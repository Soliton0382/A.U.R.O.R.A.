# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖼️ A model's picture, drawn by Aurora (C1028): the slicer's command line, with no window, does not draw the
thumbnail its preset asks for (`thumbnails = 144x144/PNG`), so the printer showed no preview of Aurora's files.

    picture(paths, size)            PNG bytes: the meshes in an isometric view, each filament in its project colour
    painted(path)                   the triangles, each with its filament (a .3mf read by prt_3mf), for prt_paint
    into_gcode(gcode, png)          the PNG put in the G-code's header (the OrcaSlicer/PrusaSlicer thumbnail block),
                                    right after `; HEADER_BLOCK_END`; nothing done when a thumbnail is already there
    tile(cfg, user, item)           the models page's picture (TILE px), drawn once and kept in `3d_models/.thumbs/`

Only numpy and Pillow (already in the venv): STL (binary or text), OBJ and 3MF (prt_3mf: components, the build's
transforms, the production extension's other model files, the parts' filaments, the painting) are read; STEP is not
(no picture: the page shows an icon). Drawn by prt_paint (a z-buffer of points, flat shading). C1034: the old
painter's drawing kept the first READ_MOST triangles and the largest 400 000 only — a scanned 6.8 M-triangle project
lost half its body and showed holes. A model that cannot be read gives no picture, never a failed slice: the
upload's MD5 is computed by prt_upload on the file as it is after this.
"""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import zipfile
from pathlib import Path

from aurora import prt_dirs
from xml.etree import ElementTree as ET

import numpy as np

from . import sys_log

log = sys_log.get_logger("printers")
GCODE = 144                                            # the preset's thumbnails = 144x144/PNG
TILE = 512                                             # the models page's tiles
READ_MOST = 8_000_000                                  # triangles read from one model
BASE_HEX = "#5CAAF5"                                   # a model with no colour said
THUMBS = ".thumbs"
DRAWN = (".stl", ".3mf", ".obj")
_drawing = threading.Lock()


class Unreadable(ValueError):
    """No triangles could be read from the model."""


def _stl(data: bytes) -> np.ndarray:
    if len(data) >= 84:
        n = int.from_bytes(data[80:84], "little")
        if 84 + 50 * n == len(data):
            rec = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]),
                                count=min(n, READ_MOST), offset=84)
            return rec["v"].astype(np.float32)
    nums = re.findall(rb"vertex\s+(\S+)\s+(\S+)\s+(\S+)", data)
    v = np.array(nums[:READ_MOST * 3], dtype=np.float32)
    return v[: len(v) // 3 * 3].reshape(-1, 3, 3)


def _obj(data: bytes) -> np.ndarray:
    verts, faces = [], []
    for line in data.decode("utf-8", "replace").splitlines():
        if line.startswith("v "):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            idx = [int(p.split("/")[0]) for p in line.split()[1:]]
            idx = [i - 1 if i > 0 else len(verts) + i for i in idx]
            faces += [(idx[0], idx[k], idx[k + 1]) for k in range(1, len(idx) - 1)]
            if len(faces) > READ_MOST:
                break
    if not verts or not faces:
        return np.zeros((0, 3, 3), np.float32)
    return np.asarray(verts, np.float32)[np.asarray(faces)]


def _3mf(path: Path) -> np.ndarray:
    from . import prt_3mf
    try:
        p = prt_3mf.read(path, READ_MOST)
    except prt_3mf.Unreadable as e:
        raise Unreadable(str(e)) from None
    return p.verts[p.faces]


def triangles(path: Path) -> np.ndarray:
    """The model's triangles (n, 3, 3) in its own units; Unreadable when there are none."""
    path = Path(path)
    ext = path.suffix.lower()
    try:
        tris = (_3mf(path) if ext == ".3mf" else _stl(path.read_bytes()) if ext == ".stl"
                else _obj(path.read_bytes()) if ext == ".obj" else np.zeros((0, 3, 3), np.float32))
    except (OSError, ValueError, KeyError, IndexError, zipfile.BadZipFile, ET.ParseError) as e:
        raise Unreadable(f"{path.name}: {type(e).__name__}") from None
    tris = tris[np.isfinite(tris).all(axis=(1, 2))] if len(tris) else tris
    if not len(tris):
        raise Unreadable(f"{path.name}: no triangles")
    return tris


def _side_by_side(meshes: list[np.ndarray]) -> np.ndarray:
    """Several parts in a row along x (their places on the plate are the slicer's: not known here)."""
    out, x = [], 0.0
    for m in meshes:
        lo, hi = m.reshape(-1, 3).min(0), m.reshape(-1, 3).max(0)
        out.append(m - np.array([lo[0] - x, (lo[1] + hi[1]) / 2, lo[2]], np.float32))
        x += float(hi[0] - lo[0]) * 1.1 + 1.0
    return np.concatenate(out)


def draw(tris: np.ndarray, size: int, colours: list | None = None) -> bytes:
    """An isometric picture of the triangles, `size` px square, PNG (prt_paint: a z-buffer, no holes, C1034)."""
    from . import prt_paint
    n = len(tris)
    return prt_paint.draw(tris.reshape(-1, 3), np.arange(3 * n, dtype=np.int32).reshape(n, 3),
                          np.ones(n, np.uint8), colours or [BASE_HEX], size)


def painted(path: Path) -> tuple[np.ndarray, np.ndarray, np.ndarray, list]:
    """(verts, faces, filament per triangle 1-based, project colours): a .3mf as its project places and paints it
    (prt_3mf), an STL/OBJ in one filament (T0)."""
    path = Path(path)
    if path.suffix.lower() == ".3mf":
        from . import prt_3mf
        try:
            p = prt_3mf.read(path, READ_MOST)
        except prt_3mf.Unreadable as e:
            raise Unreadable(str(e)) from None
        return p.verts, p.faces, p.ext, p.colours
    tris = triangles(path)
    n = len(tris)
    return tris.reshape(-1, 3), np.arange(3 * n, dtype=np.int32).reshape(n, 3), np.ones(n, np.uint8), []


def picture(paths: list, size: int = GCODE) -> bytes:
    """The models' picture, each filament in its project colour (C1034: a .3mf's parts where the project puts
    them); Unreadable when none of them gives triangles."""
    from . import prt_paint
    got = []
    for p in paths:
        try:
            got.append(painted(Path(p)))
        except Unreadable as e:
            log.info("thumbnail: %s", e)
    if not got:
        raise Unreadable("no model could be drawn")
    if len(got) == 1:
        verts, faces, ext, cols = got[0]
        return prt_paint.draw(verts, faces, ext, cols or [BASE_HEX], size)
    tris = _side_by_side([v[f] for v, f, _, _ in got])
    ext = np.concatenate([e for _, _, e, _ in got])
    n = len(tris)
    return prt_paint.draw(tris.reshape(-1, 3), np.arange(3 * n, dtype=np.int32).reshape(n, 3), ext,
                          got[0][3] or [BASE_HEX], size)


def block(png: bytes, size: int = GCODE) -> str:
    """The thumbnail block the printers' screens read: base64 in lines of 78 characters."""
    b64 = base64.b64encode(png).decode("ascii")
    lines = [f"; {b64[i:i + 78]}" for i in range(0, len(b64), 78)]
    return "\n".join(["; THUMBNAIL_BLOCK_START", f"; thumbnail begin {size}x{size} {len(b64)}", *lines,
                      "; thumbnail end", "; THUMBNAIL_BLOCK_END"]) + "\n"


def into_gcode(gcode: Path, png: bytes, size: int = GCODE) -> bool:
    """Put the picture after `; HEADER_BLOCK_END` (False: no header, or a thumbnail already there)."""
    gcode = Path(gcode)
    with gcode.open("rb") as f:
        head = f.read(64 * 1024)
    end = head.find(b"; HEADER_BLOCK_END")
    if end < 0 or b"; thumbnail begin" in head:
        return False
    cut = head.index(b"\n", end) + 1
    tmp = gcode.with_name(gcode.name + ".thumb")
    with gcode.open("rb") as src, tmp.open("wb") as dst:
        dst.write(src.read(cut))
        dst.write(b"\n" + block(png, size).encode("ascii"))
        while chunk := src.read(1 << 20):
            dst.write(chunk)
    os.chmod(tmp, 0o664)
    os.replace(tmp, gcode)
    return True


def for_slice(gcodes: list, models: list) -> int:
    """prt_slice's step after the slicer: each plate's G-code gets the models' picture; never raises."""
    try:
        png = picture(models, GCODE)
    except Exception as e:                               # a picture is never worth a failed slice
        log.info("thumbnail not drawn: %s", e)
        return 0
    done = 0
    for g in gcodes:
        try:
            done += into_gcode(g, png)
        except OSError as e:
            log.info("thumbnail not put in %s: %s", Path(g).name, e)
    return done


# a slicer project's own picture of its plate (C1034): drawn by the slicer that made it, with every part where the
# project puts it — Aurora's drawing of the bare meshes ignores the project's placements
EMBEDDED = ("Metadata/plate_1.png", "Auxiliaries/.thumbnails/thumbnail_middle.png", "Auxiliaries/.thumbnails/thumbnail_3mf.png")


def embedded(src: Path) -> bytes | None:
    """The PNG a .3mf carries of its first plate, or None (not a .3mf, none inside, not a PNG, over 4 MB)."""
    if src.suffix.lower() != ".3mf":
        return None
    try:
        with zipfile.ZipFile(src) as z:
            names = set(z.namelist())
            for n in EMBEDDED:
                if n in names and z.getinfo(n).file_size <= 4 * 2**20:
                    png = z.read(n)
                    if png.startswith(b"\x89PNG\r\n\x1a\n"):
                        return png
    except (OSError, zipfile.BadZipFile, KeyError):
        return None
    return None


def tile(cfg, user: str | None, item: dict) -> Path | None:
    """The models page's picture of `item` (prt_library.items), drawn once; None when it cannot be drawn."""
    from . import prt_library
    root = prt_library.folder(cfg, user)
    src = root / item["rel"]
    d = root / THUMBS
    out = d / f"{item['id']}.png"
    try:
        if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
            return out
        bad = d / f"{item['id']}.none"
        if bad.is_file() and bad.stat().st_mtime >= src.stat().st_mtime:
            return None                                  # tried already: not again until the file changes
        prt_dirs.shared(d)               # never setgid (C1024)
        if src.suffix.lower() not in DRAWN:
            raise Unreadable("not drawn: " + src.suffix)
        with _drawing:                                   # one at a time: a page of tiles is not a CPU storm
            if out.is_file() and out.stat().st_mtime >= src.stat().st_mtime:
                return out
            png = embedded(src) or picture([src], TILE)
    except Unreadable as e:
        bad.write_text(json.dumps({"why": str(e)}), encoding="utf-8")
        os.chmod(bad, 0o664)
        return None
    except OSError as e:
        log.info("tile of %s: %s", item.get("name"), e)
        return None
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_bytes(png)
    os.chmod(tmp, 0o664)
    os.replace(tmp, out)
    return out
