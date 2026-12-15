# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Busy, not gone (owner, 13 Dec: «sono impegnata, sto facendo X, appena mi libero ti rispondo»; C609): while her
reasoner is off — asleep for any job, or a GPU job that stopped it — a person's question is told at once what she is
doing (never another user's title), waits, and is answered for real once she is free; still busy, or a reasoner that
does not answer after the wake: an honest answer and the question kept in her memory. Invented cases, no real chat."""
import importlib
import sys
import threading
import time

from aurora import sys_busy as B, sys_config, sys_context, sys_sleep


def asleep(cfg, doing="", until=None, phase="asleep"):
    sys_sleep._write(cfg, {"phase": phase, "since": time.time(), "by": "x", "units": [],
                           **({"doing": doing} if doing else {}), **({"until": until} if until else {})})


def awake(cfg):
    sys_sleep._file(cfg).unlink()


def test_what_she_is_doing_is_said_with_its_label_and_a_time_only_when_known(cfg):
    assert B.doing(cfg) is None
    asleep(cfg, phase="falling")
    assert B.doing(cfg) is None                                  # the answers going end before she sleeps
    asleep(cfg, "disegnare le scene 3D di un video", until=time.time() + 1200)
    w = B.doing(cfg)
    t = B.text(w, "it")
    assert w["kind"] == "asleep" and "scene 3D di un video" in t and "verso le" in t and "in coda" in t
    asleep(cfg)                                                  # the owner's 😴: no label, no time
    t = B.text(B.doing(cfg), "en")
    assert "lent to something else" in t and "around" not in t and "queued" in t
    awake(cfg)
    other = B.doing(cfg, {"busy": True, "title": "", "other": True, "ready_at": time.time() + 600})
    assert "altro utente" in B.text(other, "it") and other["label"] == ""
    mine = B.text(B.doing(cfg, {"busy": True, "title": "il viaggio", "ready_at": None}), "it")
    assert "il viaggio" in mine and "verso le" not in mine


def test_a_free_reasoner_is_not_held_and_nothing_is_said(cfg):
    said = []
    assert B.hold(cfg, "it", lambda *a: said.append(a), lambda: None) == {"free": True, "told": False, "waited_s": 0.0}
    assert said == []


def test_the_question_waits_for_the_wake_then_goes_on_to_the_real_answer(cfg):
    asleep(cfg, "una simulazione")
    said = []
    threading.Timer(0.2, awake, args=(cfg,)).start()
    out = B.hold(cfg, "it", lambda e, p: said.append((e, p["text"])), lambda: B.doing(cfg), limit_s=10, step=0.02,
                 llm_ok=lambda: True)
    assert out["free"] and out["told"] and 0.1 < out["waited_s"] < 5
    assert len(said) == 1 and said[0][0] == "agent.say" and "una simulazione" in said[0][1]


def test_awake_but_a_reasoner_that_does_not_answer_keeps_the_question(cfg, monkeypatch):
    monkeypatch.setattr(B, "LLM_WAIT_S", 0.1)
    asleep(cfg)
    threading.Timer(0.1, awake, args=(cfg,)).start()
    out = B.hold(cfg, "it", lambda *a: None, lambda: B.doing(cfg), limit_s=5, step=0.02, llm_ok=lambda: False)
    assert not out["free"] and out["what"] is None
    assert "salvata" in B.still_text(out["what"], "it") and "non risponde" in B.still_text(out["what"], "it")


def test_still_asleep_after_the_wait_is_said_and_the_question_kept(cfg):
    asleep(cfg)
    out = B.hold(cfg, "en", lambda *a: None, lambda: B.doing(cfg), limit_s=0.05, step=0.01)
    assert not out["free"] and out["what"]["kind"] == "asleep"
    assert "still asleep" in B.still_text(out["what"], "en") and "saved" in B.still_text(out["what"], "en")


def test_a_queued_question_is_told_once_she_is_busy_and_only_a_persons(cfg, monkeypatch):
    said, looks = [], []

    def locked():                                                # the run ahead holds the lock for a few looks
        looks.append(1)
        if len(looks) == 2:
            asleep(cfg, "disegnare le scene 3D di un video")
        return len(looks) < 5
    assert B.tell_queued(cfg, locked, lambda e, p: said.append(p["text"]), "it", step=0.001)
    assert len(said) == 1 and "scene 3D" in said[0]
    awake(cfg)
    assert not B.tell_queued(cfg, iter([True, True, False]).__next__, lambda *a: said.append(a), "it", step=0.001)
    started = []
    monkeypatch.setattr("threading.Thread.start", lambda self: started.append(self.name))
    B.teller(cfg, False, lambda: True, "una domanda", lambda *a: None)          # a routine, a REM task
    B.teller(cfg, True, lambda: False, "una domanda", lambda *a: None)          # nothing ahead of it
    B.teller(cfg, True, lambda: True, "una domanda", lambda *a: None)
    assert started == ["run-waiting"]


def _route(cfg, monkeypatch):
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    for m in [m for m in sys.modules if m.startswith("aurora.api")]:
        monkeypatch.delitem(sys.modules, m)
    for name in ("oai", "runs"):                                                     # the app's own order (svc_api)
        importlib.import_module(f"aurora.api.{name}")
    from aurora.api import core, core_route
    monkeypatch.setattr(core, "_admin", lambda: "owner")
    kept = []
    monkeypatch.setattr(core_route, "pipeline", lambda: type("P", (), {"remember": lambda *a, **k: kept.append(a[1:3])})())
    return core_route, kept


def test_the_chat_entry_answers_after_the_wake_and_keeps_the_question_if_she_stays_asleep(cfg, monkeypatch):
    cr, kept = _route(cfg, monkeypatch)
    monkeypatch.setattr(B, "STEP_S", 0.02)
    monkeypatch.setattr(B, "_llm_ok", lambda c: True)
    tok = sys_context.CURRENT.set("owner")
    try:
        asleep(cfg, "disegnare le scene 3D di un video")
        said = []
        threading.Timer(0.2, awake, args=(cfg,)).start()
        assert cr.video_busy_answer("quanto dista la Luna?", lambda e, d: said.append((e, d)), "r1") is None
        assert said[0][0] == "agent.say" and kept == []                  # told, then on to the real answer
        monkeypatch.setattr(B, "WAIT_S", 0.1)
        asleep(cfg)
        said.clear()
        ans = cr.video_busy_answer("quanto dista la Luna?", lambda e, d: said.append((e, d)), "r2")
        assert "ancora a nanna" in ans.text and [e for e, _ in said] == ["agent.say", "answer.final", "run.end"]
        assert kept and kept[0][0] == "quanto dista la Luna?"            # the question kept in her memory
    finally:
        sys_context.CURRENT.reset(tok)
