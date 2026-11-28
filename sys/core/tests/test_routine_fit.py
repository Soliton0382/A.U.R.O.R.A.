# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C781: a proposed agent must be able to do what its goal says, with its own tools (invented cases)."""
import json
from types import SimpleNamespace

from aurora import sys_routine_advice as A
from aurora import sys_routine_fit as F

PLUGINS = [
    {"name": "ledger", "description": "conti di casa", "tools": [
        {"name": "ledger_month", "description": "Il riepilogo del mese.", "effect": "read"},
        {"name": "ledger_limit", "description": "Imposta il tetto mensile di una categoria (0 lo toglie).", "effect": "write_local"}]},
    {"name": "stars", "description": "il cielo", "tools": [
        {"name": "stars_find", "description": "Cerca un oggetto nel catalogo per nome.", "effect": "read"},
        {"name": "stars_plan", "description": "Scrive la sequenza della notte.", "effect": "write_local"}]},
    {"name": "jot", "description": "note", "tools": [
        {"name": "jot_search", "description": "Cerca le note.", "effect": "read"},
        {"name": "jot_write", "description": "Scrive una nota.", "effect": "write_local"}]},
]
IDX = F.index(PLUGINS)


def _agent(goal, plugins, notify="if_any", at="09:00"):
    return {"goal": goal, "plugins": plugins, "notify": notify, "schedule": {"every": "day", "at": at}}


def test_a_writing_tool_named_among_the_things_to_read_is_unfit():
    why = F.unfit(_agent("Leggi ledger_month e confronta con il tetto (ledger_limit). Se tutto va bene rispondi NIENTE.",
                         ["ledger"]), IDX)
    assert why and "ledger_limit" in why
    assert F.unfit(_agent("Imposta con ledger_limit il tetto della spesa a 300.", ["ledger"]), IDX) is None


def test_a_goal_that_keeps_something_with_tools_that_only_read_is_unfit():
    assert "only read" in F.unfit(_agent("Usa stars stars_find e aggiorna un registro degli oggetti fatti.", ["stars"]), IDX)
    assert F.unfit(_agent("Cerca con jot_search e aggiorna l'indice con jot_write.", ["jot"]), IDX) is None
    assert F.unfit(_agent("Elenca con jot_search le note creati ieri.", ["jot"]), IDX) is None   # a participle asks nothing


def test_an_agent_that_tells_nobody_and_writes_nothing_is_unfit():
    assert "nobody" in F.unfit(_agent("Usa stars_find per M31.", ["stars"], notify="never"), IDX)
    assert F.unfit(_agent("Scrivi con jot_write il riassunto.", ["jot"], notify="never"), IDX) is None


def test_a_time_in_the_goal_that_is_not_the_schedule_s_is_unfit():
    assert "17:00" in F.unfit(_agent("Ogni giorno alle 17:00 usa stars_find.", ["stars"], at="16:00"), IDX)
    assert F.unfit(_agent("Ogni giorno alle 16:00 usa stars_find.", ["stars"], at="16:00"), IDX) is None
    assert F.unfit(_agent("Usa stars_find; il buio inizia alle 18:30.", ["stars"], at="16:00"), IDX) is None


def test_a_tool_of_a_plugin_not_listed_is_unfit():
    assert "stars_plan" in F.unfit(_agent("Leggi ledger_month e poi stars_plan.", ["ledger"]), IDX)


def test_tools_known_only_by_name_are_never_judged_on_what_they_write():
    idx = F.index([{"name": "ledger", "tools": ["ledger_month", "ledger_limit"]}])
    assert F.unfit(_agent("Leggi ledger_limit e aggiorna tutto.", ["ledger"], notify="never"), idx) is None


def test_the_review_drops_an_unfit_proposal_and_shows_the_model_what_each_tool_does():
    asked = {}
    reply = json.dumps([
        {"action": "new", "routine": None, "title": "Tetto", "why": "utile",
         "change": {"goal": "Leggi ledger_month e il tetto con ledger_limit; segnala se sfori.", "title": "Tetto",
                    "plugins": ["ledger"], "schedule": {"every": "custom", "times": ["19:00"], "group": "all"}, "notify": "if_any"}},
        {"action": "new", "routine": None, "title": "Mese", "why": "utile",
         "change": {"goal": "Leggi ledger_month e segnala se una categoria cresce molto.", "title": "Mese",
                    "plugins": ["ledger"], "schedule": {"every": "custom", "times": ["19:30"], "group": "all"}, "notify": "if_any"}},
    ])

    def complete(system, user, *a, **k):
        asked["system"], asked["user"] = system, user
        return SimpleNamespace(answer=reply)
    out = A.review(SimpleNamespace(complete=complete), [], PLUGINS)
    assert [a["title"] for a in out] == ["Mese"]
    assert "ledger_limit (writes): Imposta il tetto" in asked["user"]
    assert "by what it does" in asked["system"]
