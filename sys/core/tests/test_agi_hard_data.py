# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The hard AGI set's answers are the program's (agi_hard_build.py), not anyone's memory: recomputed here."""
import importlib.util
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def test_every_expected_answer_is_recomputed():
    spec = importlib.util.spec_from_file_location("agi_hard_build", HERE / "agi_hard_build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    stored = json.loads((HERE / "data" / "agi_hard.json").read_text(encoding="utf-8"))
    assert stored == mod.build()
    assert [d["section"] for d in stored].count("math") == 10 == [d["section"] for d in stored].count("physics")
    assert len(stored) == 30 and len({d["q"] for d in stored}) == 30


def test_the_bench_reads_the_set_as_an_opt_in_section():
    src = (HERE.parent / "script" / "bench_agi.py").read_text(encoding="utf-8")
    assert '"hard")' in src and "agi_hard.json" in src
