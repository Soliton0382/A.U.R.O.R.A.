# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Which way a command to the house goes (9 Nov, C536).

An action that RAISES the house's security (arming the alarm, locking, closing the covers) follows the owner's usual
rule for commands (AURORA_HA_COMMANDS); one that LOWERS it (disarming, unlocking, opening a door, a gate or the covers)
always waits for the owner's own yes — in a chat too, whatever words the run read — and an automation that holds one
runs only once the owner turned it on himself (hom_auto). A plugin's owner-only tools (an alarm's disarm) lower it.

C879 (N176 M5): a deny-list let through what opens things outside the three kinds above (a valve, a gate's relay on a
switch, a button, a script, a scene, an automation). Now an allow-list: a service on a kind of device in SAFE_DOMAINS
goes by the usual rule, one on any other kind waits for the owner — unless the owner tagged that entity safe
(AURORA_HA_SAFE_ENTITIES, empty by default). Locks, alarms and covers keep their own rules, never tagged.
"""
from __future__ import annotations

LOWERS = {"lock": {"unlock", "open"},
          "alarm_control_panel": {"alarm_disarm"},
          "cover": {"open_cover", "toggle", "set_cover_position", "open_cover_tilt", "set_cover_tilt_position",
                    "toggle_cover_tilt"}}
RAISES = {"lock": {"lock"},
          "alarm_control_panel": {"alarm_arm_away", "alarm_arm_home", "alarm_arm_night", "alarm_arm_vacation",
                                  "alarm_arm_custom_bypass"},
          "cover": {"close_cover", "close_cover_tilt", "stop_cover"}}


# C590: the services every entity answers (homeassistant.toggle on cover.garage opens it; so does the generic
# turn_on): on an entity of these kinds they lower it too — a lock and an alarm with any of them (what each one maps
# to is not ours to guess)
GENERIC = {"turn_on", "turn_off", "toggle"}
GENERIC_LOWERS = {"cover": {"turn_on", "toggle"}, "lock": GENERIC, "alarm_control_panel": GENERIC}
WIDE = ("area_id", "device_id", "label_id", "floor_id")     # targets that are not entities: what they reach is unknown
GUARDED = set(LOWERS)                                       # their own lists above, whatever the owner tags
# C879: the kinds whose every service only changes comfort or says something — none opens, unlocks or runs a sequence
SAFE_DOMAINS = {"light", "climate", "media_player", "fan", "humidifier", "water_heater", "vacuum", "notify", "tts",
                "persistent_notification", "weather", "calendar", "todo", "shopping_list", "conversation"}
CONTAINERS = {"homeassistant", "group"}                     # a service of every kind: judged by the entities it names


def safe_entities(cfg) -> frozenset[str]:
    """The entities the owner tagged safe (AURORA_HA_SAFE_ENTITIES: entity ids, commas); never a lock, an alarm or a
    cover."""
    try:
        raw = str(cfg["AURORA_HA_SAFE_ENTITIES"] or "")
    except (KeyError, TypeError):
        return frozenset()
    return frozenset(e for e in (x.strip().lower() for x in raw.split(","))
                     if "." in e and e.split(".", 1)[0] not in GUARDED | CONTAINERS)


def lowers(domain: str, service: str, entity: str = "", safe: frozenset[str] = frozenset(), strict: bool = True) -> bool:
    """strict: the allow-list (a command to the house); False: the three guarded kinds only (any other tool's call)."""
    domain, service = str(domain), str(service).rsplit(".", 1)[-1]
    if domain in GUARDED:
        return service in LOWERS.get(domain, set()) or service in GENERIC_LOWERS.get(domain, set())
    if not strict or not domain or domain in SAFE_DOMAINS or domain in CONTAINERS:
        return False
    return str(entity).lower() not in safe                    # C879: any other kind waits, unless tagged safe


def action_lowers(act: dict, safe: frozenset[str] = frozenset()) -> bool:
    """An automation's action ({entity_id, service}) that lowers the house's security."""
    entity = str(act.get("entity_id", ""))
    if "." not in entity:
        return False
    service = str(act.get("service", ""))
    domain = entity.split(".", 1)[0]
    if "." in service and service.split(".", 1)[0] == "homeassistant" and service.rsplit(".", 1)[-1] not in GENERIC:
        return True                                           # homeassistant.restart, stop, reload…: the owner's
    return lowers(domain, service, entity, safe)


def _targets(args: dict) -> tuple[list[str], bool]:
    """Every entity a call names — entity_id as text (one, or several with commas) or a list, at the top, in `data`
    and in a `target` — and whether it also aims at something that is not an entity (an area, a device, «all»)."""
    found, wide = [], False
    for box in (args, args.get("data"), args.get("target"), (args.get("data") or {}).get("target")
                if isinstance(args.get("data"), dict) else None):
        if not isinstance(box, dict):
            continue
        wide = wide or any(box.get(k) for k in WIDE)
        e = box.get("entity_id")
        for one in (e if isinstance(e, (list, tuple)) else [e]):
            found += [x.strip().lower() for x in str(one or "").split(",") if x.strip()]
    return found, wide or any(e == "all" or e.startswith("group.") for e in found)


def call_lowers(manifest: dict, tool: str, args: dict, safe: frozenset[str] = frozenset()) -> bool:
    """A plugin's call that lowers it: an owner-only tool, or a service of the kinds above (call_service's domain and
    service, or an entity's domain with a service); `safe`: the entities the owner tagged (safe_entities). The
    allow-list (C879) for the tools a plugin lists as `home_commands`; for any other tool the three guarded kinds."""
    if tool in (manifest.get("owner_only") or []):
        return True
    service = str(args.get("service", "")).strip().lower()
    if not service:
        return False
    domain = str(args.get("domain", "")).strip().lower()
    if "." in service and not domain:                 # «cover.open_cover» written whole
        domain = service.split(".", 1)[0]
    service = service.rsplit(".", 1)[-1]
    entities, wide = _targets(args)
    strict = tool in (manifest.get("home_commands") or [])
    # C590: each entity's own domain, not only the one the call was given («homeassistant», toggle, cover.garage)
    if any(lowers(e.split(".", 1)[0], service, e, safe, strict) for e in entities if "." in e):
        return True
    if domain in GUARDED and lowers(domain, service):
        return True
    if strict and domain and domain not in CONTAINERS | GUARDED | SAFE_DOMAINS and \
            (wide or not entities or any(lowers(domain, service, e, safe) for e in entities)):
        return True                                   # C879: the call's own kind (switch.turn_on of an area, a valve)
    if strict and domain in CONTAINERS and service not in GENERIC:
        return True                                   # C879: homeassistant.restart, stop, reload…: the owner's
    # a generic service on what cannot be told from here (an area, a group, no entity at all): it may open a door
    return domain in CONTAINERS and service in GENERIC and (wide or not entities)
