# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🪄 Aurora's own automations on every device of the home (owner, 2026-10-20: «su smartlife ho gli automatismi… creando
una sezione apposita di scene/automatismi che prenda in considerazione di gestire tutti i device in generale,
telecamere, luci, prese»).

A vendor app's automations never reach Home Assistant (measured on the owner's: the Tuya integration is there, with no
scene, script or automation entity — Smart Life gives Home Assistant only its «tap-to-run» scenes, and there were
none), so they are kept here, per user:
    {"id", "name", "enabled", "when": {"type": "manual" | "time" | "sunrise" | "sunset", "at": "HH:MM",
     "offset_min": ±minutes from the sun, "days": [0-6, Monday 0]}, "actions": [...]}
an action is {"entity_id", "service"} on a device (a light, a plug, a camera's switch, a button: the services the 🏠
page allows, hom_devices.ALLOWED), optionally {"data"} (a light's brightness_pct 1-100 and color_temp_kelvin
2000-6500: a vendor app's «white» with its warmth), or {"scene": name} (one of hom_scenes' light scenes, started;
with "stop": true, stopped — a bulb's own «scene» mode, which Home Assistant cannot set, becomes one of Aurora's). The routines' tick (every minute) runs an automation once a day at its time —
up to WINDOW_S late (an API restart, a tick deferred), never twice; «manual» ones only by ▶. The actions that
failed because Home Assistant was away are tried again every RETRY_EVERY_S, for up to RETRY_S (C373: it was down for
hours one night and the 03:00 «off» was lost) — unless another automation has acted on that device since.
The sun's times come from Home Assistant's own sun.sun (the home's coordinates stay there).
"""
from __future__ import annotations

import re
import secrets
from datetime import datetime, timedelta

import httpx

from . import hom_devices, hom_scenes, sns_clock, sys_routines
from .sys_lang import say   # each sentence in the reader's language (C955)

FILE = "home_automations.json"
WINDOW_S = 15 * 60                                  # a time missed by this much still runs, later never
RETRY_S, RETRY_EVERY_S = 6 * 3600, 5 * 60           # Home Assistant away: its failed actions tried again
TYPES = ("manual", "time", "sunrise", "sunset")
ENTITY = re.compile(r"[a-z_]{2,20}\.[a-z0-9_]{1,120}")
MAX_ACTIONS = 30


class AutoError(ValueError):
    pass


def load(cfg) -> dict:
    return sys_routines._load(cfg, FILE, {"automations": []})


def _save(cfg, data: dict) -> None:
    sys_routines._save(cfg, FILE, data)


def _when(w: dict) -> dict:
    t = str((w or {}).get("type", "manual"))
    if t not in TYPES:
        raise AutoError(f"when: one of {', '.join(TYPES)}")
    out = {"type": t, "days": sorted({int(d) for d in (w.get("days") or range(7)) if 0 <= int(d) <= 6}) or list(range(7))}
    if t == "time":
        at = str(w.get("at", ""))
        if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", at):
            raise AutoError("at: HH:MM")
        out["at"] = at
    elif t in ("sunrise", "sunset"):
        out["offset_min"] = max(-240, min(240, int(w.get("offset_min") or 0)))
    return out


def _action(a: dict) -> dict:
    if a.get("scene"):
        return {"scene": str(a["scene"])[:80], **({"stop": True} if a.get("stop") else {})}
    eid, service = str(a.get("entity_id", "")), str(a.get("service", ""))
    domain = eid.split(".", 1)[0]
    if domain == "light" and service == "scene" and ENTITY.fullmatch(eid) and a.get("scene_name"):
        return {"entity_id": eid, "service": "scene", "scene_name": str(a["scene_name"])[:80]}   # a scene on this light
    if not ENTITY.fullmatch(eid) or service not in hom_devices.ALLOWED.get(domain, ()):
        raise AutoError(f"action not allowed: {domain}.{service}")
    out = {"entity_id": eid, "service": service}
    data = a.get("data") or {}
    if domain == "light" and service == "turn_on":
        light = {}
        if data.get("brightness_pct") is not None:
            light["brightness_pct"] = max(1, min(100, int(data["brightness_pct"])))
        if data.get("color_temp_kelvin") is not None:
            light["color_temp_kelvin"] = max(2000, min(6500, int(data["color_temp_kelvin"])))
        if light:
            out["data"] = light
    if domain == "number" and data.get("value") is not None:
        out["data"] = {"value": float(data["value"])}
    return out


def save(cfg, spec: dict, owner: bool = False) -> dict:
    """A new automation, or the one with spec["id"] changed. `owner`: the person's own click in 🏠 Casa (api/home);
    without it (the agent) an automation that lowers the house's security is kept off until the owner turns it on, and
    one the owner made is not Aurora's to change (C536)."""
    name = str(spec.get("name", "")).strip()[:80]
    if not name:
        raise AutoError("name: required")
    actions = [_action(a) for a in (spec.get("actions") or [])][:MAX_ACTIONS]
    if not actions:
        raise AutoError("actions: at least one")
    data = load(cfg)
    old = next((x for x in data["automations"] if x["id"] == spec.get("id")), None)
    if old and old.get("by_owner") and not owner:
        raise AutoError("this automation is the owner's: only he changes it, in 🏠 Casa")
    from . import hom_safety
    risky = any(hom_safety.action_lowers(x, hom_safety.safe_entities(cfg)) for x in actions)   # C879
    agreed = owner or bool(old and old.get("owner_ok") and old["actions"] == actions)
    a = {"id": old["id"] if old else secrets.token_hex(5), "name": name,
         "enabled": bool(spec.get("enabled", True)) and (agreed or not risky),
         "when": _when(spec.get("when") or {}), "actions": actions, "owner_ok": agreed or not risky,
         "by_owner": bool(owner or (old or {}).get("by_owner")),
         "last": (old or {}).get("last"), "last_ok": (old or {}).get("last_ok"), "last_text": (old or {}).get("last_text", "")}
    data["automations"] = [a if x is old else x for x in data["automations"]] if old else data["automations"] + [a]
    _save(cfg, data)
    return a


def delete(cfg, aid: str) -> bool:
    data = load(cfg)
    n = len(data["automations"])
    data["automations"] = [x for x in data["automations"] if x["id"] != aid]
    _save(cfg, data)
    return len(data["automations"]) < n


_SUN: dict = {}                       # (url, day) -> today's times, or (url, "failed") -> when it last failed
SUN_TIMEOUT_S, SUN_FAILED_S = 5, 300


def _sun(cfg) -> dict:
    """{"sunrise", "sunset"}: today's, from Home Assistant's sun.sun (its next ones, a day back when already past).
    12 Nov: asked at every routines' tick for every user with a sunrise or sunset automation, 15 s each when Home
    Assistant was slow — the tick passed aurora-rem's 30 s (automations 38.2 s of 43.8). Now once a day per Home
    Assistant, a failure remembered for SUN_FAILED_S (the clock's automations still go meanwhile)."""
    import time as _time
    url, token = str(cfg["AURORA_HA_URL"]).rstrip("/"), str(cfg["AURORA_HA_TOKEN"])
    today = sns_clock.now(cfg)
    if (hit := _SUN.get((url, today.date()))) is not None:
        return hit
    if _time.time() - _SUN.get((url, "failed"), 0) < SUN_FAILED_S:
        raise httpx.HTTPError("Home Assistant's sun: failed a moment ago")
    try:
        r = httpx.get(f"{url}/api/states/sun.sun", headers={"Authorization": f"Bearer {token}"}, timeout=SUN_TIMEOUT_S)
        r.raise_for_status()
    except httpx.HTTPError:
        _SUN[(url, "failed")] = _time.time()
        raise
    attrs, out = r.json().get("attributes", {}), {}
    for k, attr in (("sunrise", "next_rising"), ("sunset", "next_setting")):
        nxt = datetime.fromisoformat(attrs[attr]).astimezone(today.tzinfo)
        out[k] = nxt if nxt.date() == today.date() else nxt - timedelta(days=(nxt.date() - today.date()).days)
    _SUN[(url, today.date())] = out
    return out


def at_today(cfg, a: dict, sun: dict | None = None) -> datetime | None:
    """When the automation runs today, or None (manual, or not one of its days)."""
    w, today = a["when"], sns_clock.now(cfg)
    if w["type"] == "manual" or today.weekday() not in w.get("days", range(7)):
        return None
    if w["type"] == "time":
        h, m = map(int, w["at"].split(":"))
        return today.replace(hour=h, minute=m, second=0, microsecond=0)
    sun = sun or _sun(cfg)
    return sun[w["type"]] + timedelta(minutes=w.get("offset_min", 0))


def _away(e: Exception) -> bool:
    """Home Assistant not there, or failing on its side: worth trying again later."""
    return isinstance(e, (httpx.TransportError, OSError)) or (
        isinstance(e, httpx.HTTPStatusError) and e.response.status_code >= 500)


def run(cfg, a: dict, user: str = "", log=None, now: datetime | None = None, only: list | None = None) -> dict:
    """Every action in order (or the `only` ones, a retry); one that fails does not stop the others. The result kept
    with the automation, and those that failed with Home Assistant away kept to be tried again. The lights given one
    scene start it together, at the first of them; a light switched off stops a scene it was in."""
    done, failed, grouped, again = [], [], {}, []
    acts = [(i, act) for i, act in enumerate(a["actions"]) if only is None or i in only]
    for _, act in acts:
        if act.get("service") == "scene":
            grouped.setdefault(act["scene_name"], []).append(act["entity_id"])
    from . import hom_safety
    for i, act in acts:
        if hom_safety.action_lowers(act, hom_safety.safe_entities(cfg)) and not a.get("owner_ok"):   # C536, C879
            failed.append(f"{act.get('entity_id')}: {act.get('service')} waits for the owner (🏠 Casa)")
            continue
        try:
            if act.get("service") == "scene":
                lights = grouped.pop(act["scene_name"], None)
                if lights:                              # the first light of this scene: all of them at once
                    hom_scenes.start(cfg, act["scene_name"], user, log=log, lights=lights)
                    done.append(f"{act['scene_name']} on {', '.join(lights)}")
                continue
            if act.get("service") == "turn_off" and act.get("entity_id", "").startswith("light."):
                hom_scenes.stop_on(cfg, [act["entity_id"]], user)
            if act.get("scene") and act.get("stop"):
                hom_scenes.stop_scene(cfg, act["scene"], user)
            elif act.get("scene"):
                hom_scenes.start(cfg, act["scene"], user, log=log)
            else:
                domain = act["entity_id"].split(".", 1)[0]
                hom_scenes._ha(cfg, f"{domain}/{act['service']}", {"entity_id": act["entity_id"], **(act.get("data") or {})})
            done.append(f"{act['scene']}{' stop' if act.get('stop') else ''}" if act.get("scene") else f"{act['entity_id']} {act['service']}")
        except hom_scenes.SceneError as e:
            failed.append(f"{act.get('scene') or act['entity_id']}: {e}")
        except (httpx.HTTPError, OSError) as e:
            failed.append(f"{act.get('scene') or act['entity_id']}: {type(e).__name__}")
            if _away(e):
                again += [j for j, x in acts if x is act or (act.get("service") == "scene"
                                                             and x.get("scene_name") == act["scene_name"])]
    t = (now or sns_clock.now(cfg)).timestamp()
    mine = {x.get("entity_id") for _, x in acts}
    data = load(cfg)
    for x in data["automations"]:
        if x["id"] == a["id"]:
            text = say(f"{len(done)} azioni fatte", f"{len(done)} actions done") + (
                say(f"; non riuscite: {', '.join(failed)}", f"; failed: {', '.join(failed)}") if failed else "")
            if only is not None:                     # C955: in the reader's language, as the run's other words
                text += say(" (riprovate: Home Assistant non rispondeva)", " (retried: Home Assistant did not answer)")
            x.update(last=t if only is None else x.get("last"), last_ok=not failed, last_text=text)
            if again:
                x.update(pending=sorted(set(again)), retry_at=t + RETRY_EVERY_S,
                         pending_until=x.get("pending_until") if only is not None else t + RETRY_S)
            else:
                for k in ("pending", "retry_at", "pending_until"):
                    x.pop(k, None)
        elif x.get("pending") and only is None:          # a device acted on since: its old action not tried again
            x["pending"] = [j for j in x["pending"] if j < len(x["actions"]) and x["actions"][j].get("entity_id") not in mine]
    _save(cfg, data)
    if log and (only is None or done):
        log.info("automation %s ran: %d done, %d failed%s", a["name"], len(done), len(failed),
                 " (a retry)" if only is not None else "")
    return {"done": done, "failed": failed}


def due(cfg, now: datetime | None = None) -> list[dict]:
    """The automations whose time today has come (within WINDOW_S) and that have not run since it."""
    now = now or sns_clock.now(cfg)
    autos = [a for a in load(cfg)["automations"] if a.get("enabled") and a["when"]["type"] != "manual"]
    sun = None
    if any(a["when"]["type"] in ("sunrise", "sunset") for a in autos):
        try:
            sun = _sun(cfg)
        except (httpx.HTTPError, KeyError, ValueError):     # Home Assistant away a moment: the sun's wait, the clock's go
            autos = [a for a in autos if a["when"]["type"] == "time"]
    out = []
    for a in autos:
        at = at_today(cfg, a, sun)
        if at and 0 <= (now - at).total_seconds() <= WINDOW_S and (a.get("last") or 0) < at.timestamp():
            out.append(a)
    return out


TICK_SLOW_S = 2                       # a tick of the automations logged, part by part, when it takes longer


def tick(cfg, user: str = "", log=None, spent: dict | None = None, prefix: str = "") -> list[str]:
    """The routines' tick: what is due, run. 13 Nov: 50-160 s a tick in a night with nothing run, untimed inside —
    each part now timed and said when the tick is slow; `spent` (C600) gets them too, added up, names with `prefix`."""
    import time as _time
    out = spent
    spent, t0 = {}, _time.monotonic()

    def mark(name, s):
        spent[name] = spent.get(name, 0.0) + _time.monotonic() - s
    ran = []
    s = _time.monotonic()
    now_due = due(cfg)
    mark("due", s)
    for a in now_due:
        s = _time.monotonic()
        run(cfg, a, user, log)
        mark("run", s)
        ran.append(a["name"])
    t = sns_clock.now(cfg).timestamp()
    s = _time.monotonic()
    autos = load(cfg)["automations"]
    mark("load", s)
    try:
        _retries(cfg, autos, ran, t, user, log, mark)
    finally:
        total = _time.monotonic() - t0
        if log and total >= TICK_SLOW_S:
            log.warning("home automations tick took %.1f s (%s): %s", total, user or "-",
                        ", ".join(f"{k} {v:.1f} s" for k, v in sorted(spent.items(), key=lambda x: -x[1])))
        if out is not None:
            for k, v in spent.items():
                out[prefix + k] = out.get(prefix + k, 0.0) + v
    return ran


def _retries(cfg, autos: list, ran: list, t: float, user: str, log, mark) -> None:
    """Those whose actions failed with Home Assistant away: tried again on time, or given up."""
    import time as _time
    for a in autos:
        if a.get("pending") and a["name"] not in ran:
            s = _time.monotonic()
            if not a.get("enabled") or t >= a.get("pending_until", 0):
                data = load(cfg)                         # too late, or paused: given up
                for x in data["automations"]:
                    if x["id"] == a["id"]:
                        for k in ("pending", "retry_at", "pending_until"):
                            x.pop(k, None)
                _save(cfg, data)
            elif t >= a.get("retry_at", 0) and run(cfg, a, user, log, only=a["pending"])["done"]:
                ran.append(a["name"])
            mark("retry", s)


# the agent's tool (agt_loop): shown only while the homeassistant plugin is on — the way a vendor app's automations
# come in: the owner describes them, or sends the app's screenshots, and Aurora writes them here
TOOL = {"name": "home_automation", "description": "Aurora's own automations on the home's Home Assistant devices "
        "(lights, plugs, a camera's switches, buttons; a vendor app's automations, e.g. Smart Life's, cannot be read: "
        "the owner describes them or sends screenshots, and you write them here). action=list: the saved ones. "
        "action=save: name, when {type: time (at HH:MM) | sunset | sunrise (offset_min, minutes before < 0 or after > 0) "
        "| manual, days [0-6, Monday 0; all when omitted]}, actions [{entity_id (from homeassistant devices), service "
        "turn_on | turn_off | toggle | press, data {brightness_pct, color_temp_kelvin} for a light; or service scene "
        "with scene_name: that home_scene on this light only} or {scene: a "
        "home_scene's name, stop: true to stop it — started so only when it has its own lights}]; a bulb's own «scene» mode cannot be set: use a home_scene; "
        "id to change one. action=run: id, now. action=delete: id.",
        "input_schema": {"type": "object", "properties": {
            "action": {"enum": ["list", "save", "run", "delete"]}, "id": {"type": "string"}, "name": {"type": "string"},
            "when": {"type": "object"}, "actions": {"type": "array", "items": {"type": "object"}},
            "enabled": {"type": "boolean"}}, "required": ["action"]}}


def tool(cfg, args: dict, may_command: bool, log=None) -> str:
    """The agent's call. Saving is Aurora's own note; running acts on the devices: `may_command` is the owner's
    AURORA_HA_COMMANDS for this run, as for the scenes."""
    from . import sys_context
    action = str(args.get("action", ""))
    try:
        if action == "list":
            return "\n".join(f"{a['id']} «{a['name']}» {'on' if a['enabled'] else 'off'}: {a['when']}; "
                             f"{len(a['actions'])} actions {a['actions']}" for a in load(cfg)["automations"]) \
                or "No automation saved yet."
        if action == "save":
            spec = {k: args[k] for k in ("id", "name", "when", "actions", "enabled") if k in args}
            if not may_command:                         # C1080: scheduling is commanding, later — kept off unasked
                spec["enabled"] = False
            a = save(cfg, spec)
            if not may_command:
                return (f"SAVED automation «{a['name']}» ({a['id']}) but OFF: the owner did not ask for commands to the "
                        "home's devices in this conversation, so only he turns it on, in 🏠 Casa → Automazioni. Tell him.")
            if not a["owner_ok"]:
                return (f"SAVED automation «{a['name']}» ({a['id']}) but OFF: it opens or disarms something, so only "
                        "the owner turns it on, in 🏠 Casa → Automazioni. Tell him.")
            return f"SAVED automation «{a['name']}» ({a['id']}): {a['when']}, {len(a['actions'])} actions."
        found = next((a for a in load(cfg)["automations"] if a["id"] == str(args.get("id", ""))), None)
        if found is None:
            return "ERROR: unknown id (action=list gives them)"
        if action == "delete":
            if not may_command:                         # C1080: an automation he relies on, never removed unasked
                return ("REFUSED: deleting an automation needs the owner's request in this conversation (or 🏠 Casa → "
                        "Automazioni). Say which one and why.")
            if found.get("by_owner"):
                return "REFUSED: this automation is the owner's: only he deletes it, in 🏠 Casa."
            delete(cfg, found["id"])
            return f"DELETED «{found['name']}»."
        if action == "run" and not may_command:
            return ("REFUSED: a command to the home's devices that the owner did not ask for (AURORA_HA_COMMANDS: "
                    "🎚️ Autonomia → Comandi di casa). Say what you would do.")
        if action == "run":
            r = run(cfg, found, sys_context.user() or "", log)
            return f"RAN «{found['name']}»: done {r['done']}" + (f"; failed {r['failed']}" if r["failed"] else "")
    except AutoError as e:
        return f"ERROR: {e}"
    return "ERROR: action is list, save, run or delete"
