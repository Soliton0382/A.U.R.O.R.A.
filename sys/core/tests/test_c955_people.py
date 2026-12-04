# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C955: what the server says to a person in the WebUI follows that person's language — the radio's genres, the
anger's causes, an idea's labels, an invitation's e-mail, the copy of a routine — the Italian unchanged."""
import dataclasses
import json
from datetime import timezone

import pytest

from aurora import aud_radio, cal_share, kno_anger, sys_config, sys_ideas


@pytest.fixture
def readers(cfg):
    """An Italian machine with two people: «anna» chose English, «luca» chose nothing."""
    cfg.values["AURORA_LANG_DEFAULT"] = "it_IT"
    cfg.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "ui_prefs.json").write_text(json.dumps({"anna": {"lang": "en_US"}}))
    return dataclasses.replace(cfg, user="anna", base=cfg), dataclasses.replace(cfg, user="luca", base=cfg)


def serving(monkeypatch, who):
    monkeypatch.setattr(sys_config, "_cached", who)


def test_the_radio_s_families_and_genres_in_english(monkeypatch):
    monkeypatch.setattr(aud_radio, "_get", lambda path: (_ for _ in ()).throw(RuntimeError("offline")))
    it, en = aud_radio.genres("it")["families"], aud_radio.genres("en")["families"]
    assert [f["label"] for f in it][-1] == "🗞️ Parlato" and [f["label"] for f in en][-1] == "🗞️ Talk"
    assert len(it) == len(en) and all(f in aud_radio.FAMILIES_EN for f, _ in aud_radio.GENRES)
    labels = {g["tag"]: g["label"] for f in en for g in f["genres"]}
    assert labels["classical"] == "Classical" and labels["public radio"] == "Public radio" and labels["50s"] == "50s"
    assert {g["tag"]: g["label"] for f in it for g in f["genres"]}["classical"] == "Classica"
    assert [g["tag"] for f in it for g in f["genres"]] == [g["tag"] for f in en for g in f["genres"]]


def test_the_anger_s_causes_follow_the_reader(readers, monkeypatch):
    anna, luca = readers
    serving(monkeypatch, anna)
    assert kno_anger.level(anna)["causes"] == ["no offence in the last half hour"]
    serving(monkeypatch, luca)
    assert kno_anger.level(luca)["causes"] == ["nessuna offesa nell'ultima mezz'ora"]


def test_an_idea_s_labels_follow_the_reader(readers, monkeypatch):
    anna, luca = readers
    idea = {"title": "T", "kind": "feature", "priority": "high", "areas": ["chat"], "at": 0, "state": "open",
            "text": "x", "note": "n"}
    serving(monkeypatch, anna)
    en = sys_ideas.as_markdown(idea)
    serving(monkeypatch, luca)
    it = sys_ideas.as_markdown(idea)
    assert "- kind: feature · priority: high · areas: chat" in en and "Note: n" in en and "priorità" not in en
    assert "- tipo: feature · priorità: high · aree: chat" in it and "Nota: n" in it


def test_an_invitation_is_written_in_the_sender_s_language(readers, monkeypatch):
    anna, luca = readers
    item = {"id": "a1", "kind": "event", "title": "Cena", "start": "2026-12-10T20:00", "end": "2026-12-10T22:00",
            "all_day": False, "location": "", "notes": "", "alerts": [], "repeat": None, "skip": [], "people": [],
            "created": 1.0, "updated": 1.0}
    serving(monkeypatch, anna)
    subject, body, _ = cal_share.invitation(item, timezone.utc, "anna", "a@example.org")
    assert subject.startswith("Invitation: Cena") and "invites you" in body and "attached invitation" in body
    serving(monkeypatch, luca)
    subject, body, _ = cal_share.invitation(item, timezone.utc, "luca", "l@example.org", "CANCEL")
    assert subject.startswith("Annullato: Cena") and "ha annullato l'appuntamento" in body
