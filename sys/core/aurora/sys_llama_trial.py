# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🦙 The trial of a llama.cpp build (N193; owner, 21 Dec: «llama.cpp lo teniamo aggiornato con la sicurezza di non
rompere niente»): one engine started on a free loopback port with the production flags, asked the same fixed things,
measured, stopped. sys_llama_update calls it twice in the same window (Aurora asleep, the GPUs hers): the current
engine, then the candidate, so both are measured the same way.

  engine     llama-server of <root>/bin, svc_llm.command() with only the folder and the port changed (the model, the
             context, the split, the cache type, --jinja: what production runs); its output in
             <AURORA_LOG_DIR>/llm/llama_trial.log.
  measure    one warm-up request (M474: the first prompt of a fresh server is ~18 % slower), then REPEATS requests of
             the same invented ~3,100-token text, 128 tokens written with ignore_eos, temperature 0, no prompt cache:
             the median of reading and writing tokens/s, and the spread of the repeats (max − min over the median).
  check      a deterministic question (temperature 0, thinking off) whose answer is known: the engine must give it.
  compare    «ok» only when the candidate starts, answers right, and is not slower than the current engine on either
             reading or writing beyond the tolerance (AURORA_LLAMA_UPDATE_TOLERANCE_PCT). A spread of the repeats
             larger than the tolerance makes the trial «noisy»: nothing is decided, it is tried again.
Never the honeypot's port, never the reasoner's or the API's.
"""
from __future__ import annotations

import dataclasses
import os
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

import httpx

from . import sys_config

REPEATS = 3                 # after the warm-up; the median of three
N_PREDICT = 128             # tokens written per request (M474: 128 → spread 0.5 % within one server)
START_LIMIT_S = 300         # as aurora-llm's TimeoutStartSec (M473: 4.1 s warm, 44.4 s for a 36 GB file on a cold disk)
REQUEST_S = 300
NEVER_PORTS = {8088}        # the honeypot (sec_detonate): never probed, never used
QUESTION = "What is 17 multiplied by 23? Reply with the number only."
ANSWER = "391"
_popen = subprocess.Popen   # hooks the tests replace (no real server, no GPU)
_post = httpx.post
_get = httpx.get


def text() -> str:
    """The fixed, invented text the speed is measured on (~3,100 tokens with Qwen3.6's tokenizer, M474)."""
    rows = " ".join(f"Record {i}: sensor {i % 7} read {(i * 37) % 101} units at step {i}." for i in range(160))
    return rows + "\nSummarise the records above in plain words."


def _svc_llm():
    """The reasoner's own command builder (sys/core/script/svc_llm.py): the trial runs the flags production runs."""
    script = Path(__file__).resolve().parents[1] / "script"
    if str(script) not in sys.path:
        sys.path.insert(0, str(script))
    import svc_llm
    return svc_llm


def view(cfg: sys_config.Config, root: Path, port: int) -> sys_config.Config:
    """The configuration with another llama.cpp folder and port: nothing else changes."""
    if not dataclasses.is_dataclass(cfg):                        # the API's per-request view: the real one
        cfg = sys_config.get()
    return dataclasses.replace(cfg, values={**cfg.values, "AURORA_LLAMACPP_DIR": str(root),
                                            "AURORA_LLM_HOST": "127.0.0.1", "AURORA_LLM_PORT": port})


def free_port(cfg: sys_config.Config) -> int:
    """A loopback port nobody listens on, never the honeypot's, the reasoner's or the API's."""
    avoid = NEVER_PORTS | {int(cfg["AURORA_LLM_PORT"]), int(cfg["AURORA_API_PORT"])}
    for _ in range(20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        if port not in avoid:
            return port
    raise OSError("no free loopback port")


def command(cfg: sys_config.Config, root: Path, port: int) -> list[str]:
    return _svc_llm().command(view(cfg, root, port))


def _ready(port: int, proc, limit_s: float) -> bool:
    end = time.time() + limit_s
    while time.time() < end:
        if proc.poll() is not None:
            return False
        try:
            if _get(f"http://127.0.0.1:{port}/health", timeout=5).status_code == 200:
                return True
        except httpx.HTTPError:
            pass
        time.sleep(1)
    return False


def _stop(proc) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=30)


def ask(port: int) -> str:
    """The check question's answer (chat endpoint: the model's own template, thinking off)."""
    r = _post(f"http://127.0.0.1:{port}/v1/chat/completions", timeout=REQUEST_S,
              json={"messages": [{"role": "user", "content": QUESTION}], "temperature": 0, "max_tokens": 64,
                    "chat_template_kwargs": {"enable_thinking": False}})
    r.raise_for_status()
    return str(((r.json().get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip()


def right(answer: str) -> bool:
    return ANSWER in answer.replace(",", "").replace(".", "")


def _timed(port: int) -> dict:
    r = _post(f"http://127.0.0.1:{port}/completion", timeout=REQUEST_S,
              json={"prompt": text(), "n_predict": N_PREDICT, "temperature": 0, "ignore_eos": True,
                    "cache_prompt": False, "id_slot": 0})
    r.raise_for_status()
    return r.json()["timings"]


def _spread(v: list[float]) -> float:
    m = statistics.median(v)
    return (max(v) - min(v)) / m if m else 1.0


def measure(port: int, repeats: int = REPEATS) -> dict:
    """Reading and writing tokens/s (median of `repeats` after a warm-up), their spread, the check's answer."""
    _timed(port)                                                  # warm-up, not counted
    rows = [_timed(port) for _ in range(repeats)]
    pp = [float(t["prompt_per_second"]) for t in rows]
    tg = [float(t["predicted_per_second"]) for t in rows]
    answer = ask(port)
    return {"prompt_tps": round(statistics.median(pp), 1), "gen_tps": round(statistics.median(tg), 2),
            "prompt_spread": round(_spread(pp), 4), "gen_spread": round(_spread(tg), 4),
            "prompt_tokens": int(rows[-1].get("prompt_n") or 0), "answer": answer[:80], "right": right(answer)}


def run_engine(cfg: sys_config.Config, root: Path, label: str) -> dict:
    """One engine started, measured, stopped: measure()'s dict and `load_s`, or {"error": why}."""
    if not (root / "bin" / "llama-server").is_file():
        return {"error": f"{label}: no llama-server in {root / 'bin'}"}
    port = free_port(cfg)
    cmd = command(cfg, root, port)
    env = dict(os.environ, CUDA_VISIBLE_DEVICES=str(cfg["AURORA_LLM_GPUS"]))
    logf = cfg.path("AURORA_LOG_DIR") / "llm" / "llama_trial.log"
    logf.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with open(logf, "a", encoding="utf-8") as out:
        out.write(f"\n=== {label}: {' '.join(cmd)}\n")
        out.flush()
        try:
            proc = _popen(cmd, env=env, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        except OSError as e:
            return {"error": f"{label}: {type(e).__name__}: {e}"[:300]}
        try:
            if not _ready(port, proc, START_LIMIT_S):
                code = proc.poll()
                return {"error": f"{label}: did not start" + (f" (exit {code})" if code is not None else
                                                                 f" within {START_LIMIT_S} s")}
            load_s = round(time.time() - t0, 1)
            return {**measure(port), "load_s": load_s, "port": port}
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as e:
            return {"error": f"{label}: {type(e).__name__}: {str(e)[:200]}"}
        finally:
            _stop(proc)


def compare(old: dict, new: dict, tol: float) -> tuple[str, list[str]]:
    """(verdict, why): ok, not_started, wrong_answer, noisy, slower, inconclusive. `tol`: a fraction (0.03 = 3 %)."""
    if new.get("error"):
        return "not_started", [new["error"]]
    if old.get("error"):
        return "inconclusive", [f"the current engine: {old['error']}"]
    if not new.get("right"):
        if not old.get("right"):
            return "inconclusive", [f"the check question failed on the current engine too ({old.get('answer')!r})"]
        return "wrong_answer", [f"«{QUESTION}» → {new.get('answer')!r}, the current engine {old.get('answer')!r}"]
    noise = max(old["prompt_spread"], old["gen_spread"], new["prompt_spread"], new["gen_spread"])
    if noise > tol:
        return "noisy", [f"repeats spread {noise:.1%} > tolerance {tol:.1%}"]
    why = []
    for k, name in (("prompt_tps", "reading"), ("gen_tps", "writing")):
        if new[k] < old[k] * (1 - tol):
            why.append(f"{name} {old[k]:g} → {new[k]:g} t/s ({new[k] / old[k] - 1:+.1%}, tolerance −{tol:.0%})")
    return ("slower", why) if why else ("ok", [])


def production_answers(cfg: sys_config.Config) -> tuple[bool, str]:
    """After the wake: the reasoner of production answers the check question right."""
    try:
        a = ask(int(cfg["AURORA_LLM_PORT"]))
    except (httpx.HTTPError, ValueError, KeyError) as e:
        return False, f"{type(e).__name__}: {str(e)[:200]}"
    return right(a), a[:80]
