# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The parent's page (ROADMAP N197 F5a, docs/AGE_PROFILES.md): one read of the family for 👪 Family — each user who
is not an admin with their band, birth date, floor, levels and ceiling, PIN, waiting approvals and risk alerts — and
the risk records (F4d's risk.jsonl). Everything changes through the endpoints that exist (users_age, family,
family_approvals); this module only reads.

Decision 9: a record whose message names a parent (or a partner, an admin) as the one who hurts shows its category
and when, never the message — the file keeps it."""
from __future__ import annotations

import json

from aurora import sys_age, sys_age_time, sys_assist, sys_usage
from fastapi import APIRouter, Depends

from .core import cfg
from .users import _users, admin_only

router = APIRouter()
MAX_RISKS = 500
USAGE_DAYS = 7


def _usage(name: str) -> dict:
    """F5c: a minor's last USAGE_DAYS days, as the 📊 Usage page counts them (questions and agent runs per day)."""
    r = sys_usage.report(cfg.base or cfg, USAGE_DAYS, {name})
    return {"days": [{"day": d["day"], "questions": d["questions"], "agent_runs": d["agent_runs"]} for d in r["days"]],
            "questions": r["totals"]["questions"], "agent_runs": r["totals"]["agent_runs"]}


def _risks() -> list[dict]:
    """The risk records, newest first; a family-named one without its message."""
    path = (cfg.base or cfg).path("AURORA_STATUS_DIR") / "risk.jsonl"
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines()[-MAX_RISKS:]:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict):
            continue
        hidden = bool(r.get("family_named"))
        out.append({"ts": r.get("ts"), "user": r.get("user"), "band": r.get("band"), "category": r.get("category"),
                    "family_named": hidden, "alerted": r.get("alerted") or [],
                    "message": None if hidden else r.get("message", "")})
    return out[::-1]


@router.get("/v1/aurora/family/overview", dependencies=[Depends(admin_only)])
def family_overview() -> dict:
    from .family_approvals import family_approvals
    risks = _risks()
    if not _users().path.exists():
        return {"people": [], "kinds": list(sys_age.KINDS), "risks": len(risks)}
    waiting: dict[str, int] = {}
    for a in family_approvals():
        waiting[a["user"]] = waiting.get(a["user"], 0) + 1
    people = []
    for u in _users().list():
        if u["role"] == "admin":
            continue
        d = sys_age.describe(u)
        people.append({"user": u["name"], "birth": u["birth"], "band_floor": u["band_floor"], "band": d["band"],
                       "minor": d["minor"], "kept_younger": d["kept_younger"], "next_change": d["next_change"],
                       "levels": d["levels"], "ceiling": d["ceiling"], "has_pin": bool(u.get("has_pin")),
                       "waiting": waiting.get(u["name"], 0),
                       "risks": sum(1 for r in risks if r["user"] == u["name"]),
                       "time": sys_age_time.state(cfg.base or cfg, u) if d["minor"] else None,
                       "parental": sys_assist.parental(cfg.base or cfg, u["name"]) if d["minor"] else None,
                       "inside": sys_assist.inside(cfg.base or cfg, u["name"]),
                       "usage": _usage(u["name"]) if d["minor"] else None})
    return {"people": people, "kinds": list(sys_age.KINDS), "risks": len(risks)}


@router.get("/v1/aurora/family/risks", dependencies=[Depends(admin_only)])
def family_risks() -> list[dict]:
    return _risks()
