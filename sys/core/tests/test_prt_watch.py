# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N194: the camera watch — the model's answer read safely, a look every EVERY_S from the first layers, told after
TWICE «problem» in a row and once per print, paused only in «pause» mode, nothing done in «off». Invented frames,
the model replaced (no GPU)."""
import time

import pytest

from aurora import prt_store, prt_watch

ST = {"state": "printing", "file": "pesce.gcode", "layer": 10}


@pytest.mark.parametrize("text,verdict,problem", [
    ('{"verdict": "ok", "problem": "none", "why": "fine"}', "ok", "none"),
    ('Sure! {"verdict": "problem", "problem": "spaghetti", "why": "strands in the air"}', "problem", "spaghetti"),
    ('{"verdict": "problem", "problem": "volcano", "why": "?"}', "problem", "other"),
    ('{"verdict": "ok", "problem": "spaghetti"}', "ok", "none"),
    ("I cannot tell", "unsure", "none"),
    ('{"verdict": "maybe"', "unsure", "none"),
])
def test_parse_never_invents_a_problem(text, verdict, problem):
    v = prt_watch.parse(text)
    assert (v["verdict"], v["problem"]) == (verdict, problem) and len(v["why"]) <= 120


def test_due_only_while_printing_past_the_first_layers():
    now = 10_000.0
    assert prt_watch.due({}, ST, now)
    assert not prt_watch.due({}, {**ST, "state": "paused"}, now)
    assert not prt_watch.due({}, {**ST, "layer": 1}, now)
    assert not prt_watch.due({"file": "pesce.gcode", "last": now - 10}, ST, now)
    assert prt_watch.due({"file": "pesce.gcode", "last": now - prt_watch.EVERY_S}, ST, now)
    assert prt_watch.due({"file": "altro.gcode", "last": now}, ST, now)          # a new print: at once


def test_told_after_two_in_a_row_and_once():
    bad, ok = {"verdict": "problem", "problem": "spaghetti", "why": "x"}, {"verdict": "ok", "problem": "none", "why": ""}
    unsure = {"verdict": "unsure", "problem": "none", "why": ""}
    w, tell = prt_watch.step({}, ST, bad, 1.0)
    assert not tell and w["streak"] == 1
    w, tell = prt_watch.step(w, ST, unsure, 2.0)                # unsure: neither counts nor resets
    assert not tell and w["streak"] == 1
    w, tell = prt_watch.step(w, ST, bad, 3.0)
    assert tell and w["told"]
    w, tell = prt_watch.step(w, ST, bad, 4.0)
    assert not tell                                             # once
    w, tell = prt_watch.step(w, ST, ok, 5.0)
    assert w["streak"] == 0 and not w["told"]
    w, _ = prt_watch.step(w, {**ST, "file": "altro.gcode"}, bad, 6.0)
    assert w["file"] == "altro.gcode" and len(w["looks"]) == 1 and w["streak"] == 1


def _run(cfg, monkeypatch, how, verdicts):
    from aurora import prt_actions, prt_camera
    rec = prt_store.save(cfg, None, {"name": "Officina", "driver": "lan_mqtt", "address": "192.168.1.50", "code": "1"})
    if how != "warn":
        prt_store.save(cfg, None, {"watch": how}, rec["id"])
    seq = iter(verdicts)
    told, paused = [], []
    monkeypatch.setattr(prt_camera, "frame", lambda c, u, p: b"\xff\xd8fake\xff\xd9")
    monkeypatch.setattr(prt_watch, "judge", lambda c, j: next(seq))
    monkeypatch.setattr(prt_watch, "_tell", lambda pid, st, v, p: told.append((v["problem"], p)))
    monkeypatch.setattr(prt_actions, "command", lambda c, u, p, what: paused.append(what) or {"accepted": True})
    monkeypatch.setattr(prt_watch, "EVERY_S", 0.0)
    for _ in verdicts:
        prt_watch.observe(cfg, None, rec["id"], ST)
        end = time.time() + 3
        while prt_watch._busy and time.time() < end:
            time.sleep(0.01)
    return rec, told, paused


BAD = {"verdict": "problem", "problem": "detached", "why": "the part moved"}


def test_pause_mode_pauses_and_tells(cfg, monkeypatch):
    rec, told, paused = _run(cfg, monkeypatch, "pause", [BAD, BAD])
    assert told == [("detached", True)] and paused == ["pause"]
    w = prt_watch.load(cfg, None, rec["id"])
    assert w["told"] and w["looks"][-1]["paused"] is True
    assert len(list(prt_watch._file(cfg, None, rec["id"]).parent.glob("problem-*.jpg"))) >= 1


def test_warn_mode_tells_and_never_touches_the_print(cfg, monkeypatch):
    rec, told, paused = _run(cfg, monkeypatch, "warn", [BAD, BAD])
    assert told == [("detached", False)] and paused == []
    assert prt_store.mine(cfg, None)[0]["watch"] == "warn"


def test_off_mode_does_not_even_look(cfg, monkeypatch):
    rec, told, paused = _run(cfg, monkeypatch, "off", [BAD, BAD])
    assert told == [] and paused == [] and prt_watch.load(cfg, None, rec["id"]) == {}


def test_a_wrong_mode_is_refused(cfg):
    rec = prt_store.save(cfg, None, {"name": "Officina", "driver": "lan_mqtt", "address": "192.168.1.50", "code": "1"})
    with pytest.raises(prt_store.Invalid):
        prt_store.save(cfg, None, {"watch": "stop"}, rec["id"])
