# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The age profiles' data (ROADMAP N197 F1, docs/AGE_PROFILES.md): the admin enters a user's birth date and the younger
band kept, in 👥 Users; each user sees their own band and what it allows, and cannot change it."""
from __future__ import annotations

from aurora import sys_age, sys_log
from fastapi import APIRouter, Depends, HTTPException, Request

from .core import _admin, auth, cfg, log, me
from .users import _users, admin_only

router = APIRouter()


def _kind() -> str:
    return str(cfg["AURORA_INSTALL_KIND"])


@router.get("/v1/aurora/me/age", dependencies=[Depends(auth)])
def my_age() -> dict:
    """The caller's band, whether it is kept younger, the day it moves on, what it allows: never the birth date
    itself (the admin's record), never a way to change it."""
    name = me()
    u = _users().by_name(name or "") if name else None
    if u is None:                                        # single-user with the API key, no store yet: the admin
        return {**sys_age.describe({}), "install_kind": _kind()}
    return {**sys_age.describe(u), "install_kind": _kind()}


@router.get("/v1/aurora/users/{name}/age", dependencies=[Depends(admin_only)])
def user_age(name: str) -> dict:
    u = _users().by_name(name)
    if u is None:
        raise HTTPException(status_code=404, detail="no such user")
    return {"user": u["name"], "birth": u["birth"], "band_floor": u["band_floor"], **sys_age.describe(u),
            "install_kind": _kind()}


@router.put("/v1/aurora/users/{name}/age", dependencies=[Depends(admin_only)])
async def user_age_set(name: str, request: Request) -> dict:
    """{"birth": "YYYY-MM-DD" or "", "band_floor": "kids" | "preteen" | "teen" | ""}."""
    u = _users().by_name(name)
    if u is None:
        raise HTTPException(status_code=404, detail="no such user")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="a JSON object")
    try:
        rec = _users().set_age(u["id"], str(body.get("birth", "")), str(body.get("band_floor", "")))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    d = sys_age.describe(rec)
    from .family import end_pin_sessions                 # C1119: a band changed ends the kid's PIN sessions
    d["sessions_ended"] = end_pin_sessions(rec["name"])
    # the band in the log, never the date: a birth date is personal data
    log.info("audit: age band of %s set to %s%s by %s", name, d["band"], " (kept younger)" if d["kept_younger"] else "",
             me())
    sys_log.trace("api", "user.age", {"name": name, "band": d["band"]})
    return {"user": rec["name"], "birth": rec["birth"], "band_floor": rec["band_floor"], **d, "install_kind": _kind(),
            "admin": name == _admin()}


@router.put("/v1/aurora/users/{name}/age/levels", dependencies=[Depends(admin_only)])
async def user_levels_set(name: str, request: Request) -> dict:
    """F3, decision 7: who approves a minor's actions, per kind — {"own_items": 0|1|2, "projects": …, "messages": …,
    "home": …, "cloud": 0|1}; 0 not allowed, 1 the parent decides, 2 by themselves; never above the band's ceiling.
    {} = the band's defaults."""
    u = _users().by_name(name)
    if u is None:
        raise HTTPException(status_code=404, detail="no such user")
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="a JSON object")
    try:
        rec = _users().set_levels(u["id"], body)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    d = sys_age.describe(rec)
    log.info("audit: levels of %s (%s) set to %s by %s", name, d["band"], d["levels"], me())
    sys_log.trace("api", "user.age_levels", {"name": name, "band": d["band"], "levels": d["levels"]})
    return {"user": rec["name"], "band": d["band"], "levels": d["levels"], "ceiling": d["ceiling"]}


@router.put("/v1/aurora/users/{name}/age/time", dependencies=[Depends(admin_only)])
async def user_time_set(name: str, request: Request) -> dict:
    """F5b: a minor's hours — {"quiet": "HH:MM-HH:MM" | "", "school": "HH:MM-HH:MM" | "", "minutes": 0 (no limit)…}."""
    from aurora import sys_age_time
    u = _users().by_name(name)
    if u is None:
        raise HTTPException(status_code=404, detail="no such user")
    if not sys_age.describe(u)["minor"]:
        raise HTTPException(status_code=422, detail="the hours are a minor's")
    body = await request.json()
    try:
        rules = sys_age_time.set_rules(cfg.base or cfg, u, body)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    log.info("audit: hours of %s set to %s by %s", name, rules, me())
    return {"user": u["name"], **sys_age_time.state(cfg.base or cfg, u)}


@router.put("/v1/aurora/users/{name}/parental", dependencies=[Depends(admin_only)])
async def user_parental_set(name: str, request: Request) -> dict:
    """F5c, decision 2: {"on": true|false} — a minor's parental control (🛟 assistance without an end). Off: the
    admin's devices inside leave (unless the minor opened a window of their own)."""
    from aurora import sys_assist
    u = _users().by_name(name)
    if u is None:
        raise HTTPException(status_code=404, detail="no such user")
    if not sys_age.describe(u)["minor"]:
        raise HTTPException(status_code=422, detail="the parental control is a minor's")
    body = await request.json()
    on = body.get("on") if isinstance(body, dict) else None
    if not isinstance(on, bool):
        raise HTTPException(status_code=422, detail='{"on": true|false}')
    base = cfg.base or cfg
    left = sys_assist.set_parental(base, u["name"], on)
    log.info("audit: parental control of %s %s by %s", name, "on" if on else "off", me())
    sys_log.trace("api", "user.parental", {"name": name, "on": on})
    if left:
        from .assist import ended
        ended(u["name"], "leave")
    return {"user": u["name"], "parental": sys_assist.parental(base, u["name"])}
