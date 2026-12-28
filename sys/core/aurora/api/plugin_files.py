# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A plugin's files the owner handles: its icon (set by the admin, seen by everyone) and the deleted plugins' trash
(moved out of api/agents.py: the module size rule; listed before agents in MODULES, see below)."""
from __future__ import annotations

import base64

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response

from .core import _admin, auth, cfg, log, me, plugin_host
from .users import admin_only

router = APIRouter()


# registered before api/agents (MODULES): its route /plugins/{name}/{action} would take «icon» as an action (C457)
@router.post("/v1/aurora/plugins/{name}/icon", dependencies=[Depends(admin_only)])   # seen by everyone (C457)
async def plugin_icon_set(name: str, request: Request) -> dict:
    """The owner changes a plugin's icon: {"data": base64 image} or {"url": "https://..."} (checked,
    made a 64x64 PNG)."""
    import io
    from PIL import Image
    p = next((x for x in plugin_host().plugins(with_tools=False) if x.name == name), None)
    if p is None:
        raise HTTPException(status_code=404, detail="unknown plugin")
    body = await request.json()
    try:
        if body.get("url"):
            url = str(body["url"])
            if not url.startswith("https://"):
                raise ValueError("only https:// links")
            from aurora import net_public                # C426: never this machine, the LAN only for the admin
            from .core import _admin, me
            raw = net_public.request("GET", url, lan=me() == _admin(), timeout=20).content
        else:
            raw = base64.b64decode(body.get("data", ""), validate=True)
        if len(raw) > 5 * 1024 * 1024:
            raise ValueError("image larger than 5 MB")
        from aurora import sec_filecheck                 # C1172: the antivirus before the decoder reads it
        sec_filecheck.avscan(cfg, f"{name} icon", raw)
        img = Image.open(io.BytesIO(raw))
        img.load()
        img = img.convert("RGBA")
        img.thumbnail((64, 64))
        canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        canvas.paste(img, ((64 - img.width) // 2, (64 - img.height) // 2))
        mine = cfg.path("AURORA_STATUS_DIR") / "plugins" / "icons"       # user data: the plugin's own icon stays
        mine.mkdir(parents=True, exist_ok=True)
        canvas.save(mine / f"{name}.png")
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"not a usable image: {e}")
    log.info("audit: icon of plugin %s changed", name)
    return {"name": name, "icon": f"/v1/aurora/plugins/{name}/icon"}


@router.get("/v1/aurora/plugins-trash", dependencies=[Depends(auth)])
def plugins_trash() -> list[dict]:
    """The deleted plugins, newest first: the admin's."""
    from aurora import plg_trash
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin")
    return plg_trash.trashed(cfg)


@router.post("/v1/aurora/plugins-trash/{item}/purge", dependencies=[Depends(auth)])
def plugins_purge(item: str) -> dict:
    from aurora import plg_trash
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin")
    try:
        return plg_trash.purge(cfg, item)
    except plg_trash.TrashError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@router.post("/v1/aurora/plugins-trash/{item}/restore", dependencies=[Depends(auth)])
def plugins_restore(item: str) -> dict:
    from aurora import plg_trash
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin")
    try:
        return plg_trash.restore(cfg, item)
    except plg_trash.TrashError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


ICON_DEFAULT = {"tool": "🛠️", "connector": "🔌", "service": "🛰️", "trigger": "⚡"}


def _icon_version(p) -> int:
    """Changes only when the icon does: the browser keeps it otherwise (the Plugins page loaded every icon again)."""
    for f in (cfg.path("AURORA_STATUS_DIR") / "plugins" / "icons" / f"{p.name}.png", p.folder / "icon.png"):
        if f.is_file():
            return int(f.stat().st_mtime)
    return 0


@router.get("/v1/aurora/plugins/{name}/icon", dependencies=[Depends(auth)])
def plugin_icon(name: str):
    """The owner's icon (user data, AURORA_STATUS_DIR/plugins/icons), else the plugin's own icon.png, else one for its kind."""
    p = next((x for x in plugin_host().plugins(with_tools=False) if x.name == name), None)
    if p is None:
        raise HTTPException(status_code=404, detail="unknown plugin")
    for f in (cfg.path("AURORA_STATUS_DIR") / "plugins" / "icons" / f"{name}.png", p.folder / "icon.png"):
        if f.is_file():
            return FileResponse(f, media_type="image/png", headers={"Cache-Control": "no-cache"})
    glyph = ICON_DEFAULT.get(p.manifest.get("kind", "tool"), "🧩")
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='64' height='64'><rect width='64' height='64' rx='14' "
           f"fill='#2a3350'/><text x='32' y='44' font-size='32' text-anchor='middle'>{glyph}</text></svg>")
    return Response(svg, media_type="image/svg+xml")
