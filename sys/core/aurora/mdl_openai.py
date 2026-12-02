# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""An OpenAI-compatible model (the local server, a cloud provider, a service the admin added): its chat, its native
tool calls translated to and from the agent's own form, its pictures, the models a provider lists — moved out of
mdl_router.py: the module size rule."""
from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Iterator

import httpx

from . import sys_config, sys_log
from .mdl_llm import Completion
from . import mdl_router as R  # its names read at the call (the ones tests change hold)


# the agent's tools in its system prompt (agt_loop.Agent._system): one JSON spec per line, then the call format
TOOLS_LIST = re.compile(r"<tools>\n(.*?)\n</tools>", re.S)


TOOLS_BLOCK = re.compile(r"# Tools\n.*?</tool_call>", re.S)


NATIVE_NOTE = "# Tools\n\nCall the functions you are given through the API's tool calls, one or more per turn."


# a reply's tool_calls as the API gave them, by (name, arguments): sent back as they were — Gemini 3 refuses a call
# without the thought_signature it attached (measured 10 Oct: 400 «Function call is missing a thought_signature»)
_GIVEN: dict[tuple[str, str], dict] = {}
_GIVEN_MAX = 256


def _key(name: str, args) -> tuple[str, str]:
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except ValueError:
            return name, args
    return name, json.dumps(args, ensure_ascii=False, sort_keys=True)


def native_turns(messages: list[dict]) -> tuple[list[dict], list[dict]] | None:
    """(messages, tools) in the chat API's own tool form (roadmap 73: «ricordati delle API tool calling»), from the
    agent's text form: the specs leave the system prompt for the request's `tools`, an assistant turn's calls become
    its tool_calls, each tool result answers its call by id. None when the turns carry no tool list (a plain chat) or
    a spec is not JSON: the text form then goes as it is."""
    from .agt_calls import parse
    system = next((m for m in messages if m["role"] == "system" and isinstance(m["content"], str)
                   and TOOLS_LIST.search(m["content"])), None)
    if system is None:
        return None
    try:
        tools = [json.loads(x) for x in TOOLS_LIST.search(system["content"]).group(1).splitlines() if x.strip()]
    except ValueError:
        return None
    out: list[dict] = []
    waiting: list[str] = []                             # ids of the last calls not answered yet

    def settle():                                       # every call needs its answer, or the API refuses the turn
        while waiting:
            out.append({"role": "tool", "tool_call_id": waiting.pop(0), "content": "(no result)"})
    for n, m in enumerate(messages):
        if m is system:
            out.append({"role": "system", "content": TOOLS_BLOCK.sub(NATIVE_NOTE, m["content"])})
        elif m["role"] == "assistant":
            settle()
            _, calls, said = parse(m["content"] or "")
            native = []
            for k, raw in enumerate(calls):
                try:
                    c = json.loads(raw)
                    name, args = str(c["name"]), c.get("arguments") or {}
                except (ValueError, KeyError, TypeError):
                    continue
                given = _GIVEN.get(_key(name, args))
                native.append(given or {"id": f"call_{n}_{k}", "type": "function", "function": {
                    "name": name, "arguments": args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)}})
            if native:
                out.append({"role": "assistant", "content": said or None, "tool_calls": native})
                waiting = [c["id"] for c in native]
            else:
                out.append({"role": "assistant", "content": m["content"]})
        elif m["role"] == "tool" and waiting:
            out.append({"role": "tool", "tool_call_id": waiting.pop(0), "content": m["content"]})
        elif m["role"] == "tool":                       # a result with no call left to answer: said as text
            out.append({"role": "user", "content": f"TOOL RESULT:\n{m['content']}"})
        else:
            settle()
            out.append({"role": m["role"], "content": m["content"]})
    settle()
    return out, tools


def as_text(message: dict) -> str:
    """A reply's native tool_calls written in the agent's own <tool_call> form, after its words."""
    text = (message.get("content") or "").strip()
    for c in message.get("tool_calls") or []:
        fn = c.get("function") or {}
        try:
            args = json.loads(fn.get("arguments") or "{}")
        except ValueError:
            args = fn.get("arguments")
        _GIVEN[_key(fn.get("name", ""), args)] = c
        while len(_GIVEN) > _GIVEN_MAX:
            _GIVEN.pop(next(iter(_GIVEN)))
        text += "\n<tool_call>\n" + json.dumps({"name": fn.get("name", ""), "arguments": args}, ensure_ascii=False) \
                + "\n</tool_call>"
    return text.strip()


class OpenAICompatLLM:
    """Chat completions of OpenAI, Google Gemini, xAI, Mistral, OpenRouter (same protocol)."""
    context_tokens = 128_000

    def __init__(self, provider: str, model: str, cfg: sys_config.Config | None = None):
        self.cfg = cfg or sys_config.get()
        self.name, self.model = provider, model
        spec = R.PROVIDERS[provider]
        from . import mdl_accounts
        self.base, self.key = R.base_url(provider, self.cfg), mdl_accounts.key_for(self.cfg, provider, spec["key"])
        self.key_optional = bool(spec.get("key_optional"))
        self.log = sys_log.get_logger("llm_client")
        self.last_speed = None

    def _headers(self) -> dict:
        if not self.base:
            raise RuntimeError(f"{R.PROVIDERS[self.name].get('base_key')} is empty")
        if not self.key and not self.key_optional:
            raise RuntimeError(f"{R.PROVIDERS[self.name]['key']} is empty")
        return {**({"Authorization": f"Bearer {self.key}"} if self.key else {}), "Content-Type": "application/json"}

    def _account(self, usage: dict, seconds: float) -> None:
        self.log.info("%s %s: in %s out %s, %.1f s", self.name, self.model, usage.get("prompt_tokens"),
                      usage.get("completion_tokens"), seconds)
        sys_log.trace("llm_client", "cloud.call", {"provider": self.name, "model": self.model, "usage": usage,
                                                   "cost_usd": usage.get("cost"), "seconds": round(seconds, 2)})
        from . import mdl_budget
        mdl_budget.record(self.cfg, self.name, usage)

    # (provider, model) that refused a parameter: not sent to them again in this process
    _refused: set[tuple[str, str, str]] = set()
    THINK_ROOM = 4096                                  # C209: added once when the thinking took the whole budget

    def _post(self, body: dict) -> dict:
        """One chat call. A parameter the model refuses (reasoning_effort on a model that does not think, max_tokens
        where only max_completion_tokens is accepted) is dropped or renamed once, and remembered."""
        body = dict(body)
        if (self.name, self.model, "reasoning_effort") in self._refused:
            body.pop("reasoning_effort", None)
        if (self.name, self.model, "max_tokens") in self._refused and "max_tokens" in body:
            body["max_completion_tokens"] = body.pop("max_tokens")
        for _ in range(3):
            r = httpx.post(f"{self.base}/chat/completions", headers=self._headers(),
                           timeout=self.cfg["AURORA_LLM_TIMEOUT_S"], json=body)
            low = r.text.lower() if r.status_code in (400, 422) else ""
            if "reasoning_effort" in body and "reasoning" in low:
                self._refused.add((self.name, self.model, "reasoning_effort"))
                body.pop("reasoning_effort")
            elif "max_tokens" in body and "max_completion_tokens" in low:
                self._refused.add((self.name, self.model, "max_tokens"))
                body["max_completion_tokens"] = body.pop("max_tokens")
            else:
                break
        r.raise_for_status()
        return r.json()

    def _chat(self, messages: list[dict], max_tokens: int, think: bool = False, tools: list | None = None) -> Completion:
        t0 = time.time()
        body = {"model": self.model, "messages": messages, "max_tokens": max_tokens}
        if tools:
            body["tools"] = tools
        if not think:                                  # a short step: as little thinking as the model allows
            body["reasoning_effort"] = "low"
        d = self._post(body)
        text = as_text(d["choices"][0]["message"])
        if d["choices"][0].get("finish_reason") == "length" and (not text or R._thought(d, max_tokens)):
            # C209: a model that cannot stop thinking (Gemini pro) counts its thinking in max_tokens: with the 16-32
            # tokens of a short step it answered nothing (measured 8 Oct 2026, gemini-pro-latest: 0 tokens of answer).
            # C230: or a few words of it — 6 visible of 200, 190 thought: the question cut to «La mia mail è [EMAIL»
            self.log.info("%s %s: the thinking took all %d tokens, asked again with %d more", self.name, self.model,
                          max_tokens, self.THINK_ROOM)
            self._account(d.get("usage") or {}, time.time() - t0)
            d = self._post({**body, "max_tokens": max_tokens + self.THINK_ROOM})
            text = as_text(d["choices"][0]["message"])
        self._account(d.get("usage") or {}, time.time() - t0)
        u = d.get("usage") or {}
        return Completion(text, "", int(u.get("completion_tokens") or 0), time.time() - t0,
                          d["choices"][0].get("finish_reason") == "length")

    def complete(self, system: str, user: str, max_tokens: int, think: bool = False) -> Completion:
        return self._chat([{"role": "system", "content": sys_config.personal(system, self.cfg)},
                           {"role": "user", "content": user}], max_tokens, think)

    def complete_turns(self, messages: list[dict], max_tokens: int, think: bool = False) -> Completion:
        from . import mdl_formats
        native = native_turns(messages) if (self.name, self.model, "tools") not in self._refused else None
        if native and mdl_formats.cloud(self.cfg, self.name, self.model).native_tools:
            msgs, tools = native
            msgs = [{**m, "content": sys_config.personal(m["content"], self.cfg)} if m["role"] == "system" else m
                    for m in msgs]
            try:
                return self._chat(msgs, max_tokens, think, tools)
            except httpx.HTTPStatusError as e:          # a model that refuses tools after all: the text form, from now on
                if e.response.status_code not in (400, 404, 422) or "tool" not in e.response.text.lower():
                    raise
                self._refused.add((self.name, self.model, "tools"))
                self.log.info("%s %s refused native tools (%s): the text form", self.name, self.model,
                              e.response.text[:160])
        msgs = [{"role": "user" if m["role"] == "tool" else m["role"],
                 "content": (f"TOOL RESULT:\n{m['content']}" if m["role"] == "tool" else
                             sys_config.personal(m["content"], self.cfg) if m["role"] == "system" else m["content"])}
                for m in messages]
        return self._chat(msgs, max_tokens, think)

    def stream(self, system: str, user: str, max_tokens: int, think: bool = False) -> Iterator[tuple[str, str]]:
        c = self.complete(system, user, max_tokens, think)             # one piece: simple and measured
        self.last_speed = {"tokens": c.tokens, "per_second": round(c.tokens / max(0.001, c.seconds), 1)}
        yield "answer", c.answer

    def see(self, jpeg: bytes, instruction: str, max_tokens: int = 700) -> str:
        uri = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        return self._chat([{"role": "user", "content": [{"type": "text", "text": instruction},
                                                          {"type": "image_url", "image_url": {"url": uri}}]}], max_tokens).answer

    def see_many(self, frames: list[tuple[str, bytes]], instruction: str, max_tokens: int = 1600) -> str:
        parts: list[dict] = [{"type": "text", "text": instruction}]
        for label, jpeg in frames:
            parts += [{"type": "text", "text": f"Frame at {label}:"},
                      {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")}}]
        return self._chat([{"role": "user", "content": parts}], max_tokens).answer

    def count_tokens(self, text: str) -> int:
        return len(text) // 3                                          # an estimate: these APIs have no counter


def list_models(provider: str, cfg: sys_config.Config | None = None) -> list[str]:
    """The provider's own list of models (GET /models)."""
    cfg = cfg or sys_config.get()
    R._services(cfg)
    spec = R.PROVIDERS[provider]
    if spec["kind"] == "local":
        return [Path(str(cfg["AURORA_LLM_MODEL"])).name]
    if spec["kind"] == "claude_code":
        return ["opus", "sonnet", "haiku"]                             # the CLI's own aliases
    from . import mdl_accounts
    key = mdl_accounts.key_for(cfg, provider, spec.get("key") or "")
    if not R.configured(provider, cfg):
        raise RuntimeError(f"{spec.get('base_key') if spec.get('base_key') and not R.base_url(provider, cfg) else spec['key']}"
                           " is empty: add it in the plugin's settings")
    headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"} if spec["kind"] == "anthropic"
               else {"Authorization": f"Bearer {key}"} if key else {})
    r = httpx.get(f"{R.base_url(provider, cfg)}/models", headers=headers, timeout=30)
    r.raise_for_status()
    data = r.json().get("data") or r.json().get("models") or []
    return sorted({(m.get("id") or m.get("name") or "").removeprefix("models/") for m in data} - {""})
