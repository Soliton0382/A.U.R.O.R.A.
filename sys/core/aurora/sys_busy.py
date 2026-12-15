# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Busy, not gone (owner, 13 Dec: «sono impegnata, sto facendo X, appena mi libero ti rispondo» — for every job, not
only videos; C609: a person's question is never lost).

Whenever her reasoner is off for something — asleep (sys_sleep: the owner's 😴, a simulation, a video's 3D scenes) or a
GPU job that stopped it (a local video, a painting) — a person's question gets at once an honest line naming what she is
doing (the job's own label, never another user's title, C992) and when she should be free only when that is known (a
measured estimate, or a cap), then it WAITS and is answered for real once she is free:

  hold()    inside the question's run (api/core_route.video_busy_answer): the line said once, then waited for, at most
            WAIT_S; free → the run goes on to the real answer. Still busy after WAIT_S, or awake with a reasoner that
            does not answer: an honest answer, the question KEPT in her memory (remembered), the owner told.
  teller()  a question queued behind another run (api/core.start_run: one run at a time, e.g. the video that put her
            to sleep holds the run lock): told why it waits, in a thread of its own; the run waits as before.

Phase «falling» is not busy here: the answers going end before she sleeps (sys_sleep waits for them), so a question
asked then is answered at once rather than holding the sleep up.
"""
from __future__ import annotations

import threading
import time

from . import sys_sleep

WAIT_S = 25 * 60          # the longest a question is held: the video sleep's cap (20 min) + the wake's limit (5 min)
STEP_S = 2.0
LLM_WAIT_S = 120          # after the wake: the reasoner looked at for this long before the question goes on


def doing(cfg, job: dict | None = None) -> dict | None:
    """What keeps her reasoner off now, or None: {"kind": "asleep"|"gpu", "label", "until"} (`until`: an epoch when
    known — a measured estimate or a cap — else None). `job`: the API's GPU-job view (core_route.gpu_busy)."""
    s = sys_sleep.state(cfg)
    if s and s.get("phase") in ("asleep", "waking"):
        return {"kind": "asleep", "label": str(s.get("doing") or ""), "until": s.get("until")}
    if job:
        return {"kind": "gpu", "label": "" if job.get("other") else str(job.get("title") or ""),
                "other": bool(job.get("other")), "until": job.get("ready_at")}
    return None


def _it(lang: str) -> bool:
    return str(lang or "it").lower().startswith("it")


def text(what: dict, lang: str = "it") -> str:
    """The line said at once: what she is doing, when she should be free (only if known), that the answer will come."""
    it, label = _it(lang), what.get("label") or ""
    at = time.strftime("%H:%M", time.localtime(max(float(what["until"]), time.time() + 60))) if what.get("until") else ""
    if what["kind"] == "asleep":
        head = (f"😴 Sono a nanna per {label}" if label else "😴 Sono a nanna (le GPU sono prestate ad altro)") if it else \
               (f"😴 I am asleep for {label}" if label else "😴 I am asleep (the GPUs are lent to something else)")
    elif what.get("other"):
        head = ("⏳ La GPU è occupata da un lavoro di un altro utente e il mio ragionatore è spento" if it else
                "⏳ The GPU is busy with another user's job and my reasoner is off")
    else:
        head = (f"⏳ Sono impegnata: {label or 'un lavoro sulla GPU'}, e il mio ragionatore è spento" if it else
                f"⏳ I am busy: {label or 'a job on the GPU'}, and my reasoner is off")
    when = ((f" Dovrei liberarmi verso le {at}." if it else f" I should be free around {at}.") if at else "")
    return head + "." + when + (" La tua domanda resta in coda: ti rispondo appena mi libero." if it else
                                " Your question stays queued: I will answer as soon as I am free.")


def still_text(what: dict | None, lang: str = "it") -> str:
    """The honest answer when she is still not free after WAIT_S, or awake with a reasoner that does not answer."""
    it = _it(lang)
    if what is None:
        return ("⚠️ Mi sono liberata ma il mio ragionatore non risponde ancora: la tua domanda è salvata qui, "
                "rifammela tra qualche minuto (se continua, guarda 📊 Stato)." if it else
                "⚠️ I am free again but my reasoner does not answer yet: your question is saved here, ask me again in "
                "a few minutes (if it goes on, look at 📊 Status).")
    if what["kind"] == "asleep":
        return ("😴 Sono ancora a nanna: la tua domanda è salvata qui, rifammela quando mi sveglio (o svegliami da "
                "📊 Stato → 😴 Nanna)." if it else
                "😴 I am still asleep: your question is saved here, ask me again when I wake up (or wake me from "
                "📊 Status → 😴 Sleep).")
    return ("⏳ Sono ancora impegnata: la tua domanda è salvata qui, rifammela quando ho finito." if it else
            "⏳ I am still busy: your question is saved here, ask me again when I am done.")


def _llm_ok(cfg) -> bool:
    from . import mdl_image
    return mdl_image._llm_ok(cfg)


def hold(cfg, lang: str, emit, busy, limit_s: float | None = None, step: float | None = None, llm_ok=None) -> dict:
    """`busy()`: doing(...) now. Not busy: {"free": True, "told": False} at once. Else the line said once (an event
    the chat shows, «agent.say»), then waited for: {"free", "told": True, "waited_s", "what"} — free with a reasoner
    that answers (when she slept), or not free (`what`: what still keeps her, None = the reasoner)."""
    what = busy()
    if what is None:
        return {"free": True, "told": False, "waited_s": 0.0}
    t0, step = time.time(), STEP_S if step is None else step
    emit("agent.say", {"text": text(what, lang)})
    limit = WAIT_S if limit_s is None else limit_s
    while time.time() - t0 < limit:
        time.sleep(step)
        if busy() is None:
            break
    still = busy()
    out = {"told": True, "waited_s": round(time.time() - t0, 1), "what": still}
    if still is None and what["kind"] == "asleep":                  # awake: the reasoner looked at, not assumed
        ok = llm_ok or (lambda: _llm_ok(cfg))
        end = time.time() + min(LLM_WAIT_S, max(0.0, limit - (time.time() - t0)) + 30)
        while not ok() and time.time() < end:
            time.sleep(step)
        if not ok():
            return {**out, "free": False, "what": None}
    return {**out, "free": still is None}


def tell_queued(cfg, locked, emit, lang: str = "", step: float = STEP_S, job=None) -> bool:
    """While a run waits for the run lock (`locked()`): once she is busy (doing), it is told why it waits. True when
    told. Never raises."""
    try:
        while locked():
            what = doing(cfg, job() if job else None)
            if what is not None:
                emit("agent.say", {"text": text(what, lang or "it")})
                return True
            time.sleep(step)
    except Exception:                                 # noqa: BLE001 — the question waits anyway: only the words lost
        pass
    return False


def teller(cfg, person: bool, locked, question: str, emit) -> None:
    """api/core.start_run: a person's run that waits behind another (`locked()`: the run lock held and this run not
    done) gets tell_queued in a thread of its own; the run itself just blocks on the run lock, as before, and is
    answered as soon as the run ahead ends (a video wakes her before it does)."""
    if not (person and locked()):
        return
    from . import txt_lang
    threading.Thread(target=tell_queued, args=(cfg, locked, emit, txt_lang.detect(question)), daemon=True,
                     name="run-waiting").start()
