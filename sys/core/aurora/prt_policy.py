# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Which LAN addresses a person's printer may have (C898, N176 L5) — the owner's default of 4 Dec, his to change.

prt_net keeps a printer on a private address. That alone let any logged-in user save the router, the firewall, the NAS
or this server as «a printer» and ask «reachable?» on its ports: a LAN probe. Now:
  - a user who is not the admin: only an address the admin approved, in this machine's list (the printers' admin page,
    <AURORA_STATUS_DIR>/printers/allowed.json) — checked when saved and again at every call (a removal holds at once);
  - the admin: any private address, except this machine's own addresses, the default gateway, the firewall
    (AURORA_FIREWALL_API_URL) and AURORA_DEFENCE_PROTECTED — checked when a new address is saved; a record he saved
    before keeps working as it was.
The admin's list itself refuses those same addresses.
"""
from __future__ import annotations

import ipaddress
import json
import os
import subprocess
from pathlib import Path

from . import prt_net, sys_config

MOST = 64


class Refused(prt_net.Refused):
    """An address this person's printer may not have."""


def _file(cfg: sys_config.Config) -> Path:
    base = cfg.base or cfg
    return base.path("AURORA_STATUS_DIR") / "printers" / "allowed.json"


def allowed(cfg: sys_config.Config) -> list[str]:
    try:
        data = json.loads(_file(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [str(a) for a in data.get("addresses", [])] if isinstance(data, dict) else []


def _admin(cfg: sys_config.Config, user: str | None) -> bool:
    if not user:
        return True                                      # the machine's own (one person, no users yet)
    from .sys_users import Users
    base = cfg.base or cfg
    try:
        return user == Users(base).admin_name()
    except Exception:                                    # noqa: BLE001 — no users' store: nobody is the admin
        return False


def _gateways() -> set[str]:
    try:
        r = subprocess.run(["ip", "-j", "route", "show", "default"], capture_output=True, text=True, timeout=5)
        return {str(x["gateway"]) for x in json.loads(r.stdout or "[]") if x.get("gateway")}
    except (OSError, ValueError, subprocess.SubprocessError):
        return set()


def never(cfg: sys_config.Config, ip: str) -> str:
    """Why `ip` is never a printer's ("" when it may be): this machine, the gateway, the firewall, a protected one."""
    from . import sec_defence, sec_fwapi
    from urllib.parse import urlparse
    a = ipaddress.ip_address(ip)
    if prt_net.LOOPBACK_FOR_TESTS and a.is_loopback:
        return ""                                        # the tests' fake printer on 127.0.0.1 only
    if ip in sec_fwapi._own_addresses():
        return f"{ip} is this server"
    if ip in _gateways():
        return f"{ip} is the network's gateway"
    if ip == (urlparse(sec_fwapi.base_url(cfg)).hostname or ""):
        return f"{ip} is the firewall"
    if any(a in n for n in sec_defence.protected(cfg)):
        return f"{ip} is a protected address (AURORA_DEFENCE_PROTECTED)"
    return ""


def at_save(cfg: sys_config.Config, user: str | None, ip: str) -> None:
    """A new or changed address, before it is kept."""
    if not _admin(cfg, user):
        if ip not in allowed(cfg):
            raise Refused(f"{ip}: not among the printers' addresses the admin approved (ask the admin to add it)")
        return
    if why := never(cfg, ip):
        raise Refused(f"{why}: never a printer")


def at_call(cfg: sys_config.Config, user: str | None, ip: str) -> None:
    """Every call: a user's printer only while the admin's list holds its address; the admin's records as saved."""
    if not _admin(cfg, user) and ip not in allowed(cfg):
        raise Refused(f"{ip}: no longer among the printers' addresses the admin approved")


def set_allowed(cfg: sys_config.Config, addresses: list) -> list[str]:
    """The admin's list, each a private address that is none of never()'s; ValueError says which is not."""
    if not isinstance(addresses, list) or len(addresses) > MOST:
        raise ValueError(f"a list of at most {MOST} addresses")
    out = []
    for raw in addresses:
        ip = prt_net._ip(str(raw).strip())
        if ip is None or not prt_net.private(ip):
            raise ValueError(f"{raw}: not a private LAN address")
        if why := never(cfg, str(ip)):
            raise ValueError(f"{why}: never a printer")
        if str(ip) not in out:
            out.append(str(ip))
    f = _file(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps({"addresses": out}, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, f)
    return out
