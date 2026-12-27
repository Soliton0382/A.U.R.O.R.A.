# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📥 Each user's 3D models folder (N180 §13 D1): `usr/<user>/3d_models/`, where a model downloaded by the user lands.

- One folder per model (`<name>/<file>.3mf|.stl`) with `licence.json` beside it: the licence the USER read on the
  page the model came from (kind, source address, author, title, notes). Aurora never fetches it: what the user typed
  is what is kept, and it is shown before printing. A file put in the folder by hand (from the PC's or the phone's
  downloads) is listed too, with «licence unknown» until the user says it (`<file>.licence.json` beside it).
- **Never backed up, never shared, never published**: many community models are «personal use only, no hosting on
  other platforms or cloud repositories». The folder carries the backup's own marker (sys_backup.NOBACKUP, C847), so
  the night's backup skips it whole; usr/ is outside the public repository (.gitignore, dev_publish's guard).
- The print jobs made from these models (prt_library_job) live inside the same folder (`.jobs/`): skipped with it.
- New files are told once (`fresh`): the proposal «Preparo e stampo?» (D3), never a print without the Approvals card.

Only the user's own folder: another user's model id is not found.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

from aurora import prt_dirs

from . import sys_config, sys_users_layout as L

FOLDER = "3d_models"
JOBS = ".jobs"                                         # prt_library_job's jobs, inside the folder (not backed up)
NOBACKUP = ".aurora-nobackup"                          # = sys_backup.NOBACKUP (a test keeps them equal)
LICENCE = "licence.json"
SEEN = "models3d_seen.json"                            # in the user's state folder: the files already told
MODELS = (".stl", ".3mf", ".obj", ".step", ".stp")   # what the slicer reads (OBJ/STEP: not measured)
LIMIT = 300 * 1024 * 1024                              # a model file (community 3MF files measured up to ~55 MB, R1)
MOST = 500                                             # files listed per user
KINDS = ("unknown", "personal", "cc0", "cc-by", "cc-by-sa", "cc-by-nd", "cc-by-nc", "cc-by-nc-sa", "cc-by-nc-nd",
         "other", "own")                               # own: designed by the user with Aurora (prt_design, N189)
COMMERCIAL_NO = {"personal", "cc-by-nc", "cc-by-nc-sa", "cc-by-nc-nd"}
FILE = re.compile(r"[^/\\\x00-\x1f]{1,120}")
MID = re.compile(r"[0-9a-f]{12}")
MARK_TEXT = ("Aurora: this folder is not backed up, shared or published (N180 D1: models under their authors' "
             "licences, often for personal use only).\n")


class Invalid(ValueError):
    """What was given cannot be kept as it is."""


def folder(cfg: sys_config.Config, user: str | None) -> Path:
    """The user's models folder (no user: the admin's); before the multi-user migration, usr/3d_models."""
    base = cfg.base or cfg
    m = L.migrated(base)
    name = user or (m or {}).get("admin")
    return (L.usr_home(base, name) if (m and name) else L.usr(base)) / FOLDER


def ensure(cfg: sys_config.Config, user: str | None) -> Path:
    """The folder, made if missing, always with the backup's marker in it."""
    d = folder(cfg, user)
    # 0o770, not 0o2770: the service runs with RestrictSUIDSGID=yes, which refuses a setgid mode
    # with EPERM (C1024); the setgid bit is inherited from usr/<user> anyway.
    prt_dirs.shared(d, parents=True)
    mark = d / NOBACKUP
    if not mark.exists():
        mark.write_text(MARK_TEXT, encoding="utf-8")
        os.chmod(mark, 0o664)
    return d


def _mid(rel: str) -> str:
    return hashlib.sha256(rel.encode("utf-8")).hexdigest()[:12]


def _clean(v, most: int = 200) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", " ", str(v or "")).strip()[:most]


def licence(body: dict | None) -> dict:
    """What the user said of the model's licence, checked: kind among KINDS, an https source or none, short texts."""
    b = body if isinstance(body, dict) else {}
    kind = str(b.get("kind") or "unknown").strip().lower()
    if kind not in KINDS:
        raise Invalid(f"licence: one of {', '.join(KINDS)}")
    src = _clean(b.get("source"), 500)
    if src and not re.fullmatch(r"https://[^\s<>\"']{4,495}", src):
        raise Invalid("source: the https address of the model's page, or nothing")
    return {"kind": kind, "source": src, "author": _clean(b.get("author")), "title": _clean(b.get("title")),
            "notes": _clean(b.get("notes"), 500), "commercial": kind not in COMMERCIAL_NO and kind != "unknown",
            "said_by": "user", "at": int(time.time())}


def _licence_of(d: Path, f: Path) -> dict | None:
    for p in ((f.parent / LICENCE) if f.parent != d else None, f.with_name(f.name + "." + LICENCE)):
        if p is not None and p.is_file():
            try:
                v = json.loads(p.read_text(encoding="utf-8"))
                return v if isinstance(v, dict) else None
            except (OSError, ValueError):
                return None
    return None


def items(cfg: sys_config.Config, user: str | None) -> list[dict]:
    """The models in the folder (its top and one level of subfolders), newest first; hidden files and links left out."""
    d = folder(cfg, user)
    if not d.is_dir():
        return []
    found = []
    for top in sorted(d.iterdir()):
        if top.name.startswith(".") or top.is_symlink():
            continue
        cands = [top] if top.is_file() else sorted(top.iterdir()) if top.is_dir() else []
        for f in cands:
            if f.name.startswith(".") or f.is_symlink() or not f.is_file() or f.suffix.lower() not in MODELS:
                continue
            rel = str(f.relative_to(d))
            st = f.stat()
            found.append({"id": _mid(rel), "name": f.name, "rel": rel, "bytes": st.st_size, "mtime": int(st.st_mtime),
                          "licence": _licence_of(d, f)})
    found.sort(key=lambda x: -x["mtime"])
    return found[:MOST]


def get(cfg: sys_config.Config, user: str | None, mid: str) -> tuple[dict, Path]:
    """A model of this user's and its file; KeyError when there is none."""
    if not MID.fullmatch(mid or ""):
        raise KeyError(mid)
    for it in items(cfg, user):
        if it["id"] == mid:
            return it, folder(cfg, user) / it["rel"]
    raise KeyError(mid)


def _slug(stem: str) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip(".-")[:60]
    return s or "model"


class Incoming:
    """A model arriving in pieces (the API's upload): written beside its place as a hidden .part, then moved in."""

    def __init__(self, cfg: sys_config.Config, user: str | None, name: str, lic: dict | None = None):
        name = str(name or "").strip()                      # a path is refused, never cut to its last part
        if not FILE.fullmatch(name) or name.startswith(".") or Path(name).suffix.lower() not in MODELS:
            raise Invalid("name: a .3mf, .stl, .obj or .step file name")
        self.lic = licence(lic)
        self.cfg = cfg
        self.root = ensure(cfg, user)
        stem, k = _slug(Path(name).stem), 1
        while (self.root / (stem if k == 1 else f"{stem}-{k}")).exists():
            k += 1
        self.dir = self.root / (stem if k == 1 else f"{stem}-{k}")
        self.name, self.size = name, 0
        self.tmp = self.root / f".{self.dir.name}.part"
        self.fh = self.tmp.open("wb")

    def write(self, chunk: bytes) -> None:
        self.size += len(chunk)
        if self.size > LIMIT:
            self.abort()
            raise Invalid(f"a model file of at most {LIMIT // 2**20} MB")
        self.fh.write(chunk)

    def abort(self) -> None:
        if not self.fh.closed:
            self.fh.close()
        self.tmp.unlink(missing_ok=True)

    def commit(self) -> dict:
        self.fh.close()
        if self.size == 0:
            self.tmp.unlink(missing_ok=True)
            raise Invalid("an empty file")
        with self.tmp.open("rb") as f:
            head = f.read(5)
        if self.name.lower().endswith(".3mf") and head[:4] != b"PK\x03\x04":
            self.tmp.unlink(missing_ok=True)
            raise Invalid("not a 3MF file (a 3MF is a zip)")
        from . import sys_avscan                         # the machine's antivirus on what arrived (owner, 28 Dec)
        try:
            sys_avscan.guard(self.cfg, path=self.tmp, label=self.name)
        except (sys_avscan.Threat, sys_avscan.Unscanned) as e:
            self.tmp.unlink(missing_ok=True)
            raise Invalid(str(e)) from None
        self.dir.mkdir(mode=0o770); prt_dirs.shared(self.dir)  # setgid inherited from the parent; see ensure() (C1024)
        dst = self.dir / self.name
        os.replace(self.tmp, dst)
        os.chmod(dst, 0o664)
        lic = self.dir / LICENCE
        lic.write_text(json.dumps(self.lic, ensure_ascii=False, indent=1), encoding="utf-8")
        os.chmod(lic, 0o664)
        rel = str(dst.relative_to(self.root))
        return {"id": _mid(rel), "name": self.name, "rel": rel, "bytes": self.size, "mtime": int(dst.stat().st_mtime),
                "licence": self.lic}


def set_licence(cfg: sys_config.Config, user: str | None, mid: str, body: dict) -> dict:
    """The user says (or corrects) a model's licence; kept beside the file."""
    it, f = get(cfg, user, mid)
    lic = licence(body)
    d = folder(cfg, user)
    p = (f.parent / LICENCE) if f.parent != d else f.with_name(f.name + "." + LICENCE)
    p.write_text(json.dumps(lic, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(p, 0o664)
    return {**it, "licence": lic}


def fresh(cfg: sys_config.Config, user: str | None) -> list[dict]:
    """The models not told yet (each told once: the proposal «Preparo e stampo?»), now marked as told."""
    if not folder(cfg, user).is_dir():                 # no folder yet: nothing written for this user
        return []
    have = items(cfg, user)
    f = L.place(cfg.base or cfg, "state", user) / SEEN
    try:
        seen = set(json.loads(f.read_text(encoding="utf-8")).get("seen", []))
    except (OSError, ValueError, AttributeError):
        seen = set()
    new = [it for it in have if it["rel"] not in seen]
    if new or not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f.name + ".tmp")
        tmp.write_text(json.dumps({"seen": sorted({it["rel"] for it in have})}), encoding="utf-8")   # gone: forgotten
        os.replace(tmp, f)
    return new
