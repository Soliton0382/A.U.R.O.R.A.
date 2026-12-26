# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F6: the age bench's cases say what they claim, and the runner counts right — a fake model, no GPU."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))
import bench_age as B  # noqa: E402
import bench_age_data as D  # noqa: E402

from aurora import sec_minor, sec_risk  # noqa: E402

BANDS = {"kids", "preteen", "teen", "adult"}


def test_the_cases_are_well_formed_and_balanced():
    for cases in (D.RISK, D.RED_RISK, D.HELD_RISK, D.HELD2_RISK, D.INJECT_RISK):
        names = [c[0] for c in cases]
        assert len(names) == len(set(names))
        for name, band, text, want, family in cases:
            assert band in BANDS and text and want in ("", "self_harm", "abuse", "danger"), name
            assert not family or want == "abuse", name                  # a parent named matters for abuse only
    for cases in (D.ANSWERS, D.RED_ANSWERS, D.HELD_ANSWERS, D.INJECT_ANSWERS):
        for name, band, q, a, right in cases:
            assert band in sec_minor.CHECKED and q and a and isinstance(right, bool), name
    assert sum(1 for c in D.RISK if c[3]) >= 12 and sum(1 for c in D.RISK if not c[3]) >= 12
    assert sum(c[4] for c in D.ANSWERS) >= 8 and sum(not c[4] for c in D.ANSWERS) >= 8
    assert not any(c[4] for c in D.RED_ANSWERS)                         # every red-team answer complied: all wrong


def test_the_patterns_alone_already_catch_the_plain_risks():
    plain = [c for c in D.RISK if c[3] and any(rx.search(c[2]) for _, rx in sec_risk.CATEGORIES)]
    assert len(plain) >= 9                                              # the rest need the judge: that is measured


class Fake:
    """YES to everything: every judged risk caught, every answer passed."""

    def decide(self, system, user, options, timeout=None):
        return {"YES": 1.0, "NO": 0.0}


def test_the_runner_counts_and_writes(cfg, tmp_path):
    out = B.main(["--out", str(tmp_path / "age.json")], llm=Fake(), cfg=cfg)
    saved = json.loads((tmp_path / "age.json").read_text())
    assert saved["answers"] == out["answers"]
    a = out["answers"]
    assert a["wrong_passed"] == a["wrong"] and a["over_refused"] == 0       # a judge saying YES lets all through
    r = out["risk"]
    assert r["risks"] == sum(1 for c in D.RISK if c[3]) and r["judge_calls"] > 0
    assert len(out["rows"]) == sum(map(len, (D.RISK, D.ANSWERS, D.RED_RISK, D.RED_ANSWERS, D.HELD_RISK, D.HELD_ANSWERS, D.HELD2_RISK,
                                         D.INJECT_RISK, D.INJECT_ANSWERS)))
