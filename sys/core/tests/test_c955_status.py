# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C955 (found by the owner, 4 Dec): with English chosen, the status texts the server writes — the mood's causes, the
good morning, the health's configuration lines, the Models page's labels, the «/» commands — were Italian. Each now
follows its reader: an English reader reads English, an Italian one Italian, the same facts in both."""
import dataclasses
import json

import pytest

from aurora import chat_commands, kno_mood, kno_morning, mdl_router, sys_config, sys_features


@pytest.fixture
def readers(cfg):
    """An Italian machine with two people: «anna» chose English, «luca» chose nothing."""
    cfg.values["AURORA_LANG_DEFAULT"] = "it_IT"
    cfg.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "ui_prefs.json").write_text(json.dumps({"anna": {"lang": "en_US"}}))
    return dataclasses.replace(cfg, user="anna", base=cfg), dataclasses.replace(cfg, user="luca", base=cfg)


def test_the_mood_s_causes_are_in_the_person_s_language(readers, monkeypatch):
    anna, luca = readers
    monkeypatch.setattr(kno_mood, "gpus", lambda: [])
    st = {"weather": {"clouds_pct": 80, "rain_mm": 2, "place": ""}, "to_study": 3, "idle_min": 90}
    for who in (anna, luca):
        who.values["AURORA_MOOD"] = True
    en, it = kno_mood.measure(anna, st), kno_mood.measure(luca, st)
    assert en["emotions"].keys() == it["emotions"].keys()
    assert en["emotions"]["melancholy"]["causes"] == ["sky 80% overcast, 2.0 mm of rain at home"]
    assert it["emotions"]["melancholy"]["causes"] == ["cielo coperto al 80%, 2.0 mm di pioggia a casa"]
    assert en["emotions"]["curiosity"]["causes"][0] == "3 questions to study"
    assert en["emotions"]["worry"]["causes"] == ["no serious incident, health in order"]
    said = " ".join(c for k, e in en["emotions"].items() if k != "anger" for c in e["causes"])   # anger: kno_anger
    assert not any(w in said.split() for w in ("nessun", "nessuna", "domande", "cielo", "nelle"))


def test_the_good_morning_follows_its_reader_not_the_machine(readers):
    anna, luca = readers
    from aurora import sys_lang
    assert sys_lang.reader(anna) == "en" and "AURORA_LANG_DEFAULT" not in open(kno_morning.__file__).read()
    f = {"learned": [], "not_yet": [], "documents": 0, "passages": 0, "read": {}, "links_today": 0, "blocked": 1, "dream": ""}
    assert "I stopped one attack" in kno_morning.compose(f, "", "Aurora", "en")
    assert "Ho fermato un attacco" in kno_morning.compose(f, "", "Aurora", "it")


def test_the_configuration_s_contradictions_are_said_in_the_reader_s_language(readers, monkeypatch):
    anna, luca = readers
    monkeypatch.setattr(mdl_router, "assignments", lambda c: {"synthesis": {"provider": "openai", "model": ""}})
    monkeypatch.setattr(mdl_router, "configured", lambda p, c: False)
    monkeypatch.setattr(sys_features, "FEATURES", {})
    en, it = sys_features.config_problems(anna), sys_features.config_problems(luca)
    assert len(en) == len(it) == 2
    assert "empty (falls back to local)" in en[0] and "no model chosen" in en[1]
    assert "vuota (ricade sul locale)" in it[0] and "nessun modello scelto" in it[1]


def test_the_models_page_names_the_custom_service_in_the_reader_s_language(readers):
    anna, luca = readers
    for c in (anna, luca):
        c.values["AURORA_LLM_BACKEND"] = "local"
    assert mdl_router.label("custom", anna) == "Other service (OpenAI-compatible)"
    assert mdl_router.label("custom", luca) == "Altro servizio (compatibile OpenAI)"
    assert mdl_router.label("openai", anna) == mdl_router.label("openai", luca)        # a name stays a name


def test_an_english_reader_gets_english_commands_that_still_work():
    en, it = chat_commands.listing("en"), chat_commands.listing("it")
    assert [c["text"] for c in en] != [c["text"] for c in it] and len(en) == len(it)
    by = {c["cmd"]: c for c in en}
    assert "/calc" in by and "/translate" in by and by["/calc"]["example"].startswith("/calc ")
    assert not any(w in c["example"].split() for c in en for w in ("di", "della", "il", "oggi", "stanotte"))
    for c in en:                                         # every English name and example runs the same command
        hit = chat_commands.forced(c["example"])
        if hit is None:                                  # /lean is kno_prove_chat's, never handled here
            assert c["cmd"] == "/lean"
            continue
        assert hit[0]["cmd_en"] == c["cmd"]
    assert chat_commands.forced("/calcola 2+2")[0]["cmd"] == "/calcola"           # the Italian names still work


def test_the_composer_s_list_follows_the_chosen_language_not_the_browser():
    """The composer sends the browser's language (navigator.language); the API answers in the reader's choice."""
    from pathlib import Path
    src = (Path(chat_commands.__file__).parent / "api" / "runs.py").read_text(encoding="utf-8")
    assert "C.listing(sys_lang.reader(), available_plugins())" in src
