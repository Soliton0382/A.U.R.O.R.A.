# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Client of the reasoner (llama.cpp server).

Prompts are built in ChatML, as in the measurements (M20-M24):
- with thinking, the prompt opens the reasoning block (`<think>\\n`): without
  it Qwen3.6 skips reasoning altogether (M22, first attempt);
- without thinking, an empty block is given, so the model answers directly.

`complete` returns the answer and the reasoning separately; `stream` yields
("thought", text) and ("answer", text) pieces as they arrive, splitting on the
closing tag even when it is cut across two pieces.

Another family (owner, 9 Oct: «se uno lo vuole cambiare con un modello suo»): its profile (mdl_formats, read from the
GGUF) says «native» — the prompt goes through llama-server's chat endpoint with the model's own template (--jinja),
the reasoning switched as the template understands it and given back apart (reasoning_content).
"""
from __future__ import annotations

import base64
import json
import math
import time
from dataclasses import dataclass
from typing import Iterator

import httpx

from . import mdl_formats, sys_config, sys_log

END_THINK = "</think>"
STOPS = ["<|im_end|>", "<|im_start|>", "<|endoftext|>"]


@dataclass
class Completion:
    answer: str
    thought: str
    tokens: int
    seconds: float
    truncated: bool          # budget exhausted before the answer ended


def chatml(system: str, user: str, think: bool) -> str:
    tail = "<think>\n" if think else "<think>\n\n</think>\n"
    return (f"<|im_start|>system\n{system}<|im_end|>\n<|im_start|>user\n{user}<|im_end|>\n"
            f"<|im_start|>assistant\n{tail}")


def chatml_turns(messages: list[dict], think: bool) -> str:
    """A multi-turn ChatML prompt (system, user, assistant, tool messages), ending with Aurora's turn.
    Tool results go back as a user turn wrapped in <tool_response>, as Qwen's own template does."""
    parts = []
    for m in messages:
        role, content = m["role"], m["content"]
        if role == "tool":
            role, content = "user", f"<tool_response>\n{content}\n</tool_response>"
        parts.append(f"<|im_start|>{role}\n{content}<|im_end|>\n")
    tail = "<think>\n" if think else "<think>\n\n</think>\n"
    return "".join(parts) + f"<|im_start|>assistant\n{tail}"


_SEEN: dict[str, tuple[float, str, float]] = {}


def model_now(cfg: sys_config.Config) -> str:
    """AURORA_LLM_MODEL as the machine's .env holds it now (cached on the file's mtime); the configuration's own
    value when the .env cannot be read."""
    env = (getattr(cfg, "base", None) or cfg).env_file
    try:
        mtime = env.stat().st_mtime
        seen = _SEEN.get(str(env))
        every = max(1.0, float(cfg["AURORA_FORMATS_CACHE_H"])) * 3600
        if not seen or seen[0] != mtime or time.time() - seen[2] > every:   # changed, or 3 times a day all the same
            model = sys_config.parse_env(env.read_text(encoding="utf-8")).get("AURORA_LLM_MODEL", "")
            if seen and seen[1] != model:
                LLM._no_tools = False                     # a new model: its template is asked for tools again
            seen = (mtime, model, time.time())
            _SEEN[str(env)] = seen
        return seen[1] or str(cfg["AURORA_LLM_MODEL"])
    except (OSError, AttributeError, TypeError):
        return str(cfg["AURORA_LLM_MODEL"])


def at_limit(data: dict) -> bool:
    """llama-server stopped at n_predict: «stop_type»: «limit» (this build, measured 20 Nov), «stopped_limit» before
    (C6xx-b: only the old field was read, so every local cut came back as a whole answer)."""
    return data.get("stop_type") == "limit" or bool(data.get("stopped_limit"))


class LLM:
    def __init__(self, cfg: sys_config.Config | None = None):
        self.cfg = cfg or sys_config.get()
        self.url = f"http://{self.cfg['AURORA_LLM_HOST']}:{self.cfg['AURORA_LLM_PORT']}"
        self.timeout = self.cfg["AURORA_LLM_TIMEOUT_S"]
        self.log = sys_log.get_logger("llm_client")

    @property
    def fmt(self):
        """The format of the model aurora-llm runs NOW: the .env's AURORA_LLM_MODEL, read again when the .env
        changes. C257: the API's pipelines kept the client built at the API's start, so after a switch from the
        Models page Aurora spoke to Nemotron, Qwen3-Next… in Qwen 3.6's ChatML with its empty think block (empty
        replies, answers in English) — the contest's numbers of every other family were not theirs."""
        return mdl_formats.local(self.cfg, model_now(self.cfg))

    # a template that refused the tools as a list (llama-server's error): the text form for this process
    _no_tools = False

    def _native(self, messages: list[dict], max_tokens: int, think: bool, stream: bool = False) -> dict:
        """The chat endpoint's body for a model with its own template (a tool's result as a user turn: not every
        template takes a «tool» role without a call id). An agent's turns go with the tools as the API's own list:
        llama-server writes them in the model's own format and reads its calls back (M169: Mistral Small 3.2 mixed
        its [TOOL_CALLS]…[ARGS] with the <tool_call> of the prompt, and no call was read)."""
        from .mdl_router import native_turns                # here: mdl_router imports this module
        native = None if self._no_tools or stream else native_turns(messages)
        if native:
            msgs = [{**m, "content": self.fmt.system(sys_config.personal(m["content"], self.cfg), think)}
                    if m["role"] == "system" else m for m in native[0]]
            return {"messages": msgs, "tools": native[1], "max_tokens": max_tokens, "stream": False,
                    "temperature": 0.6 if think else 0.0, "top_p": 0.95,
                    "chat_template_kwargs": self.fmt.kwargs(think), "cache_prompt": True}
        msgs = []
        for m in messages:
            role, content = m["role"], m["content"]
            if role == "system":
                content = self.fmt.system(sys_config.personal(content, self.cfg), think)
            elif role == "tool":
                role, content = "user", f"TOOL RESULT:\n{content}"
            msgs.append({"role": role, "content": content})
        if not msgs or msgs[0]["role"] != "system":
            line = self.fmt.system("", think).strip()
            if line:
                msgs.insert(0, {"role": "system", "content": line})
        return {"messages": msgs, "max_tokens": max_tokens, "stream": stream, "temperature": 0.6 if think else 0.0,
                "top_p": 0.95, "chat_template_kwargs": self.fmt.kwargs(think), "cache_prompt": True}

    def _chat(self, messages: list[dict], max_tokens: int, think: bool) -> Completion:
        from .mdl_router import as_text
        self._ready()
        t0 = time.time()
        body = self._native(messages, max_tokens, think)
        r = httpx.post(self.url + "/v1/chat/completions", json=body, timeout=self.timeout)
        for _ in range(2):
            # M170: gpt-oss now and then writes what llama-server cannot read back («does not match the expected …
            # format», 7 of 8 agent runs lost once the first one sent everything to the text form): the same request
            # again — a new sample — not the text form
            if r.status_code != 500 or "does not match" not in r.text:
                break
            self.log.info("local model's output not read by the server (HTTP %s): asked again", r.status_code)   # C1096
            r = httpx.post(self.url + "/v1/chat/completions", json=body, timeout=self.timeout)
        if r.status_code >= 400 and "tools" in body and "tool" in r.text.lower() and "does not match" not in r.text:
            LLM._no_tools = True                            # the model's template takes no tools: the text form
            self.log.info("local model refused the tools as a list (HTTP %s): the text form", r.status_code)   # C1096
            r = httpx.post(self.url + "/v1/chat/completions", json=self._native(messages, max_tokens, think),
                           timeout=self.timeout)
        r.raise_for_status()
        d = r.json()
        msg = d["choices"][0]["message"]
        answer, thought = as_text(msg), msg.get("reasoning_content") or ""
        if END_THINK in answer:                    # a template that leaves the reasoning in the text
            thought, _, answer = answer.partition(END_THINK)
            thought = thought.replace("<think>", "")
        return Completion(answer.strip(), thought.strip(), int((d.get("usage") or {}).get("completion_tokens") or 0),
                          time.time() - t0, d["choices"][0].get("finish_reason") == "length")

    def _ready(self) -> None:
        """A picture has the reasoner out of the GPU: the call waits for it (C486)."""
        from . import mdl_image                             # here: the client alone needs no image code
        mdl_image.swap_wait(self.cfg, self.timeout)

    def health(self) -> bool:
        try:
            return httpx.get(self.url + "/health", timeout=3).json().get("status") == "ok"
        except (httpx.HTTPError, ValueError):
            return False

    def _body(self, system: str, user: str, max_tokens: int, think: bool, stream: bool) -> dict:
        return {"prompt": chatml(sys_config.personal(system, self.cfg), user, think), "n_predict": max_tokens, "stream": stream,
                "temperature": 0.6 if think else 0.0, "top_p": 0.95, "top_k": 20,
                "stop": STOPS, "cache_prompt": True}

    def _off(self) -> dict:
        """No reasoning, in the model's own words (Qwen's: enable_thinking, as measured)."""
        return {"enable_thinking": False} if self.fmt.template == "chatml" else self.fmt.kwargs(False)

    def decide(self, system: str, user: str, options: list[str], timeout: float | None = None) -> dict[str, float] | None:
        """A choice read from the probabilities of ONE answer token, nothing generated (M197, M199: the same decisions
        as a written word, in half the time, with how sure it is). {option: probability}, summing to 1; None when the
        answer is not one of the options (the caller asks in words, as before). `timeout`: the whole call bounded,
        the swap's wait included (C706: a tie-break never left waiting on the model) — None after it."""
        system = sys_config.personal(system, self.cfg)
        if self.fmt.template == "native":
            system = self.fmt.system(system, False)
        limit = min(self.timeout, timeout) if timeout else self.timeout
        t0 = time.time()
        if timeout:
            from . import mdl_image
            mdl_image.swap_wait(self.cfg, limit)
            limit = max(0.1, limit - (time.time() - t0))
        else:
            self._ready()
        try:
            r = httpx.post(self.url + "/v1/chat/completions", timeout=limit, json={
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "max_tokens": 1, "temperature": 0.0, "logprobs": True, "top_logprobs": 10, "cache_prompt": True,
                "chat_template_kwargs": self._off()})
            r.raise_for_status()
            top = r.json()["choices"][0]["logprobs"]["content"][0]["top_logprobs"]
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            return None
        mass = dict.fromkeys(options, 0.0)
        for t in top:                                 # «KN» is the first token of «KNOWLEDGE»
            tok = t["token"].strip().upper()
            hit = [o for o in options if tok and (o.startswith(tok) or tok.startswith(o))]
            if len(hit) == 1:
                mass[hit[0]] += math.exp(t["logprob"])
        total = sum(mass.values())
        return {o: p / total for o, p in mass.items()} if total >= 0.5 else None

    def see(self, jpeg: bytes, instruction: str, max_tokens: int = 700) -> str:
        """Look at an image (JPEG bytes) and answer the instruction, without thinking.

        Goes through llama-server's chat endpoint, which applies the model's own template to the
        image; needs the vision projector (AURORA_LLM_MMPROJ) loaded."""
        self._ready()
        t0 = time.time()
        uri = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        r = httpx.post(self.url + "/v1/chat/completions", timeout=self.timeout, json={
            "messages": [{"role": "user", "content": [{"type": "text", "text": instruction},
                                                        {"type": "image_url", "image_url": {"url": uri}}]}],
            "max_tokens": max_tokens, "temperature": 0.0, "chat_template_kwargs": self._off()})
        r.raise_for_status()
        text = r.json()["choices"][0]["message"].get("content") or ""
        self.log.info("see: %d bytes image, %d chars in %.1f s", len(jpeg), len(text), time.time() - t0)
        return text.strip()

    def see_many(self, frames: list[tuple[str, bytes]], instruction: str, max_tokens: int = 1600) -> str:
        """Look at several images in order, each with its label (a video's frames with their time), in one call."""
        self._ready()
        t0 = time.time()
        parts: list[dict] = [{"type": "text", "text": instruction}]
        for label, jpeg in frames:
            parts += [{"type": "text", "text": f"Frame at {label}:"},
                      {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")}}]
        r = httpx.post(self.url + "/v1/chat/completions", timeout=self.timeout, json={
            "messages": [{"role": "user", "content": parts}], "max_tokens": max_tokens, "temperature": 0.0,
            "chat_template_kwargs": self._off()})
        r.raise_for_status()
        text = r.json()["choices"][0]["message"].get("content") or ""
        self.log.info("see_many: %d images, %d chars in %.1f s", len(frames), len(text), time.time() - t0)
        return text.strip()

    def complete(self, system: str, user: str, max_tokens: int, think: bool = False) -> Completion:
        if self.fmt.template == "native":
            return self._chat([{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens, think)
        self._ready()
        t0 = time.time()
        r = httpx.post(self.url + "/completion", json=self._body(system, user, max_tokens, think, False),
                       timeout=self.timeout)
        r.raise_for_status()
        data = r.json()
        text = data.get("content", "")
        if think:
            thought, found, answer = text.partition(END_THINK)
            if not found:                          # the budget ended inside the reasoning
                thought, answer = text, ""
        else:
            thought, answer = "", text
        done = Completion(answer.strip(), thought.strip(), int(data.get("tokens_predicted", 0)),
                          time.time() - t0, at_limit(data) or (think and not found))
        self.log.debug("complete: think=%s %d tokens in %.1f s%s", think, done.tokens, done.seconds,
                       " (truncated)" if done.truncated else "")
        return done

    def count_tokens(self, text: str) -> int:
        """Tokens of a text for this model (llama-server /tokenize)."""
        r = httpx.post(self.url + "/tokenize", json={"content": text}, timeout=60)
        r.raise_for_status()
        return len(r.json()["tokens"])

    def complete_turns(self, messages: list[dict], max_tokens: int, think: bool = False) -> Completion:
        """Like complete(), for a conversation of several turns (agents)."""
        if self.fmt.template == "native":
            return self._chat(messages, max_tokens, think)
        self._ready()
        t0 = time.time()
        messages = [{**m, "content": sys_config.personal(m["content"], self.cfg)} if m["role"] == "system" else m for m in messages]
        body = {"prompt": chatml_turns(messages, think), "n_predict": max_tokens, "stream": False,
                "temperature": 0.6 if think else 0.0, "top_p": 0.95, "top_k": 20, "stop": STOPS, "cache_prompt": True}
        r = httpx.post(self.url + "/completion", json=body, timeout=self.timeout)
        r.raise_for_status()
        data = r.json()
        text = data.get("content", "")
        found = True
        if think:
            thought, found, answer = text.partition(END_THINK)
            if not found:
                thought, answer = text, ""
        else:
            thought, answer = "", text
        return Completion(answer.strip(), thought.strip(), int(data.get("tokens_predicted", 0)), time.time() - t0,
                          at_limit(data) or (think and not found))

    def _stream_native(self, system: str, user: str, max_tokens: int, think: bool) -> Iterator[tuple[str, str]]:
        body = self._native([{"role": "system", "content": system}, {"role": "user", "content": user}], max_tokens,
                            think, stream=True)
        self.last_speed = None
        self.last_truncated = False
        self._ready()
        with httpx.stream("POST", self.url + "/v1/chat/completions", json=body, timeout=self.timeout) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data: ") or line.strip() == "data: [DONE]":
                    continue
                choice = (json.loads(line[6:]).get("choices") or [{}])[0]
                if choice.get("finish_reason"):
                    self.last_truncated = choice["finish_reason"] == "length"     # C6xx-e
                delta = choice.get("delta") or {}
                if delta.get("reasoning_content"):
                    yield "thought", delta["reasoning_content"]
                if delta.get("content"):
                    yield "answer", delta["content"]

    def stream(self, system: str, user: str, max_tokens: int, think: bool = False) -> Iterator[tuple[str, str]]:
        if self.fmt.template == "native":
            yield from self._stream_native(system, user, max_tokens, think)
            return
        self._ready()
        phase = "thought" if think else "answer"
        pending = ""
        self.last_speed = None
        self.last_truncated = False
        with httpx.stream("POST", self.url + "/completion", json=self._body(system, user, max_tokens, think, True),
                          timeout=self.timeout) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                chunk = json.loads(line[6:])
                piece = chunk.get("content", "")
                if chunk.get("stop"):                               # the room ended inside the text (C6xx-e)
                    self.last_truncated = at_limit(chunk)
                if chunk.get("stop") and chunk.get("timings"):      # measured by llama-server, not estimated
                    tm = chunk["timings"]
                    self.last_speed = {"tokens": tm.get("predicted_n"), "per_second": round(tm.get("predicted_per_second", 0), 1)}
                if phase == "answer":
                    if piece:
                        yield "answer", piece
                    continue
                pending += piece
                if END_THINK in pending:
                    before, _, after = pending.partition(END_THINK)
                    if before:
                        yield "thought", before
                    phase, pending = "answer", ""
                    if after.lstrip():
                        yield "answer", after.lstrip()
                    continue
                keep = len(END_THINK) - 1              # the tag may be cut across two pieces
                if len(pending) > keep:
                    yield "thought", pending[:-keep]
                    pending = pending[-keep:]
        if phase == "thought" and pending:
            yield "thought", pending
