# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C915: a project past its yellow threshold is told once; past red the owner is asked once, and nothing new runs in it
until allowed (its red becomes its size and a half), until it shrinks, or until its own threshold is raised."""
import pytest

from aurora import prj_run_disk, prj_size as S

GB = S.GB


def _project(cfg, monkeypatch, name="grande"):
    (cfg.path("AURORA_PROJECTS_DIR") / name).mkdir(parents=True, exist_ok=True)
    size = {"b": 0}
    monkeypatch.setattr(prj_run_disk, "disk_bytes", lambda root, *a, **k: size["b"])
    told, asked = [], []
    tell = lambda p, gb, warn: told.append((p, gb, warn))                       # noqa: E731
    ask = lambda p, gb, red: asked.append((p, gb, red)) or f"a{len(asked)}"     # noqa: E731
    return size, told, asked, tell, ask


def test_the_thresholds_are_every_project_s_and_a_project_may_have_its_own(cfg):
    assert S.limits(cfg, "x") == (float(cfg["AURORA_PROJECT_SIZE_WARN_GB"]), float(cfg["AURORA_PROJECT_SIZE_RED_GB"]))
    assert S.level(None, 50, 100) == "ok" and S.level(49 * GB, 50, 100) == "ok"
    assert S.level(50 * GB, 50, 100) == "warn" and S.level(100 * GB, 50, 100) == "red"
    assert S.level(10 ** 15, 0, 0) == "ok"                                     # 0 = off
    v = S.set_limits(cfg, "x", "80", 300)
    assert (v["warn_used"], v["red_used"]) == (80.0, 300.0)
    v = S.set_limits(cfg, "x", None, "")                                       # empty: every project's again
    assert (v["warn_gb"], v["red_gb"]) == (None, None)
    with pytest.raises(ValueError):
        S.set_limits(cfg, "x", 200, 100)                                       # yellow above red
    with pytest.raises(ValueError):
        S.set_limits(cfg, "x", -1, None)


def test_yellow_is_told_once_red_asked_once_and_blocks_until_allowed(cfg, monkeypatch):
    size, told, asked, tell, ask = _project(cfg, monkeypatch)
    S.set_limits(cfg, "grande", 1, 2)
    size["b"] = int(0.5 * GB)
    S.sweep(cfg, tell, ask)
    S.refuse(cfg, "grande")                                                    # under both: runs
    size["b"] = int(1.2 * GB)
    S.sweep(cfg, tell, ask)
    S.sweep(cfg, tell, ask)
    assert told == [("grande", 1.2, 1.0)] and asked == []                     # once
    size["b"] = int(2.5 * GB)
    S.sweep(cfg, tell, ask)
    S.sweep(cfg, tell, ask)
    assert asked == [("grande", 2.5, 2.0)]                                     # once
    with pytest.raises(RuntimeError, match="red threshold"):
        S.refuse(cfg, "grande")
    v = S.allow(cfg, "grande")
    assert v["red_gb"] == 4.0 and v["level"] == "warn" and v["asked"] is None  # 2.5 × 1.5 = 3.75 → 4
    S.refuse(cfg, "grande")


def test_back_under_red_a_new_crossing_asks_again_and_raising_the_threshold_unblocks(cfg, monkeypatch):
    size, told, asked, tell, ask = _project(cfg, monkeypatch)
    S.set_limits(cfg, "grande", 0, 2)
    size["b"] = 3 * GB
    S.sweep(cfg, tell, ask)
    size["b"] = 1 * GB
    S.sweep(cfg, tell, ask)
    S.refuse(cfg, "grande")
    size["b"] = 3 * GB
    S.sweep(cfg, tell, ask)
    assert len(asked) == 2 and told == []                                     # yellow off: never told
    S.set_limits(cfg, "grande", 0, 10)                                         # the owner raises it on the page
    S.refuse(cfg, "grande")


def test_a_project_that_cannot_be_measured_is_left_as_it_was(cfg, monkeypatch):
    size, told, asked, tell, ask = _project(cfg, monkeypatch)

    def bad(root, *a, **k):
        raise prj_run_disk.Unmeasurable("more than 1000000 entries")
    monkeypatch.setattr(prj_run_disk, "disk_bytes", bad)
    assert S.check(cfg, "grande", tell, ask)["gb"] is None and told == asked == []


def test_a_long_run_and_a_command_are_refused_in_a_project_past_red(cfg, monkeypatch):
    from aurora import prj_longrun, prj_run
    size, told, asked, tell, ask = _project(cfg, monkeypatch)
    S.set_limits(cfg, "grande", 0, 1)
    size["b"] = 2 * GB
    S.sweep(cfg, tell, ask)
    monkeypatch.setattr(prj_longrun, "enabled", lambda c: True)
    with pytest.raises(RuntimeError, match="C915"):
        prj_longrun.start(cfg, "grande", "python x.py", {"gpu": False})
    monkeypatch.setattr(prj_run.shutil, "which", lambda n: "/usr/bin/bwrap")
    with pytest.raises(RuntimeError, match="C915"):
        prj_run.run(cfg, "grande", "ls")
