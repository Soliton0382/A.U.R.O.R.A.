# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔧 A user's printer's maintenance by printing hours (N198, prt_maint). Only the caller's own printers: another
user's id is not found. Listed before `printers` in MODULES (its POST /printers/{pid}/{what} would take these)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .core import auth, cfg, in_thread, me

router = APIRouter()


def _driver(user, pid: str) -> str:
    from aurora import prt_store
    rec = prt_store.get(cfg, user, pid)
    if not rec:
        raise HTTPException(status_code=404, detail="unknown printer")
    return str(rec.get("driver") or "")


def _do(fn, *args):
    from aurora import prt_maint, prt_manual
    try:
        return fn(*args)
    except (prt_maint.Invalid, prt_manual.Invalid) as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


async def _body(request: Request) -> dict:
    try:
        b = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    return b if isinstance(b, dict) else {}


@router.get("/v1/aurora/printers/{pid}/maintenance", dependencies=[Depends(auth)])
async def maintenance(pid: str) -> dict:
    """Printing hours, the checks (the maker's steps, the user's intervals), which are due."""
    from aurora import prt_maint
    user = me()
    return await in_thread(prt_maint.state, cfg, user, pid, await in_thread(_driver, user, pid))


@router.put("/v1/aurora/printers/{pid}/maintenance", dependencies=[Depends(auth)])
async def maintenance_set(pid: str, request: Request) -> dict:
    """{"start_hours"?, "checks": {key: hours | null}}: the hours done before, each check's interval."""
    from aurora import prt_maint
    body, user = await _body(request), me()
    return await in_thread(_do, prt_maint.configure, cfg, user, pid, await in_thread(_driver, user, pid), body)


@router.post("/v1/aurora/printers/{pid}/maintenance/done", dependencies=[Depends(auth)])
async def maintenance_done(pid: str, request: Request) -> dict:
    """{"key"}: ✅ done now, its count starts again."""
    from aurora import prt_maint
    body, user = await _body(request), me()
    return await in_thread(_do, prt_maint.done, cfg, user, pid, await in_thread(_driver, user, pid), str(body.get("key") or ""))


@router.post("/v1/aurora/printers/{pid}/maintenance/later", dependencies=[Depends(auth)])
async def maintenance_later(pid: str, request: Request) -> dict:
    """{"key", "hours"}: ⏰ asked again after that many printing hours."""
    from aurora import prt_maint
    body, user = await _body(request), me()
    return await in_thread(_do, prt_maint.later, cfg, user, pid, await in_thread(_driver, user, pid), str(body.get("key") or ""),
                           body.get("hours", 10))


@router.get("/v1/aurora/printers/{pid}/level", dependencies=[Depends(auth)])
async def level(pid: str) -> dict:
    """📏 N192: levelling every N prints — N, prints since the last one, whether this print should level."""
    from aurora import prt_maint
    user = me()
    await in_thread(_driver, user, pid)
    return await in_thread(prt_maint.level_plan, cfg, user, pid)


@router.put("/v1/aurora/printers/{pid}/level", dependencies=[Depends(auth)])
async def level_set(pid: str, request: Request) -> dict:
    """{"every": N} (0: ask each time)."""
    from aurora import prt_maint
    body, user = await _body(request), me()
    await in_thread(_driver, user, pid)
    return await in_thread(_do, prt_maint.set_level_every, cfg, user, pid, body.get("every"))


# ---- 📘 the manual: its link, read by Aurora, its checks proposed (prt_manual) ----
@router.get("/v1/aurora/printers/{pid}/manual", dependencies=[Depends(auth)])
async def manual(pid: str) -> dict:
    from aurora import prt_manual
    user = me()
    await in_thread(_driver, user, pid)
    return await in_thread(prt_manual.state, cfg, user, pid)


@router.put("/v1/aurora/printers/{pid}/manual", dependencies=[Depends(auth)])
async def manual_set(pid: str, request: Request) -> dict:
    """{"url"}: the manual's link (https, a public address); empty: forgotten."""
    from aurora import prt_manual
    body, user = await _body(request), me()
    await in_thread(_driver, user, pid)
    return await in_thread(_do, prt_manual.set_url, cfg, user, pid, body.get("url"))


@router.post("/v1/aurora/printers/{pid}/manual/read", dependencies=[Depends(auth)])
async def manual_read(pid: str) -> dict:
    """Downloads and reads the manual in a thread (OCR: minutes); the page reads …/manual until «reading» is false."""
    from aurora import prt_manual
    from .core import pipeline
    user = me()
    await in_thread(_driver, user, pid)
    return await in_thread(prt_manual.read, cfg, user, pid, pipeline().llm)


@router.post("/v1/aurora/printers/{pid}/manual/accept", dependencies=[Depends(auth)])
async def manual_accept(pid: str, request: Request) -> dict:
    """{"keys": [...]}: the chosen proposals become the printer's own checks."""
    from aurora import prt_manual
    body, user = await _body(request), me()
    return await in_thread(_do, prt_manual.accept, cfg, user, pid, await in_thread(_driver, user, pid), body.get("keys"))
