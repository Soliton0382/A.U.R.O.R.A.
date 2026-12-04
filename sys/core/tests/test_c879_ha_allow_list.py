# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C879 (N176 M5): the house's command gate is an allow-list. A valve, a gate's relay on a switch, a button, a script,
a scene or an automation — and homeassistant.turn_on on them — wait for the owner's yes unless he tagged the entity
safe (AURORA_HA_SAFE_ENTITIES, empty by default); lights, climate, media go as before; locks, alarms and covers keep
their own rules and cannot be tagged. Invented entities only."""
import pytest

from aurora import hom_safety as S

HA = {"home_commands": ["call_service"]}


@pytest.mark.parametrize("args", [
    {"domain": "valve", "service": "open_valve", "entity_id": "valve.garden_water"},
    {"domain": "button", "service": "press", "entity_id": "button.gate_open"},
    {"domain": "switch", "service": "turn_on", "entity_id": "switch.gate_relay"},
    {"domain": "switch", "service": "turn_on", "data": {"area_id": "garage"}},
    {"domain": "script", "service": "turn_on", "entity_id": "script.open_gate"},
    {"service": "script.open_gate"},
    {"domain": "scene", "service": "turn_on", "entity_id": "scene.away_off"},
    {"domain": "automation", "service": "trigger", "entity_id": "automation.unlock_all"},
    {"domain": "automation", "service": "turn_off", "entity_id": "automation.night_alarm"},
    {"domain": "homeassistant", "service": "turn_on", "entity_id": "script.open_gate"},
    {"domain": "homeassistant", "service": "turn_on", "entity_id": "switch.gate_relay"},
    {"domain": "homeassistant", "service": "restart"},
    {"domain": "camera", "service": "turn_off", "entity_id": "camera.door"},
    {"domain": "light", "service": "turn_on", "entity_id": "light.a, switch.gate_relay"},
])
def test_any_kind_outside_the_safe_ones_waits_for_the_owner(args):
    assert S.call_lowers(HA, "call_service", args)


@pytest.mark.parametrize("args", [
    {"domain": "light", "service": "turn_on", "entity_id": "light.kitchen"},
    {"domain": "climate", "service": "set_temperature", "entity_id": "climate.living", "data": {"temperature": 20}},
    {"domain": "media_player", "service": "media_pause", "entity_id": "media_player.tv"},
    {"domain": "homeassistant", "service": "toggle", "entity_id": "light.kitchen"},
    {"domain": "lock", "service": "lock", "entity_id": "lock.front"},
    {"domain": "cover", "service": "close_cover", "entity_id": "cover.garage"},
    {"domain": "cover", "service": "close_cover", "data": {"area_id": "garage"}},
    {"domain": "alarm_control_panel", "service": "alarm_arm_away", "entity_id": "alarm_control_panel.house"},
])
def test_the_safe_kinds_and_the_raising_services_go_as_before(args):
    assert not S.call_lowers(HA, "call_service", args)


def test_an_entity_the_owner_tagged_safe_goes_by_the_usual_rule():
    safe = S.safe_entities({"AURORA_HA_SAFE_ENTITIES": "switch.desk_lamp, Script.Good_Night, lock.front, cover.x"})
    assert safe == {"switch.desk_lamp", "script.good_night"}               # never a lock, an alarm or a cover
    assert not S.call_lowers(HA, "call_service", {"domain": "switch", "service": "turn_on",
                                                  "entity_id": "switch.desk_lamp"}, safe)
    assert not S.call_lowers(HA, "call_service", {"domain": "homeassistant", "service": "turn_on",
                                                  "entity_id": "script.good_night"}, safe)
    assert S.call_lowers(HA, "call_service", {"domain": "switch", "service": "turn_on",
                                              "entity_id": "switch.desk_lamp, switch.gate_relay"}, safe)
    assert S.call_lowers(HA, "call_service", {"domain": "switch", "service": "turn_on", "data": {"area_id": "x"}}, safe)
    assert S.call_lowers(HA, "call_service", {"domain": "lock", "service": "unlock", "entity_id": "lock.front"},
                         S.safe_entities({"AURORA_HA_SAFE_ENTITIES": "lock.front"}))
    assert S.safe_entities({"AURORA_HA_SAFE_ENTITIES": ""}) == frozenset() and S.safe_entities({}) == frozenset()


def test_an_automations_action_on_a_switch_or_a_button_waits_unless_tagged():
    assert S.action_lowers({"entity_id": "switch.gate_relay", "service": "turn_on"})
    assert S.action_lowers({"entity_id": "button.gate_open", "service": "press"})
    assert not S.action_lowers({"entity_id": "switch.desk_lamp", "service": "turn_on"}, frozenset({"switch.desk_lamp"}))
    assert not S.action_lowers({"entity_id": "light.a", "service": "scene", "scene_name": "x"})


def test_another_tool_with_a_domain_argument_is_not_judged_as_a_house_command():
    assert not S.call_lowers({}, "lookup", {"domain": "example.org", "service": "http"})
    assert S.call_lowers({}, "x", {"domain": "lock", "service": "unlock", "entity_id": "lock.front"})   # the guarded kinds


def test_the_setting_is_declared_empty():
    from aurora import sys_config
    spec = {s["key"]: s for s in sys_config.load_schema()["settings"]}["AURORA_HA_SAFE_ENTITIES"]
    assert spec["recommended"] == "" and spec["type"] == "str"


def test_aurora_s_automation_with_an_untagged_switch_stays_off_until_the_owner(cfg):
    from aurora import hom_auto as A
    plug = [{"entity_id": "switch.gate_relay", "service": "turn_on"}]
    held = A.save(cfg, {"name": "gate", "when": {"type": "time", "at": "07:00"}, "actions": plug})
    assert held["enabled"] is False and held["owner_ok"] is False
    cfg.values["AURORA_HA_SAFE_ENTITIES"] = "switch.gate_relay"
    tagged = A.save(cfg, {"name": "lamp", "when": {"type": "time", "at": "07:00"}, "actions": plug})
    assert tagged["enabled"] and tagged["owner_ok"]
