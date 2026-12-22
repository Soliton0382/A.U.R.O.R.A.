# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1052: on a new installation (no memories, nothing to dream of) aurora-rem started the owed dream at every tick —
«the night missed, made up now, no dream yet», 7 times in 8 minutes — because a skipped dream wrote nothing. The
attempt is now kept per user and spends tonight's window; the rest of the night goes on."""
import importlib
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

from aurora import sys_config
from aurora.kno_rem import Rem
from test_kno_rem import pipeline


@pytest.fixture
def rem(cfg, monkeypatch):
    cfg.values.update(AURORA_REM_DREAM_HOURS="2-6", AURORA_REM_IDLE_MIN=20, AURORA_MOOD_STRESS_PAUSE=0.9)
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "script"))
    sys.modules.pop("svc_rem", None)
    m = importlib.import_module("svc_rem")
    yield m
    sys.modules.pop("svc_rem", None)


def test_a_dream_with_nothing_to_dream_of_is_kept_as_tried(cfg, monkeypatch):
    p = pipeline(cfg)
    r = Rem(p, cfg)
    monkeypatch.setattr(r, "_fragments", lambda: [])
    assert r.state()["last"]["dream_tried"] is None
    assert r.dream(lambda e, x: None) == {"skipped": "nothing to dream of"}
    tried = Rem(p, cfg).state()["last"]["dream_tried"]
    assert tried and (datetime.now(timezone.utc) - datetime.fromisoformat(tried)).total_seconds() < 60
    assert Rem(p, cfg).state()["last"]["dream"] is None          # never told as a dream


def test_the_tried_dream_is_not_started_again_and_the_night_goes_on(rem, monkeypatch):
    monkeypatch.setattr(rem.sns_clock, "now", lambda cfg: datetime.fromisoformat("2026-12-20T10:10:00"))
    st = {"idle_min": 60, "sessions_to_consolidate": 0, "last": {"dream": None, "thought": None}, "train_due": True}
    assert rem.choose(st)[0] == "dream"                                         # a new installation, owed
    st["last"]["dream_tried"] = "2026-12-20T10:05:00"                           # tried at the last tick
    assert rem.choose(st)[0] == "train"                                         # not again: the rest of the night
    st["last"]["dream_tried"] = "2026-12-18T10:05:00"                           # a night ago: owed again
    assert rem.choose(st)[0] == "dream"
