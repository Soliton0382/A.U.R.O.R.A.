# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🗑️ The 3D models' trash (owner, 27 Dec: «aggiungi la possibilità di eliminare i modelli… magari spostarlo nel
cestino»): a model of «Modelli 3D» or a design of «Progetta da foto» is moved, never deleted, into the user's own
`3d_models/.trash/<id>/` (hidden from both lists, not backed up like the rest of the folder, browsable from the PC).

    model(cfg, user, mid)       a model to the trash: its own subfolder when it holds only that model (licence and
                                all), else the file with its `<file>.licence.json`
    design(cfg, user, did)      a design to the trash, photos and versions with it (not while the designer works)
    items(cfg, user)            what is in the trash, newest first
    restore(cfg, user, tid)     back where it was (a «-2» name when that place was taken meanwhile)
    purge(cfg, user, tid)       gone for good — only on the user's own click, one item at a time («Elimina per sempre»)

Each item keeps `.trashed.json` beside its content: what it was, its name, where it came from, when. Only the user's
own folder: another user's id is not found.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path

from . import prt_design, prt_dirs, prt_library, sys_config

TRASH = ".trash"
TID = re.compile(r"[0-9a-f]{12}")
META = ".trashed.json"
Invalid = prt_library.Invalid


def _root(cfg: sys_config.Config, user: str | None) -> Path:
    return prt_dirs.shared(prt_library.ensure(cfg, user) / TRASH)


def _put(cfg, user, kind: str, name: str, rel: str, moves: list[Path], files: list[str] | None = None) -> dict:
    """The paths moved into a new trash item; its record (`files`: what went with a model's own folder)."""
    tid = secrets.token_hex(6)
    box = prt_dirs.shared(_root(cfg, user) / tid)
    for p in moves:
        os.replace(p, box / p.name)
    meta = {"id": tid, "kind": kind, "name": name, "rel": rel, "at": int(time.time()), "moved": [p.name for p in moves],
            **({"files": files} if files else {})}
    (box / META).write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(box / META, 0o664)
    return meta


def model(cfg: sys_config.Config, user: str | None, mid: str) -> dict:
    item, path = prt_library.get(cfg, user, mid)                   # KeyError: not this user's
    root = prt_library.folder(cfg, user)
    sub = path.parent
    if sub != root:
        # C1154: the whole folder only when it is the model's own — no other model, no subfolder, no link — and the
        # files that go with it are named in the trash (a purge never deletes what the user did not see listed)
        inside = list(sub.iterdir())
        others = [f for f in inside if f != path and (f.is_symlink() or f.is_dir() or not f.is_file()
                                                      or f.suffix.lower() in prt_library.MODELS)]
        if not others:
            files = sorted(f.name for f in inside if f != path)
            return _put(cfg, user, "model", item["name"], item["rel"], [sub], files=files[:50])
    moves = [path] + [p for p in (path.with_name(path.name + "." + prt_library.LICENCE),) if p.is_file()]
    return _put(cfg, user, "model", item["name"], item["rel"], moves)


def design(cfg: sys_config.Config, user: str | None, did: str) -> dict:
    rec = prt_design.get(cfg, user, did)                           # KeyError: not this user's
    if rec.get("state") == "working":
        raise Invalid("the designer is working on it: wait until it ends")
    d = prt_library.folder(cfg, user) / prt_design.DESIGNS / did
    return _put(cfg, user, "design", rec["name"], f"{prt_design.DESIGNS}/{did}", [d])


def _box(cfg, user, tid: str) -> tuple[Path, dict]:
    if not TID.fullmatch(tid or ""):
        raise KeyError(tid)
    box = prt_library.folder(cfg, user) / TRASH / tid
    if box.is_symlink() or not (box / META).is_file():
        raise KeyError(tid)
    return box, json.loads((box / META).read_text(encoding="utf-8"))


def items(cfg: sys_config.Config, user: str | None) -> list[dict]:
    root = prt_library.folder(cfg, user) / TRASH
    out = []
    if root.is_dir():
        for b in root.iterdir():
            try:
                out.append(_box(cfg, user, b.name)[1])
            except (KeyError, OSError, ValueError):
                continue
    return sorted(out, key=lambda m: -m.get("at", 0))


def _free(p: Path) -> Path:
    """`p`, or the same name with -2, -3… when it is taken."""
    if not p.exists():
        return p
    k = 2
    while True:
        q = p.with_name(f"{p.stem}-{k}{p.suffix}") if p.suffix and not p.is_dir() else p.with_name(f"{p.name}-{k}")
        if not q.exists():
            return q
        k += 1


def restore(cfg: sys_config.Config, user: str | None, tid: str) -> dict:
    box, meta = _box(cfg, user, tid)
    root = prt_library.folder(cfg, user)
    rel = Path(meta["rel"])
    if rel.is_absolute() or ".." in rel.parts:
        raise Invalid("this item does not say a place inside the models folder")
    moved = [str(m) for m in meta.get("moved") or []]
    if any(m != Path(m).name or m in ("", ".", "..") for m in moved) or meta.get("kind") not in ("design", "model"):
        raise Invalid("this item's record is not one Aurora wrote")              # C1155: a name, never a path
    if meta["kind"] == "design":
        dest = root / prt_design.DESIGNS
        if any(not prt_design.DID.fullmatch(m) for m in moved):
            raise Invalid("this item's record is not one Aurora wrote")
    else:
        whole = len(moved) == 1 and len(rel.parts) == 2 and moved[0] == rel.parts[0]
        dest = root if whole else (root / rel).parent
    if not dest.resolve().is_relative_to(root.resolve()):                       # C1155: no link out of the folder
        raise Invalid("this item does not say a place inside the models folder")
    prt_dirs.shared(dest, parents=True)
    back, main = [], None
    for name in moved:
        src = box / name
        if src.is_symlink() or not src.exists():
            continue
        sidecar = main is not None and name.endswith("." + prt_library.LICENCE)
        target = dest / f"{main}.{prt_library.LICENCE}" if sidecar else _free(dest / name)   # follows its model
        if sidecar and target.exists():
            continue
        os.replace(src, target)
        main = main or target.name
        back.append(target.name)
    (box / META).unlink()
    try:
        box.rmdir()
    except OSError:                                                # a file left (a licence that found its place
        pass                                                       # taken): kept in the trash folder, never deleted
    return {"id": tid, "kind": meta["kind"], "name": meta["name"], "restored": back}


def purge(cfg: sys_config.Config, user: str | None, tid: str) -> dict:
    box, meta = _box(cfg, user, tid)
    shutil.rmtree(box)
    return {"id": tid, "kind": meta["kind"], "name": meta["name"], "purged": True}
