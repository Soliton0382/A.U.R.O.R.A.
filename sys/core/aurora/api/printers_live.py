# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📷🎞️ A user's printer seen live and its timelapses (N180 §13 D4-lite: prt_camera, prt_timelapse). The page gets the
camera's frames and the videos from here, never the printer's address or a URL on the LAN. Every route serves only
the caller's own printers: another user's id is not found. Listed before `printers` in MODULES: its
`POST /v1/aurora/printers/{pid}/{what}` would otherwise take `/camera`."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from .core import auth, cfg, everyone, in_thread, me
from .users import admin_only
from .printers import _run

router = APIRouter()


def _live(fn, *args):
    """_run's answers, and: not now (409), no such print or video (404)."""
    from aurora import prt_timelapse
    try:
        return _run(fn, *args)
    except prt_timelapse.Busy as e:
        raise HTTPException(status_code=409, detail=str(e)) from None
    except KeyError:
        raise HTTPException(status_code=404, detail="no such timelapse") from None


@router.get("/v1/aurora/printers/{pid}/frame", dependencies=[Depends(auth)])
async def printers_frame(pid: str) -> Response:
    """One JPEG of the printer's camera (at most one read of the printer per second, shared by every page)."""
    from aurora import prt_camera
    data = await in_thread(_live, prt_camera.frame, cfg, me(), pid)
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/v1/aurora/printers/{pid}/stream", dependencies=[Depends(auth)])
async def printers_stream(pid: str, request: Request):
    """The camera live (multipart/x-mixed-replace, for an <img>): one connection to the printer shared by every
    viewer, at most prt_stream.MOST_FPS frames a second; ends when the printer's stream ends (the page falls back to
    /frame)."""
    import asyncio
    from aurora import prt_actions, prt_stream
    user = me()
    drv = await in_thread(_live, prt_actions.driver, cfg, user, pid)          # another user's printer: 404
    try:
        relay = prt_stream.join(user, pid, lambda: drv.frames(5.0))
    except prt_stream.Full as e:
        raise HTTPException(status_code=429, detail=str(e)) from None

    async def frames():
        seq = 0
        try:
            while True:
                seq, jpg, ended = await asyncio.to_thread(relay.wait, seq, 5.0)
                if ended:
                    return
                if jpg is not None:
                    yield prt_stream.multipart(jpg)
        finally:
            relay.leave()

    from .core_guard import live                      # C535: the frames stop when the caller's right is over
    return StreamingResponse(live(request, frames()), media_type="multipart/x-mixed-replace; boundary=frame",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@router.post("/v1/aurora/printers/{pid}/camera", dependencies=[Depends(auth)])
async def printers_camera_on(pid: str) -> dict:
    """Switch the printer's camera on (the stream only: nothing moves or heats)."""
    from aurora import prt_camera
    return await in_thread(_live, prt_camera.switch_on, cfg, me(), pid)


@router.post("/v1/aurora/printers/{pid}/light", dependencies=[Depends(auth)])
async def printers_light(pid: str, request: Request) -> dict:
    """The printer's light on or off, {"on": bool} (owner, 20 Dec; nothing moves or heats)."""
    from aurora import prt_actions
    try:
        on = (await request.json()).get("on")
    except Exception:
        on = None
    if not isinstance(on, bool):
        raise HTTPException(status_code=400, detail='{"on": true|false}')
    return await in_thread(_live, prt_actions.light, cfg, me(), pid, on)


@router.get("/v1/aurora/printers/{pid}/timelapses", dependencies=[Depends(auth)])
async def printers_timelapses(pid: str) -> dict:
    from aurora import prt_timelapse
    return await in_thread(_live, prt_timelapse.listing, cfg, me(), pid)


@router.post("/v1/aurora/printers/{pid}/timelapses/{task}/fetch", dependencies=[Depends(auth)])
async def printers_timelapse_fetch(pid: str, task: str) -> dict:
    """Copy a print's video from the printer into Aurora (not while it prints: then the printer serves no file)."""
    from aurora import prt_timelapse
    return await in_thread(_live, prt_timelapse.fetch, cfg, me(), pid, task)


@router.post("/v1/aurora/printers/{pid}/timelapses/{task}/render", dependencies=[Depends(auth)])
async def printers_timelapse_render(pid: str, task: str) -> dict:
    """The printer makes the video of a timelapse left as raw frames; it shows in the list when ready."""
    from aurora import prt_timelapse
    return await in_thread(_live, prt_timelapse.render, cfg, me(), pid, task)


@router.get("/v1/aurora/printers/{pid}/timelapses/{task}/video", dependencies=[Depends(auth)])
async def printers_timelapse_video(pid: str, task: str):
    """The copy in Aurora of a print's video (the player asks ranges of it)."""
    from aurora import prt_timelapse
    path = await in_thread(_live, prt_timelapse.video, cfg, me(), pid, task)
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, max-age=3600"})


@router.post("/v1/aurora/printers/watch", dependencies=[Depends(admin_only)])
async def printers_watch() -> dict:
    """aurora-rem's round (C1027): every user's prints that Aurora is following — read once, closed when over, and
    Aurora's videos of the ended ones made. A printer with no capture open is not contacted."""
    from aurora import prt_tlcap, sys_context
    read = made = 0
    for user in everyone():
        with sys_context.acting_as(user):
            got = await in_thread(prt_tlcap.watch, cfg, user)
        read, made = read + got["read"], made + got["made"]
    return {"read": read, "made": made}
