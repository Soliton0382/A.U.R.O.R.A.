# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ Each user's own 3D printers (N180 phase A: prt_store, prt_actions): add, change, remove, check from here, the
state and the files, start (through the user's approval), pause, resume, stop; the admin's read-only list of who has
which printer (never a code); each user's filament spools (prt_spools), the admin seeing only how many. Every
route serves only the caller's own printers and spools: another user's id is not found."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .core import auth, cfg, everyone, in_thread, me
from .users import admin_only

router = APIRouter()


def _who():
    return me()


async def _body(request: Request) -> dict:
    try:
        body = await request.json() if request.headers.get("content-length", "0") != "0" else {}
    except ValueError:
        raise HTTPException(status_code=422, detail="a JSON object") from None
    if not isinstance(body, dict):
        raise HTTPException(status_code=422, detail="a JSON object")
    return body


def _run(fn, *args):
    """A driver's call with its errors said as HTTP: not found, refused address, unreachable, the printer's no."""
    from aurora import prt_actions, prt_net
    from aurora.prt_driver import PrinterError, Unreachable
    try:
        return fn(*args)
    except prt_actions.NotFound:
        raise HTTPException(status_code=404, detail="unknown printer") from None
    except prt_net.Refused as e:
        raise HTTPException(status_code=409, detail=f"address refused: {e}") from None
    except Unreachable as e:
        raise HTTPException(status_code=503, detail=f"not reachable from this server: {e}") from None
    except PrinterError as e:
        raise HTTPException(status_code=502, detail=f"the printer said: {e}") from None
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.get("/v1/aurora/printers", dependencies=[Depends(auth)])
def printers_list() -> dict:
    from aurora import prt_driver, prt_store
    return {"printers": prt_store.mine(cfg, _who()),
            "drivers": [{"id": k, "label": v.label} for k, v in prt_driver.drivers().items()]}


@router.get("/v1/aurora/printers/all", dependencies=[Depends(admin_only)])
def printers_everyone() -> dict:
    from aurora import prt_spools, prt_store
    users = everyone()
    return {"printers": prt_store.everyone(cfg, users), "spools": prt_spools.counts(cfg, users)}


@router.get("/v1/aurora/printers/allowed", dependencies=[Depends(admin_only)])
def printers_allowed() -> dict:
    """C898 (N176 L5): the LAN addresses the admin approved for the other users' printers (before /{pid}: its name)."""
    from aurora import prt_policy
    return {"addresses": prt_policy.allowed(cfg)}


@router.put("/v1/aurora/printers/allowed", dependencies=[Depends(admin_only)])
async def printers_allowed_set(request: Request) -> dict:
    from aurora import prt_policy
    try:
        return {"addresses": await in_thread(prt_policy.set_allowed, cfg, (await _body(request)).get("addresses"))}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


@router.get("/v1/aurora/printers/slicer", dependencies=[Depends(auth)])
async def printers_slicer() -> dict:
    """N180 C: which slicer version prints for the services' account (or how to install it); the admin also sees the
    latest release, the trial of a newer one and the versions known to work."""
    from aurora import prt_update
    from .core import _admin
    s = await in_thread(prt_update.status, cfg)
    return s if me() == _admin() else {k: s[k] for k in ("active", "ok", "why", "account", "install")}


_slicer_check: list = []


@router.post("/v1/aurora/printers/slicer/check", dependencies=[Depends(admin_only)])
def printers_slicer_check(if_due: bool = False) -> dict:
    """The weekly check of the slicer's releases (svc_rem's daily round asks with if_due: a week passed since the last,
    whenever Aurora is on — N139), in the background: the trial of a new version takes minutes."""
    import threading
    from aurora import prt_update, sys_config
    real = sys_config.get()
    if if_due and not prt_update.due(real):
        return {"started": False, "why": "checked less than a week ago"}
    if any(t.is_alive() for t in _slicer_check):
        return {"started": False, "why": "a check is running"}

    def propose(cand: dict) -> str:
        from aurora.sys_approvals import Approvals
        title, text, preview, action = prt_update.proposal(cand)
        return Approvals(real).request("slicer_switch", "external", title, text, preview, action)["id"]

    def job() -> None:
        from .core import log, note
        try:
            out = prt_update.check(real, propose=propose, tell=lambda ev, p: note("printers", ev, p))
            log.info("audit: slicer check: %s", out.get("status"))
        except Exception:                                   # noqa: BLE001 — logged, the next round tries again
            log.exception("slicer check")
    _slicer_check[:] = [threading.Thread(target=job, daemon=True, name="slicer-check")]
    _slicer_check[0].start()
    return {"started": True}


@router.get("/v1/aurora/spools", dependencies=[Depends(auth)])
def spools_list() -> dict:
    from aurora import prt_spools
    return {"spools": prt_spools.mine(cfg, _who())}


async def _spool(sid: str | None, request: Request) -> dict:
    from aurora import prt_spools
    try:
        return {"spool": prt_spools.save(cfg, _who(), await _body(request), sid)}
    except prt_spools.Invalid as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown spool") from None


@router.post("/v1/aurora/spools", dependencies=[Depends(auth)])
async def spools_add(request: Request) -> dict:
    return await _spool(None, request)


@router.post("/v1/aurora/spools/sync", dependencies=[Depends(auth)])
async def spools_sync(request: Request) -> dict:
    """«🔄 Leggi dalla stampante» (owner, 20 Dec): the multi-material unit of each of the caller's printers (or the one
    named) read now — a read: nothing moves — and the spools updated; a printer that cannot be read says why."""
    from aurora import prt_actions, prt_store
    user, want = _who(), str((await _body(request)).get("printer") or "")
    out = []
    for rec in prt_store.mine(cfg, user):
        if want and rec["id"] != want:
            continue
        try:
            got = await in_thread(_run, prt_actions.read_slots, cfg, user, rec["id"])
            out.append({"printer": rec["id"], "name": rec.get("name"), "ok": True, **got})
        except HTTPException as e:
            out.append({"printer": rec["id"], "name": rec.get("name"), "ok": False, "error": e.detail})
    if want and not out:
        raise HTTPException(status_code=404, detail="unknown printer")
    return {"printers": out}


@router.get("/v1/aurora/spools/usage", dependencies=[Depends(auth)])
def spools_usage() -> dict:
    """The printers' prints already looked at (prt_usage): counted off which spools, or why not."""
    from aurora import prt_usage
    return {"prints": prt_usage.ledger(cfg, _who())}


@router.put("/v1/aurora/spools/{sid}", dependencies=[Depends(auth)])
async def spools_change(sid: str, request: Request) -> dict:
    return await _spool(sid, request)


@router.delete("/v1/aurora/spools/{sid}", dependencies=[Depends(auth)])
def spools_remove(sid: str) -> dict:
    from aurora import prt_spools
    if not prt_spools.delete(cfg, _who(), sid):
        raise HTTPException(status_code=404, detail="unknown spool")
    return {"removed": sid}


async def _saved(pid: str | None, body: dict) -> dict:
    from aurora import prt_actions, prt_store
    user = _who()
    try:
        rec = prt_store.save(cfg, user, body, pid)
    except prt_store.Invalid as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown printer") from None
    from aurora import prt_driver
    prt_driver.forget(user, rec["id"])                    # a changed record: its old connection closed
    try:                                                  # «raggiungibile da qui?» at save time; saved either way
        await in_thread(prt_actions.check, cfg, user, rec["id"])
    except Exception:                                     # noqa: BLE001 — the check never undoes the save
        pass
    return {"printer": next(p for p in prt_store.mine(cfg, user) if p["id"] == rec["id"])}


@router.post("/v1/aurora/printers", dependencies=[Depends(auth)])
async def printers_add(request: Request) -> dict:
    return await _saved(None, await _body(request))


@router.put("/v1/aurora/printers/{pid}", dependencies=[Depends(auth)])
async def printers_change(pid: str, request: Request) -> dict:
    return await _saved(pid, await _body(request))


@router.delete("/v1/aurora/printers/{pid}", dependencies=[Depends(auth)])
def printers_remove(pid: str) -> dict:
    from aurora import prt_driver, prt_store
    if not prt_store.delete(cfg, _who(), pid):
        raise HTTPException(status_code=404, detail="unknown printer")
    prt_driver.forget(_who(), pid)
    return {"removed": pid}


@router.post("/v1/aurora/printers/{pid}/check", dependencies=[Depends(auth)])
async def printers_check(pid: str) -> dict:
    from aurora import prt_actions
    return {"reach": await in_thread(_run, prt_actions.check, cfg, _who(), pid)}


@router.get("/v1/aurora/printers/{pid}/status", dependencies=[Depends(auth)])
async def printers_status(pid: str) -> dict:
    from aurora import prt_actions, prt_tlcap, sys_context
    st = await in_thread(_run, prt_actions.status, cfg, _who(), pid)
    # C1027: where the state is read, Aurora keeps her own frames of the print (in the background: never slower)
    sys_context.start(prt_tlcap.observe, cfg, _who(), pid, st, name=f"prt-observe-{pid}")
    # owner, 20 Dec: the filaments of the job printing now (the «In stampa» tab; the slot in use is in st["slots"])
    from aurora import prt_usage
    going = st.get("state") in prt_usage.PRINTING and st.get("file")
    return {"status": st, "using": await in_thread(prt_usage.now_using, cfg, _who(), st["file"]) if going else []}


@router.get("/v1/aurora/printers/{pid}/files", dependencies=[Depends(auth)])
async def printers_files(pid: str) -> dict:
    from aurora import prt_actions
    return {"files": await in_thread(_run, prt_actions.files, cfg, _who(), pid)}


@router.post("/v1/aurora/printers/{pid}/start", dependencies=[Depends(auth)])
async def printers_start(pid: str, request: Request) -> dict:
    """Never sent now: an approval card (📬 Approvals); the print starts when the user approves it."""
    from aurora import prt_actions
    body = await _body(request)
    return _run(prt_actions.request_start, cfg, _who(), pid, body)


@router.post("/v1/aurora/printers/{pid}/{what}", dependencies=[Depends(auth)])
async def printers_command(pid: str, what: str) -> dict:
    """Pause, resume, stop: at once, no approval (they make things safer)."""
    from aurora import prt_actions
    if what not in ("pause", "resume", "stop"):
        raise HTTPException(status_code=404, detail="unknown command")
    return {"done": what, **await in_thread(_run, prt_actions.command, cfg, _who(), pid, what)}
