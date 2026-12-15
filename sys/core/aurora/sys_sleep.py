# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""😴 Nanna (N183, owner 6 Dec 2026: «nella WebUI un pulsante per metterla a nanna così se serve usare le GPU per altri
scopi passiamo da lì»): Aurora put to sleep from the WebUI so that the GPUs serve something else, and woken from there.

  sleep  the state written first (phase «falling»: a new question is told she is going to sleep, a new GPU job is
         refused), the GPU job holding the lock and the answers being written end (open runs, the reasoner's slots: at
         most SWAP_WAIT_S, as mdl_image.reasoner_out), the natural voice closed, then the GPU holders stopped in
         order: aurora-llm, then aurora-models when its encoder, re-ranker or Whisper may sit on a GPU. Phase «asleep»,
         with the memory each GPU has before and after.
  wake   phase «waking», the units started again (aurora-models, then aurora-llm), the reasoner waited for until it
         answers, the state removed whatever happened, the health said.

The state is a file in AURORA_STATUS_DIR (asleep.json), so an API restarted keeps it. While it is there: svc_llm and
svc_models do not start (a restart of aurora-api, whose Wants= start them, cannot wake her), mdl_image.gpu_lock refuses
every GPU job (pictures, edits, songs, videos, GPU long runs), a local call raises Asleep, sys_health counts the stopped
units as asleep (never «down»), aurora-rem and the harvester wait; what fell due meanwhile is done after waking (their
«owed» logic, N139). Nothing is sent to the cloud instead: the chat says she is asleep.
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
import time
from pathlib import Path

from . import sys_config, sys_features, sys_log

LLM_UNIT, MODELS_UNIT = "aurora-llm", "aurora-models"
SWAP_WAIT_S = 300          # as mdl_image.SWAP_WAIT_S (C486): the longest local call in 34 days of trace lasted 261.5 s
WAKE_LIMIT_S = 300         # aurora-llm's TimeoutStartSec
_lock = threading.Lock()   # one sleep or wake at a time in this process
_last: dict = {}           # the last wake's result, for the page
_run = subprocess.run      # hooks the tests replace (no real systemctl, no real GPU)


class SleepError(RuntimeError):
    """A sleep or wake that cannot start now: why."""


def _say(it: str, en: str) -> str:
    from .sys_lang import say
    return say(it, en)


def _busy_text() -> str:
    return _say("un'altra nanna o sveglia è in corso", "another sleep or wake is going on")


class Asleep(sys_features.Missing):
    """A local reasoning call, or a GPU job, while Aurora sleeps: the sentence says so (api/core shows it as an answer)."""

    def __init__(self, cfg: sys_config.Config, lang: str = ""):
        super().__init__("asleep", text(cfg, lang))


def _file(cfg: sys_config.Config) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "asleep.json"


def state(cfg: sys_config.Config) -> dict | None:
    """The state on disk, None when she is awake. A file that cannot be read keeps her asleep (the GPUs stay free)."""
    f = _file(cfg)
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {"phase": "asleep", "units": [LLM_UNIT, MODELS_UNIT]}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {"phase": "asleep", "units": [LLM_UNIT, MODELS_UNIT]} if f.exists() else None


def asleep(cfg: sys_config.Config) -> bool:
    """Falling asleep, asleep or waking: no new question to the reasoner, no new GPU job."""
    return state(cfg) is not None


def keeps_off(cfg: sys_config.Config, unit: str) -> bool:
    """`unit` must not start now (svc_llm, svc_models): she is falling asleep or asleep, and the unit is one she stops."""
    s = state(cfg)
    return bool(s) and s.get("phase") in ("falling", "asleep") and unit in s.get("units", [])


def text(cfg: sys_config.Config, lang: str = "") -> str:
    """What the chat answers while she sleeps, in the reader's language."""
    from .sys_lang import say
    phase = (state(cfg) or {}).get("phase", "asleep")
    it, en = {
        "falling": ("😴 Sto andando a nanna per lasciare libere le GPU: per ora non posso rispondere. Svegliami da "
                    "📊 Stato → 😴 Nanna quando hai finito.",
                    "😴 I am going to sleep to leave the GPUs free: I cannot answer now. Wake me from 📊 Status → "
                    "😴 Sleep when you are done."),
        "waking": ("🌅 Mi sto svegliando: il ragionatore si sta caricando, riprova tra un minuto.",
                   "🌅 I am waking up: the reasoner is loading, try again in a minute."),
    }.get(phase, ("😴 Sono a nanna: le GPU sono libere per altro e il mio ragionatore è spento, quindi non posso "
                  "rispondere (niente va al cloud al posto mio). Svegliami da 📊 Stato → 😴 Nanna quando hai finito.",
                  "😴 I am asleep: the GPUs are free for something else and my reasoner is off, so I cannot answer "
                  "(nothing goes to the cloud in my place). Wake me from 📊 Status → 😴 Sleep when you are done."))
    if lang:
        return it if str(lang).lower().startswith("it") else en
    return say(it, en, cfg)


def local_call(cfg: sys_config.Config, limit_s: float) -> None:
    """Before a local reasoning call (mdl_image.swap_wait): asleep raises Asleep; waking waits for the reasoner;
    falling lets the answers already going end."""
    s = state(cfg)
    if not s or s.get("phase") == "falling":
        return
    if s.get("phase") == "waking":
        end = time.time() + limit_s
        while time.time() < end and asleep(cfg):
            time.sleep(1)
        if not asleep(cfg):
            return
    raise Asleep(cfg)


def gpu_units(cfg: sys_config.Config) -> list[str]:
    """The units that hold a GPU, in the order they are stopped: the reasoner (when it is local), then aurora-models
    when its encoder or re-ranker are on a GPU or Whisper may go there (AURORA_STT_DEVICE=auto)."""
    units = [] if str(cfg["AURORA_LLM_BACKEND"]) == "cloud" else [LLM_UNIT]
    if (any(str(cfg[k]).startswith("cuda") for k in ("AURORA_EMBEDDER_DEVICE", "AURORA_RERANKER_DEVICE"))
            or str(cfg["AURORA_STT_DEVICE"]) == "auto"):
        units.append(MODELS_UNIT)
    return units


def _gpus() -> list[dict]:
    """Per GPU: index, used and free memory (MiB), from nvidia-smi; [] where there is none."""
    from . import sys_metrics
    return [{"index": g["index"], "used_mib": g["used_mib"], "total_mib": g["total_mib"],
             "free_mib": g["total_mib"] - g["used_mib"]} for g in sys_metrics._gpus()]


def _slots_idle(cfg: sys_config.Config) -> bool:
    from . import mdl_image
    return mdl_image._slots_idle(cfg)


def _llm_ok(cfg: sys_config.Config) -> bool:
    from . import mdl_image
    return mdl_image._llm_ok(cfg)


def _health(cfg: sys_config.Config) -> dict:
    from . import sys_health
    h = sys_health.check(cfg)
    return {"level": h["level"], "problems": h["problems"]}


def _release() -> None:
    from . import mdl_tts
    mdl_tts.release()                                 # the natural voice gives its GPU memory back


def _write(cfg: sys_config.Config, d: dict) -> None:
    f = _file(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.{os.getpid()}")
    tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, f)


def _wait(cond, limit_s: float, step: float) -> bool:
    end = time.time() + limit_s
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


def _systemctl(verb: str, unit: str) -> str:
    """'' when done, else why (50-aurora.rules lets the services' account start and stop these units)."""
    try:
        r = _run(["systemctl", verb, unit], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return f"{unit}: {type(e).__name__}"
    return "" if r.returncode == 0 else f"{unit}: {((r.stderr or r.stdout) or '').strip()[-200:] or r.returncode}"


def check_start(cfg: sys_config.Config) -> None:
    """Why a sleep cannot start now (SleepError), checked before any change: one GPU job at a time (rule 6)."""
    from . import sys_health
    if _lock.locked():
        raise SleepError(_busy_text())
    s = state(cfg)
    if s and s.get("phase") in ("asleep", "waking"):
        raise SleepError(_say("è già a nanna", "she is asleep already") if s.get("phase") == "asleep"
                         else _say("si sta svegliando", "she is waking up"))
    job = sys_health.lock_holder(cfg)
    if job:
        raise SleepError(_say(f"la GPU sta lavorando ({job}): riprova alla fine", f"the GPU is working ({job}): try again when it ends"))


def sleep(cfg: sys_config.Config, busy=lambda: 0, by: str = "", wait_s: float = SWAP_WAIT_S, step: float = 1.0,
          doing: str = "", until: float | None = None) -> dict:
    """Put her to sleep (see the module's text). `busy`: how many answers are open now (the API's runs). `doing`: what
    she sleeps for, said to a question meanwhile (sys_busy: generic words, no private detail); `until`: when she should
    be awake again, only when known (a cap or a measured time)."""
    from . import sys_health
    log = sys_log.get_logger("sleep")
    if not _lock.acquire(blocking=False):
        raise SleepError(_busy_text())
    try:
        s = state(cfg)
        if s and s.get("phase") == "asleep":
            return status(cfg)
        units = gpu_units(cfg)
        before = _gpus()
        st = {"phase": "falling", "since": time.time(), "by": by, "units": units, "stopped": [], "errors": [],
              "gpus_before": before, **({"doing": doing} if doing else {}), **({"until": until} if until else {})}
        _write(cfg, st)                                # from now: new questions told, new GPU jobs refused
        if not _wait(lambda: not sys_health.lock_holder(cfg) and not busy() and _slots_idle(cfg), wait_s, step):
            log.warning("going to sleep: answers or a GPU job still going after %d s, stopped anyway", wait_s)
        with contextlib.suppress(Exception):          # noqa: BLE001 — a voice that cannot close is killed by its unit
            _release()
        for u in units:
            why = _systemctl("stop", u)
            (st["errors"].append(why) if why else st["stopped"].append(u))
        st.update(phase="asleep", asleep_at=time.time(), gpus_after=_gpus())
        _write(cfg, st)
        log.info("audit: asleep, stopped %s%s", ", ".join(st["stopped"]) or "nothing",
                 f"; errors: {'; '.join(st['errors'])}" if st["errors"] else "")
        sys_log.trace("sleep", "sleep.asleep", {"stopped": st["stopped"], "errors": st["errors"]})
        return status(cfg)
    finally:
        _lock.release()


def wake(cfg: sys_config.Config, limit_s: float = WAKE_LIMIT_S, step: float = 3.0) -> dict:
    """Wake her: the units started again, the reasoner waited for, the state removed whatever happened, the health."""
    log = sys_log.get_logger("sleep")
    if not _lock.acquire(blocking=False):
        raise SleepError(_busy_text())
    try:
        s = state(cfg)
        if not s:
            return status(cfg)
        units = [u for u in (MODELS_UNIT, LLM_UNIT) if u in s.get("units", [])]
        _write(cfg, {**s, "phase": "waking", "waking_at": time.time()})
        errors, healthy = [], True
        try:
            for u in units:
                why = _systemctl("start", u)
                if why:
                    errors.append(why)
            if LLM_UNIT in units and not any(e.startswith(LLM_UNIT) for e in errors):
                healthy = _wait(lambda: _llm_ok(cfg), limit_s, step)
            elif LLM_UNIT in units:
                healthy = False
        finally:
            with contextlib.suppress(OSError):
                _file(cfg).unlink()                    # awake whatever happened: never left asleep by a failure
        out = {"at": time.time(), "slept_s": round(time.time() - float(s.get("since") or time.time())),
               "started": [u for u in units if not any(e.startswith(u) for e in errors)], "errors": errors,
               "healthy": healthy}
        try:
            out["health"] = _health(cfg)
        except Exception as e:                         # noqa: BLE001 — a health check that fails is said, not raised
            out["health"] = {"level": "warn", "problems": [f"health: {type(e).__name__}"]}
        _last.clear()
        _last.update(out)
        log.info("audit: awake after %d s, started %s, reasoner %s%s", out["slept_s"], ", ".join(out["started"]) or "nothing",
                 "answering" if healthy else "NOT answering yet", f"; errors: {'; '.join(errors)}" if errors else "")
        sys_log.trace("sleep", "sleep.awake", {k: out[k] for k in ("slept_s", "started", "errors", "healthy")})
        return status(cfg)
    finally:
        _lock.release()


def status(cfg: sys_config.Config) -> dict:
    """For the page: asleep or not, since when, the units stopped, the memory free on each GPU now and freed."""
    s = state(cfg)
    now = _gpus()
    out = {"asleep": bool(s), "phase": (s or {}).get("phase", "awake"), "working": _lock.locked(), "gpus": now,
           "last_wake": dict(_last) or None}
    if s:
        before = {g["index"]: g["used_mib"] for g in s.get("gpus_before", [])}
        out.update(since=s.get("since"), by=s.get("by", ""), units=s.get("units", []), stopped=s.get("stopped", []),
                   errors=s.get("errors", []),
                   freed_mib={str(g["index"]): before[g["index"]] - g["used_mib"] for g in now if g["index"] in before},
                   stuck=s.get("phase") in ("falling", "waking") and not _lock.locked())
    return out


def start(cfg: sys_config.Config, what: str, **kw) -> dict:
    """The API's way: checked now (a reason comes back at once as SleepError), done in the background (the page asks
    status() until it is over: a sleep may wait minutes for an answer to end, a wake for the reasoner to load)."""
    if what == "sleep":
        check_start(cfg)
    elif _lock.locked():
        raise SleepError(_busy_text())
    fn = sleep if what == "sleep" else wake
    log = sys_log.get_logger("sleep")

    def job():
        try:
            fn(cfg, **kw)
        except Exception:                               # noqa: BLE001 — said in the log, the page shows the state
            log.exception("%s failed", what)
    threading.Thread(target=job, daemon=True, name=f"sleep-{what}").start()
    time.sleep(0.05)                                  # the thread has taken the lock: the page sees «working»
    return status(cfg)
