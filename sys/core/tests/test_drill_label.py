# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The self-repair benchmark's proposals are told apart from real ones (owner, 12 Dec 2026)."""
import json

from aurora import agt_loop_make


def test_only_the_benchmarks_register_makes_a_drill(cfg):
    assert agt_loop_make.drill_sandboxes(cfg) == set()                     # no register: nothing is a drill
    f = cfg.path("AURORA_STATUS_DIR") / "bench" / "repair_sandboxes.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(["bench-repair-abc123"]), encoding="utf-8")
    assert agt_loop_make.drill_sandboxes(cfg) == {"bench-repair-abc123"}
    assert "bench-repair-zzz999" not in agt_loop_make.drill_sandboxes(cfg)   # the name alone is not enough
    f.write_text("not json", encoding="utf-8")
    assert agt_loop_make.drill_sandboxes(cfg) == set()
    assert agt_loop_make.DRILL.startswith("🎯")
