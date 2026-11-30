# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Cloud reasoners with the same interface as the local one (mdl_llm.LLM).

  anthropic     Anthropic Messages API over HTTPS (AURORA_ANTHROPIC_API_KEY): thinking, streaming,
                images, token counting.
  claude_code   the Claude Code CLI in print mode (`claude -p`), with the owner's subscription:
                no tools, no project settings, run from an empty folder; streaming; cost reported.

Only the reasoning roles go to the cloud (AURORA_CLOUD_ROLES); the small service calls (route,
translation, gate, verification, vision) stay on the local model. Every call logs its tokens and,
when known, its cost, so that the saving of the compression (txt_compress) is measured, not assumed.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
import tempfile
import time
from contextlib import contextmanager
from typing import Iterator

import httpx

from . import sys_config, sys_ethics, sys_log

TRANSCRIPT_DAYS = 30     # the CLI's own copy of a conductor session not used for this long is removed (C572)
_purged: dict[str, float] = {}
from .mdl_llm import Completion

API = "https://api.anthropic.com/v1"


def _flatten(messages: list[dict]) -> tuple[str, str]:
    """(system, transcript) of a multi-turn conversation, for a provider that takes one prompt."""
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    lines = []
    for m in messages:
        if m["role"] == "user":
            lines.append(f"USER:\n{m['content']}")
        elif m["role"] == "assistant":
            lines.append(f"ASSISTANT:\n{m['content']}")
        elif m["role"] == "tool":
            lines.append(f"TOOL RESULT:\n<tool_response>\n{m['content']}\n</tool_response>")
    lines.append("Continue as ASSISTANT: write only your next turn.")
    return system, "\n\n".join(lines)


def cli_folder(path) -> str:
    """The name the CLI gives a working folder under <config>/projects: its path, every other character a dash."""
    import re
    return re.sub(r"[^A-Za-z0-9]", "-", str(path))


def purge_transcripts(cfg: sys_config.Config, config_dir: str = "", now: float | None = None, every_s: float = 3600) -> int:
    """C572: the CLI keeps each session it may resume (the conductor's talk, one per project and user) as a plain
    file under its own configuration folder, for ever. It must stay readable by the CLI, so it cannot be sealed: what
    Aurora sends there is masked, the folders are made the account's alone (0700/0600), and a session not used for
    TRANSCRIPT_DAYS is removed — Aurora's own sealed copy of the talk stays, and the conductor starts a new CLI
    session when the old one is gone. Only the folders of Aurora's own working folders (<status>/claude_code/…)
    are touched, never another project of the same account. At most once every `every_s` per folder."""
    from pathlib import Path
    now = now or time.time()
    home = Path(config_dir) if config_dir else Path.home() / ".claude"
    if now - _purged.get(str(home), 0) < every_s:
        return 0
    _purged[str(home)] = now
    mine = cli_folder(cfg.path("AURORA_STATUS_DIR") / "claude_code")
    gone = 0
    for d in (home / "projects").glob(mine + "*") if (home / "projects").is_dir() else []:
        if not d.is_dir() or d.is_symlink():
            continue
        for f in sorted(d.rglob("*"), reverse=True):       # files first, then the folders they leave empty
            try:
                if f.is_symlink():
                    continue
                if f.is_file() and now - f.stat().st_mtime > TRANSCRIPT_DAYS * 86400:
                    f.unlink()
                    gone += 1
                elif f.is_file():
                    f.chmod(0o600)
                elif f.is_dir() and not any(f.iterdir()):
                    f.rmdir()
            except OSError:
                continue
        try:
            d.chmod(0o700)
        except OSError:
            pass
    if gone:
        sys_log.get_logger("llm_client").info("audit: claude_code: %d transcripts older than %d days removed",
                                              gone, TRANSCRIPT_DAYS)
    return gone


def forget_user(cfg: sys_config.Config, user: str) -> int:
    """C572: a purged user's conductor sessions gone from the CLI too — their working folders
    (<status>/claude_code/talk/<user>/<project>) and the transcripts the CLI kept for each of them, in every login's
    folder (the shared accounts', the service's own): they waited there up to TRANSCRIPT_DAYS. Only the folders named
    exactly after this user's working folders. Returns how many transcript folders were removed."""
    import shutil
    from pathlib import Path
    base = cfg.base or cfg
    talk = base.path("AURORA_STATUS_DIR") / "claude_code" / "talk" / user
    if not user or "/" in user or user in (".", "..") or not talk.is_dir() or talk.is_symlink():
        return 0
    names = {cli_folder(p) for p in talk.iterdir() if p.is_dir()}
    homes = [Path.home() / ".claude"] + [Path(os.environ[k]) for k in ("CLAUDE_CONFIG_DIR",) if os.environ.get(k)]
    accounts = base.path("AURORA_STATUS_DIR") / "cloud_accounts"
    homes += [d for d in accounts.iterdir() if d.is_dir()] if accounts.is_dir() else []
    gone = 0
    for home in homes:
        for name in names:
            d = home / "projects" / name
            if d.is_dir() and not d.is_symlink():
                shutil.rmtree(d, ignore_errors=True)
                gone += 1
    shutil.rmtree(talk, ignore_errors=True)
    sys_log.get_logger("llm_client").info("audit: claude_code: a purged user's sessions removed (%d transcript folders)", gone)
    return gone


class ClaudeCodeLLM:
    name = "claude_code"
    context_tokens = 200_000
    shell_login = False
    max_usd = None                                         # N149: a caller's --max-budget-usd (None: none)
    last_cost = None                                       # the last call's total_cost_usd, as the CLI said it

    def __init__(self, cfg: sys_config.Config | None = None, model: str | None = None, shell_login: bool = False):
        self.cfg = cfg or sys_config.get()
        self.shell_login = shell_login                     # a benchmark run from a person's shell (C489, _env)
        # resolved here: on Windows a bare «claude» is only looked for as claude.exe, and npm installs claude.cmd
        # (found on a real Windows, 9 Oct: WinError 2); shutil.which follows PATHEXT there, and is the same path on Linux
        # absolute: Windows's which also looks in the current folder and answers «.\claude.CMD», wrong from the cwd below
        found = shutil.which(str(self.cfg["AURORA_CLAUDE_CODE_BIN"]))
        self.bin = os.path.abspath(found) if found else str(self.cfg["AURORA_CLAUDE_CODE_BIN"])
        self.model = model or self.cfg["AURORA_CLAUDE_CODE_MODEL"]
        self.cwd = self.cfg.path("AURORA_STATUS_DIR") / "claude_code"      # empty: no project instructions
        self.cwd.mkdir(parents=True, exist_ok=True)
        self.log = sys_log.get_logger("llm_client")

    @contextmanager
    def _command(self, system: str, stream: bool, max_tokens: int):
        """The command, with its system prompt in a private file removed once the call is over — always (C572: under
        100 KB it was an argument, and a process's arguments are read by every local account: the prompt is masked,
        but it still carries the conversation). A long one never fitted an argument anyway (C370: Linux, 128 KB)."""
        cmd = self._cmd(system, stream, max_tokens)
        i = cmd.index("--system-prompt")
        f = tempfile.NamedTemporaryFile("w", encoding="utf-8", prefix="aurora-sys-", suffix=".txt", delete=False)  # 0600
        try:
            with f:
                f.write(cmd[i + 1])
            yield cmd[:i] + ["--system-prompt-file", f.name] + cmd[i + 2:]
        finally:
            os.unlink(f.name)

    def _cmd(self, system: str, stream: bool, max_tokens: int) -> list[str]:
        # The CLI has no output limit (A16): the budget is stated in the prompt; Italian measured at ~3.1
        # tokens per word (273 tokens / 88 words), so 0.35 words per token.
        system = sys_config.personal(system, self.cfg) + f"\n\nLENGTH: answer in at most about {max(20, int(max_tokens * 0.35))} words."
        # --strict-mcp-config with no --mcp-config: no MCP server at all. Without it the CLI loads the account's
        # claude.ai connectors (C133): the model saw those tools, called Aurora's in that form and failed, and could
        # act on the owner's account. The text is the only channel: Aurora's tools go through her own CALL format.
        cmd = [self.bin, "-p", "--model", self.model, "--no-session-persistence", "--tools", "",
               "--setting-sources", "", "--strict-mcp-config", "--system-prompt", system]
        if self.max_usd is not None:
            cmd += ["--max-budget-usd", str(self.max_usd)]
        return cmd + (["--output-format", "stream-json", "--include-partial-messages", "--verbose"] if stream
                      else ["--output-format", "json"])

    def _account(self, d: dict, seconds: float) -> None:
        u = d.get("usage", {})
        self.last_cost = d.get("total_cost_usd")
        self.log.info("claude_code %s: in %s (+cache %s/%s) out %s, cost %.4f USD, %.1f s", self.model,
                      u.get("input_tokens"), u.get("cache_read_input_tokens"), u.get("cache_creation_input_tokens"),
                      u.get("output_tokens"), d.get("total_cost_usd") or 0, seconds)
        sys_log.trace("llm_client", "cloud.call", {"provider": self.name, "model": self.model, "usage": u,
                                                   "cost_usd": d.get("total_cost_usd"), "seconds": round(seconds, 2)})
        from . import mdl_budget
        mdl_budget.record(self.cfg, self.name, u)

    @staticmethod
    def _cap(max_tokens: int) -> dict:
        """The CLI's own output ceiling (CLAUDE_CODE_MAX_OUTPUT_TOKENS): twice what was asked, 4,096 to 64,000 — it
        ignores max_tokens (C43), and one agent turn wrote 128,159 tokens in 10 minutes (C313)."""
        return {**os.environ, "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(min(64000, max(4096, 2 * int(max_tokens))))}

    def _env(self, max_tokens: int) -> dict:
        """The ceiling and this user's account (mdl_accounts: CLAUDE_CONFIG_DIR, logged in from the page; 106)."""
        from . import mdl_accounts
        account = mdl_accounts.claude_env(self.cfg)
        if account is None:
            raise RuntimeError("no Claude account for this user (the admin's policy: their own account)")
        # the shared account's credentials are the service user's alone: from a shell, that shell's own login (C489)
        if self.shell_login and not os.access(os.path.join(account.get("CLAUDE_CONFIG_DIR", ""), ".credentials.json"), os.R_OK):
            account = {}
        try:                                               # C572: the CLI's old transcripts of Aurora's sessions go
            purge_transcripts(self.cfg, account.get("CLAUDE_CONFIG_DIR") or os.environ.get("CLAUDE_CONFIG_DIR") or "")
        except OSError as e:
            self.log.warning("claude_code: old transcripts not removed: %s", e)
        return {**self._cap(max_tokens), **account}

    def complete(self, system: str, user: str, max_tokens: int, think: bool = False) -> Completion:
        t0 = time.time()
        with self._command(system, False, max_tokens) as cmd:
            r = subprocess.run(cmd, input=user, capture_output=True, text=True,
                               timeout=self.cfg["AURORA_LLM_TIMEOUT_S"], cwd=self.cwd, env=self._env(max_tokens))
        try:
            d = json.loads(r.stdout)
        except ValueError:
            raise RuntimeError(f"claude -p failed: {(r.stderr or r.stdout)[-400:]}")
        if d.get("is_error") and "output token maximum" in str(d.get("result", "")):
            self._account(d, time.time() - t0)            # over the ceiling: a truncated turn, said as such
            return Completion("", "", int(d.get("usage", {}).get("output_tokens", 0)), time.time() - t0, True)
        if d.get("is_error"):
            raise RuntimeError(f"claude -p: {d.get('result') or d.get('api_error_status')}")
        self._account(d, time.time() - t0)
        return Completion(str(d.get("result", "")).strip(), "", int(d.get("usage", {}).get("output_tokens", 0)),
                          time.time() - t0, d.get("stop_reason") == "max_tokens")

    def stream(self, system: str, user: str, max_tokens: int, think: bool = False) -> Iterator[tuple[str, str]]:
        t0 = time.time()
        with self._command(system, True, max_tokens) as cmd:
            p = subprocess.Popen(cmd, env=self._env(max_tokens),
                                 stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True, cwd=self.cwd)
            p.stdin.write(user)
            p.stdin.close()
            self.last_speed, first = None, None
            for line in p.stdout:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "stream_event" and e["event"].get("type") == "content_block_delta":
                    delta = e["event"]["delta"]
                    first = first or time.time()
                    if delta.get("type") == "text_delta":
                        yield "answer", delta["text"]
                    elif delta.get("type") == "thinking_delta":
                        yield "thought", delta.get("thinking", "")
                elif e.get("type") == "result":
                    self._account(e, time.time() - t0)
                    if e.get("is_error") and "output token maximum" not in str(e.get("result", "")):
                        # 12 Nov: the subscription's 5-hour limit came back as a «result» with is_error and no text:
                        # the chat got an empty answer. Raised, the router answers with the local model
                        p.kill()
                        raise RuntimeError(f"claude -p: {str(e.get('result') or e.get('api_error_status'))[:300]}")
                    n = int(e.get("usage", {}).get("output_tokens", 0))
                    if n and first:
                        self.last_speed = {"tokens": n, "per_second": round(n / max(0.001, time.time() - first), 1)}
            p.wait(timeout=30)
            if first is None and p.returncode:            # died with nothing said: the router's local fallback
                raise RuntimeError(f"claude -p exited {p.returncode}: {(p.stderr.read() or '')[-300:]}")

    def complete_turns(self, messages: list[dict], max_tokens: int, think: bool = False) -> Completion:
        system, transcript = _flatten(messages)
        return self.complete(system, transcript, max_tokens, think)

    def count_tokens(self, text: str) -> int:
        return len(text) // 4                              # the CLI has no tokenizer: an estimate

    def see(self, jpeg: bytes, instruction: str, max_tokens: int = 700) -> str:
        raise NotImplementedError("vision stays on the local model")


class AnthropicLLM:
    name = "anthropic"
    context_tokens = 200_000

    def __init__(self, cfg: sys_config.Config | None = None, model: str | None = None):
        self.cfg = cfg or sys_config.get()
        self.model = model or self.cfg["AURORA_ANTHROPIC_MODEL"]
        from . import mdl_accounts
        self.key = mdl_accounts.key_for(self.cfg, "anthropic", "AURORA_ANTHROPIC_API_KEY")
        self.log = sys_log.get_logger("llm_client")

    def _headers(self) -> dict:
        if not self.key:
            raise RuntimeError("AURORA_ANTHROPIC_API_KEY is empty")
        return {"x-api-key": self.key, "anthropic-version": "2023-06-01", "content-type": "application/json"}

    def _body(self, system: str, messages: list[dict], max_tokens: int, think: bool, stream: bool) -> dict:
        budget = min(self.cfg["AURORA_PIPELINE_THINK_TOKENS"], max(1024, max_tokens - 1024)) if think else 0
        body = {"model": self.model, "system": sys_config.personal(system, self.cfg), "messages": messages, "stream": stream,
                "max_tokens": max_tokens + budget if think else max_tokens}
        if think:
            body["thinking"] = {"type": "enabled", "budget_tokens": budget}
        return body

    def _account(self, usage: dict, seconds: float) -> None:
        self.log.info("anthropic %s: in %s out %s, %.1f s", self.model, usage.get("input_tokens"),
                      usage.get("output_tokens"), seconds)
        from . import mdl_budget
        mdl_budget.record(self.cfg, self.name, usage)
        sys_log.trace("llm_client", "cloud.call", {"provider": self.name, "model": self.model, "usage": usage,
                                                   "seconds": round(seconds, 2)})

    @staticmethod
    def _turns(messages: list[dict]) -> tuple[str, list[dict]]:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        out = []
        for m in messages:
            if m["role"] == "system":
                continue
            role = "assistant" if m["role"] == "assistant" else "user"
            text = m["content"] if m["role"] != "tool" else f"<tool_response>\n{m['content']}\n</tool_response>"
            if out and out[-1]["role"] == role:
                out[-1]["content"] += "\n\n" + text
            else:
                out.append({"role": role, "content": text})
        return system, out

    def _complete(self, system: str, messages: list[dict], max_tokens: int, think: bool) -> Completion:
        t0 = time.time()
        r = httpx.post(f"{API}/messages", headers=self._headers(), timeout=self.cfg["AURORA_LLM_TIMEOUT_S"],
                       json=self._body(system, messages, max_tokens, think, False))
        if r.status_code >= 400:
            raise RuntimeError(f"Anthropic {r.status_code}: {r.text[:300]}")
        d = r.json()
        answer = "".join(b.get("text", "") for b in d["content"] if b["type"] == "text")
        thought = "".join(b.get("thinking", "") for b in d["content"] if b["type"] == "thinking")
        self._account(d.get("usage", {}), time.time() - t0)
        return Completion(answer.strip(), thought.strip(), int(d.get("usage", {}).get("output_tokens", 0)),
                          time.time() - t0, d.get("stop_reason") == "max_tokens")

    def complete(self, system: str, user: str, max_tokens: int, think: bool = False) -> Completion:
        return self._complete(system, [{"role": "user", "content": user}], max_tokens, think)

    def complete_turns(self, messages: list[dict], max_tokens: int, think: bool = False) -> Completion:
        system, msgs = self._turns(messages)
        return self._complete(system, msgs, max_tokens, think)

    def stream(self, system: str, user: str, max_tokens: int, think: bool = False) -> Iterator[tuple[str, str]]:
        t0 = time.time()
        body = self._body(system, [{"role": "user", "content": user}], max_tokens, think, True)
        with httpx.stream("POST", f"{API}/messages", headers=self._headers(), json=body,
                          timeout=self.cfg["AURORA_LLM_TIMEOUT_S"]) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Anthropic {r.status_code}: {r.read()[:300]!r}")
            usage, first = {}, None
            self.last_speed = None
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                e = json.loads(line[6:])
                if e.get("type") == "content_block_delta":
                    first = first or time.time()
                    d = e["delta"]
                    if d.get("type") == "text_delta":
                        yield "answer", d["text"]
                    elif d.get("type") == "thinking_delta":
                        yield "thought", d.get("thinking", "")
                elif e.get("type") == "message_delta":
                    usage = e.get("usage", usage)
        self._account(usage, time.time() - t0)
        n = int(usage.get("output_tokens", 0))
        if n and first:
            self.last_speed = {"tokens": n, "per_second": round(n / max(0.001, time.time() - first), 1)}

    def count_tokens(self, text: str) -> int:
        r = httpx.post(f"{API}/messages/count_tokens", headers=self._headers(), timeout=30,
                       json={"model": self.model, "messages": [{"role": "user", "content": text}]})
        return r.json().get("input_tokens", len(text) // 4) if r.status_code < 400 else len(text) // 4

    def see(self, jpeg: bytes, instruction: str, max_tokens: int = 700) -> str:
        msg = [{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode()}},
            {"type": "text", "text": instruction}]}]
        return self._complete("", msg, max_tokens, False).answer

    def see_many(self, frames: list[tuple[str, bytes]], instruction: str, max_tokens: int = 1600) -> str:
        """Several images in order, each with its label (a video's frames with their time), in one call."""
        parts: list[dict] = [{"type": "text", "text": instruction}]
        for label, jpeg in frames:
            parts += [{"type": "text", "text": f"Frame at {label}:"},
                      {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                   "data": base64.b64encode(jpeg).decode()}}]
        return self._complete("", [{"role": "user", "content": parts}], max_tokens, False).answer
