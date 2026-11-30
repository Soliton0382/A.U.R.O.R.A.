# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The Autonomy panel (owner, 2026-10-05): how free Aurora is, area by area, in one place.

Each area has levels — 0 🔒 ask always, 1 🤝 propose and the owner decides, 2 🚀 by herself within limits — and a level
IS a set of existing settings: the level shown is read from them, a choice writes them. Nothing new to keep in sync.
Ready profiles (careful / balanced / free) choose every area at once. The ethics code's limits are never crossed by
a level: level A always; level B (an action outside the machine, a change of her code) only on an installation the
owner exempted — without it the 🚀 of social and security does nothing more than 🤝.

Who decides (owner): the machine's areas only the admin; a user's own areas (scope user: social) the user, if the
admin lets them choose (may_choose), else the admin for them. A new user starts careful.

What she did by herself is written to a ledger (log): the daily line of the panel. The statistics of her proposals
(approved, refused, done alone, undone by the owner) are counted per area; an area where she has proved good is
SUGGESTED for more freedom — never raised by herself.
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import Counter
from pathlib import Path

from . import sys_config

_lock = threading.Lock()
# area: (scope, {level: {setting: value}}) — the levels an area has are the keys
AREAS: dict[str, tuple[str, dict[int, dict[str, str]]]] = {
    "social": ("user", {0: {"AURORA_SOCIAL_AUTONOMY": "0"}, 2: {"AURORA_SOCIAL_AUTONOMY": "1"}}),
    # C559 (owner, 12 Nov): three areas where there was one. «forge» is her plugins only — at 0 nothing she builds is
    # installed by itself, not even a read-only one; «self_change» is her own code, with its own setting (it rode on
    # the forge's: «forge: by herself» also applied code changes); «external» is every other action that leaves the
    # machine, which had no place in the panel (AURORA_CONFIRM_EXTERNAL_ACTIONS, as it was set)
    "forge": ("machine", {0: {"AURORA_FORGE_MODE": "ask"}, 2: {"AURORA_FORGE_MODE": "auto"}}),
    "self_change": ("machine", {0: {"AURORA_SELF_CHANGE_MODE": "ask"}, 2: {"AURORA_SELF_CHANGE_MODE": "auto"}}),
    "external": ("user", {0: {"AURORA_CONFIRM_EXTERNAL_ACTIONS": "1"}, 2: {"AURORA_CONFIRM_EXTERNAL_ACTIONS": "0"}}),
    "repairs": ("machine", {0: {"AURORA_SELF_REPAIR": "0"}, 1: {"AURORA_SELF_REPAIR": "1"}}),
    "security": ("machine", {0: {"AURORA_SENTINEL_INVESTIGATE": "0", "AURORA_DEFENCE_MODE": "suggest"},
                             1: {"AURORA_SENTINEL_INVESTIGATE": "1", "AURORA_DEFENCE_MODE": "suggest"},
                             2: {"AURORA_SENTINEL_INVESTIGATE": "1", "AURORA_DEFENCE_MODE": "auto"}}),
    "updates": ("machine", {0: {"AURORA_UPDATE_MODE": "off"}, 1: {"AURORA_UPDATE_MODE": "notify"},
                            2: {"AURORA_UPDATE_MODE": "auto"}}),
    "knowledge": ("machine", {0: {"AURORA_ACQUIRE_AUTO": "0"}, 2: {"AURORA_ACQUIRE_AUTO": "1"}}),
    "inner": ("machine", {0: {"AURORA_REM_ENABLED": "0"}, 2: {"AURORA_REM_ENABLED": "1"}}),
    # owner, 2026-10-06: "widen what we can let her do"
    "study": ("machine", {0: {"AURORA_STUDY_PER_NIGHT": "0"}, 1: {"AURORA_STUDY_PER_NIGHT": "2"}, 2: {"AURORA_STUDY_PER_NIGHT": "5"}}),
    "shadow": ("machine", {0: {"AURORA_SHADOW": "0"}, 2: {"AURORA_SHADOW": "1"}}),
    "morning": ("machine", {0: {"AURORA_MORNING_HOUR": "0"}, 2: {"AURORA_MORNING_HOUR": "8"}}),
    "train": ("machine", {0: {"AURORA_SHADOW_TRAIN_PER_NIGHT": "0"}, 2: {"AURORA_SHADOW_TRAIN_PER_NIGHT": "150"}}),
    # owner, 2026-10-12: a new device of Home Assistant gets its agents (hom_devices)
    "devices": ("user", {0: {"AURORA_HA_DEVICE_AGENTS": "0"}, 1: {"AURORA_HA_DEVICE_AGENTS": "1"},
                         2: {"AURORA_HA_DEVICE_AGENTS": "2"}}),
    # owner, 2026-10-12: «se io le chiedo di farlo deve farlo automaticamente»: commands to the home's devices
    "home": ("user", {0: {"AURORA_HA_COMMANDS": "0"}, 1: {"AURORA_HA_COMMANDS": "1"}, 2: {"AURORA_HA_COMMANDS": "2"}}),
    # owner, 2026-10-12: «rivedi la sezione autonomia perché credo che manchino delle voci»: what she did by herself
    # with no place in the panel — the night's deductions, the synapses' growth, her second thoughts, the harvester
    "deduce": ("machine", {0: {"AURORA_DEDUCE_PER_NIGHT": "0"}, 2: {"AURORA_DEDUCE_PER_NIGHT": "6"}}),
    "synapses": ("machine", {0: {"AURORA_SYNAPSE_PER_NIGHT": "0"}, 2: {"AURORA_SYNAPSE_PER_NIGHT": "2000"}}),
    "review": ("machine", {0: {"AURORA_REVIEW_PER_DAY": "0"}, 1: {"AURORA_REVIEW_PER_DAY": "1"},
                           2: {"AURORA_REVIEW_PER_DAY": "3"}}),
    "harvest": ("machine", {0: {"AURORA_HARVEST_ENABLED": "0"}, 2: {"AURORA_HARVEST_ENABLED": "1"}}),
    # owner, 2026-10-13: «agenti che lo facciano senza interazioni da parte mia» — projects carried step by step (prj_plan)
    "projects": ("user", {0: {"AURORA_PROJECT_AUTONOMY": "0"}, 1: {"AURORA_PROJECT_AUTONOMY": "1"},
                          2: {"AURORA_PROJECT_AUTONOMY": "2"}}),
    # owner, 2026-10-15: «verificherei che lì ci sia davvero tutto»: the scanners blocked at Cloudflare (net_cfwaf) were
    # done by herself with no place in the panel, and counted nowhere
    "edge": ("machine", {0: {"AURORA_CLOUDFLARE_AUTOBLOCK": "0"}, 2: {"AURORA_CLOUDFLARE_AUTOBLOCK": "1"}}),
}
# the page's groups (owner, 2026-10-15: «nel medesimo stile» of the Models page): every area in exactly one
GROUPS = {"learn": ["knowledge", "study", "harvest", "train", "shadow"],
          "mind": ["inner", "deduce", "synapses", "review", "morning"],
          "code": ["forge", "self_change", "repairs", "updates"],
          "outside": ["external", "social", "security", "edge"],
          "home": ["devices", "home"],
          "projects": ["projects"]}
# what she always does by herself and that changes nothing: said on the page, no level to choose
ALWAYS = ["introspect", "react", "audit"]
# an area shown only while what it governs is there and working (owner, 2026-10-12: «deve mostrare solo ciò che è
# attivo e funzionante»): its plugin on; the others are Aurora's own and always there
NEEDS_PLUGIN = {"devices": "homeassistant", "home": "homeassistant", "edge": "cloudflare"}
PROFILES = {
    "careful": {"social": 0, "forge": 0, "self_change": 0, "external": 0, "repairs": 0, "security": 1, "updates": 1, "knowledge": 0, "inner": 2,
                "study": 1, "shadow": 2, "morning": 2, "train": 0, "devices": 1, "home": 1,
                "deduce": 2, "synapses": 2, "review": 1, "harvest": 2, "projects": 0, "edge": 0},
    "balanced": {"social": 0, "forge": 0, "self_change": 0, "external": 0, "repairs": 1, "security": 1, "updates": 1, "knowledge": 2, "inner": 2,
                 "study": 2, "shadow": 2, "morning": 2, "train": 2, "devices": 1, "home": 1,
                 "deduce": 2, "synapses": 2, "review": 2, "harvest": 2, "projects": 1, "edge": 0},
    # C559: no profile frees her own code or every external action: only the owner does, on that area («Su misura»)
    "free": {"social": 2, "forge": 2, "self_change": 0, "external": 0, "repairs": 1, "security": 2, "updates": 2, "knowledge": 2, "inner": 2,
             "study": 2, "shadow": 2, "morning": 2, "train": 2, "devices": 2, "home": 2,
             "deduce": 2, "synapses": 2, "review": 2, "harvest": 2, "projects": 2, "edge": 2},
}
# their 🚀 acts outside the machine or on her own code: level B decides (sys_approvals.needs_owner)
EXTERNAL = {"social", "security", "home", "edge", "external", "self_change"}
PROVED = {"days": 30, "decided": 10, "approved": 0.9}   # what "proved good" means; shown, never acted on alone


def _same(spec_type: str, a, b: str) -> bool:
    if spec_type == "bool":
        return bool(a) == (str(b).lower() in ("1", "true", "yes", "on"))
    return str(a) == str(b)


def levels(cfg: sys_config.Config) -> dict[str, int | None]:
    """Each area's level as its settings say now (None: a mix no level describes — changed by hand)."""
    types = {s["key"]: s["type"] for s in sys_config.load_schema()["settings"]}
    out = {}
    for area, (_, lv) in AREAS.items():
        out[area] = next((n for n, sets in sorted(lv.items())
                          if all(_same(types.get(k, "str"), cfg[k], v) for k, v in sets.items())), None)
    return out


def available(area: str, ready: set[str], social: bool) -> bool:
    """Whether the area is shown: a social plugin on for «social», its plugin on for one that needs it."""
    if area == "social":
        return social
    return NEEDS_PLUGIN.get(area) in ready if area in NEEDS_PLUGIN else True


def profile_of(lv: dict[str, int | None], shown: set[str] | None = None) -> str:
    """The profile the levels match, on the areas shown (an area hidden does not make it «custom»)."""
    return next((name for name, p in PROFILES.items()
                 if all(lv.get(a) == n for a, n in p.items() if shown is None or a in shown)), "custom")


def changes(choice: dict[str, int]) -> tuple[dict[str, str], dict[str, str]]:
    """({machine settings}, {user settings}) for the chosen levels; ValueError for a level an area does not have."""
    machine, user = {}, {}
    for area, n in choice.items():
        if area not in AREAS:
            raise ValueError(f"unknown area: {area}")
        scope, lv = AREAS[area]
        if int(n) not in lv:
            raise ValueError(f"{area}: levels {sorted(lv)}")
        (user if scope == "user" else machine).update(lv[int(n)])
    return machine, user


# ---- who may choose -------------------------------------------------------------------------------------------------
def _policy_file(cfg: sys_config.Config) -> Path:
    return (cfg.base or cfg).path("AURORA_STATUS_DIR") / "autonomy.json"


def policy(cfg: sys_config.Config) -> dict:
    f = _policy_file(cfg)
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"may_choose": {}}
    except ValueError:
        return {"may_choose": {}}


def set_may_choose(cfg: sys_config.Config, user: str, allowed: bool) -> dict:
    with _lock:
        p = policy(cfg)
        p.setdefault("may_choose", {})[user] = bool(allowed)
        f = _policy_file(cfg)
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(p, indent=1), encoding="utf-8")
        os.replace(tmp, f)
    return p


# ---- what she did by herself: the ledger and the daily line ---------------------------------------------------------
def _ledger(cfg: sys_config.Config) -> Path:
    return (cfg.base or cfg).path("AURORA_STATUS_DIR") / "autonomy_ledger.jsonl"


# the areas whose line is written from a user's words (the question searched, a post's text, an agent's purpose, a
# forge need): sealed with that user's key in the shared file (N64 phase 4); the machine's own (security, updates,
# devices, edge) stay plain
PRIVATE_AREAS = ("knowledge", "social", "other", "forge")


def _label(row: dict) -> str:
    return f"autonomy/{row['at']}/{row['area']}"


def log(cfg: sys_config.Config, area: str, text: str, user: str | None = None) -> None:
    """One thing Aurora did by herself (a post, a block, an update, a search, a plugin)."""
    row = {"at": round(time.time(), 1), "day": time.strftime("%Y-%m-%d"), "area": area, "text": text[:240],
           "user": user or cfg.user}
    if area in PRIVATE_AREAS:
        from . import sys_log
        row = sys_log.seal_fields(cfg, row, ("text",), _label(row), row["user"])
    _ledger(cfg).parent.mkdir(parents=True, exist_ok=True)
    with _lock, open(_ledger(cfg), "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def days(cfg: sys_config.Config, n: int = 14, user: str | None = None, viewer: str | None = None) -> list[dict]:
    """[{"day", "count", "areas": {area: count}, "items": [...]}] newest first: the daily line. `user`: only that
    user's lines (None: every line, the admin's page). `viewer` (default: the user of this work) reads the text of their
    own lines (default: `user`, else the user of this work); another user's sealed text is «(private: <user>)» (N64)."""
    from . import sys_context, sys_log
    admin = sys_log.admin_name(cfg)
    viewer = viewer or user or sys_context.user() or admin
    f = _ledger(cfg)
    since = time.time() - n * 86400
    by: dict[str, list] = {}
    for line in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r["at"] >= since and (user is None or r.get("user") in (user, None)):
            mine = (r.get("user") or admin) == viewer
            r = sys_log.open_fields(cfg, r, _label(r), r.get("user")) if mine else sys_log.hide_fields(r, r.get("user"))
            by.setdefault(r["day"], []).append(r)
    return [{"day": d, "count": len(rows), "areas": dict(Counter(r["area"] for r in rows)), "items": rows[-20:][::-1]}
            for d, rows in sorted(by.items(), reverse=True)]


# ---- statistics of her proposals, per area --------------------------------------------------------------------------
def area_of(item: dict, social_tools: set[str]) -> str:
    kind, title = item.get("kind", ""), item.get("title", "")
    if kind in ("forge_cloud", "plugin_install", "plugin_update"):
        return "forge"
    if kind == "code_change":
        return "self_change"                          # C559: what is decided there is a change to her code
    if title in social_tools or title.split(".")[0] in ("facebook", "instagram", "mastodon", "telegram"):
        return "social"
    return "other"


def _security(cfg: sys_config.Config, c: Counter, since: float) -> None:
    """Security's proposals are the incidents from an address outside the house (each offers its block): approved
    when the owner blocked it, refused when closed without a block, pending while open; alone: her automatic blocks.
    One per address (C174: before, the owner's blocks were never counted and a second click made a second row)."""
    from . import sec_defence
    from .sec_incidents import Incidents
    rows = sec_defence._load(cfg)
    manual = {b["ip"] for b in rows if not b.get("auto") and b["at"] >= since}
    for ip in {b["ip"] for b in rows if b.get("auto") and b["at"] >= since}:
        c["alone"] += 1
        if any(b["ip"] == ip and b.get("auto") and b.get("released_by") == "owner" for b in rows):
            c["undone"] += 1
    seen: dict[str, str] = {}
    for i in Incidents(cfg).list(None, True):
        if i.get("internal") or float(i.get("received_ts") or 0) < since or i.get("defence") in ("blocked", "already blocked"):
            continue
        st = "approved" if i["source"] in manual else "pending" if i.get("status") == "open" else "refused"
        if seen.get(i["source"]) != "approved":       # an address blocked once counts once, as approved
            seen[i["source"]] = st
    for st in seen.values():
        c["proposed"] += 1
        c[st] += 1


def statistics(cfg: sys_config.Config, approvals: list[dict], social_tools: set[str]) -> dict[str, dict]:
    """Per area over PROVED["days"]: proposed, approved, refused, done alone, and whether she proved good."""
    since = time.time() - PROVED["days"] * 86400
    out: dict[str, Counter] = {a: Counter() for a in AREAS}
    for it in approvals:
        try:
            t = time.mktime(time.strptime(str(it.get("created", ""))[:19], "%Y-%m-%dT%H:%M:%S"))
        except ValueError:
            continue
        if t < since:
            continue
        a = area_of(it, social_tools)
        if a not in out:
            continue
        st = it.get("status")
        if st == "reserved":                          # C573: a post's place held while it goes out, not a proposal
            continue
        out[a]["proposed"] += 1
        out[a]["approved" if st in ("approved", "executed") else "refused" if st == "rejected"
               else "alone" if st == "auto" else "failed" if st == "failed" else "pending"] += 1
    _security(cfg, out["security"], since)
    f = _ledger(cfg)                                  # what she did by herself (searches, plugins, …): the ledger (C174)
    for line in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        # social: her own posts are the approvals' "auto" rows; security: the blocks themselves (above); the
        # Cloudflare blocks were written as «security» before their area (15 Oct) and counted nowhere
        area = "edge" if r.get("area") == "security" and "at Cloudflare" in r.get("text", "") else r.get("area")
        if r.get("at", 0) >= since and area in out and area not in ("social", "security"):
            out[area]["alone"] += 1
    res = {}
    for a, c in out.items():
        decided = c["approved"] + c["refused"]
        rate = c["approved"] / decided if decided else None
        res[a] = {**{k: c[k] for k in ("proposed", "approved", "refused", "alone", "failed", "pending", "undone")},
                  "rate": round(rate, 2) if rate is not None else None,
                  "proved": bool(decided >= PROVED["decided"] and rate >= PROVED["approved"] and not c["undone"])}
    return res
