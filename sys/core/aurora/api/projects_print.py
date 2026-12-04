# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ A project's models for a 3D printer (prj_print, ROADMAP N41): the list, and one zip per model; a print job
(prt_job, N180 phase B): sliced, downloaded for a USB stick, or sent to the user's printer for approval."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response

from .core import auth, cfg, in_thread, me

router = APIRouter()


@router.get("/v1/aurora/projects/{name}/cad", dependencies=[Depends(auth)])
def print_models(name: str) -> dict:
    from aurora import prj_print
    try:
        return {"models": prj_print.models(cfg, name)}
    except ValueError:
        raise HTTPException(status_code=404, detail="no such project") from None


@router.get("/v1/aurora/projects/{name}/cad/{model}/print.zip", dependencies=[Depends(auth)])
def print_zip(name: str, model: str, lang: str = "it") -> Response:
    from aurora import prj_print
    try:
        data = prj_print.bundle(cfg, name, model, lang)
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="no printable model") from None
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{name}-{model}-stampa3d.zip"'})


# ---- N180 phase B: a print job from a model (prt_job): sliced, downloaded for a USB stick, or sent for approval ----
def _job_errors(fn, *args):
    from aurora import prt_actions, prt_job, prt_net, prt_slice, prt_spools
    from aurora.prt_driver import PrinterError, Unreachable
    try:
        return fn(*args)
    except prt_slice.NotInstalled as e:
        raise HTTPException(status_code=503, detail=str(e)) from None
    except prt_slice.SliceError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except (prt_job.Invalid, prt_spools.Invalid) as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except prt_actions.NotFound:
        raise HTTPException(status_code=404, detail="unknown printer") from None
    except KeyError:
        raise HTTPException(status_code=404, detail="no such print job") from None
    except prt_net.Refused as e:
        raise HTTPException(status_code=409, detail=f"address refused: {e}") from None
    except Unreachable as e:
        raise HTTPException(status_code=503, detail=f"not reachable from this server: {e}") from None
    except PrinterError as e:
        raise HTTPException(status_code=502, detail=f"the printer said: {e}") from None
    except ValueError as e:
        raise HTTPException(status_code=404 if str(e) in ("bad name", "no such project") else 422,
                            detail=str(e)) from None


@router.get("/v1/aurora/projects/{name}/cad/{model}/job", dependencies=[Depends(auth)])
async def print_job_options(name: str, model: str) -> dict:
    """What a job can be made of: the model's parts, the presets per nozzle, the roles, the user's spools and printers,
    and whether the slicer runs here."""
    from aurora import prj_print, prt_job, prt_slice, prt_spools, prt_store
    models = _job_errors(prj_print.models, cfg, name)
    m = next((x for x in models if x["model"] == model), None)
    if m is None:
        raise HTTPException(status_code=404, detail="no printable model")
    return {"parts": m["parts"], "presets": prt_slice.presets(cfg), "roles": prt_job.roles(),
            "spools": prt_spools.mine(cfg, me()),
            "printers": [{"id": p["id"], "name": p["name"], "reachable": bool((p.get("reach") or {}).get("ok"))}
                         for p in prt_store.mine(cfg, me())],
            "slicer": await in_thread(prt_slice.available, cfg)}


@router.post("/v1/aurora/projects/{name}/cad/{model}/job", dependencies=[Depends(auth)])
async def print_job_make(name: str, model: str, request: Request) -> dict:
    """Slice a job (seconds to minutes): its record with the slicer's time, grams per spool and layers."""
    from aurora import prt_job, prt_slice
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    ok = await in_thread(prt_slice.available, cfg)
    if not ok["ok"]:
        raise HTTPException(status_code=503, detail=ok["why"])
    return {"job": await in_thread(_job_errors, prt_job.make, cfg, me(), name, model, body)}


@router.get("/v1/aurora/projects/{name}/jobs/{job}/usb.zip", dependencies=[Depends(auth)])
def print_job_usb(name: str, job: str, lang: str = "it") -> Response:
    from aurora import prt_job
    data, fname = _job_errors(prt_job.usb_zip, cfg, me(), name, job, lang)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.post("/v1/aurora/projects/{name}/jobs/{job}/send", dependencies=[Depends(auth)])
async def print_job_send(name: str, job: str, request: Request) -> dict:
    """Upload to the user's printer, then an approval card: the print starts only when the user approves it."""
    from aurora import prt_job
    try:
        body = await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    body = body if isinstance(body, dict) else {}
    return await in_thread(_job_errors, prt_job.send, cfg, me(), name, job, str(body.get("printer") or ""),
                           body.get("options") if isinstance(body.get("options"), dict) else None)
