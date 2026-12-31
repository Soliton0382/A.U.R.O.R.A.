# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🦠 The antivirus section in the chat (owner, 30 Dec: «la chat con aurora deve essere ben integrata con ogni
aspetto che aurora riesce a fare nella sezione specifica»).

    antivirus_status   the 🦠 Antivirus page's report (sys_avscan_report.report): product, health, Aurora's scans,
                       the detections (open and closed), the counts; the log's news only on request
    antivirus_refresh  the page's ↻ (sys_avscan.events): the antivirus' new log lines read now, each detection an
                       incident and a notification

The admin's only, as the page (api/security_av: admin_only); never in the anonymous chat."""
from __future__ import annotations

import json
import re

from . import sys_config, sys_context

STATUS, REFRESH = "antivirus_status", "antivirus_refresh"
NAMES = (STATUS, REFRESH)
WANTS = re.compile(r"(?i)\b(antivirus|anti-virus|av|virus|malware|sophos|clamav|defender|quarantena|quarantine|"
                   r"minacc\w*|threat\w*|detection\w*|rilevament\w*|infett\w*|scansion\w*|scan\w*)\b")
MOST = 4000

TOOLS = [
    {"name": STATUS, "description": "The machine's antivirus as the 🦠 Antivirus page shows it: the product and its "
     "health, Aurora's own scans (files and attachments she checked), the detections with their state (open or "
     "closed), the counts; news=true adds the antivirus' latest log lines.",
     "input_schema": {"type": "object", "properties": {"news": {"type": "boolean"}}}},
    {"name": REFRESH, "description": "Read the antivirus' new log lines now (the page's ↻): each new detection becomes "
     "an incident and a notification. Returns how many lines and detections were new.",
     "input_schema": {"type": "object", "properties": {}}},
]


def _admin(user: str | None) -> bool:
    from .sys_users import Users
    base = sys_config.get()
    admin = Users(base.base or base).admin_name()
    return admin is None or (user or admin) == admin


def offered(cfg: sys_config.Config, goal: str) -> list[dict]:
    if sys_context.anonymous_now() or not WANTS.search(goal or "") or not _admin(sys_context.user()):
        return []
    return TOOLS


def brief(rep: dict, news: bool = False) -> dict:
    """What the chat reads of the report (pure: tested offline): closed detections kept short."""
    dets = rep.get("detections") or []
    out = {"installed": rep.get("installed"), "mode": rep.get("mode"),
           "product": (rep.get("engine") or {}).get("name"), "health": rep.get("health"), "counts": rep.get("counts"),
           "detections": [{k: d.get(k) for k in ("status", "severity", "received", "title", "count", "source")}
                          for d in dets[:15]],
           "aurora_scans": [{k: s.get(k) for k in ("at", "file", "verdict")} for s in (rep.get("scans") or [])[:10]]}
    if news:
        out["news"] = [n.get("line", "")[:200] for n in (rep.get("news") or [])[:15]]
    return out


def agent_call(agent, name: str, a: dict) -> str:
    if sys_context.anonymous_now():
        return f"ERROR: {name} is not available in the anonymous chat"
    if not _admin(sys_context.user()):
        return "ERROR: the antivirus is the admin's (as its page)"
    cfg = agent.cfg
    try:
        if name == STATUS:
            from . import sys_avscan_report
            rep = sys_avscan_report.report(cfg)
            return json.dumps(brief(rep, bool((a or {}).get("news"))), ensure_ascii=False, default=str)[:MOST]
        if name == REFRESH:
            from . import sys_avscan
            new = sys_avscan.events(cfg)
            return json.dumps({"new_lines": len(new), "detections": sum(1 for n in new if n.get("detection"))})
    except Exception as e:                            # noqa: BLE001 — the antivirus silent: said, never raised
        return f"ERROR: {type(e).__name__}: {str(e)[:300]}"
    return f"ERROR: {name} is not an antivirus tool"
