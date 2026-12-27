# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🦠 The antivirus page (N200; owner, 28 Dec): the machine's antivirus as Aurora sees it, whatever the product."""
from __future__ import annotations

import asyncio
import base64

from fastapi import APIRouter, Body, Depends, HTTPException, Response

from .core import cfg
from .users import admin_only

router = APIRouter()
MOST = 64 << 20                                  # a file tried from the page: what an upload may be


@router.get("/v1/aurora/security/antivirus", dependencies=[Depends(admin_only)])
async def antivirus() -> dict:
    """Product found, its health and exclusions, its own scans, Aurora's scans, the detections, the news of its logs."""
    from aurora import sys_avscan_report
    return await asyncio.to_thread(sys_avscan_report.report, cfg)


@router.post("/v1/aurora/security/antivirus/events", dependencies=[Depends(admin_only)])
async def antivirus_events() -> dict:
    """aurora-rem's round (and the page's ↻): the antivirus' new lines; each detection an incident and a notification."""
    from aurora import sys_avscan, sys_avscan_icon
    new = await asyncio.to_thread(sys_avscan.events, cfg)
    driver = (await asyncio.to_thread(sys_avscan.engine)).get("driver", "")
    await asyncio.to_thread(sys_avscan_icon.refresh, cfg, driver)   # the vendor's icon, when due (a week)
    return {"new": len(new), "detections": sum(1 for n in new if n.get("detection"))}


@router.get("/v1/aurora/security/antivirus/icon/{driver}", dependencies=[Depends(admin_only)])
async def antivirus_icon(driver: str) -> Response:
    """The vendor's icon as Aurora last fetched it (bitmap only, sys_avscan_icon)."""
    from aurora import sys_avscan_icon
    got = await asyncio.to_thread(sys_avscan_icon.icon, cfg, driver)
    if not got:
        raise HTTPException(404, "no icon yet")
    return Response(got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=86400",
                                                       "X-Content-Type-Options": "nosniff",
                                                       "Content-Security-Policy": "default-src 'none'"})


@router.post("/v1/aurora/security/antivirus/scan", dependencies=[Depends(admin_only)])
async def antivirus_scan(body: dict = Body(...)) -> dict:
    """A file tried from the page: scanned like a received one, never kept; a threat is an incident like any other."""
    from aurora import sys_avscan
    name = str(body.get("name") or "file")[:120]
    try:
        data = base64.b64decode(str(body.get("data") or ""), validate=True)
    except ValueError:
        raise HTTPException(400, "data: base64")
    if not data or len(data) > MOST:
        raise HTTPException(413, f"a file from 1 byte to {MOST >> 20} MB")
    try:
        got = await asyncio.to_thread(lambda: sys_avscan.guard(cfg, label=name, data=data))
    except sys_avscan.Threat as e:
        return {"verdict": "threat", "said": str(e)}
    except sys_avscan.Unscanned as e:
        return {"verdict": "error", "said": str(e)}
    return got
