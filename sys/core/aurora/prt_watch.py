# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""👁️ N194: Aurora watches a print and says when it goes wrong (owner, 23 Dec: «capire quando stanno avvenendo problemi
tipo spaghetti filamenti etc così interrompe la stampa e avverte»).

Every EVERY_S while a printer prints, one camera frame (prt_camera: the live view's when it runs) is looked at by the
local vision model with a fixed question; the answer is a short JSON verdict. Two «problem» verdicts in a row (TWICE)
→ the owner is told (event printer.problem, the frame kept beside the capture) and, only when that printer's mode is
«pause», the print is PAUSED (never stopped: a pause can still be resumed; prt_actions.command, like the page's).
Mode per printer (prt_store `watch`): «off», «warn» (the default: told, nothing done), «pause». Until false alarms are
measured on real prints, «warn» is the recommended mode.

No daemon of its own: observe() is called where the state is already read (prt_tlcap.observe: the page and aurora-rem's
round). A look runs in a short thread, one per printer at a time, so a state read never waits for the model.
Everything on disk (`3d_models/.timelapse/<printer>/.aurora/watch.json` and `problem-*.jpg`): a restart carries on."""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from . import prt_store, sys_config, sys_log



class _Log:                         # the logger wants the configuration: taken at the first line, not at import
    def __getattr__(self, name):
        return getattr(sys_log.get_logger("printers"), name)


log = _Log()
MODES = ("off", "warn", "pause")
DEFAULT = "warn"
EVERY_S = 180.0                     # one look every 3 min (a spaghetti nest needs minutes to grow)
FIRST_LAYER = 2                     # from this layer: before, the plate is almost empty and a judgment is noise
TWICE = 2                           # verdicts «problem» in a row before telling (one bad frame is not enough)
LOOKS_KEPT = 60
PROBLEMS = ("spaghetti", "detached", "blob", "layer_shift", "other")
QUESTION = (
    "You see one frame from a 3D printer's camera during a print. Judge ONLY whether the print is failing. "
    "Failures: 'spaghetti' (loose tangled strands of filament, the extruder printing in the air), 'detached' (the part "
    "knocked over or moved off the bed), 'blob' (a lump of plastic around the nozzle), 'layer_shift' (layers visibly "
    "offset sideways), 'other'. A normal partial print, supports, a purge tower, a brim or the head covering part of "
    "the view are NOT failures. If the picture is too dark or unclear, answer unsure. "
    'Answer with one JSON object and nothing else: {"verdict": "ok" | "problem" | "unsure", '
    '"problem": "none" | "spaghetti" | "detached" | "blob" | "layer_shift" | "other", "why": "<at most 12 words>"}')

_guard = threading.Lock()
_busy: set = set()


def mode(rec: dict | None) -> str:
    m = (rec or {}).get("watch")
    return m if m in MODES else DEFAULT


def parse(text: str) -> dict:
    """The model's answer → {"verdict", "problem", "why"}; anything not understood is «unsure» (never a problem)."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else {}
    except ValueError:
        d = {}
    v = d.get("verdict") if d.get("verdict") in ("ok", "problem", "unsure") else "unsure"
    p = d.get("problem") if d.get("problem") in PROBLEMS else ("other" if v == "problem" else "none")
    why = re.sub(r"\s+", " ", str(d.get("why") or ""))[:120]
    return {"verdict": v, "problem": p if v == "problem" else "none", "why": why}


def judge(cfg: sys_config.Config, jpeg: bytes) -> dict:
    from .mdl_llm import LLM
    return parse(LLM(cfg).see(jpeg, QUESTION, max_tokens=120))


def _file(cfg, user, pid) -> Path:
    from . import prt_tlcap
    return prt_tlcap.root(cfg, user, pid, make=True) / "watch.json"


def load(cfg: sys_config.Config, user: str | None, pid: str) -> dict:
    try:
        return json.loads(_file(cfg, user, pid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(cfg, user, pid, w: dict) -> None:
    f = _file(cfg, user, pid)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(w, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)


def due(w: dict, st: dict, now: float) -> bool:
    """A look is due: printing (not paused), past the first layers, EVERY_S after the last look of this file."""
    if st.get("state") != "printing" or not st.get("file") or int(st.get("layer") or 0) < FIRST_LAYER:
        return False
    if w.get("file") != st.get("file"):
        return True
    return now - float(w.get("last") or 0) >= EVERY_S


def step(w: dict, st: dict, verdict: dict, now: float) -> tuple[dict, bool]:
    """Add one verdict; (the new state, whether to tell now). Told once per print until a look says ok again."""
    if w.get("file") != st.get("file"):
        w = {"file": st.get("file"), "looks": [], "streak": 0, "told": False}
    w = {**w, "last": now}
    w["looks"] = (w.get("looks") or [])[-(LOOKS_KEPT - 1):] + [{"t": round(now), "layer": st.get("layer"), **verdict}]
    if verdict["verdict"] == "problem":
        w["streak"] = int(w.get("streak") or 0) + 1
    elif verdict["verdict"] == "ok":
        w["streak"], w["told"] = 0, False
    tell = w["streak"] >= TWICE and not w.get("told")
    if tell:
        w["told"] = True
    return w, tell


def observe(cfg: sys_config.Config, user: str | None, pid: str, st: dict) -> None:
    """Hook of a state read: start a look when one is due. Never raises, never waits for the model."""
    try:
        rec = prt_store.get(cfg, user, pid)
        if mode(rec) == "off" or not due(load(cfg, user, pid), st or {}, time.time()):
            return
        key = (user or "", pid)
        with _guard:
            if key in _busy:
                return
            _busy.add(key)
        threading.Thread(target=_look, args=(cfg, user, pid, dict(st), mode(rec)), daemon=True,
                         name=f"prt-watch-{pid}").start()
    except Exception:
        log.exception("printer %s: watch", pid)


def _look(cfg, user, pid, st: dict, how: str) -> None:
    from . import prt_actions, prt_camera, sys_context
    try:
        with sys_context.acting_as(user):
            jpeg = prt_camera.frame(cfg, user, pid)
            verdict = judge(cfg, jpeg)
            now = time.time()
            w, tell = step(load(cfg, user, pid), st, verdict, now)
            if verdict["verdict"] == "problem":
                (_file(cfg, user, pid).parent / f"problem-{int(now)}.jpg").write_bytes(jpeg)
            paused = False
            if tell and how == "pause":
                try:
                    prt_actions.command(cfg, user, pid, "pause")
                    paused = True
                except Exception as e:
                    log.warning("printer %s: watch could not pause (%s)", pid, e)
            if tell:
                w["looks"][-1]["paused"] = paused
                _tell(pid, st, verdict, paused)
            _save(cfg, user, pid, w)
            log.info("printer %s: watch layer %s → %s %s", pid, st.get("layer"), verdict["verdict"], verdict["problem"])
    except Exception as e:
        log.info("printer %s: watch, no look (%s)", pid, type(e).__name__)
    finally:
        with _guard:
            _busy.discard((user or "", pid))


def _tell(pid: str, st: dict, verdict: dict, paused: bool) -> None:
    from .api.core import note
    from .sys_lang import say
    what = {"spaghetti": "spaghetti", "detached": say("pezzo staccato", "part detached"),
            "blob": say("blob sull'ugello", "blob on the nozzle"), "layer_shift": say("strati spostati", "layer shift"),
            "other": say("qualcosa non va", "something is wrong")}[verdict["problem"]]
    done = say("stampa in pausa", "print paused") if paused else say("la stampa continua: controlla", "still printing: check it")
    note("printers", "printer.problem", {"text": f"{st.get('file')}: {what} ({verdict['why']}), "
                                                 f"{say('strato', 'layer')} {st.get('layer')} — {done}"[:180]})
