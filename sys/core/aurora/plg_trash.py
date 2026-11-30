# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Deleting a plugin, and taking it back (owner, 2026-10-08: «non va bene che non posso eliminare dei plugin, mettiamo
subito l'opzione di eliminazione» — after a wrong click on an approval the same night).

delete() moves the plugin's folder out of AURORA_PLUGINS_DIR into <STATUS>/plugins/trash/<name>-<time>: the plugin
is gone for Aurora (no tools, no routines, no page) and comes back whole with restore(). Its settings stay in the
.env (a restored plugin finds them). Never deleted: the plugins Aurora needs to repair herself (KEEP).
The admin's alone (api/agents).
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from . import sys_config, sys_log
from .sys_lang import say as _t   # each sentence in the reader's language (C526)

KEEP = {"self", "security"}                           # her repairs go through self; the security suite's tools are security's


class TrashError(Exception):
    pass


def _trash(cfg: sys_config.Config) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "plugins" / "trash"


def delete(cfg: sys_config.Config, name: str) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}", name):
        raise TrashError(_t("nome di plugin non valido", "not a valid plugin name"))
    if name in KEEP:
        raise TrashError(_t(f"«{name}» non si elimina: " + ("Aurora lo usa per ripararsi" if name == "self" else
                                                         "sono gli strumenti della suite di sicurezza"), f"«{name}» cannot be deleted: " + ("Aurora uses it to repair herself" if name == "self" else
                                                         "they are the tools of the security suite")))
    src = cfg.path("AURORA_PLUGINS_DIR") / name
    if not (src / "plugin.json").is_file():
        raise TrashError(_t(f"nessun plugin «{name}»", f"no plugin «{name}»"))
    dest = _trash(cfg) / f"{name}-{time.strftime('%Y%m%d-%H%M%S')}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    (dest / ".deleted.json").write_text(json.dumps({"name": name, "at": time.time()}), encoding="utf-8")
    sys_log.get_logger("plugins").info("audit: plugin %s deleted (in the trash: %s)", name, dest.name)
    return {"name": name, "trash": dest.name}


def trashed(cfg: sys_config.Config) -> list[dict]:
    out = []
    d = _trash(cfg)
    for f in sorted(d.glob("*/.deleted.json"), reverse=True) if d.is_dir() else []:
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except ValueError:
            continue
        out.append({"id": f.parent.name, "name": info.get("name", ""), "at": info.get("at")})
    return out


def purge(cfg: sys_config.Config, item: str) -> dict:
    """Out of the trash for good (owner, 16 Oct: «vorrei avere la possibilità di eliminare i plugin»)."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}-\d{8}-\d{6}", item):
        raise TrashError(_t("elemento del cestino non valido", "not a valid item of the bin"))
    src = _trash(cfg) / item
    if not (src / ".deleted.json").is_file():
        raise TrashError(_t(f"nel cestino non c'è «{item}»", f"«{item}» is not in the bin"))
    shutil.rmtree(src)
    sys_log.get_logger("plugins").info("audit: plugin %s deleted for good from the trash", item)
    return {"purged": item}


def restore(cfg: sys_config.Config, item: str) -> dict:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,40}-\d{8}-\d{6}", item):
        raise TrashError(_t("elemento del cestino non valido", "not a valid item of the bin"))
    src = _trash(cfg) / item
    try:
        name = json.loads((src / ".deleted.json").read_text(encoding="utf-8"))["name"]
    except (OSError, ValueError, KeyError):
        raise TrashError(_t(f"nel cestino non c'è «{item}»", f"«{item}» is not in the bin")) from None
    from . import plg_contract
    dest = cfg.path("AURORA_PLUGINS_DIR") / str(name)
    if not isinstance(name, str) or not plg_contract.NAME.fullmatch(name) or dest.parent != cfg.path("AURORA_PLUGINS_DIR"):
        raise TrashError(_t("nome del plugin nel cestino non valido", "not a valid plugin name in the bin"))   # C812
    if dest.exists():
        raise TrashError(_t(f"esiste già un plugin «{name}»: eliminalo prima, o rinominalo", f"a plugin «{name}» exists already: delete it first, or rename it"))
    (src / ".deleted.json").unlink()
    shutil.move(str(src), str(dest))
    sys_log.get_logger("plugins").info("audit: plugin %s restored from the trash", name)
    return {"name": name}
