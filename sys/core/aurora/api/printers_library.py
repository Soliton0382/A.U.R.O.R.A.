# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📥 Each user's 3D models folder (N180 §13 D1, D3: prt_library, prt_library_job): the list with each model's
licence, a model the user downloaded put in (from the PC or the phone: the file and the licence the user read), the
licence said or corrected, «Preparo e stampo?» (slice, then upload and the Approvals card — never a print without it).

Aurora never browses, logs in to or downloads from a model library: the user does, in their own browser (the library's
terms forbid automated access, R1 in docs/local/N180_progetto.md §13). The page only links to the library the
admin set (AURORA_PRINT_LIBRARY_URL). New files, also those put in the folder by hand, are told once by aurora-rem's
round (POST /v1/aurora/models3d/scan): «📥 Nuovo modello: preparo e stampo?»."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from .core import auth, cfg, everyone, in_thread, me, note
from .users import admin_only

router = APIRouter()


def _errors(fn, *args):
    from aurora import prt_actions, prt_library, prt_net, prt_slice, prt_spools
    from aurora.prt_driver import PrinterError, Unreachable
    try:
        return fn(*args)
    except prt_slice.NotInstalled as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except prt_slice.SliceError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except (prt_library.Invalid, prt_spools.Invalid) as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except prt_actions.NotFound:
        raise HTTPException(status_code=404, detail="unknown printer") from None
    except KeyError:
        raise HTTPException(status_code=404, detail="no such model or job") from None
    except prt_net.Refused as e:
        raise HTTPException(status_code=409, detail=f"address refused: {e}") from None
    except Unreachable as e:
        raise HTTPException(status_code=503, detail=f"not reachable from this server: {e}") from None
    except PrinterError as e:
        raise HTTPException(status_code=502, detail=f"the printer said: {e}") from None
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


def _tell(it: dict) -> None:
    """The proposal (D3): in the feed and, as the user chose, a notification that opens the printers page."""
    from aurora.prt_library_job import licence_line
    note("printers", "printer.model", {"text": f"{it['name']} — {licence_line(it.get('licence'))}"[:180],
                                       "id": it["id"], "name": it["name"]})


def _public(it: dict) -> dict:
    from aurora.prt_library_job import licence_line
    return {k: it[k] for k in ("id", "name", "rel", "bytes", "mtime", "licence")} | {"licence_line": licence_line(it["licence"])}


@router.get("/v1/aurora/models3d", dependencies=[Depends(auth)])
async def models_list() -> dict:
    """The user's models, newest first; what a print can be made of (presets, spools, printers, the slicer)."""
    from aurora import prt_downloads, prt_library, prt_library_job, prt_slice, prt_spools, prt_store
    user = me()
    await in_thread(prt_library.ensure, cfg, user)
    jobs = await in_thread(prt_library_job.last_by_model, cfg, user)
    root = prt_library.folder(cfg, user)
    items = await in_thread(prt_library.items, cfg, user)
    cols = await in_thread(lambda: {i["id"]: prt_library_job.colours(root / i["rel"]) for i in items})
    return {"models": [_public(i) | {"last_job": jobs.get(i["id"]), "colours": cols[i["id"]]} for i in items],
            "downloads": await in_thread(prt_downloads.manifest, cfg, user),
            "kinds": list(prt_library.KINDS), "library_url": str(cfg["AURORA_PRINT_LIBRARY_URL"] or ""),
            "limit_mb": prt_library.LIMIT // 2**20, "presets": prt_slice.presets(cfg),
            "spools": prt_spools.mine(cfg, user),
            "printers": [{"id": p["id"], "name": p["name"], "reachable": bool((p.get("reach") or {}).get("ok"))}
                         for p in prt_store.mine(cfg, user)],
            "slicer": await in_thread(prt_slice.available, cfg)}


@router.get("/v1/aurora/models3d/{mid}/thumb", dependencies=[Depends(auth)])
async def models_thumb(mid: str):
    """C1028: the model's picture (drawn once by Aurora, kept beside the models); 404 when it cannot be drawn."""
    from aurora import prt_library, prt_thumb
    item, _ = await in_thread(_errors, prt_library.get, cfg, me(), mid)
    p = await in_thread(prt_thumb.tile, cfg, me(), item)
    if p is None:
        raise HTTPException(status_code=404, detail="no picture of this model")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


def _painting(item: dict):
    """C1036: the model's prepared drawing (read once per file change); 404 when it cannot be drawn."""
    from aurora import prt_paint, prt_thumb
    try:
        return prt_paint.prepared(cfg, me(), item)
    except (prt_thumb.Unreadable, OSError, ValueError, MemoryError) as e:
        raise HTTPException(status_code=404, detail=f"no picture of this model ({type(e).__name__})") from None


@router.get("/v1/aurora/models3d/{mid}/paint", dependencies=[Depends(auth)])
async def models_paint(mid: str) -> dict:
    """C1036: which filaments (0-based: T0, T1, …) print some part of the model, and the project's colours.
    The first call reads the model (seconds for a large one); then it is kept beside the tiles."""
    from aurora import prt_library
    from aurora import prt_author
    item, path = await in_thread(_errors, prt_library.get, cfg, me(), mid)
    author = await in_thread(prt_author.read, path)                 # C1070: the author's own settings
    r, cols = await in_thread(_painting, item)
    return {"used": r.used, "colours": cols, "author": author}


@router.get("/v1/aurora/models3d/{mid}/colours.png", dependencies=[Depends(auth)])
async def models_colours(mid: str, c: str = ""):
    """C1036 (owner, 20 Dec): the model with each filament T_k in the colour `c` gives it (hex, comma-separated, in
    filament order; an empty one keeps the project's colour)."""
    from aurora import prt_library, prt_paint
    cols = c.split(",") if c else []
    if len(cols) > 16 or any(x and not prt_paint.HEX.fullmatch(x.strip()) for x in cols):
        raise HTTPException(status_code=422, detail="c: up to 16 colours like 1A2B3C, comma-separated")
    item, _ = await in_thread(_errors, prt_library.get, cfg, me(), mid)
    await in_thread(_painting, item)
    p = await in_thread(prt_paint.preview, cfg, me(), item, [x.strip() for x in cols])
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.post("/v1/aurora/models3d", dependencies=[Depends(auth)])
async def models_add(request: Request, name: str, kind: str = "unknown", source: str = "", author: str = "",
                     title: str = "", notes: str = "") -> dict:
    """A model the user downloaded: the file as the body, its licence as the user read it (query)."""
    from aurora import prt_library
    lic = {"kind": kind, "source": source, "author": author, "title": title, "notes": notes}
    inc = _errors(prt_library.Incoming, cfg, me(), name, lic)
    try:
        async for chunk in request.stream():
            _errors(inc.write, chunk)
        it = _errors(inc.commit)
    except BaseException:
        inc.abort()
        raise
    for new in await in_thread(prt_library.fresh, cfg, me()):   # told here (with any put in by hand), not by the round
        _tell(new)
    return {"model": _public(it)}


@router.post("/v1/aurora/models3d/lithophane", dependencies=[Depends(auth)])
async def models_lithophane(request: Request) -> dict:
    """🖼️ N191: a photo made into a lithophane (prt_lithophane), kept among the user's models as their own design.
    {name, data: base64, width_mm?, thin_mm?, thick_mm?, frame_mm?}"""
    import base64
    import re as _re
    from aurora import prt_library, prt_lithophane
    try:
        body = await request.json()
        data = base64.b64decode(str(body.get("data") or ""), validate=True)
    except ValueError:
        raise HTTPException(status_code=422, detail="{name, data: base64 of the photo}") from None
    try:
        model, facts = await in_thread(prt_lithophane.stl, data, body.get("width_mm", 100), body.get("thin_mm", 0.8),
                                       body.get("thick_mm", 3.0), body.get("frame_mm", 3.0))
    except prt_lithophane.Invalid as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    stem = _re.sub(r"[^\w .-]+", "", str(body.get("name") or "photo"))[:50].strip() or "photo"
    inc = _errors(prt_library.Incoming, cfg, me(), f"lithophane {stem}.stl",
                  {"kind": "own", "title": f"lithophane {stem}", "notes": "made by Aurora from the user's photo (N191)"})
    try:
        _errors(inc.write, model)
        it = _errors(inc.commit)
    except BaseException:
        inc.abort()
        raise
    return {"model": _public(it), "facts": facts}


@router.put("/v1/aurora/models3d/{mid}/licence", dependencies=[Depends(auth)])
async def models_licence(mid: str, request: Request) -> dict:
    from aurora import prt_library
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    return {"model": _public(await in_thread(_errors, prt_library.set_licence, cfg, me(), mid, body))}


@router.post("/v1/aurora/models3d/scan", dependencies=[Depends(admin_only)])
async def models_scan() -> dict:
    """aurora-rem's round: every user's new files (also put in by hand) told once, to their owner only."""
    from aurora import prt_downloads, prt_library, sys_context
    told = 0
    for user in everyone():
        with sys_context.acting_as(user):
            await in_thread(prt_downloads.manifest, cfg, user)   # what Aurora Desktop watches for this user
            for it in await in_thread(prt_library.fresh, cfg, user):
                _tell(it)
                told += 1
    return {"told": told}


@router.get("/v1/aurora/models3d/{mid}/file", dependencies=[Depends(auth)])
async def models_file(mid: str):
    """The model's own file, to keep or carry (owner, 20 Dec: «un export… su chiavetta USB»)."""
    from aurora import prt_library
    item, path = await in_thread(_errors, prt_library.get, cfg, me(), mid)
    return FileResponse(path, filename=item["name"], media_type="application/octet-stream")


@router.get("/v1/aurora/models3d/jobs/{jid}/plates/{n}/gcode", dependencies=[Depends(auth)])
async def models_job_gcode(jid: str, n: int):
    """A sliced plate's G-code, thumbnail included, under the name the printer would get: for a USB stick."""
    from aurora import prt_library_job
    job, d = await in_thread(_errors, prt_library_job.get, cfg, me(), jid)
    p = next((x for x in job.get("plates") or [] if x.get("n") == n), None)
    if p is None or not (d / p["gcode"]).is_file():
        raise HTTPException(status_code=404, detail="no such plate")
    return FileResponse(d / p["gcode"], filename=p["file"], media_type="application/octet-stream")


@router.post("/v1/aurora/models3d/{mid}/job", dependencies=[Depends(auth)])
async def models_job(mid: str, request: Request) -> dict:
    """Slice the model (seconds to minutes): the job with each plate's time, grams and layers."""
    from aurora import prt_library_job, prt_slice
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    ok = await in_thread(prt_slice.available, cfg)
    if not ok["ok"]:
        raise HTTPException(status_code=503, detail=ok["why"])
    return {"job": await in_thread(_errors, prt_library_job.make, cfg, me(), mid, body)}


@router.post("/v1/aurora/models3d/{mid}/precheck", dependencies=[Depends(auth)])
async def models_precheck(mid: str, request: Request) -> dict:
    """🔍 N196: the model checked before slicing (prt_precheck): the findings, each with its fix, nothing changed."""
    from aurora import prt_precheck, prt_thumb
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    try:
        return await in_thread(_errors, prt_precheck.check, cfg, me(), mid, body)
    except prt_thumb.Unreadable as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.post("/v1/aurora/models3d/{mid}/compare", dependencies=[Depends(auth)])
async def models_compare(mid: str, request: Request) -> dict:
    """⚖️ The model sliced in a few ways (prt_library_compare): time and grams side by side, each a job to send."""
    from aurora import prt_library_compare, prt_slice
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    ok = await in_thread(prt_slice.available, cfg)
    if not ok["ok"]:
        raise HTTPException(status_code=503, detail=ok["why"])
    return await in_thread(_errors, prt_library_compare.compare, cfg, me(), mid, body)


@router.post("/v1/aurora/models3d/jobs/{jid}/send", dependencies=[Depends(auth)])
async def models_send(jid: str, request: Request) -> dict:
    """Upload a plate to the user's printer, then an approval card: the print starts only when the user approves it."""
    from aurora import prt_library_job
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    body = body if isinstance(body, dict) else {}
    try:
        plate = int(body.get("plate") or 1)
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail="plate: a number") from None
    return await in_thread(_errors, prt_library_job.send, cfg, me(), jid, str(body.get("printer") or ""), plate,
                           body.get("options") if isinstance(body.get("options"), dict) else None)


# 🗑️ the trash (prt_trash; owner, 27 Dec: «eliminare i modelli… spostarlo nel cestino»): moved, never deleted, until
# the user's own «Elimina per sempre»
@router.delete("/v1/aurora/models3d/{mid}", dependencies=[Depends(auth)])
async def models_trash(mid: str) -> dict:
    from aurora import prt_trash
    return {"trashed": await in_thread(_errors, prt_trash.model, cfg, me(), mid)}


@router.get("/v1/aurora/models3d/trash", dependencies=[Depends(auth)])
async def trash_list() -> dict:
    from aurora import prt_trash
    return {"items": await in_thread(prt_trash.items, cfg, me())}


@router.post("/v1/aurora/models3d/trash/{tid}/restore", dependencies=[Depends(auth)])
async def trash_restore(tid: str) -> dict:
    from aurora import prt_trash
    return {"restored": await in_thread(_errors, prt_trash.restore, cfg, me(), tid)}


@router.delete("/v1/aurora/models3d/trash/{tid}", dependencies=[Depends(auth)])
async def trash_purge(tid: str) -> dict:
    from aurora import prt_trash
    return {"purged": await in_thread(_errors, prt_trash.purge, cfg, me(), tid)}
