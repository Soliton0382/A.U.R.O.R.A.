# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
# C1074: «render» on a timelapse listed raw answered 404 «no such timelapse» when the printer had started making the
# video by itself (its history then holds neither frames nor video for a few minutes). Now: busy, said; made: ready.
from __future__ import annotations

import pytest

TASK = "0f1e2d3c-aaaa-bbbb-cccc-000000000009"


class _Drv:
    def __init__(self, entry):
        self.entry, self.asked = entry, []

    def status(self):
        return {"state": "idle"}

    def history(self):
        return [self.entry]

    def render(self, frames):
        self.asked.append(frames)
        return {"accepted": True, "pending": True}


def _with(monkeypatch, entry):
    from aurora import prt_actions
    d = _Drv({"task": TASK, **entry})
    monkeypatch.setattr(prt_actions, "driver", lambda cfg, user, pid: d)
    return d


def test_c1074_rendering_already_is_busy_not_missing(cfg, monkeypatch):
    from aurora import prt_timelapse
    d = _with(monkeypatch, {"video": "", "frames": ""})
    with pytest.raises(prt_timelapse.Busy, match="making this video"):
        prt_timelapse.render(None, None, "p1", TASK)
    assert d.asked == []


def test_c1074_a_made_video_is_ready_and_nothing_is_asked(cfg, monkeypatch):
    from aurora import prt_timelapse
    d = _with(monkeypatch, {"video": "video/a.mp4", "frames": ""})
    assert prt_timelapse.render(None, None, "p1", TASK) == {"accepted": False, "ready": True}
    assert d.asked == []


def test_c1074_raw_frames_are_still_rendered(cfg, monkeypatch):
    from aurora import prt_timelapse
    d = _with(monkeypatch, {"video": "", "frames": "picture/b6"})
    assert prt_timelapse.render(None, None, "p1", TASK)["accepted"] and d.asked == ["picture/b6"]


def test_c1074_an_unknown_print_is_still_missing(cfg, monkeypatch):
    from aurora import prt_timelapse
    _with(monkeypatch, {"video": "", "frames": ""})
    with pytest.raises(KeyError):
        prt_timelapse.render(None, None, "p1", "0f1e2d3c-aaaa-bbbb-cccc-00000000000f")
