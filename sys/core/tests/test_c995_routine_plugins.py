# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C995: a new agent proposed with a tool's name where its plugin's name goes («plugins": ["backup_status"]) ran with
no tool at all, said the capability was missing and asked the forge for a tool that was already there."""
from aurora import sys_routine_advice as A
from aurora import sys_routine_fit as F

IDX = F.index([
    {"name": "backup", "tools": [{"name": "backup_status", "effect": "read", "description": "last backup"}]},
    {"name": "backup_files", "tools": [{"name": "backup_files_check", "effect": "read", "description": "files"}]},
    {"name": "cloud", "tools": [{"name": "cloud_providers", "effect": "read", "description": "costs"}]},
    {"name": "a", "tools": [{"name": "same_tool", "effect": "read"}]},
    {"name": "b", "tools": [{"name": "same_tool", "effect": "read"}]},
])


def _new(plugins, goal="Usa backup_status per verificare l'ultimo backup. Se tutto ok, rispondi NIENTE."):
    return {"action": "new", "title": "Backup check", "why": "the nightly backup is never checked",
            "change": {"goal": goal, "title": "Backup check", "plugins": plugins,
                       "schedule": {"every": "day", "at": "08:30"}, "notify": "if_any"}}


def test_resolve_turns_a_tool_into_its_plugin_and_keeps_plugins():
    assert F.resolve(["backup_status", "backup_files_check"], IDX) == ["backup", "backup_files"]
    assert F.resolve(["cloud"], IDX) == ["cloud"]
    assert F.resolve(["backup", "backup_status"], IDX) == ["backup"]          # one plugin once


def test_resolve_refuses_an_unknown_or_ambiguous_name():
    assert F.resolve(["nope"], IDX) is None
    assert F.resolve(["same_tool"], IDX) is None                              # two plugins have it: no guess


def test_a_proposal_with_tool_names_is_shown_with_the_plugins():
    out = A._checked(_new(["backup_status", "backup_files_check"]), {}, {}, {}, IDX)
    assert out is not None and out["change"]["plugins"] == ["backup", "backup_files"]


def test_a_proposal_with_an_unknown_plugin_is_not_shown():
    assert A._checked(_new(["backup_reader"]), {}, {}, {}, IDX) is None


def test_a_copy_is_found_once_the_names_are_plugins():
    old = {"id": "r1", "kind": "agent", "title": "Backup check", "enabled": True, "plugins": ["backup"],
           "goal": "Usa backup_status per verificare l'ultimo backup. Se tutto ok, rispondi NIENTE.",
           "schedule": {"every": "day", "at": "08:00"}}
    assert A._checked(_new(["backup_status"]), {"r1": old}, {"r1": old}, {}, IDX) is None
