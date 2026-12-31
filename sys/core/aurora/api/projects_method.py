# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧪 A project's profile and verification method (prj_method, N203), and its row in the atlas (prj_atlas): chosen
in the creation form (api/projects.project_new calls checked and applied), shown and changed on the project's page."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .core import auth, cfg, in_thread, log, plugin_host

router = APIRouter()


def checked(body: dict) -> dict:
    """The creation form's profile, method and atlas flag, validated BEFORE the project is made (400 when wrong)."""
    from aurora import prj_method
    try:
        return prj_method.parse(body)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None


def applied(name: str, spec: dict, description: str = "", body: dict | None = None) -> dict:
    """After project_create: with the form's `body`, how Aurora handles it (prj_policy: models, publish, chosen in the
    same form); the method kept in policy.json; with «atlas», the project's row in the atlas (the atlas project made
    first when there is none). {"policy"?, "method", "atlas"?}."""
    from aurora import prj_atlas, prj_method, prj_policy
    out = {}
    if body is not None:
        out["policy"] = prj_policy.save(cfg, name, {"models": body.get("models"),
                                                    "publish": body.get("publish") not in (False, "no")})
    out["method"] = prj_method.save(cfg, name, spec)
    if spec.get("atlas") and name != prj_atlas.ATLAS:
        if not prj_atlas.exists(cfg):
            made = plugin_host().call("projects", "project_create", {
                "name": prj_atlas.ATLAS, "description": "Atlas: an index of the related projects' results"})
            log.info("audit: atlas project created for %s (%s)", name, "ok" if made.get("ok") else "failed")
        try:
            out["atlas"] = prj_atlas.track(cfg, name, description, spec["profile"],
                                           prj_policy.load(cfg, name)["riservato"])
        except (OSError, ValueError) as e:                 # the project stays made: the atlas's failure said
            out["atlas"] = {"tracked": False, "why": str(e)[:200]}
    return out


@router.get("/v1/aurora/project-methods", dependencies=[Depends(auth)])
def methods() -> dict:
    """The profiles, the rules and each profile's preset: what the creation form and the project's page show."""
    from aurora import prj_method
    return prj_method.catalog()


def _project(name: str) -> None:
    from aurora import prj_run
    try:
        prj_run.project_dir(cfg, name)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


@router.get("/v1/aurora/projects/{name}/method", dependencies=[Depends(auth)])
def method_get(name: str) -> dict:
    from aurora import prj_method
    _project(name)
    return prj_method.load(cfg, name)


@router.put("/v1/aurora/projects/{name}/method", dependencies=[Depends(auth)])
async def method_set(name: str, request: Request) -> dict:
    """{"profile"?, "method"?: {"rules", "extra"}, "atlas"?}: only what it names changes (a profile changed without a
    method: its preset). Atlas turned on: the row written now."""
    from aurora import prj_method
    _project(name)
    body = await request.json()
    try:
        before = prj_method.load(cfg, name)
        out = prj_method.save(cfg, name, body if isinstance(body, dict) else {})
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    log.info("audit: project %s method: %s, %d rules, atlas %s", name, out["profile"], len(out["method"]["rules"]),
             out["atlas"])
    if out["atlas"] and not before["atlas"]:
        out = {**out, **{"tracked": (await in_thread(applied, name, out)).get("atlas")}}
    return out
