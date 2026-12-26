# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🪄 The home's automations (hom_auto): any device the 🏠 page allows, at a time, at sunrise or sunset with an offset,
on chosen days; once a day, a missed time still run within the window, never twice; one failed action not the end."""
from datetime import timedelta

import httpx
import pytest

from aurora import hom_auto as A
from aurora import hom_scenes, sns_clock

@pytest.fixture(autouse=True)
def plugs_tagged_safe(cfg):
    """C879: a switch in Aurora's automations waits for the owner unless he tagged it safe — these tests are about the
    clock and the scenes, so their invented plugs are tagged (test_c879 holds the untagged case)."""
    cfg.values["AURORA_HA_SAFE_ENTITIES"] = "switch.presa_esempio, switch.presa"


PLUGS = [{"entity_id": "switch.presa_esempio", "service": "turn_on"},
         {"entity_id": "light.lampada_giardino", "service": "turn_on", "data": {"brightness_pct": 140}}]


def test_only_what_the_home_page_allows_is_saved(cfg):
    a = A.save(cfg, {"name": "Luci del giardino", "when": {"type": "time", "at": "19:30", "days": [0, 1, 2, 3, 4]},
                     "actions": PLUGS + [{"scene": "Natale"}]})
    assert a["actions"][1]["data"] == {"brightness_pct": 100} and a["when"]["days"] == [0, 1, 2, 3, 4]
    assert A.save(cfg, {**a, "name": "Giardino"})["id"] == a["id"] and len(A.load(cfg)["automations"]) == 1
    for bad in ({"entity_id": "lock.porta", "service": "open"}, {"entity_id": "shell_command.x", "service": "run"}):
        with pytest.raises(A.AutoError):
            A.save(cfg, {"name": "x", "actions": [bad]})
    with pytest.raises(A.AutoError):
        A.save(cfg, {"name": "x", "when": {"type": "time", "at": "25:00"}, "actions": PLUGS})


def test_a_time_runs_once_a_missed_one_within_the_window_and_on_its_days_only(cfg, monkeypatch):
    sent = []
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: sent.append((path, body["entity_id"])))
    now = sns_clock.now(cfg).replace(hour=19, minute=40, second=0, microsecond=0)
    a = A.save(cfg, {"name": "Sera", "when": {"type": "time", "at": "19:30"}, "actions": PLUGS})
    assert [x["name"] for x in A.due(cfg, now)] == ["Sera"]                          # 10 min late: still run
    A.run(cfg, A.due(cfg, now)[0], now=now)
    assert sent == [("switch/turn_on", "switch.presa_esempio"), ("light/turn_on", "light.lampada_giardino")]
    assert A.due(cfg, now) == [] and A.load(cfg)["automations"][0]["last_ok"]          # never twice
    assert A.due(cfg, now.replace(hour=20, minute=0)) == []                           # 30 min late: no
    A.save(cfg, {**a, "when": {"type": "time", "at": "19:30", "days": [(now.weekday() + 1) % 7]}, "last": None})
    assert A.due(cfg, now) == []                                                       # not one of its days


def test_the_sun_with_its_offset_and_a_failed_action_is_not_the_end(cfg, monkeypatch):
    now = sns_clock.now(cfg).replace(hour=18, minute=5, second=0, microsecond=0)
    monkeypatch.setattr(A, "_sun", lambda c: {"sunrise": now.replace(hour=7, minute=44), "sunset": now.replace(hour=18, minute=28)})
    A.save(cfg, {"name": "Prima del tramonto", "when": {"type": "sunset", "offset_min": -30}, "actions": PLUGS})
    assert A.at_today(cfg, A.load(cfg)["automations"][0]) == now.replace(hour=17, minute=58)
    assert [x["name"] for x in A.due(cfg, now)] == ["Prima del tramonto"]

    def ha(c, path, body):
        if body["entity_id"].startswith("switch"):
            raise httpx.ConnectError("away")
    monkeypatch.setattr(hom_scenes, "_ha", ha)
    out = A.run(cfg, A.due(cfg, now)[0], now=now)
    assert out["done"] == ["light.lampada_giardino turn_on"] and "switch.presa_esempio" in out["failed"][0]
    assert "non riuscite" in A.load(cfg)["automations"][0]["last_text"]
    assert A.due(cfg, now + timedelta(minutes=1)) == []


def test_a_white_with_its_warmth_and_a_scene_started_then_stopped(cfg, monkeypatch):
    a = A.save(cfg, {"name": "Natale", "when": {"type": "sunset"}, "actions": [
        {"entity_id": "light.lampada", "service": "turn_on", "data": {"brightness_pct": 15, "color_temp_kelvin": 9000}},
        {"scene": "Natale"}, {"scene": "Natale", "stop": True}]})
    assert a["actions"][0]["data"] == {"brightness_pct": 15, "color_temp_kelvin": 6500}
    seen = []
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: seen.append(("ha", path, body)))
    monkeypatch.setattr(hom_scenes, "start", lambda c, name, user, log=None: seen.append(("start", name)))
    monkeypatch.setattr(hom_scenes, "stop_scene", lambda c, name, user: seen.append(("stop", name)))
    out = A.run(cfg, a)
    assert seen == [("ha", "light/turn_on", {"entity_id": "light.lampada", "brightness_pct": 15, "color_temp_kelvin": 6500}),
                    ("start", "Natale"), ("stop", "Natale")] and out["done"][2] == "Natale stop"


def test_a_scene_on_chosen_lights_grouped_and_a_light_off_stops_it(cfg, monkeypatch):
    a = A.save(cfg, {"name": "Natale", "when": {"type": "sunset"}, "actions": [
        {"entity_id": "light.lampada_grande", "service": "scene", "scene_name": "natale"},
        {"entity_id": "switch.presa", "service": "turn_on"},
        {"entity_id": "light.lampada_piccola", "service": "scene", "scene_name": "natale"},
        {"entity_id": "light.suprema", "service": "scene", "scene_name": "colorful"}]})
    seen = []
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: seen.append(("ha", path)))
    monkeypatch.setattr(hom_scenes, "start", lambda c, name, user, log=None, lights=None: seen.append(("start", name, lights)))
    monkeypatch.setattr(hom_scenes, "stop_on", lambda c, lights, user="": seen.append(("stop_on", lights)))
    A.run(cfg, a)
    assert seen == [("start", "natale", ["light.lampada_grande", "light.lampada_piccola"]), ("ha", "switch/turn_on"),
                    ("start", "colorful", ["light.suprema"])]                   # one start for the two balls
    seen.clear()
    off = A.save(cfg, {"name": "Notte", "actions": [{"entity_id": "light.lampada_grande", "service": "turn_off"}]})
    A.run(cfg, off)
    assert seen == [("stop_on", ["light.lampada_grande"]), ("ha", "light/turn_off")]


def test_a_normal_white_is_set_once_and_a_scene_runs_on_the_lights_given(cfg, monkeypatch):
    sent = []
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: sent.append(body))
    s = hom_scenes.save(cfg, "Luce normale", ["light.lampada_grande"], ["3000K"], brightness=15)
    assert s["colours"] == ["k3000"] and hom_scenes.step(s, 0)[0][1] == {"brightness_pct": 15, "color_temp_kelvin": 3000}
    import threading
    stop = threading.Event()
    hom_scenes._run(cfg, "", "luce normale", {**s, "every_s": 0.01, "lights": ["light.a", "light.b"]}, stop, 0, None)
    assert [b["entity_id"] for b in sent] == ["light.a", "light.b"]               # once, not every few seconds


def test_off_from_the_page_switches_off_the_light_a_white_scene_was_tried_on(cfg, monkeypatch):
    sent = []
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: sent.append((path, body)))
    hom_scenes.save(cfg, "Ordinaria", [], ["3125K"], brightness=15)
    import threading
    hom_scenes._run(cfg, "", "ordinaria", {**hom_scenes.find(cfg, "ordinaria")[1], "lights": ["light.s"]}, threading.Event(), 0, None)
    assert not hom_scenes.stop_scene(cfg, "ordinaria", "", True)              # a white: over at once, nothing running
    hom_scenes.stop_on(cfg, ["light.s"], "")
    hom_scenes._ha(cfg, "light/turn_off", {"entity_id": ["light.s"]})        # what the page's ⏹ does after it
    assert sent[-1] == ("light/turn_off", {"entity_id": ["light.s"]}) and sent[0][1]["color_temp_kelvin"] == 3125


def test_the_sun_unread_a_moment_does_not_stop_the_clock_s_automations(cfg, monkeypatch):
    def away(c):
        raise httpx.ConnectError("away")
    monkeypatch.setattr(A, "_sun", away)
    now = sns_clock.now(cfg).replace(hour=19, minute=31, second=0, microsecond=0)
    A.save(cfg, {"name": "Tramonto", "when": {"type": "sunset"}, "actions": PLUGS})
    A.save(cfg, {"name": "Sera", "when": {"type": "time", "at": "19:30"}, "actions": PLUGS})
    assert [x["name"] for x in A.due(cfg, now)] == ["Sera"]


def _retry_now(cfg):
    data = A.load(cfg)
    for x in data["automations"]:
        x["retry_at"] = 0
    A._save(cfg, data)


def test_home_assistant_away_its_failed_actions_tried_again_when_it_is_back(cfg, monkeypatch):
    # C373: Home Assistant down for hours one night, the 03:00 «off» was lost
    away, sent = [True], []

    def ha(c, path, body):
        if away[0]:
            raise httpx.ConnectError("refused")
        sent.append((path, body["entity_id"]))
    monkeypatch.setattr(hom_scenes, "_ha", ha)
    monkeypatch.setattr(hom_scenes, "stop_on", lambda c, lights, user="": [])
    off = A.save(cfg, {"name": "Notte", "actions": [{"entity_id": "light.lampada", "service": "turn_off"},
                                                    {"entity_id": "switch.presa", "service": "turn_off"}]})
    A.run(cfg, off)
    assert A.load(cfg)["automations"][0]["pending"] == [0, 1]
    assert A.tick(cfg) == [] and sent == []                                  # not every minute: every RETRY_EVERY_S
    _retry_now(cfg)
    assert A.tick(cfg) == [] and A.load(cfg)["automations"][0]["pending"] == [0, 1]   # still away: kept
    away[0] = False
    _retry_now(cfg)
    assert A.tick(cfg) == ["Notte"] and sent == [("light/turn_off", "light.lampada"), ("switch/turn_off", "switch.presa")]
    a = A.load(cfg)["automations"][0]
    assert "pending" not in a and a["last_ok"] and "riprovate" in a["last_text"]


def test_a_device_acted_on_since_is_not_given_the_old_action_and_too_late_is_given_up(cfg, monkeypatch):
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: (_ for _ in ()).throw(httpx.ConnectError("refused")))
    monkeypatch.setattr(hom_scenes, "stop_on", lambda c, lights, user="": [])
    on = A.save(cfg, {"name": "Sera", "actions": [{"entity_id": "light.lampada", "service": "turn_on"},
                                                  {"entity_id": "switch.presa", "service": "turn_on"}]})
    A.run(cfg, on)
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: None)
    A.run(cfg, A.save(cfg, {"name": "Notte", "actions": [{"entity_id": "light.lampada", "service": "turn_off"}]}))
    assert A.load(cfg)["automations"][0]["pending"] == [1]                  # the light was switched off since
    data = A.load(cfg)
    data["automations"][0]["pending_until"] = 0
    A._save(cfg, data)
    assert A.tick(cfg) == [] and "pending" not in A.load(cfg)["automations"][0]


def test_a_scene_with_no_light_is_not_started_on_nothing_and_comes_back_on_its_lights(cfg, monkeypatch):
    # C373: «applied to the Suprema», saved as the whole scene — it has no lights: «1 done», nothing lit
    hom_scenes.save(cfg, "Colorful", [], ["rosso", "verde"], brightness=80)
    with pytest.raises(hom_scenes.SceneError):
        hom_scenes.start(cfg, "Colorful")
    out = A.run(cfg, A.save(cfg, {"name": "Mattina", "actions": [{"scene": "colorful"}]}))
    assert out["done"] == [] and "no light" in out["failed"][0]
    started = []
    monkeypatch.setattr(hom_scenes.sys_context, "start", lambda *a, **k: started.append(a[4]["lights"]))
    data = hom_scenes.load(cfg)
    data["running"]["colorful"] = {"since": 0, "until": 0, "lights": ["light.suprema"]}
    hom_scenes._save(cfg, data)
    assert hom_scenes.resume(cfg) == ["colorful"] and started == [["light.suprema"]]


def test_what_lowers_the_house_s_security_waits_for_the_owner(cfg, monkeypatch):
    """C536: arming and locking need no confirmation; disarming and opening always the owner's own yes —
    an automation of Aurora's that opens stays off until he turns it on, and his own are not hers to change."""
    from aurora import hom_safety as S
    assert S.lowers("lock", "unlock") and S.lowers("alarm_control_panel", "alarm_disarm") and S.lowers("cover", "open_cover")
    assert not S.lowers("lock", "lock") and not S.lowers("alarm_control_panel", "alarm_arm_away") and not S.lowers("light", "turn_on")
    assert S.call_lowers({"owner_only": ["disarm"]}, "disarm", {})                       # an alarm plugin's disarm
    assert S.call_lowers({}, "call_service", {"domain": "alarm_control_panel", "service": "alarm_disarm", "entity_id": "x"})
    assert not S.call_lowers({}, "call_service", {"domain": "lock", "service": "lock", "entity_id": "lock.door"})
    sent = []
    monkeypatch.setattr(hom_scenes, "_ha", lambda c, path, body: sent.append(path))
    when = {"type": "time", "at": "03:00"}
    out = A.tool(cfg, {"action": "save", "name": "night", "when": when,
                       "actions": [{"entity_id": "lock.front", "service": "unlock"}]}, may_command=True)
    assert "only the owner turns it on" in out
    a = A.load(cfg)["automations"][0]
    assert a["enabled"] is False and a["owner_ok"] is False
    A.run(cfg, a)                                                                       # even run: the unlock skipped
    assert sent == []
    locked = A.save(cfg, {"name": "lock at night", "when": when, "actions": [{"entity_id": "lock.front", "service": "lock"}]})
    assert locked["enabled"] and locked["owner_ok"]                                     # raising it: no confirmation
    mine = A.save(cfg, {**a, "enabled": True}, owner=True)                              # the owner turns it on himself
    assert mine["enabled"] and mine["owner_ok"]
    A.run(cfg, mine)
    assert sent == ["lock/unlock"]
    assert "owner's" in A.tool(cfg, {"action": "save", "id": mine["id"], "name": "x", "when": when,
                                     "actions": [{"entity_id": "lock.front", "service": "unlock"}]}, may_command=True)
    assert "REFUSED" in A.tool(cfg, {"action": "delete", "id": mine["id"]}, may_command=True)


def test_c1080_an_unasked_agent_saves_automations_off_and_never_deletes(cfg):
    """C1080 (audit 26 Dec): saving an automation is a command scheduled for later; unasked, it was saved on."""
    out = A.tool(cfg, {"action": "save", "name": "Notte", "when": {"type": "time", "at": "03:00"}, "actions": PLUGS},
                 False)
    a = A.load(cfg)["automations"][0]
    assert out.startswith("SAVED") and "OFF" in out and a["enabled"] is False
    assert "REFUSED" in A.tool(cfg, {"action": "delete", "id": a["id"]}, False) and A.load(cfg)["automations"]
    asked = A.tool(cfg, {"action": "save", "name": "Sera", "when": {"type": "time", "at": "19:00"}, "actions": PLUGS}, True)
    assert asked.startswith("SAVED") and "OFF" not in asked
    assert A.tool(cfg, {"action": "delete", "id": a["id"]}, True).startswith("DELETED")
