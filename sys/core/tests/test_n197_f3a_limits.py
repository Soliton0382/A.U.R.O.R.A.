# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F3a: the age bands' hard limits on actions (decision 7) — invented people only: boss (the admin), pico (7),
mira (11), nova (15)."""
import dataclasses
import datetime as dt
import json

import pytest

from aurora import plg_access, sys_age, sys_age_gate as A, sys_context, sys_users_perm
from aurora.sys_users import Users

TODAY = dt.date.today()


def _born(years: int) -> str:
    return dt.date(TODAY.year - years, 1, 1).isoformat() if TODAY >= dt.date(TODAY.year, 1, 1) else ""


@pytest.fixture
def family(cfg):
    u = Users(cfg)
    u.add("boss", "admin", "pw-boss-1234")
    for name, years in (("pico", 7), ("mira", 11), ("nova", 15)):
        rec = u.add(name, "user", f"pw-{name}-1234")
        u.set_age(rec["id"], _born(years))
    return u


def _as(cfg, name):
    return dataclasses.replace(cfg, base=cfg, user=name)


# ---- the table ------------------------------------------------------------------------------------------------------
def test_levels_never_pass_the_band_s_ceiling_and_defaults_hold():
    assert sys_age.levels_of("kids", {"messages": 2, "own_items": 2}) == {**sys_age.DEFAULT["kids"], "own_items": 1}
    assert sys_age.levels_of("teen", None) == sys_age.DEFAULT["teen"]
    assert sys_age.levels_of("teen", {"messages": True})["messages"] == 0        # a bool is no level
    for band in sys_age.BANDS:
        assert all(sys_age.DEFAULT[band][k] <= sys_age.CEILING[band][k] for k in sys_age.KINDS)
        assert sys_age.CEILING[band]["cloud"] <= (2 if band == "adult" else 1)


@pytest.mark.parametrize("band,levels", [("kids", {"messages": 1}), ("preteen", {"messages": 1}),
                                         ("teen", {"cloud": 2}), ("teen", {"wallet": 1}), ("teen", {"home": 3}),
                                         ("teen", {"home": True}), ("teen", ["home"]), ("adult", {"home": 1})])
def test_what_the_admin_sets_is_checked(band, levels):
    with pytest.raises(ValueError):
        sys_age.check_levels(band, levels)


def test_a_younger_floor_cuts_the_levels_and_a_birthday_raises_nothing(cfg, family):
    nova = family.by_name("nova")
    family.set_levels(nova["id"], {"messages": 2, "projects": 2})
    assert sys_age.of(cfg, "nova")["levels"]["messages"] == 2
    family.set_age(nova["id"], nova["birth"], "preteen")                     # kept younger: cut to its ceiling
    assert sys_age.of(cfg, "nova")["levels"]["messages"] == 0
    family.set_age(nova["id"], nova["birth"], "")                            # the floor lifted: not given back
    assert sys_age.of(cfg, "nova")["levels"]["messages"] == 0 and sys_age.of(cfg, "nova")["levels"]["projects"] == 1


def test_the_admin_unknown_names_and_no_store_are_adults(cfg, family, tmp_path):
    assert not sys_age.of(cfg, "boss")["minor"] and not sys_age.of(cfg, "nobody")["minor"]
    assert not sys_age.of(cfg, None)["minor"]
    empty = dataclasses.replace(cfg, values={**cfg.values, "AURORA_STATUS_DIR": str(tmp_path / "none")})
    assert not sys_age.of(empty, "pico")["minor"] and not (tmp_path / "none" / "users.db").exists()


# ---- what kind a tool is --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("plugin,manifest,tool,effect,kind", [
    ("web", {}, "search", "read", "read"),
    ("notes", {}, "note_add", "write_local", "own_items"),
    ("projects", {}, "project_write", "write_local", "projects"),
    ("email", {"publishes": {"send_email": "body"}}, "send_email", "external", "messages"),
    ("facebook", {"social": True}, "list_posts", "read", "messages"),
    ("homeassistant", {}, "states", "read", "home"),
    ("lights", {"home_commands": ["turn_on"]}, "turn_on", "external", "home"),
    ("mine", {"forged": True}, "do", "write_local", "never"),
    ("odd", {}, "x", "something", "messages")])
def test_the_kind_of_a_tool(plugin, manifest, tool, effect, kind):
    assert A.kind_of(plugin, manifest, tool, effect) == kind


def test_built_ins_by_kind():
    assert A.builtin_kind("search_vault") == "read" and A.builtin_kind("finish") == "read"
    assert A.builtin_kind("propose_change") == "never" and A.builtin_kind("request_capability") == "never"
    assert A.builtin_kind("home_scene") == "home" and A.builtin_kind("phone_action") == "messages"
    assert A.builtin_kind("a_new_one") == "projects"                         # not listed: the careful kind


def test_levels_per_person(cfg, family):
    assert A.level(cfg, "pico", "read") == 2 and A.level(cfg, "pico", "own_items") == 1
    assert A.level(cfg, "pico", "messages") == 0 and A.level(cfg, "pico", "never") == 0
    assert A.level(cfg, "nova", "own_items") == 2 and A.level(cfg, "nova", "messages") == 0
    assert A.level(cfg, "boss", "never") == 2 and A.level(cfg, None, "messages") == 2


# ---- the door: the user's plugin host -------------------------------------------------------------------------------
TOOLS = {"notes": [("note_add", "write_local"), ("note_list", "read")],
         "email": [("send_email", "external"), ("inbox", "read")]}


@pytest.fixture
def plugins(cfg, monkeypatch):
    for name, tools in TOOLS.items():
        d = cfg.path("AURORA_PLUGINS_DIR") / name
        d.mkdir(parents=True)
        man = {"name": name, "requires": [], "version": "1", "kind": "tool", "description": {"it": "x", "en": "x"},
               "command": ["true"], "effects": {t: e for t, e in tools}}
        if name == "email":
            man["publishes"] = {"send_email": "body"}
        (d / "plugin.json").write_text(json.dumps(man))
        plg_access.set_for_users(cfg, name, True)
    from aurora.plg_host import PluginHost
    monkeypatch.setattr(PluginHost, "_tools", lambda self, p, mtime: [
        {"name": t, "description": "", "input_schema": {}, "effect": e} for t, e in TOOLS[p.name]])
    called = []

    def fake_call(self, plugin, tool, args, run_id=None):
        called.append((plugin, tool))
        return {"ok": True, "text": "done", "seconds": 0}
    monkeypatch.setattr(PluginHost, "call", fake_call)
    return called


def _offered(cfg, name):
    return {p.name: sorted(t["name"] for t in p.tools)
            for p in plg_access.UserPluginHost(_as(cfg, name)).plugins() if p.enabled}


def test_a_kid_is_offered_reading_and_their_own_notes_never_a_message(cfg, family, plugins):
    assert _offered(cfg, "pico") == {"notes": ["note_add", "note_list"], "email": ["inbox"]}
    nova = family.by_name("nova")
    family.set_levels(nova["id"], {"messages": 2})
    assert _offered(cfg, "nova") == {"notes": ["note_add", "note_list"], "email": ["inbox", "send_email"]}


def test_the_door_refuses_what_the_band_forbids_whoever_calls(cfg, family, plugins):
    pico = plg_access.UserPluginHost(_as(cfg, "pico"))
    out = pico.call("email", "send_email", {"body": "hi"})
    assert not out["ok"] and "does not allow messages" in out["text"] and plugins == []
    out = pico.call("notes", "note_add", {"text": "x"})                      # level 1: the parent decides
    assert not out["ok"] and "decided by their parent" in out["text"] and plugins == []
    token = A.PARENT_OK.set(True)
    try:
        assert pico.call("notes", "note_add", {"text": "x"})["ok"]           # the parent decided it: once through
        assert not pico.call("email", "send_email", {"body": "hi"})["ok"]    # never a level 0, even so
    finally:
        A.PARENT_OK.reset(token)
    assert pico.call("notes", "note_list", {})["ok"] and plugins == [("notes", "note_add"), ("notes", "note_list")]
    assert plg_access.UserPluginHost(_as(cfg, "nova")).call("notes", "note_add", {})["ok"]   # a teen: theirs


# ---- approvals ------------------------------------------------------------------------------------------------------
class _Host:
    def __init__(self, manifest, effect):
        self.p = type("P", (), {"manifest": manifest, "effect": lambda s, t: effect})()

    def get(self, name):
        return self.p


def test_a_minor_never_approves_what_the_parent_decides(cfg, family):
    item = {"kind": "tool_call", "action": {"plugin": "notes", "tool": "note_add", "parent": True}}
    host = _Host({}, "write_local")
    assert "parent decides" in A.decide_refusal(cfg, host, item, "pico")
    assert "parent decides" in A.decide_refusal(cfg, host, item, "nova")     # held as the parent's: stays theirs
    assert A.decide_refusal(cfg, host, {**item, "action": {**item["action"], "parent": False}}, "nova") == ""
    mail = {"kind": "tool_call", "action": {"plugin": "email", "tool": "send_email"}}
    assert "does not allow" in A.decide_refusal(cfg, _Host({"publishes": {"send_email": "b"}}, "external"), mail, "nova")
    assert "parent decides" not in A.decide_refusal(cfg, host, {**item, "action": {**item["action"], "parent": False}},
                                                    "boss")                    # the admin decides their own
    token = A.PARENT_OK.set(True)
    try:
        assert A.decide_refusal(cfg, host, item, "pico") == ""
    finally:
        A.PARENT_OK.reset(token)


# ---- areas and cloud ------------------------------------------------------------------------------------------------
def test_a_minor_has_no_settings_nor_autonomy_and_routines_only_with_projects(cfg, family):
    for name in ("pico", "mira", "nova"):
        assert not sys_users_perm.may(cfg, name, "settings", "boss")
        assert not sys_users_perm.may(cfg, name, "autonomy", "boss")
        assert not sys_users_perm.may(cfg, name, "routines", "boss")
    family.set_levels(family.by_name("nova")["id"], {"projects": 2})
    assert sys_users_perm.may(cfg, "nova", "routines", "boss")
    assert sys_users_perm.may(cfg, "boss", "settings", "boss")


def test_a_minor_without_the_parent_s_yes_stays_on_the_local_model(cfg, family):
    from aurora import mdl_accounts, mdl_budget
    with sys_context.acting_as("pico"):
        assert mdl_budget.user_over(cfg, {}) is True
    with sys_context.acting_as("boss"):
        assert mdl_budget.user_over(cfg, {}) is False
    assert mdl_accounts.pick(_as(cfg, "pico"), "anthropic") is None
    family.set_levels(family.by_name("mira")["id"], {"cloud": 1})           # the parent's yes, once (decision 3)
    with sys_context.acting_as("mira"):
        assert mdl_budget.user_over(cfg, {}) is False


# ---- the agent's own gate --------------------------------------------------------------------------------------------
def test_the_agent_holds_a_pre_teen_s_note_for_the_parent_and_never_sends_their_message(cfg, family):
    from test_agents import FakeHost, FakeLLM, call, fake_pipeline
    from aurora.agt_loop import Agent
    llm = FakeLLM([call("demo__read_log", component="api"),
                   call("demo__project_edit_file", path="a.txt", text="x"),
                   call("demo__send_message", text="ciao"),
                   call("propose_change", summary="x"),
                   call("finish", summary="fatto")])
    agent = Agent(fake_pipeline(llm), cfg)
    agent.host = FakeHost()
    heard = []
    agent.notify = lambda e, p: heard.append((sys_context.user(), e, p.get("family")))
    plg_access.set_for_users(cfg, "demo", True)
    with sys_context.acting_as("mira"):
        agent.run("prova", lambda e, p: None, "run-mira")
    assert agent.host.calls == [("demo", "read_log", {"component": "api"})]          # nothing else ran
    [held] = agent.approvals.list("pending")
    assert held["title"] == "demo.project_edit_file" and held["action"]["parent"] is True
    assert "the parent decides" in held["purpose"]
    said = [m["content"] for m in llm.seen if m.get("role") == "tool"]
    assert any("does not allow messages" in t for t in said)                          # refused, not held
    assert any("not available for a minor" in t for t in said)                        # propose_change: never
    assert ("boss", "approval.pending", "mira") in heard                              # the parent is told
