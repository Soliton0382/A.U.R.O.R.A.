# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Each user's filament spools (N180 phase A; the owner's request of 4 Dec): what a user has to print with.

A spool: the material, the vendor's filament profile name (as the slicer's profiles call it), the colour's name and
hex when known, the diameter, the grams it had and has left, whether it carries an RFID tag, the slot of the
multi-material unit it is loaded in (1–4, with the printer it is in) and notes. Kept like the printers: in the
user's state folder, sealed with the user's key (prt_store's way); never another user's. The admin's list shows only
how many each user has.

Hook for phase B (the print's assignment UI): `resolve(cfg, user, assignment)` takes {"<part or layer range>":
spool_id} and gives back the user's own spools for each, refusing an id that is not theirs — the print's approval
card will show them and the driver's slot_map will come from their slots.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
from pathlib import Path

from . import sys_config, sys_seal, sys_users_layout as L

FILE = "spools.json"
MOST = 200
DIAMETERS = (1.75, 2.85)
TEXT = re.compile(r"[^\x00-\x1f<>]{0,120}")
HEX = re.compile(r"#?[0-9A-Fa-f]{6}")
_lock = threading.Lock()


class Invalid(ValueError):
    """What the user sent cannot be saved."""


def _base(cfg: sys_config.Config) -> sys_config.Config:
    return cfg.base or cfg


def _file(cfg: sys_config.Config, user: str | None) -> Path:
    return L.place(_base(cfg), "state", user) / FILE


def _load(cfg, user) -> list[dict]:
    f = _file(cfg, user)
    if not f.exists():
        return []
    d = json.loads(sys_seal.read_any(_base(cfg), f, user, "state"))
    return [s for s in (d.get("spools") or []) if isinstance(s, dict) and s.get("id")] if isinstance(d, dict) else []


def _save(cfg, user, items: list[dict]) -> None:
    sys_seal.write(_base(cfg), _file(cfg, user), json.dumps({"spools": items}, ensure_ascii=False).encode("utf-8"),
                   user, "state")


def mine(cfg: sys_config.Config, user: str | None) -> list[dict]:
    with _lock:
        return _load(cfg, user)


def _text(body: dict, key: str, need: bool = False) -> str:
    v = str(body.get(key) or "").strip()
    if not TEXT.fullmatch(v) or (need and not v):
        raise Invalid(f"{key}: {'required, ' if need else ''}at most 120 characters")
    return v


def _grams(v, key: str) -> float:
    try:
        g = float(v)
    except (TypeError, ValueError):
        raise Invalid(f"{key}: grams, a number") from None
    if not 0 <= g <= 20000:
        raise Invalid(f"{key}: 0 to 20000 g")
    return round(g, 1)


def _checked(body: dict, old: dict) -> dict:
    b = {**old, **body}
    out = {"id": old.get("id"), "material": _text(b, "material", True), "profile": _text(b, "profile"),
           "colour": _text(b, "colour"), "notes": _text(b, "notes")[:120]}
    hexv = str(b.get("hex") or "").strip()
    if hexv and not HEX.fullmatch(hexv):
        raise Invalid("hex: a colour like #1A2B3C")
    out["hex"] = ("#" + hexv.lstrip("#").upper()) if hexv else ""
    try:
        d = float(b.get("diameter") or 1.75)
    except (TypeError, ValueError):
        d = 0.0
    if d not in DIAMETERS:
        raise Invalid("diameter: 1.75 or 2.85 mm")
    out["diameter"] = d
    out["initial_g"] = _grams(b.get("initial_g", 1000), "initial_g")
    out["remaining_g"] = _grams(b.get("remaining_g", out["initial_g"]), "remaining_g")
    if out["remaining_g"] > out["initial_g"]:
        raise Invalid("remaining_g: not more than initial_g")
    out["rfid"] = bool(b.get("rfid"))
    slot = b.get("slot")
    if slot in (None, "", 0, "0"):
        out["slot"], out["printer"] = None, ""
    else:
        try:
            out["slot"] = int(slot)
        except (TypeError, ValueError):
            raise Invalid("slot: 1 to 4") from None
        if not 1 <= out["slot"] <= 4:
            raise Invalid("slot: 1 to 4")
        out["printer"] = str(b.get("printer") or "")[:16]
    return out


def save(cfg: sys_config.Config, user: str | None, body: dict, sid: str | None = None) -> dict:
    if not isinstance(body, dict):
        raise Invalid("a JSON object")
    with _lock:
        items = _load(cfg, user)
        if sid is None:
            if len(items) >= MOST:
                raise Invalid(f"at most {MOST} spools")
            rec = _checked(body, {})
            rec["id"] = secrets.token_hex(4)
            items.append(rec)
        else:
            old = next((s for s in items if s["id"] == sid), None)
            if old is None:
                raise KeyError(sid)
            rec = _checked(body, old)
            items[items.index(old)] = rec
        if rec["slot"] and any(s is not rec and s.get("slot") == rec["slot"] and s.get("printer") == rec["printer"]
                               for s in items):
            raise Invalid(f"slot {rec['slot']} already holds another spool")
        _save(cfg, user, items)
        return rec


def delete(cfg: sys_config.Config, user: str | None, sid: str) -> bool:
    with _lock:
        items = _load(cfg, user)
        kept = [s for s in items if s["id"] != sid]
        if len(kept) == len(items):
            return False
        _save(cfg, user, kept)
        return True


def counts(cfg: sys_config.Config, users: list) -> dict:
    """The admin's view: how many spools each user has, nothing else."""
    out = {}
    for u in users:
        try:
            out[u or ""] = len(mine(cfg, u))
        except (OSError, ValueError, RuntimeError):
            out[u or ""] = None
    return out


def resolve(cfg: sys_config.Config, user: str | None, assignment: dict) -> dict:
    """Phase B's hook: {part or layer range: spool id} → {same key: the user's spool}; another's id refused."""
    own = {s["id"]: s for s in mine(cfg, user)}
    if not isinstance(assignment, dict):
        raise Invalid("an assignment {part: spool id}")
    missing = [v for v in assignment.values() if v not in own]
    if missing:
        raise Invalid("a spool that is not yours")
    return {str(k): own[v] for k, v in assignment.items()}
