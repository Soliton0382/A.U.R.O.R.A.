# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A person's own: the API keys of their programs, and their interface — the menu's style, the theme, the date's form, the language, pins and tiles, and the
first run's welcome seen once (moved out of api/users.py: the module size rule)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import sys_lang
from .core import BASE, _admin, auth, cfg, devices, log, me
from .core_guard import confirm_again

router = APIRouter()


# the menu's style, the pinned pages and the colours (owner, 15 Oct: «leghiamo le configurazioni agli utenti e non ai
# device»)
PREFS = {"style": ("completo", "essenziale", "misto"),
         "theme": ("aurora", "notte", "oceano", "foresta", "tramonto", "chiaro", "contrasto"),
         # how dates are written (owner, 19 Oct: «la selezione del tipo di formato della data, sai dd-mm-aaaa o mm-dd-aaaa»)
         "date_format": ("dd/mm/yyyy", "dd-mm-yyyy", "mm/dd/yyyy", "mm-dd-yyyy", "yyyy-mm-dd"),
         # the interface's language (owner, 9 Nov: it went back to Italian on another device: it lived in one browser)
         "lang": sys_lang.available()}                   # N181: the tables present in webui/i18n


def _prefs_file():
    return (BASE.base or BASE).path("AURORA_STATUS_DIR") / "ui_prefs.json"


def _prefs() -> dict:
    import json
    try:
        return json.loads(_prefs_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@router.put("/v1/aurora/me/prefs", dependencies=[Depends(auth)])
async def my_prefs(request: Request) -> dict:
    """{"style"?, "theme"?, "date_format"?, "lang"?, "pins"?, "tiles"?}: only what is sent changes; a value out of its
    list is refused."""
    import json
    import re
    body = await request.json()
    mine = dict(_prefs().get(me() or "", {}))
    for key, allowed in PREFS.items():
        if key in body:
            if body[key] not in allowed:
                raise HTTPException(status_code=422, detail=f"{key}: one of {allowed}")
            mine[key] = body[key]
    if "pins" in body:
        pins = body["pins"] if isinstance(body["pins"], list) else []
        if not all(isinstance(x, str) and re.fullmatch(r"[a-z][a-z0-9_-]{0,40}", x) for x in pins):
            raise HTTPException(status_code=422, detail="pins: page ids")
        mine["pins"] = list(dict.fromkeys(pins))[-8:]
    if "tiles" in body:                              # Oggi's tiles: their order and the hidden ones (today_edit.js)
        tiles = body["tiles"] if isinstance(body["tiles"], dict) else {}
        lists = [tiles.get("order", []), tiles.get("off", [])]
        if not all(isinstance(x, list) and len(x) <= 80 for x in lists) or not all(   # a tile, or a page ("page:<id>")
                isinstance(x, str) and re.fullmatch(r"(page:)?[a-z][a-z0-9_-]{0,40}", x) for x in lists[0] + lists[1]):
            raise HTTPException(status_code=422, detail="tiles: {order: [ids], off: [ids]}")
        mine["tiles"] = {"order": list(dict.fromkeys(lists[0])), "off": list(dict.fromkeys(lists[1]))}
    allp = {**_prefs(), me() or "": mine}
    f = _prefs_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(allp), encoding="utf-8")
    return mine


# the first run's five screens (ROADMAP 107): seen once per person, on any device; the Appearance dialog opens them again
def _welcome_file():
    return (BASE.base or BASE).path("AURORA_STATUS_DIR") / "welcomed.json"


def _welcomed() -> dict:
    import json
    try:
        return json.loads(_welcome_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@router.post("/v1/aurora/me/welcomed", dependencies=[Depends(auth)])
def welcomed() -> dict:
    import json
    import time
    seen = {**_welcomed(), me() or "": time.time()}
    f = _welcome_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(seen), encoding="utf-8")
    return {"welcomed": True}


# ---- the user's own API keys (Chatbox, LibreChat...: an OpenAI-compatible client works as this user) ------------
@router.get("/v1/aurora/me/keys", dependencies=[Depends(auth)])
def my_keys() -> dict:
    who = me()
    keys = [d for d in devices.list() if d.get("kind") == "api" and (d.get("user") or _admin()) == who]
    domain, port = cfg["AURORA_DOMAIN"], cfg["AURORA_HTTPS_PORT"]
    return {"keys": keys, "base_url": f"https://{domain}{'' if port == 443 else f':{port}'}/v1", "model": "aurora"}


@router.post("/v1/aurora/me/keys", dependencies=[Depends(auth)])
async def my_key_new(request: Request) -> dict:
    """{"name", "password", "code"?}: a key for one program; shown only now, kept only as a hash; it works as this
    user. The password (and the authenticator's code) again first (C570: a session left open made a key that outlives
    it)."""
    body = await request.json()
    confirm_again(request, body)
    name = str(body.get("name", "")).strip()[:60] or "API"
    token, rec = devices.register(name, "api key", user=me(), kind="api")
    log.info("audit: %s created an API key (%s)", me(), rec["id"])
    return {"key": token, **rec}


@router.delete("/v1/aurora/me/keys/{key_id}", dependencies=[Depends(auth)])
def my_key_revoke(key_id: str) -> dict:
    who = me()
    d = next((x for x in devices.list() if x["id"] == key_id and x.get("kind") == "api"), None)
    if d is None or (d.get("user") or _admin()) != who:
        raise HTTPException(status_code=404, detail="unknown key")
    devices.revoke(key_id)
    log.info("audit: %s revoked an API key (%s)", who, key_id)
    return {"revoked": key_id}
