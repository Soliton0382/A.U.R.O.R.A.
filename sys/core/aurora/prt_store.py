# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Each user's own 3D printers (N180 phase A; owner, 4 Dec: «ogni utente potrebbe configurarsi la sua nella sua rete»).

A user may keep several printers: a name, the driver, the private LAN address (prt_net: checked at save time, pinned
at every call), the serial when known, and the access code — a password: the whole file is sealed with the user's own
key (sys_seal, «state», like the approvals and the routines), in the user's state folder
(<AURORA_STATUS_DIR>/users/<name>/printers.json after the per-user layout). The code is never returned: `public` says
only whether it is set, empty, or the published default. The last reachability check is kept with the printer.
A user's file is read only for that user: no route takes another user's name.
"""
from __future__ import annotations

import json
import re
import secrets
import threading
import time
from pathlib import Path

from . import prt_net, sys_config, sys_seal, sys_users_layout as L

FILE = "printers.json"
MOST = 10                                            # printers per user
DEFAULT_CODES = ("123456",)                          # the family's published default (N180_ricerca §1)
NAME = re.compile(r"[^\x00-\x1f<>]{1,60}")
SERIAL = re.compile(r"[A-Za-z0-9_-]{0,40}")
_lock = threading.Lock()


class Invalid(ValueError):
    """What the user sent cannot be saved (said in the page)."""


def _base(cfg: sys_config.Config) -> sys_config.Config:
    return cfg.base or cfg


def _file(cfg: sys_config.Config, user: str | None) -> Path:
    return L.place(_base(cfg), "state", user) / FILE


def _load(cfg: sys_config.Config, user: str | None) -> list[dict]:
    f = _file(cfg, user)
    if not f.exists():
        return []
    d = json.loads(sys_seal.read_any(_base(cfg), f, user, "state"))
    return [r for r in d.get("printers", []) if isinstance(r, dict) and r.get("id")] if isinstance(d, dict) else []


def _save(cfg: sys_config.Config, user: str | None, items: list[dict]) -> None:
    sys_seal.write(_base(cfg), _file(cfg, user), json.dumps({"printers": items}, ensure_ascii=False).encode("utf-8"),
                   user, "state")


def code_state(code: str) -> str:
    return "empty" if not code else "default" if code in DEFAULT_CODES else "set"


def public(rec: dict) -> dict:
    """What a page may see of a printer: never the code."""
    out = {k: rec.get(k) for k in ("id", "name", "driver", "address", "host", "serial", "created", "reach")}
    out["light_auto"] = bool(rec.get("light_auto"))
    out["watch"] = rec.get("watch") if rec.get("watch") in ("off", "warn", "pause") else "warn"   # N194 (prt_watch)
    out["code"] = code_state(str(rec.get("code") or ""))
    return out


def mine(cfg: sys_config.Config, user: str | None) -> list[dict]:
    with _lock:
        return [public(r) for r in _load(cfg, user)]


def get(cfg: sys_config.Config, user: str | None, pid: str) -> dict | None:
    """The full record (with its code), for the driver only."""
    with _lock:
        return next((r for r in _load(cfg, user) if r["id"] == pid), None)


def _checked(body: dict, rec: dict, cfg: sys_config.Config | None = None, user: str | None = None) -> dict:
    from . import prt_driver
    out = dict(rec)
    if "name" in body or not rec:
        name = str(body.get("name") or "").strip()
        if not NAME.fullmatch(name):
            raise Invalid("a name of 1 to 60 characters")
        out["name"] = name
    if "driver" in body or not rec:
        drv = str(body.get("driver") or "")
        if drv not in prt_driver.drivers():
            raise Invalid("unknown driver")
        out["driver"] = drv
    if "address" in body or not rec:
        try:
            out["address"], out["host"] = prt_net.check_saved(str(body.get("address") or ""))
        except prt_net.Refused as e:
            raise Invalid(str(e)) from None
        if cfg is not None and (not rec or out["address"] != rec.get("address")):
            from . import prt_policy                     # C898 (N176 L5): the admin's list, or never this server
            try:
                prt_policy.at_save(cfg, user, out["address"])
            except prt_net.Refused as e:
                raise Invalid(str(e)) from None
        if rec and (out["address"], out["host"]) != (rec.get("address"), rec.get("host")):
            out["reach"] = None                          # another address: checked again
    if "serial" in body:
        serial = str(body.get("serial") or "").strip()
        if not SERIAL.fullmatch(serial):
            raise Invalid("a serial of letters, digits, - and _")
        out["serial"] = serial
    if "light_auto" in body:                             # owner, 20 Dec: the light on only while it prints (prt_tlcap)
        out["light_auto"] = bool(body.get("light_auto"))
    if "watch" in body:                                  # N194: what the camera watch does (prt_watch.MODES)
        if body.get("watch") not in ("off", "warn", "pause"):
            raise Invalid("watch: off, warn or pause")
        out["watch"] = body["watch"]
    if body.get("clear_code"):
        out["code"] = ""
    elif isinstance(body.get("code"), str) and body["code"]:
        code = body["code"].strip()
        if len(code) > 64 or not code.isprintable():
            raise Invalid("an access code of at most 64 printable characters")
        out["code"] = code
    out.setdefault("code", "")
    out.setdefault("serial", "")
    return out


def save(cfg: sys_config.Config, user: str | None, body: dict, pid: str | None = None) -> dict:
    """A new printer (`pid` None) or one changed; the full record back (the caller makes it public)."""
    if not isinstance(body, dict):
        raise Invalid("a JSON object")
    with _lock:
        items = _load(cfg, user)
        if pid is None:
            if len(items) >= MOST:
                raise Invalid(f"at most {MOST} printers")
            rec = _checked(body, {}, cfg, user)
            rec.update(id=secrets.token_hex(4), created=time.strftime("%Y-%m-%d"), reach=None)
            items.append(rec)
        else:
            old = next((r for r in items if r["id"] == pid), None)
            if old is None:
                raise KeyError(pid)
            rec = _checked(body, old, cfg, user)
            items[items.index(old)] = rec
        if sum(1 for r in items if r["name"] == rec["name"]) > 1:
            raise Invalid("another printer has this name")
        _save(cfg, user, items)
        return rec


def delete(cfg: sys_config.Config, user: str | None, pid: str) -> bool:
    with _lock:
        items = _load(cfg, user)
        kept = [r for r in items if r["id"] != pid]
        if len(kept) == len(items):
            return False
        _save(cfg, user, kept)
        return True


def set_reach(cfg: sys_config.Config, user: str | None, pid: str, reach: dict, serial: str = "") -> None:
    """The last check kept with the printer (and the serial the discovery gave, when none was written)."""
    with _lock:
        items = _load(cfg, user)
        rec = next((r for r in items if r["id"] == pid), None)
        if rec is None:
            return
        rec["reach"] = reach
        if serial and not rec.get("serial") and SERIAL.fullmatch(serial):
            rec["serial"] = serial
        _save(cfg, user, items)


def everyone(cfg: sys_config.Config, users: list) -> list[dict]:
    """The admin's list: who has which printer, its driver, address and last check — never a code."""
    out = []
    for u in users:
        try:
            recs = mine(cfg, u)
        except (OSError, ValueError, RuntimeError):      # a file that does not open: said, not hidden
            out.append({"user": u, "error": "unreadable"})
            continue
        for r in recs:
            out.append({"user": u, **{k: r[k] for k in ("id", "name", "driver", "address", "reach")}})
    return out
