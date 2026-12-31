# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🩺 Aurora's own health in the chat (owner, 30 Dec: «check dello stato di salute di aurora» from the chat, as the
📊 Status page shows it; C1183).

    aurora_health   sys_health.check: the overall level (ok, warn, down), every service, the disk, the GPUs, each
                    problem with its sentence — the admin's whole report, anyone else only the level (as the page,
                    api/activity.health_all)

Read only; never in the anonymous chat."""
from __future__ import annotations

import json
import re

from . import sys_config, sys_context

NAME = "aurora_health"
NAMES = (NAME,)
WANTS = re.compile(r"(?i)\b(salute|health|stato\s+di\s+aurora|come\s+stai|servizi|services?|status|stato|"
                   r"funziona\w*|problem\w*|guast\w*|errori|errors?|gpu|disco|disk|verde|green|rosso|red)\b")
MOST = 4000

TOOLS = [{"name": NAME, "description": "Aurora's own health now, as the Status page shows it: the overall level "
          "(ok green, warn yellow, down red), each service (systemd and its real check), the disk, the GPUs, and every "
          "problem with what is wrong. Use it for «come stai?», «Aurora è in salute?», «c'è qualcosa che non va?».",
          "input_schema": {"type": "object", "properties": {}}}]


def _admin(user: str | None) -> bool:
    from .sys_users import Users
    base = sys_config.get()
    admin = Users(base.base or base).admin_name()
    return admin is None or (user or admin) == admin


def offered(cfg: sys_config.Config, goal: str) -> list[dict]:
    if sys_context.anonymous_now() or not WANTS.search(goal or ""):
        return []
    return TOOLS


def brief(v: dict, admin: bool) -> dict:
    """What the chat reads of the check (pure: tested offline): problems first, every item short."""
    if not admin:
        return {"level": v.get("level"), "checked": v.get("checked")}
    items = v.get("items") or []
    return {"level": v.get("level"), "checked": v.get("checked"), "problems": v.get("problems") or [],
            "items": [{k: i.get(k) for k in ("label", "level", "text")} for i in items][:40]}


def agent_call(agent, name: str, a: dict) -> str:
    if sys_context.anonymous_now():
        return f"ERROR: {name} is not available in the anonymous chat"
    try:
        from . import sys_health
        v = sys_health.check(agent.cfg)
    except Exception as e:                            # noqa: BLE001 — said, never raised
        return f"ERROR: {type(e).__name__}: {str(e)[:300]}"
    return json.dumps(brief(v, _admin(sys_context.user())), ensure_ascii=False, default=str)[:MOST]
