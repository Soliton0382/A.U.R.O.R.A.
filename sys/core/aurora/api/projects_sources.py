# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔎 The source integrity audit of a project (kno_sources_audit, N206): run from the project's page («🔎 Verifica
fonti»), its last report read back, and whether a research project may be packaged for publishing (kno_sources_gate)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .core import auth, cfg, in_thread, log, pipeline

router = APIRouter()


def _root(name: str):
    from aurora import prj_run
    try:
        return prj_run.project_dir(cfg, name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@router.get("/v1/aurora/projects/{name}/audit-sources", dependencies=[Depends(auth)])
async def audit_last(name: str) -> dict:
    """The last report's summary (None before the first audit) and the publication gate's state."""
    from aurora import kno_sources_gate, kno_sources_report
    root = _root(name)
    last = await in_thread(kno_sources_report.last, root)
    try:
        gate = await in_thread(kno_sources_gate.gate, cfg, name)
    except (OSError, ValueError) as e:
        gate = {"required": False, "ok": True, "why": f"not read: {str(e)[:200]}", "warn": ""}
    return {"last": kno_sources_report.summary(last), "gate": gate}


@router.post("/v1/aurora/projects/{name}/audit-sources", dependencies=[Depends(auth)])
async def audit_run(name: str, request: Request) -> dict:
    """{paths?: [folders or files], roles?: false to skip the brick/context reading}: the audit run now (identifiers
    only leave; none for a «riservato» project), its report written in docs/, the ledger seeded."""
    from aurora import kno_sources_audit, kno_sources_report
    _root(name)
    body = await request.json() if (await request.body()) else {}
    body = body if isinstance(body, dict) else {}
    p = pipeline() if body.get("roles") is not False else None
    try:
        r = await in_thread(lambda: kno_sources_audit.audit(cfg, name, pipeline=p, **kno_sources_audit.args(body)))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    log.info("audit: source audit of project %s: %s sources, %s", name, r["total"],
             ", ".join(f"{k} {v}" for k, v in r["counts"].items()))
    return {"summary": kno_sources_report.summary(r), "report": r.get("report", ""), "status": r["status"],
            "seconds": r["seconds"]}
