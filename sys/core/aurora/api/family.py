# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""👪 Logging in as a minor (ROADMAP N197 F2, docs/AGE_PROFILES.md): the admin marks a browser as a family device and
sets a kid's or pre-teen's PIN; on that device the profile picker lists those profiles only, and a PIN gives a session
of that profile alone. Adults and teens keep their full login (api.users), on a family device too."""
from __future__ import annotations

import asyncio

from aurora import sys_context, sys_log
from aurora.sys_devices import COOKIE
from aurora.sys_family import FAMILY_COOKIE, PIN_FAILS, PIN_WINDOW_S, FamilyDevices, pin_failed, pin_locked, pin_ok
from aurora.sys_users import PIN_BANDS
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from .core import BASE, _failed, _locked, cfg, devices, log, me
from .users import _users, admin_only

router = APIRouter()


def _family() -> FamilyDevices:
    return FamilyDevices(BASE.base or BASE)


def _multi() -> None:
    if str(cfg["AURORA_USER_MODE"]) != "multi":
        raise HTTPException(status_code=409, detail="family devices are for multi-user mode")


def _on_family_device(request: Request) -> dict:
    """The family device this browser is, or 401 (counted as a wrong credential when a cookie was sent)."""
    _locked(request)
    token = request.cookies.get(FAMILY_COOKIE, "")
    fam = _family().check(token)
    if fam is None:
        if token:
            _failed(request)
        raise HTTPException(status_code=401, detail="not a family device")
    return fam


async def _body(request: Request) -> dict:
    body = await request.json() if request.headers.get("content-length", "0") != "0" else {}
    if not isinstance(body, dict):                     # C1122: a list or a string was a 500
        raise HTTPException(status_code=422, detail="a JSON object")
    return body


def end_pin_sessions(name: str) -> int:
    """C1119: the kid's PIN sessions out (a PIN set or removed, the age changed); their password sessions stay."""
    gone = [d["id"] for d in devices.list() if d.get("user") == name and d.get("kind") == "family"]
    for i in gone:
        devices.revoke(i)
    return len(gone)


def _minors() -> list[dict]:
    from aurora import sys_age
    return [u for u in _users().list() if u["role"] != "admin" and u["has_pin"]
            and sys_age.band(u["birth"], u["band_floor"]) in PIN_BANDS]


# ---- the admin ----------------------------------------------------------------------------------------------------
@router.post("/v1/aurora/family/devices", dependencies=[Depends(admin_only)])
async def family_add(request: Request) -> JSONResponse:
    """{"name"}: this browser becomes a family device (its cookie set here, HttpOnly)."""
    _multi()
    body = await _body(request)
    token, rec = _family().add(str(body.get("name", "")), me() or "")
    log.info("audit: family device %s added by %s", rec["id"], me())
    resp = JSONResponse(rec)
    resp.set_cookie(FAMILY_COOKIE, token, max_age=int(cfg["AURORA_DEVICE_DAYS"]) * 86400, httponly=True, secure=True,
                    samesite="strict", path="/v1/aurora/family")
    return resp


@router.get("/v1/aurora/family/devices", dependencies=[Depends(admin_only)])
def family_list() -> dict:
    return {"devices": _family().list(), "profiles": [u["name"] for u in _minors()]}


@router.delete("/v1/aurora/family/devices/{device_id}", dependencies=[Depends(admin_only)])
def family_revoke(device_id: str) -> dict:
    if not _family().revoke(device_id):
        raise HTTPException(status_code=404, detail="no such family device")
    gone = [d["id"] for d in devices.list() if d.get("family") == device_id]   # C1118: its PIN sessions too
    for i in gone:
        devices.revoke(i)
    log.info("audit: family device %s revoked by %s; %d PIN session(s) ended", device_id, me(), len(gone))
    return {"revoked": device_id, "sessions_ended": len(gone)}


@router.put("/v1/aurora/users/{name}/pin", dependencies=[Depends(admin_only)])
async def user_pin(name: str, request: Request) -> dict:
    """{"pin": "4-6 digits" or ""}: a kid's or pre-teen's PIN, set or removed by the admin."""
    u = _users().by_name(name)
    if u is None:
        raise HTTPException(status_code=404, detail="no such user")
    body = await _body(request)
    try:
        _users().set_pin(u["id"], str(body.get("pin", "")))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    has = bool(_users().by_name(name)["has_pin"])
    ended = end_pin_sessions(u["name"])
    log.info("audit: PIN of %s %s by %s; %d PIN session(s) ended", u["name"], "set" if has else "removed", me(), ended)
    return {"user": u["name"], "has_pin": has, "sessions_ended": ended}


# ---- the family device --------------------------------------------------------------------------------------------
@router.get("/v1/aurora/family/profiles")
def family_profiles(request: Request) -> dict:
    """The picker: the kids' and pre-teens' profiles with a PIN, only on a family device; never an adult's."""
    _multi()
    fam = _on_family_device(request)
    return {"device": fam["name"], "profiles": [u["name"] for u in _minors()]}


@router.post("/v1/aurora/family/login")
async def family_login(request: Request) -> JSONResponse:
    """{"name", "pin"} on a family device → a session of that profile (the usual device cookie)."""
    _multi()
    fam = _on_family_device(request)
    body = await _body(request)
    _locked(request)                                     # C1125: again after the body, a burst counted meanwhile
    name, pin = str(body.get("name", "")).strip().lower()[:40], str(body.get("pin", "")).strip()
    if pin_locked(name, PIN_FAILS, PIN_WINDOW_S):
        raise HTTPException(status_code=429, detail="too many wrong PINs: ask a parent, or try again later")
    u = await asyncio.to_thread(_users().check_pin, name, pin)     # C1127: scrypt off the event loop
    if u is None:
        # C1124: on a real family device a child's wrong PINs count for the profile only — the address's count led to
        # the host firewall blocking the family tablet for hours
        if pin_failed(name, PIN_WINDOW_S) == PIN_FAILS:
            log.warning("audit: %d wrong PINs for one profile on family device %s: refused for %d s", PIN_FAILS,
                        fam["id"], PIN_WINDOW_S)
        raise HTTPException(status_code=401, detail="wrong name or PIN")
    pin_ok(name)
    token, rec = devices.register(f"{fam['name']} (PIN)", request.headers.get("user-agent", ""), user=u["name"],
                                  kind="family", family=fam["id"])
    log.info("audit: PIN login of %s on family device %s, device %s", u["name"], fam["id"], rec["id"])
    with sys_context.acting_as(u["name"]):
        sys_log.trace("api", "user.login", {"device": rec["id"], "family": fam["id"]})
    resp = JSONResponse({"user": u["name"], "role": u["role"]})
    resp.set_cookie(COOKIE, token, max_age=int(cfg["AURORA_DEVICE_DAYS"]) * 86400, httponly=True, secure=True,
                    samesite="strict", path="/")
    return resp
