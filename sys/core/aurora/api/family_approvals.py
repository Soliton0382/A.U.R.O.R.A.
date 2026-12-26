# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The parent's approvals (ROADMAP N197 F3a, decision 7): a minor's held action whose level is «the parent decides»
waits in the minor's own approvals, and only the admin decides it, here — listed for every minor, decided as that
minor's work (their plugin host, their log) with the parent's mark, which the minor's door lets through once."""
from __future__ import annotations

from aurora import sys_age, sys_age_gate, sys_context
from fastapi import APIRouter, Depends, HTTPException

from .core import cfg, log, me
from .users import _users, admin_only

router = APIRouter()


def _minor(name: str) -> dict:
    u = _users().by_name(name)
    if u is None or u["role"] == "admin" or not sys_age.of(cfg.base or cfg, u["name"])["minor"]:
        raise HTTPException(status_code=404, detail="no such minor")
    return u


@router.get("/v1/aurora/family/approvals", dependencies=[Depends(admin_only)])
def family_approvals() -> list[dict]:
    """The pending held actions of every minor that their parent decides."""
    from aurora.sys_approvals import Approvals
    out = []
    if not _users().path.exists():
        return out
    for u in _users().list():
        if u["role"] == "admin" or not sys_age.of(cfg.base or cfg, u["name"])["minor"]:
            continue
        with sys_context.acting_as(u["name"]):
            out += [{**a, "user": u["name"]} for a in Approvals(cfg).list("pending")
                    if a.get("kind") == "tool_call" and (a.get("action") or {}).get("parent")]
    return out


@router.post("/v1/aurora/family/approvals/{name}/{approval_id}/{decision}", dependencies=[Depends(admin_only)])
def family_decide(name: str, approval_id: str, decision: str) -> dict:
    """The parent approves or rejects a minor's held action: run as the minor's work, the door told it was decided."""
    u = _minor(name)
    from .agents import decide
    parent = me()
    with sys_context.acting_as(u["name"]):
        token = sys_age_gate.PARENT_OK.set(True)
        try:
            out = decide(approval_id, decision)
        finally:
            sys_age_gate.PARENT_OK.reset(token)
    log.info("audit: %s's held action %s %s by the parent %s", u["name"], approval_id, out.get("status"), parent)
    return {**out, "user": u["name"]}
