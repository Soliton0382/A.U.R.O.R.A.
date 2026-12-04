# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C955 (agents, forge, projects, approvals): what the server writes into these pages and notices follows the
reader's language, Italian kept as it was (the readers/serving pattern of test_reader_lang.py)."""
import dataclasses
import json
import re

import pytest

from aurora import sys_config

IT_WORDS = re.compile(r"\b(il|la|non|del|della|che|passi|nessuna|stampa|fatto)\b")


@pytest.fixture
def readers(cfg):
    """An Italian machine with two people: «anna» chose English, «luca» chose nothing."""
    cfg.values["AURORA_LANG_DEFAULT"] = "it_IT"
    cfg.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "ui_prefs.json").write_text(json.dumps({"anna": {"lang": "en_US"}}))
    return dataclasses.replace(cfg, user="anna", base=cfg), dataclasses.replace(cfg, user="luca", base=cfg)


def serving(monkeypatch, who):
    monkeypatch.setattr(sys_config, "_cached", who)


CAND = {"version": "2.3.1", "from": "2.3.0", "sha256": "ab" * 32, "notes": "", "old": {}, "new": {},
        "keys": {"new": ["a", "b"], "values_changed": 3}}


def test_a_slicer_s_approval_card_is_in_the_reader_s_language(readers, monkeypatch):
    from aurora import prt_update
    anna, luca = readers
    serving(monkeypatch, luca)
    it = prt_update.proposal(CAND)[1]
    serving(monkeypatch, anna)
    en = prt_update.proposal(CAND)[1]
    assert "ha dato gli stessi risultati" in it and "2 nuovi, 3 valori cambiati" in it
    assert "gave the same results as 2.3.0" in en and "2 new, 3 values changed" in en and not IT_WORDS.search(en)


def test_the_desktop_s_result_in_the_chat_follows_the_reader(readers, monkeypatch):
    from aurora import desk_run
    anna, luca = readers
    for who, want in ((luca, "fatto: ho letto «42»"), (anna, "done: I read «42»")):
        serving(monkeypatch, who)
        said, answers = [], iter([{"status": "ok", "state": "done", "read": "42"}])
        assert desk_run.watch(7, "kcalc/calcola", ask=lambda m: next(answers), say=said.append,
                              sleep=lambda s: None) == "done"
        assert said == [f"kcalc/calcola: {want}."]
    t = iter(range(0, 10_000, 100))
    said = []
    desk_run.watch(8, "kcalc/calcola", ask=lambda m: {"status": "unknown"}, say=said.append,
                   clock=lambda: next(t), sleep=lambda s: None)
    assert "no approval from the phone" in said[0]


def test_a_project_s_documents_have_a_name_in_both_languages():
    from aurora import prj_docs
    assert set(prj_docs.LABEL_EN) == set(prj_docs.TARGETS)
    assert not any(IT_WORDS.search(v) for v in prj_docs.LABEL_EN.values())


def test_lean_missing_is_said_in_the_reader_s_language(readers, monkeypatch, tmp_path):
    from aurora import prj_proof
    anna, luca = readers
    for who, want in ((luca, "Lean non installato"), (anna, "Lean not installed")):
        serving(monkeypatch, who)
        for c in (who, who.base):
            c.values["AURORA_LEAN_HOME"] = str(tmp_path / "nolean")
        with pytest.raises(RuntimeError, match=want):
            prj_proof.toolchain(who)
