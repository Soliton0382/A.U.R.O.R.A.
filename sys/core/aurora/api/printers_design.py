# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📐 «Progetta da foto» (ROADMAP N189 F1–F3; prt_design): a design with its photos and the user's measures, the
designer's versions (OpenSCAD → STL, preview), a dimension changed by hand, a version into the models folder.
Only the user's own designs: another's id is not found. The photos are read by the local model only."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from .core import auth, cfg, in_thread, me, pipeline

router = APIRouter()
TYPES = {"photo": "image/jpeg", "preview": "image/png", "stl": "model/stl", "scad": "text/plain; charset=utf-8"}


def _errors(fn, *args, **kw):
    from aurora import prt_design, prt_design_scad
    try:
        return fn(*args, **kw)
    except prt_design_scad.Refused as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except prt_design.Invalid as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except KeyError:
        raise HTTPException(status_code=404, detail="no such design or version") from None


async def _body(request: Request) -> dict:
    try:
        b = await request.json()
    except ValueError:
        b = None
    return b if isinstance(b, dict) else {}


def _lang(request: Request) -> str:
    return "it" if (request.headers.get("accept-language") or "it").lower().startswith("it") else "en"


@router.get("/v1/aurora/designs3d", dependencies=[Depends(auth)])
async def designs_list() -> dict:
    from aurora import prt_design, prt_design_scad
    try:
        prt_design_scad.openscad()
        have = True
    except prt_design_scad.Refused:
        have = False
    return {"designs": await in_thread(prt_design.items, cfg, me()), "openscad": have,
            "most_photos": prt_design.MOST_PHOTOS, "photo_mb": prt_design.PHOTO_BYTES // 2**20}


@router.post("/v1/aurora/designs3d", dependencies=[Depends(auth)])
async def designs_create(request: Request) -> dict:
    from aurora import prt_design
    b = await _body(request)
    return {"design": await in_thread(_errors, prt_design.create, cfg, me(), b.get("name"), b.get("measures"))}


@router.get("/v1/aurora/designs3d/{did}", dependencies=[Depends(auth)])
async def designs_get(did: str) -> dict:
    from aurora import prt_design
    return {"design": await in_thread(_errors, prt_design.get, cfg, me(), did)}


@router.put("/v1/aurora/designs3d/{did}/measures", dependencies=[Depends(auth)])
async def designs_measures(did: str, request: Request) -> dict:
    from aurora import prt_design
    b = await _body(request)
    return {"design": await in_thread(_errors, prt_design.set_measures, cfg, me(), did, b.get("measures"))}


@router.post("/v1/aurora/designs3d/{did}/photos", dependencies=[Depends(auth)])
async def designs_photo(did: str, request: Request) -> dict:
    from aurora import prt_design
    data, most = b"", prt_design.PHOTO_BYTES
    async for chunk in request.stream():
        data += chunk
        if len(data) > most:
            raise HTTPException(status_code=422, detail=f"a photo of at most {most // 2**20} MB")
    return {"design": await in_thread(_errors, prt_design.add_photo, cfg, me(), did, data)}


@router.post("/v1/aurora/designs3d/{did}/generate", dependencies=[Depends(auth)])
async def designs_generate(did: str, request: Request) -> dict:
    """The designer starts (a thread: the page reads the design again until it is no longer «working»)."""
    from aurora import prt_design
    b = await _body(request)
    p = pipeline()
    return {"design": await in_thread(_errors, prt_design.generate, cfg, me(), did, p.llm, str(b.get("request") or ""),
                                      _lang(request), False, _cloud(p))}    # in_thread: positional only


@router.post("/v1/aurora/designs3d/{did}/versions/{n}/params", dependencies=[Depends(auth)])
async def designs_params(did: str, n: int, request: Request) -> dict:
    from aurora import prt_design
    b = await _body(request)
    values = b.get("values") if isinstance(b.get("values"), dict) else {}
    if not values:
        raise HTTPException(status_code=422, detail="values: the dimensions to change, by name")
    return {"design": await in_thread(_errors, prt_design.set_params, cfg, me(), did, n, values)}


@router.post("/v1/aurora/designs3d/{did}/versions/{n}/library", dependencies=[Depends(auth)])
async def designs_to_library(did: str, n: int) -> dict:
    from aurora import prt_design
    return {"model": await in_thread(_errors, prt_design.to_library, cfg, me(), did, n)}


def _cloud(p):
    from aurora.mdl_router import Fallback
    agent = p._for("agent")                                  # C1149: the cloud only after 3 local tries, and only
    return agent if isinstance(agent, Fallback) else None    # when the owner assigned one (masked, never a photo)


@router.post("/v1/aurora/designs3d/{did}/versions/{n}/review", dependencies=[Depends(auth)])
async def designs_review(did: str, n: int, request: Request) -> dict:
    """F2: the reviewer again on a version (the local model: it sees the photos)."""
    from aurora import prt_design
    return {"design": await in_thread(_errors, prt_design.review_version, cfg, me(), did, n, pipeline().llm,
                                      _lang(request))}


@router.post("/v1/aurora/designs3d/{did}/versions/{n}/slice", dependencies=[Depends(auth)])
async def designs_slice(did: str, n: int, request: Request) -> dict:
    """F3: a fit-test slice of a version, as a new version: {axis, start, thick} in mm."""
    from aurora import prt_design
    b = await _body(request)
    return {"design": await in_thread(_errors, prt_design.slice_version, cfg, me(), did, n, str(b.get("axis") or "z"),
                                      b.get("start", 0), b.get("thick", 3))}


@router.post("/v1/aurora/designs3d/{did}/versions/{n}/weigh", dependencies=[Depends(auth)])
async def designs_weigh(did: str, n: int, request: Request) -> dict:
    """F3: the slicer's grams and time for a version (Aurora's presets; the defaults when none is given)."""
    from aurora import prt_design
    b = await _body(request)
    return {"design": await in_thread(_errors, prt_design.weigh_version, cfg, me(), did, n, str(b.get("nozzle") or ""),
                                      str(b.get("process") or ""), str(b.get("filament") or ""))}


@router.post("/v1/aurora/designs3d/{did}/versions/{n}/lighten", dependencies=[Depends(auth)])
async def designs_lighten(did: str, n: int, request: Request) -> dict:
    """F3: a lighter version by the designer, the fits kept; {pct}. Weighs the version first when it was not."""
    from aurora import prt_design
    b = await _body(request)
    p = pipeline()
    return {"design": await in_thread(_errors, prt_design.lighten, cfg, me(), did, n, p.llm, b.get("pct", 30),
                                      _lang(request), False, _cloud(p))}


@router.get("/v1/aurora/designs3d/{did}/{what}/{n}", dependencies=[Depends(auth)])
async def designs_file(did: str, what: str, n: int):
    from aurora import prt_design
    p = await in_thread(_errors, prt_design.file, cfg, me(), did, what, n)
    name = {"stl": f"{did}-v{n}.stl", "scad": f"{did}-v{n}.scad"}.get(what)
    return FileResponse(p, media_type=TYPES[what], filename=name,
                        headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@router.delete("/v1/aurora/designs3d/{did}", dependencies=[Depends(auth)])
async def designs_trash(did: str) -> dict:
    """To the models' trash (prt_trash): photos and versions with it, back with «Ripristina»."""
    from aurora import prt_trash
    return {"trashed": await in_thread(_errors, prt_trash.design, cfg, me(), did)}
