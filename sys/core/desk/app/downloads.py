# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📥 Aurora Desktop watches the person's Downloads folder for 3D models (N180 §13, the printers page's «Community»
tab): the person downloads a model by hand in their browser; this moves it into their Aurora models folder, where
aurora-rem's round proposes it («📥 Nuovo modello 3D: preparo e stampo?»). No contact with any web site.

What to watch comes from Aurora (aurora/prt_downloads.py writes `usr/<user>/3d_models/.downloads.json` from the user's
own settings); Aurora's folder is the one root wrote down at setup (/etc/aurora/root.conf, root's own file). Only a
manifest whose folder is inside this person's home is followed, and only on the PC where Aurora runs.

- only .stl, .3mf, .obj, .step/.stp and a .zip holding some of them; never a file still downloading (.crdownload,
  .part, a size that still changes between two looks), never one older than the watcher's first look, never one
  above the size cap;
- MOVED: copied beside its place as a hidden .part, checked (bytes and SHA-256; a zip's members by their CRC), put in
  place (files 664, folders 770 — the setgid bit comes from the folder), and only then the original removed (kept when
  the person chose so);
- a zip: only its model files, by their own names (no folders, no links), at most MOST_MEMBERS;
- `.downloads.desk.json` beside the manifest: when it last looked and what it moved (the page shows it).

    tick(state_file)        one look at every manifest; called every TICK_S by the tray app
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
import zipfile
from pathlib import Path

ROOT_CONF = Path("/etc/aurora/root.conf")
MANIFEST, DESK = ".downloads.json", ".downloads.desk.json"
MODELS = (".stl", ".3mf", ".obj", ".step", ".stp")
BUSY = (".crdownload", ".part", ".partial", ".download", ".tmp")
TICK_S = 10
MOST_MEMBERS = 50


def aurora_root() -> Path | None:
    """Aurora's folder: DESK_AURORA_ROOT (tests), else root's own record of it."""
    env = os.environ.get("DESK_AURORA_ROOT")
    if env:
        return Path(env)
    try:
        st = ROOT_CONF.stat()
        if st.st_uid != 0 or st.st_mode & 0o022:
            return None
        return Path(ROOT_CONF.read_text(encoding="utf-8").strip())
    except OSError:
        return None


def manifests(root: Path) -> list[tuple[Path, dict]]:
    """The manifests this person may follow: a folder inside their own home."""
    home = Path.home().resolve()
    out = []
    for f in [*sorted((root / "usr").glob(f"*/3d_models/{MANIFEST}")), root / "usr" / "3d_models" / MANIFEST]:
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
            src = Path(m["dir"]).resolve()
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if src.is_relative_to(home) and src.is_dir() and os.access(f.parent, os.W_OK):
            out.append((f.parent, {**m, "src": src}))
    return out


def _slug(stem: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", stem).strip(".-")[:60] or "model"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _place(dest: Path, stem: str) -> tuple[Path, Path]:
    s, k = _slug(stem), 1
    while (dest / (s if k == 1 else f"{s}-{k}")).exists() or (dest / f".{s if k == 1 else f'{s}-{k}'}.part").exists():
        k += 1
    name = s if k == 1 else f"{s}-{k}"
    return dest / name, dest / f".{name}.part"


def members(z: zipfile.ZipFile, limit: int) -> list[zipfile.ZipInfo]:
    """The model files of a zip, by their own names; [] when there are none or they are too many or too big."""
    out = [i for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in MODELS
           and not Path(i.filename).name.startswith(".") and (i.external_attr >> 28) != 0o12]   # no links
    if not out or len(out) > MOST_MEMBERS or sum(i.file_size for i in out) > limit:
        return []
    return out


def move(src: Path, dest: Path, limit: int, keep: bool) -> dict | None:
    """One downloaded file into the models folder; what was put there, or None (not a model: left alone)."""
    is_zip = src.suffix.lower() == ".zip"
    if is_zip:
        try:
            with zipfile.ZipFile(src) as z:
                if not members(z, limit):
                    return None
        except (OSError, zipfile.BadZipFile):
            return None
    final, part = _place(dest, src.stem)
    part.mkdir(mode=0o770)
    try:
        names = []
        if is_zip:
            with zipfile.ZipFile(src) as z:
                for i in members(z, limit):
                    name, n = Path(i.filename).name, 1
                    while (part / name).exists():
                        n += 1
                        name = f"{Path(i.filename).stem}-{n}{Path(i.filename).suffix}"
                    with z.open(i) as a, (part / name).open("wb") as b:      # the CRC is checked at the end
                        shutil.copyfileobj(a, b, 1 << 20)
                    if (part / name).stat().st_size != i.file_size:
                        raise OSError(f"{name}: size")
                    names.append(name)
        else:
            shutil.copyfile(src, part / src.name)
            if _sha(src) != _sha(part / src.name):
                raise OSError("the copy differs from the original")
            names.append(src.name)
        for n in names:
            os.chmod(part / n, 0o664)
        os.replace(part, final)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    if not keep:
        src.unlink(missing_ok=True)
    return {"from": src.name, "to": final.name, "files": names, "at": int(time.time()), "kept": keep}


def _load(state_file: Path) -> dict:
    try:
        v = json.loads(state_file.read_text(encoding="utf-8"))
        return v if isinstance(v, dict) else {}
    except (OSError, ValueError):
        return {}


def tick(state_file: Path, root: Path | None = None, now: float | None = None) -> list[dict]:
    """One look at every followed folder; the files moved."""
    root = root or aurora_root()
    if root is None:
        return []
    now = now or time.time()
    st = _load(state_file)
    st.setdefault("since", now)                       # older downloads are never taken
    seen, sizes = st.setdefault("seen", {}), st.setdefault("sizes", {})
    moved = []
    for dest, m in manifests(root):
        src, keep, limit = m["src"], bool(m.get("keep")), int(m.get("limit") or 300 * 2 ** 20)
        done = []
        for f in sorted(src.iterdir()):
            try:
                if f.name.startswith(".") or f.is_symlink() or not f.is_file():
                    continue
                if f.suffix.lower() not in (*MODELS, ".zip") or any(f.with_name(f.name + b).exists() for b in BUSY):
                    continue
                s = f.stat()
                key = f"{f}|{s.st_size}|{int(s.st_mtime)}"
                if key in seen or s.st_mtime < st["since"] or not 0 < s.st_size <= limit:
                    continue
                if sizes.get(str(f)) != [s.st_size, int(s.st_mtime)] or now - s.st_mtime < 3:
                    sizes[str(f)] = [s.st_size, int(s.st_mtime)]       # the next look decides: still growing?
                    continue
                sizes.pop(str(f), None)
                seen[key] = int(now)
                got = move(f, dest, limit, keep)
                if got:
                    done.append(got)
            except (OSError, zipfile.BadZipFile) as e:
                done.append({"from": f.name, "error": str(e)[:200], "at": int(now)})
        moved += done
        desk = _load(dest / DESK)
        desk = {"at": int(now), "dir": str(src), "moved": ((desk.get("moved") or []) + done)[-20:]}
        tmp = dest / f"{DESK}.tmp"
        tmp.write_text(json.dumps(desk, ensure_ascii=False), encoding="utf-8")
        os.chmod(tmp, 0o664)
        os.replace(tmp, dest / DESK)
    st["seen"] = dict(sorted(seen.items(), key=lambda kv: kv[1])[-500:])
    st["sizes"] = {k: v for k, v in sizes.items() if Path(k).exists()}
    state_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = state_file.with_name(state_file.name + ".tmp")
    tmp.write_text(json.dumps(st), encoding="utf-8")
    os.replace(tmp, state_file)
    return moved
