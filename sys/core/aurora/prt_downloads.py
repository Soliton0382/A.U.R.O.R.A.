# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📥 The user's Downloads folder, watched by Aurora Desktop (N180 §13, the «Community» tab): the user browses the
community models site in their own browser, signs in and downloads by hand; the file lands in the PC's Downloads, not
in the server. The services' account cannot see a person's home, so the watcher is Aurora Desktop, which runs as the
person on their PC (desk/app/downloads.py): it MOVES a new model (copy, check, then the original removed — kept when
the user said so) into `usr/<user>/3d_models/`, and aurora-rem's round tells it («📥 Nuovo modello 3D: preparo e
stampo?», printer.model) as for any file put there.

The server's half is this manifest, `3d_models/.downloads.json`, written from the user's own settings at every round
and every open of the page: the folder to watch (AURORA_PRINT_DOWNLOADS_DIR, empty = off), whether to keep the
original (AURORA_PRINT_DOWNLOADS_KEEP), the kinds and the size cap. Aurora Desktop reads it (the person is in the
services' group on the server's own PC) and writes back `.downloads.desk.json`: when it last looked and what it moved.
Same machine only (the owner's PC is the server); a PC elsewhere sends files through the page (N177 later).
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import prt_library, sys_config

MANIFEST = ".downloads.json"
DESK = ".downloads.desk.json"
KINDS = (".stl", ".3mf", ".obj", ".step", ".stp", ".zip")


def _setting(cfg: sys_config.Config, key: str, default=""):
    try:
        return cfg[key]
    except KeyError:                                   # a settings file older than the key
        return default


def wanted(cfg: sys_config.Config) -> dict:
    """The user's choice: the folder (absolute, or empty: off) and whether the original stays."""
    raw = str(_setting(cfg, "AURORA_PRINT_DOWNLOADS_DIR") or "").strip()
    d = os.path.normpath(raw) if raw else ""
    if d and (not os.path.isabs(d) or ".." in Path(d).parts):
        d = ""
    return {"dir": d, "keep": bool(_setting(cfg, "AURORA_PRINT_DOWNLOADS_KEEP", False))}


def _desk_person(cfg: sys_config.Config, user: str | None) -> bool:
    """The admin (or no user: single-user), whose PC Aurora Desktop watches."""
    if not user:
        return True
    try:
        from .sys_users import Users
        return user == Users(cfg.base or cfg).admin_name()
    except Exception:  # noqa: BLE001 — no users' store: single-user, the one person
        return False


def manifest(cfg: sys_config.Config, user: str | None) -> dict:
    """Write (or take away) the manifest for Aurora Desktop; what the page shows: the folder, and the desk's last look."""
    w = wanted(cfg)
    root = prt_library.ensure(cfg, user)
    f = root / MANIFEST
    if w["dir"] and not _desk_person(cfg, user):
        # C1097 (audit 26 Dec): Aurora Desktop runs as the person of the PC where Aurora runs (the admin) and follows
        # every manifest whose folder is in their home — another user naming «/home/<admin>/Downloads» got the admin's
        # downloaded models moved into their own folder. Only the admin's choice is written (N177 will bind a desk to
        # its person).
        w = {**w, "dir": ""}
    if w["dir"]:
        body = {"dir": w["dir"], "keep": w["keep"], "kinds": list(KINDS), "limit": prt_library.LIMIT,
                "user": user or "", "written": int(time.time())}
        old = None
        try:
            old = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if not isinstance(old, dict) or {k: v for k, v in old.items() if k != "written"} != \
                {k: v for k, v in body.items() if k != "written"}:
            tmp = f.with_name(f.name + ".tmp")
            tmp.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
            os.chmod(tmp, 0o664)
            os.replace(tmp, f)
    else:
        f.unlink(missing_ok=True)
    desk = None
    try:
        desk = json.loads((root / DESK).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    desk = desk if isinstance(desk, dict) else {}
    return {"on": bool(w["dir"]), "dir": w["dir"], "keep": w["keep"], "desk_seen": desk.get("at"),
            "moved": (desk.get("moved") or [])[-5:]}
