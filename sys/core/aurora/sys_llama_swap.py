# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🦙 The trial and the switch of a llama.cpp build (N193, steps 3–6 of sys_llama_update): a built candidate tried only at
a quiet moment, with Aurora asleep the official way (sys_sleep, as kno_story_sleep), promoted only when it is not
worse, the wake always, the check that she answers, and the way back by itself when she does not.

attempt() → {"status": waiting | promoted | kept | rolled_back | retry, …}; what happened is in the state's «last»
and «history», and told to the owner (engine.updated, engine.kept, engine.rolled_back).
"""
from __future__ import annotations

import time

from . import sys_config, sys_llama_trial as trial, sys_llama_update as U, sys_log

CAP_S = 900                 # the most she stays asleep for one trial: two loads (≤ 300 s each) and the measures
ANSWER_TRIES = 3            # after the wake: the check question asked up to this many times, ANSWER_GAP_S apart
ANSWER_GAP_S = 10
RETRY = ("noisy", "inconclusive", "error")    # nothing decided: tried again at the next quiet moment


def _say(it: str, en: str) -> str:
    from .sys_lang import say
    return say(it, en)


def _sleep(cfg: sys_config.Config, night: dict, checked: bool = True) -> bool:
    """Put her to sleep; True when the sleep on disk is ours (then she must be woken, whatever happens).
    `checked`: refused when a GPU job holds the lock (the trial); the way back after a bad promotion is not."""
    from . import sys_sleep
    try:
        if checked:
            sys_sleep.check_start(cfg)
        sys_sleep.sleep(cfg, by=U.BY, wait_s=U.SLEEP_WAIT_S, doing=_say(*U.DOING), until=time.time() + CAP_S)
    except Exception as e:                            # noqa: BLE001 — refused or broken: no trial now, said
        night["why"] = f"not asleep: {type(e).__name__}: {str(e)[:200]}"
    s = sys_sleep.state(cfg) or {}
    ours = s.get("by") == U.BY
    if s and not ours and "why" not in night:
        night["why"] = "another sleep is going on: the GPUs stay lent"
    return ours


def _wake(cfg: sys_config.Config, night: dict, log) -> None:
    """Wake her: tried again while another wake (the owner's button) is going; never left asleep without a word."""
    from . import sys_sleep
    for _ in range(3):
        try:
            last = sys_sleep.wake(cfg).get("last_wake") or {}
            night["wake"] = {k: last.get(k) for k in ("started", "errors", "healthy")}
        except Exception as e:                        # noqa: BLE001 — another wake going: waited for, then looked at
            night.setdefault("wake_errors", []).append(f"{type(e).__name__}: {str(e)[:200]}")
            end = time.time() + sys_sleep.WAKE_LIMIT_S
            while time.time() < end and sys_sleep.status(cfg).get("working"):
                time.sleep(2)
        if not sys_sleep.asleep(cfg):
            break
    if sys_sleep.asleep(cfg):
        night["still_asleep"] = True
        log.error("audit: ⚠️ the llama.cpp trial's sleep could not be ended: she is STILL ASLEEP — wake her from "
                  "Status → Sleep")


def _answers(cfg: sys_config.Config) -> tuple[bool, str]:
    ok, said = False, ""
    for i in range(ANSWER_TRIES):
        ok, said = trial.production_answers(cfg)
        if ok:
            break
        if i + 1 < ANSWER_TRIES:
            time.sleep(ANSWER_GAP_S)
    return ok, said


def _numbers(old: dict, new: dict) -> tuple[str, str]:
    if old.get("error") or new.get("error") or not old.get("gen_tps") or not new.get("gen_tps"):
        return "", ""
    it = (f"Lettura {old['prompt_tps']:g} → {new['prompt_tps']:g} t/s, scrittura {old['gen_tps']:g} → "
          f"{new['gen_tps']:g} t/s")
    en = (f"Reading {old['prompt_tps']:g} → {new['prompt_tps']:g} t/s, writing {old['gen_tps']:g} → "
          f"{new['gen_tps']:g} t/s")
    return it, en


def _trial(cfg: sys_config.Config, today: str, log) -> tuple[str, list[str], dict, dict, object]:
    """Both engines measured under the GPU lock (she sleeps), the candidate promoted when it is not worse.
    → (verdict, why, old, new, the dated copy or None)."""
    from . import mdl_image
    old: dict = {}
    new: dict = {}
    with mdl_image.gpu_lock(cfg, 0, "llama.cpp update: trial", asleep_ok=True):
        old = trial.run_engine(cfg, U.prod(cfg), "current")
        new = trial.run_engine(cfg, U.trial_root(cfg), "candidate")
        verdict, why = trial.compare(old, new, U.tolerance(cfg))
        log.info("llama update: trial %s — current %s, candidate %s%s", verdict,
                 {k: old.get(k) for k in ("prompt_tps", "gen_tps", "load_s", "error") if k in old},
                 {k: new.get(k) for k in ("prompt_tps", "gen_tps", "load_s", "error") if k in new},
                 f"; {'; '.join(why)}" if why else "")
        copy = U.promote(cfg, today) if verdict == "ok" else None
    return verdict, why, old, new, copy


def attempt(cfg: sys_config.Config, st: dict, busy, tell, now: float) -> dict:
    """The built candidate tried now, if nothing would be lost (see the module's text)."""
    from . import sys_sleep
    log = sys_log.get_logger("llama")
    cand = st["candidate"]
    why_not = "asleep for something else: the GPUs are lent" if sys_sleep.asleep(cfg) else busy()
    if why_not:
        cand["waiting"] = str(why_not)[:200]
        U.save(cfg, st)
        return {"status": "waiting", "why": cand["waiting"]}
    cand.pop("waiting", None)
    cand["attempts"] = int(cand.get("attempts") or 0) + 1
    U.save(cfg, st)
    today = time.strftime("%Y-%m-%d", time.localtime(now))
    night: dict = {}
    if not _sleep(cfg, night):
        cand["waiting"] = night.get("why", "not asleep")
        cand["attempts"] -= 1                          # nothing was tried
        U.save(cfg, st)
        return {"status": "waiting", "why": cand["waiting"]}
    old: dict = {}
    new: dict = {}
    copy = None
    try:
        verdict, why, old, new, copy = _trial(cfg, today, log)
    except Exception as e:                             # noqa: BLE001 — the lock, a rename: nothing decided, said
        verdict, why = "error", [f"{type(e).__name__}: {str(e)[:200]}"]
        log.exception("llama update: trial")
    finally:
        _wake(cfg, night, log)
    if copy is not None:
        ok, said = (False, "still asleep") if night.get("still_asleep") else _answers(cfg)
        if ok:
            verdict = "promoted"
        else:                                          # the way back, by itself
            verdict, back = "rolled_back", {}
            why = [f"after the switch the reasoner did not answer right ({said!r})"]
            slept = _sleep(cfg, back, checked=False)
            err = U.roll_back(cfg, copy, today)
            if slept:
                _wake(cfg, back, log)
            ok2, said2 = _answers(cfg)
            why.append(f"way back: {err or 'done'}; the reasoner {'answers' if ok2 else 'does NOT answer: ' + repr(said2)}")
            night["back"] = back
            log.error("audit: llama update: %s rolled back — %s", cand["commit"][:9], "; ".join(why))
    return _record(cfg, st, verdict, why, old, new, copy, night, now, tell, log)


def _record(cfg, st: dict, verdict: str, why: list, old: dict, new: dict, copy, night: dict, now: float, tell,
            log) -> dict:
    cand, tol = st["candidate"], U.tolerance(cfg)
    where = copy.name if copy is not None else "?"
    sha, frm = cand["commit"], cand.get("from") or ""
    last = {"at": now, "verdict": verdict, "commit": sha, "from": frm, "why": why, "tolerance": tol,
            "old": old, "new": new, "night": night, **({"copy": copy.name} if copy is not None else {})}
    st["last"] = last
    st["history"] = (st.get("history") or [])[-11:] + [{k: last[k] for k in ("at", "verdict", "commit", "from")}]
    nums_it, nums_en = _numbers(old, new)
    if verdict == "promoted":
        st["current"] = {"commit": sha, "since": time.strftime("%Y-%m-%d", time.localtime(now))}
        st.pop("candidate", None)
        last["tidied"] = U.tidy(cfg)
        U.save(cfg, st)
        log.info("audit: llama update: %s → %s promoted (%s)", frm[:9], sha[:9], nums_en)
        tell("engine.updated", {"text": _say(
            f"llama.cpp {frm[:9]} → {sha[:9]}. {nums_it} (tolleranza {tol:.0%}). Aurora risponde; la versione "
            f"di prima è in {where}.",
            f"llama.cpp {frm[:9]} → {sha[:9]}. {nums_en} (tolerance {tol:.0%}). Aurora answers; the previous "
            f"build is in {where}.")})
        return {"status": "promoted", "commit": sha, "old": old, "new": new}
    if verdict in RETRY and int(cand.get("attempts") or 0) < U.MAX_ATTEMPTS:
        cand["retry_why"] = why
        U.save(cfg, st)
        log.info("llama update: %s, nothing decided (%s): tried again at the next quiet moment", verdict, "; ".join(why))
        return {"status": "retry", "verdict": verdict, "why": why}
    cand.update(phase="kept", verdict=verdict, why=why)
    U.trash(U.trial_root(cfg) / "bin")                # the candidate kept out: recoverable from the trash, not deleted
    U.save(cfg, st)
    reason = "; ".join(why)[:220]
    if verdict == "rolled_back":
        tell("engine.rolled_back", {"text": _say(
            f"llama.cpp {sha[:9]} provato e messo in uso, ma Aurora non rispondeva bene: tornata da sola a "
            f"{frm[:9]}. {reason}", f"llama.cpp {sha[:9]} tried and switched to, but Aurora did not answer right: "
            f"back to {frm[:9]} by herself. {reason}")[:300]})
        return {"status": "rolled_back", "why": why}
    log.info("llama update: %s kept out (%s): %s", sha[:9], verdict, reason)
    tell("engine.kept", {"text": _say(f"llama.cpp {sha[:9]} scartato, resta {frm[:9]}: {reason}. {nums_it}",
                                      f"llama.cpp {sha[:9]} kept out, {frm[:9]} stays: {reason}. {nums_en}")[:300]})
    return {"status": "kept", "verdict": verdict, "why": why}


def at_start(cfg: sys_config.Config, tell) -> str:
    """aurora-api started again: a trial its restart cut is ended here (aurora-rem does not tick while she sleeps,
    so nobody else would). Her sleep ours: she is woken; a switch already made is checked as after any switch."""
    from . import sys_sleep
    log = sys_log.get_logger("llama")
    s = sys_sleep.state(cfg) or {}
    if s.get("by") != U.BY:
        return ""
    night: dict = {}
    _wake(cfg, night, log)
    st = U.load(cfg)
    cand = st.get("candidate") or {}
    if not cand.get("commit") or U.marked(cfg) != cand["commit"]:   # the switch was not made
        log.warning("audit: llama update: a trial cut by a restart, Aurora woken; the candidate is tried again")
        return "woken"
    dated = sorted(p for p in U.prod(cfg).iterdir() if U.DATED.match(p.name))
    now = time.time()
    ok, said = _answers(cfg)
    if ok or not dated:
        verdict, why = "promoted", ["checked after a restart that cut the trial"]
    else:
        today = time.strftime("%Y-%m-%d", time.localtime(now))
        back: dict = {}
        slept = _sleep(cfg, back, checked=False)
        err = U.roll_back(cfg, dated[-1], today)
        if slept:
            _wake(cfg, back, log)
        verdict, why = "rolled_back", [f"after a restart the reasoner did not answer right ({said!r}); way back: "
                                       f"{err or 'done'}"]
    _record(cfg, st, verdict, why, {}, {}, dated[-1] if dated else None, night, now, tell, log)
    return verdict
