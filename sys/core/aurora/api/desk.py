# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖥️ N157 stage 3b: the owner's phone and root's desktop verifier, with Aurora as the postman (aurora/desk_post.py).
Only the admin (the owner): their phone pairs, approves, and asks. Aurora carries what both sides sign and checks
nothing a signature does not already check — she cannot change it unseen."""
from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path

from aurora import desk_post, sys_lang, sys_line
from fastapi import APIRouter, Depends, HTTPException, Request

from .core import BASE, cfg, log, note
from .users import admin_only

router = APIRouter()
ROOTS = Path(__file__).resolve().parents[2] / "desk" / "attest_roots.json"
_last_offer = [0.0]


def _status() -> Path:
    return (BASE.base or BASE).path("AURORA_STATUS_DIR")


def _ask(msg: dict) -> dict:
    try:
        return desk_post.ask(msg)
    except OSError as e:
        raise HTTPException(status_code=503, detail=f"the desktop verifier does not answer ({str(e)[:80]})") from None


def tick() -> None:
    """From the owner's line (api/line): at most once a minute, the pairing offered when `desk pair` made a new key;
    once a week, the attestation roots and the revocation list checked. Never raises."""
    now = time.time()
    if now - _last_offer[0] < 60:
        return
    _last_offer[0] = now
    try:
        hello = desk_post.ask({"op": "hello"}, timeout=3)
        if desk_post.offer(_status(), hello, lambda ev: sys_line.post(ev, cfg)):
            log.info("audit: desk: the verifier's public key offered to the owner's phone (install %s)", hello["install"])
        if desk_post.confirm(_status(), hello, lambda ev: sys_line.post(ev, cfg)):
            log.info("audit: desk: root trusts the phone's key: the phone told (install %s)", hello["install"])
    except OSError:
        pass                                             # no verifier on this machine (or not yet installed)
    if desk_post.due(_status()) and not any(t.name == "desk-attest" for t in threading.enumerate()):
        threading.Thread(target=lambda: desk_post.watch(_status(), ROOTS, lambda ev, p: note("desk", ev, p)),
                         daemon=True, name="desk-attest").start()


@router.post("/v1/aurora/desk/phone", dependencies=[Depends(admin_only)])
async def phone(request: Request) -> dict:
    """{"install", "chain": [base64 DER]}: the phone's attested key, left for `sudo aurora-root desk phone`."""
    body = await request.json()
    hello = await asyncio.to_thread(_ask, {"op": "hello"})
    if not isinstance(body, dict) or body.get("install") != hello.get("install"):
        raise HTTPException(status_code=409, detail="not this installation's pairing")
    try:
        await asyncio.to_thread(desk_post.save_phone, _status(), body["install"], body.get("chain"))
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    log.info("audit: desk: the phone's key received (%d certificates): root checks it", len(body["chain"]))
    return {"ok": True, "next": "sudo aurora-root desk phone"}


@router.post("/v1/aurora/desk/answer", dependencies=[Depends(admin_only)])
async def answer(request: Request) -> dict:
    """{"number", "rho"}: the phone's approval, handed to the verifier as it came."""
    body = await request.json()
    n, rho = (body or {}).get("number"), (body or {}).get("rho")
    if not isinstance(n, int) or isinstance(n, bool) or not isinstance(rho, str) or not 0 < len(rho) <= 512:
        raise HTTPException(status_code=422, detail="number (integer) and rho (hex)")
    plan, decline = (body or {}).get("plan") is True, (body or {}).get("decline") is True
    op = ("plan_decline" if decline else "plan_answer") if plan else "answer"      # N178: the phone says which R it was
    out = await asyncio.to_thread(_ask, {"op": op, "number": n, "rho": rho})
    log.info("audit: desk: approval %d → %s", n, out.get("status"))
    if out.get("status") == "not_delivered":            # approved, but nobody on the PC to do it: said, not hidden
        note("desk", "desk.done", {"text": sys_lang.say("🖥️ Approvata, ma l'esecutore sul PC non è collegato: non è successo niente.",
                                               "🖥️ Approved, but the runner on the PC is not connected: nothing happened.")})
    return {"status": out.get("status"), **({"why": out["why"]} if "why" in out else {})}


@router.get("/v1/aurora/desk/now", dependencies=[Depends(admin_only)])
async def now() -> dict:
    """The run the chat's bar shows (PRED_N157_BAR): waiting for the phone, its step, or not busy."""
    from aurora import desk_run
    return desk_run.now()


@router.get("/v1/aurora/desk/status/{number}", dependencies=[Depends(admin_only)])
async def status(number: int) -> dict:
    """What the runner reported for a run: step k of n, its name, running / done / stopped (filtered by root)."""
    return await asyncio.to_thread(_ask, {"op": "status", "number": number})


@router.post("/v1/aurora/desk/request", dependencies=[Depends(admin_only)])
async def request_run(request: Request) -> dict:
    """{"id", "values"}: a procedure asked of the verifier; when it needs the owner, R goes to their phone."""
    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("id"), str) or not isinstance(body.get("values"), dict):
        raise HTTPException(status_code=422, detail="id (text) and values (object)")
    out = await asyncio.to_thread(_ask, {"op": "request", "id": body["id"], "values": body["values"]})
    if out.get("status") == "approve":
        await asyncio.to_thread(sys_line.post, desk_post.approve_event(out), cfg)
        log.info("audit: desk: %s asked, approval %d sent to the phone", body["id"][:80], out["number"])
        return {"status": "approve", "number": out["number"]}
    return {k: out[k] for k in ("status", "why", "sha256") if k in out}


# ---- N178: free plans (a session on an app, its table, a plan for the phone) ------------------------------------------
@router.post("/v1/aurora/desk/plan/open", dependencies=[Depends(admin_only)])
async def plan_open(request: Request) -> dict:
    """{"exe", "pointer"?, "target"?}: root opens a session on an app it allows; the runner reads it and sends root the
    table (then GET /desk/plan/{session})."""
    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("exe"), str):
        raise HTTPException(status_code=422, detail="exe (text), pointer (bool), target (virtual|desktop)")
    msg = {"op": "plan_open", "exe": body["exe"], "pointer": body.get("pointer", False) is True,
           "target": body.get("target", "virtual") if body.get("target") in ("virtual", "desktop") else "virtual"}
    out = await asyncio.to_thread(_ask, msg)
    log.info("audit: desk: plan session on %s (%s, mouse %s) → %s", msg["exe"][:80], msg["target"], msg["pointer"],
             out.get("status"))
    return out


@router.get("/v1/aurora/desk/plan/{session}", dependencies=[Depends(admin_only)])
async def plan_table(session: int) -> dict:
    """The session's table (id and numbered lines), the last plan's outcome and the table it left."""
    return await asyncio.to_thread(_ask, {"op": "plan_table", "session": session})


@router.post("/v1/aurora/desk/plan/request", dependencies=[Depends(admin_only)])
async def plan_request(request: Request) -> dict:
    """{"table_id", "plan"}: root classifies the plan with its own code; when allowed, R goes to the owner's phone."""
    body = await request.json()
    if not isinstance(body, dict) or not isinstance(body.get("table_id"), str) or not isinstance(body.get("plan"), str):
        raise HTTPException(status_code=422, detail="table_id (text) and plan (text)")
    out = await asyncio.to_thread(_ask, {"op": "plan_request", "table_id": body["table_id"], "plan": body["plan"]})
    if out.get("status") == "approve":
        await asyncio.to_thread(sys_line.post, desk_post.approve_event(out), cfg)
        log.info("audit: desk: plan %d sent to the phone", out["number"])
        return {"status": "approve", "number": out["number"]}
    return {k: out[k] for k in ("status", "why") if k in out}
