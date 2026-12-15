# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The Autonomy panel (sys_autonomy): areas and levels, profiles, the daily line, the statistics, who may choose."""
from __future__ import annotations

import asyncio

from aurora import sys_config, sys_log
from fastapi import APIRouter, Depends, HTTPException, Request

from .core import BASE, _admin, auth, cfg, in_thread, log, plugin_host, user_of
from .users import admin_only

router = APIRouter()


def shown(user: str | None) -> set[str]:
    """The areas whose feature is there and working for this user (sys_autonomy.available)."""
    from aurora import sys_autonomy
    plugins = [p for p in plugin_host(user or _admin()).plugins(with_tools=False) if p.available]
    ready, social = {p.name for p in plugins}, any(p.manifest.get("social") for p in plugins)
    return {a for a in sys_autonomy.AREAS if sys_autonomy.available(a, ready, social)}


def _view(user: str | None) -> dict:
    from aurora import sys_autonomy, sys_ethics, sys_user_config
    ucfg = sys_user_config.for_user(BASE, user) if user else BASE      # the objects updated in place, not the proxy
    lv = sys_autonomy.levels(ucfg)
    admin = user is None or user == _admin()
    may = admin or sys_autonomy.policy(cfg).get("may_choose", {}).get(user, False)
    on = shown(user)
    areas = [{"id": a, "scope": scope, "levels": sorted(lvl), "level": lv[a],
              "mine": admin if scope == "machine" else may, "external": a in sys_autonomy.EXTERNAL}
             for a, (scope, lvl) in sys_autonomy.AREAS.items() if a in on]
    return {"user": user, "admin": admin, "may_choose": may, "areas": areas, "profile": sys_autonomy.profile_of(lv, on),
            "profiles": sys_autonomy.PROFILES, "exempt": sys_ethics.exempt(cfg),
            "groups": sys_autonomy.GROUPS, "always": sys_autonomy.ALWAYS}


@router.get("/v1/aurora/autonomy", dependencies=[Depends(auth)])
async def autonomy(request: Request, days: int = 14) -> dict:
    from aurora import sys_autonomy
    from aurora.sys_approvals import Approvals, auto_tools
    user = user_of(request)
    out = await in_thread(_view, user)               # C1006: the plugins' list hashes files: never on the loop
    out["days"] = sys_autonomy.days(cfg, max(1, min(days, 90)), None if out["admin"] else user, viewer=user)
    if out["admin"]:
        out["stats"] = await asyncio.to_thread(sys_autonomy.statistics, cfg, Approvals(cfg)._load(), auto_tools(cfg))
        from aurora.sys_users import Users
        try:
            users = [u["name"] for u in Users(BASE.base or BASE).list() if u["role"] != "admin"]
        except Exception:                                 # noqa: BLE001 — single-user: no users store
            users = []
        out["users"] = [{"name": u, **(await in_thread(_view, u))} for u in users]
    return out


@router.get("/v1/aurora/ethics/policy", dependencies=[Depends(admin_only)])
async def ethics_policy() -> dict:
    """Level B per user (N138): what the admin proposed, what root signed, and whether a signature is waited for."""
    from aurora import sys_ethics
    root = BASE.root
    proposed, signed = sys_ethics.proposed_policy(root), sys_ethics.signed_policy(root)
    return {"lift": sys_ethics.USER_LIFT, "rules": sorted(sys_ethics.LIFTABLE.values()), "proposed": proposed, "signed": signed,
            "pending": (root / sys_ethics.POLICY).exists() and proposed != signed, "exempt": sys_ethics.exempt(cfg),
            "sign": "sudo aurora-root sign"}


@router.put("/v1/aurora/ethics/policy", dependencies=[Depends(admin_only)])
async def ethics_policy_set(request: Request) -> dict:
    """{"users": {name: ["level_b"]}}: a proposal (level B's ceiling lifted for them); it holds once root signs it."""
    from aurora import sys_ethics
    from aurora.sys_users import Users
    body = await request.json()
    users = body.get("users")
    if not isinstance(users, dict):
        raise HTTPException(status_code=422, detail="users: {name: [rule]}")
    try:
        known = {u["name"] for u in Users(BASE.base or BASE).list() if u["role"] != "admin"}
    except Exception:                                 # noqa: BLE001 — single-user: nobody to lift a rule for
        known = set()
    unknown = sorted(set(users) - known)
    if unknown:
        raise HTTPException(status_code=422, detail=f"not users of this installation: {', '.join(unknown)}")
    bad = sorted({str(r) for rules in users.values() if isinstance(rules, list) for r in rules} - {sys_ethics.USER_LIFT})
    if bad:
        raise HTTPException(status_code=422, detail=f"only {sys_ethics.USER_LIFT!r} per user (rules 7 and 9), not: {', '.join(bad)}")
    clean = await asyncio.to_thread(sys_ethics.propose_policy, users, BASE.root)
    log.warning("ethics level B per user proposed by the admin: %s (holds after sudo aurora-root sign)", clean or "none")
    from .core import note
    note("ethics", "ethics.policy.proposed", {"users": clean})
    return {"proposed": clean, "pending": clean != sys_ethics.signed_policy(BASE.root), "sign": "sudo aurora-root sign"}


@router.put("/v1/aurora/autonomy", dependencies=[Depends(auth)])
async def autonomy_set(request: Request) -> dict:
    """{"profile": "careful|balanced|free"} or {"levels": {area: n}}, optional "user" (the admin choosing for a user).
    The machine's areas: the admin only; a user's own: the user if the admin lets them, else the admin."""
    from aurora import sys_autonomy, sys_user_config
    body = await request.json()
    me, admin = user_of(request), _admin()
    is_admin = me is None or me == admin
    target = str(body.get("user") or me or "") or None
    if target != me and not is_admin:
        raise HTTPException(status_code=403, detail="only the admin chooses for another user")
    choice = dict(sys_autonomy.PROFILES.get(str(body.get("profile")), {})) if body.get("profile") else {}
    choice.update({str(k): int(v) for k, v in (body.get("levels") or {}).items()})
    on = await in_thread(shown, target if target != admin else None)
    choice = {a: n for a, n in choice.items() if a in on}       # a profile leaves alone what is not there
    if not choice:
        raise HTTPException(status_code=422, detail="a profile or levels")
    if target and target != admin:                       # a user: only their own areas
        choice = {a: n for a, n in choice.items() if sys_autonomy.AREAS.get(a, ("machine",))[0] == "user"}
        if not is_admin and not sys_autonomy.policy(cfg).get("may_choose", {}).get(target, False):
            raise HTTPException(status_code=403, detail="the admin chooses your autonomy")
    elif not is_admin:
        raise HTTPException(status_code=403, detail="only the admin")
    try:
        machine, user = sys_autonomy.changes(choice)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    if machine:
        sys_config.write_env(sys_config.env_file_path(), machine)
    if user:
        from aurora import sys_users_layout
        if target and sys_users_layout.migrated(BASE.base or BASE):   # the user's own usr/<name>/.env
            sys_user_config.write(BASE.base or BASE, target, user)
        else:
            sys_config.write_env(sys_config.env_file_path(), user)
    specs = {s["key"]: s for s in sys_config.load_schema()["settings"]}
    # the API reads these settings at each action: reloaded here, in memory, instead of restarting aurora-api (a
    # restart per click left the page calling a server that was not back yet: the "" error, 2026-10-05)
    fresh = sys_config.load(sys_config.env_file_path())
    sys_user_config._cache.clear()                    # first: _view goes through that cache (a stale view otherwise)
    view = sys_config._view(fresh)                    # the admin's view, as the process holds it
    live = {id(c): c for c in (BASE, sys_config._cached) if c is not None}   # every live view, updated in place
    for c in list(live.values()):
        if c.base is not None:
            live[id(c.base)] = c.base
    for c in live.values():
        new = fresh if c.base is None else view
        c.values.update(new.values)
        c.raw.update(new.raw)
    sys_user_config._cache.clear()
    restart = sorted({svc for k in {**machine, **user} for svc in specs[k]["services"]} - {"aurora-api"})
    log.info("audit: autonomy of %s set by %s: %s", target or "the machine", me or "admin",
             ", ".join(f"{a}={n}" for a, n in choice.items()))
    sys_log.trace("api", "autonomy.change", {"user": target, "levels": choice})
    return {**(await in_thread(_view, target if target != admin else None)), "restart": restart}


@router.put("/v1/aurora/autonomy/may-choose", dependencies=[Depends(admin_only)])
async def autonomy_may_choose(request: Request) -> dict:
    """{"user", "allowed"}: whether a user chooses their own autonomy."""
    from aurora import sys_autonomy
    body = await request.json()
    user = str(body.get("user", ""))
    if not user:
        raise HTTPException(status_code=422, detail="user")
    p = sys_autonomy.set_may_choose(cfg, user, bool(body.get("allowed")))
    log.info("audit: %s may%s choose their autonomy", user, "" if body.get("allowed") else " not")
    return p
