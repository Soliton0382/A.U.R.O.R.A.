# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""😴 Nanna (N183): Aurora put to sleep from the WebUI to lend the GPUs to something else, and woken (sys_sleep).
The admin's alone: the GPUs are the machine's. The API stays up while she sleeps, so the page can wake her."""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException

from .core import _runs, cfg, log, me
from .users import admin_only

router = APIRouter()


@router.get("/v1/aurora/sleep", dependencies=[Depends(admin_only)])
async def sleep_state() -> dict:
    """Asleep or not, since when, the units stopped, each GPU's memory free now and freed by the sleep."""
    from aurora import sys_sleep
    return await asyncio.to_thread(sys_sleep.status, cfg)


@router.post("/v1/aurora/sleep", dependencies=[Depends(admin_only)])
async def sleep_now() -> dict:
    """Put her to sleep, in the background (the page asks GET until «asleep»); 409 with the reason when she cannot now
    (a GPU job, a sleep or wake already going)."""
    from aurora import sys_sleep
    busy = lambda: sum(not r["done"] for r in list(_runs.values()))      # noqa: E731 — every user's open answers
    try:
        out = await asyncio.to_thread(sys_sleep.start, cfg, "sleep", busy=busy, by=me() or "")
    except sys_sleep.SleepError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    log.info("audit: 😴 sleep asked from the WebUI")
    return out


@router.post("/v1/aurora/wake", dependencies=[Depends(admin_only)])
async def wake_now() -> dict:
    """Wake her, in the background: the units started again, the reasoner waited for, the health said (GET)."""
    from aurora import sys_sleep
    try:
        out = await asyncio.to_thread(sys_sleep.start, cfg, "wake")
    except sys_sleep.SleepError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    log.info("audit: 🌅 wake asked from the WebUI")
    return out
