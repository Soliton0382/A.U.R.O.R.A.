# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🎨 A model drawn in the colours of the spools chosen for it (C1036; owner, 20 Dec: «un'anteprima del modello che mi
fa vedere a quali colori di quale parte si riferisce»), and the drawing of every model picture (C1028, C1034).

    raster(verts, faces, ext, px)    -> Raster: which filament (0 = background, k = T(k-1)) and how lit, per pixel
    colourise(r, colours, size)      -> PNG bytes: each filament in its colour, reduced to `size`
    prepared(cfg, user, item)        -> the model's Raster, kept in `3d_models/.thumbs/<id>.paint.npz`
    preview(cfg, user, item, cols)   -> the PNG for those colours, kept in `.thumbs/colours/` (at most KEEP files)

The drawing is a z-buffer of points: every triangle is sampled on a grid finer than a pixel (a large one gets many
points, a scanned model's tiny ones their corners and centre), each point keeps the nearest depth. Only numpy, one
process: a 6.8 M-triangle project is read in seconds once, then every recolouring is a table lookup.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import sys_log

log = sys_log.get_logger("printers")
SS = 2                                                 # drawn at twice the size, then reduced: smooth edges
PREP = 512                                             # the prepared raster's size (before SS)
STEP = 0.9                                             # px between a triangle's samples
POINTS = 6_000_000                                     # points splatted per pass
KEEP = 200                                             # coloured previews kept per user
VERSION = 1                                            # bump when the raster changes: old .npz are drawn again
BG = (58, 62, 70)                                      # mid grey: black and white spools both show
DEFAULT = "#5CAAF5"                                    # a filament with no colour said
HEX = re.compile(r"#?[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?")
EYE = np.array([-0.55, -1.0, 0.75])                    # front left, from above: the slicer project's own plate view


@dataclass
class Raster:
    ext: np.ndarray                                    # (px, px) uint8: 0 background, k = filament T(k-1)
    shade: np.ndarray                                  # (px, px) uint8: light, 0..255
    used: list                                         # filaments (0-based) that print some triangle


def _view(verts: np.ndarray):
    eye = EYE / np.linalg.norm(EYE)
    right = np.cross([0.0, 0.0, 1.0], eye)
    right /= np.linalg.norm(right)
    up = np.cross(eye, right)
    c = (verts.min(0).astype(np.float64) + verts.max(0)) / 2
    v = verts.astype(np.float64) - c
    return v @ right, v @ up, v @ eye, eye


def _grid(n: int) -> np.ndarray:
    """Barycentric weights of a triangle sampled n steps a side (n=1: corners and centre)."""
    if n <= 1:                                         # smaller than a pixel: its centre (the corners are shared)
        return np.array([[1 / 3, 1 / 3, 1 / 3]], np.float32)
    i, j = np.meshgrid(np.arange(n + 1), np.arange(n + 1), indexing="ij")
    keep = i + j <= n
    a, b = i[keep] / n, j[keep] / n
    return np.stack([a, b, 1 - a - b], 1).astype(np.float32)


def raster(verts: np.ndarray, faces: np.ndarray, ext: np.ndarray, px: int) -> Raster:
    """The triangles from the front left, above; filament and light per pixel of a `px` square."""
    sx, sy, sz, eye = _view(verts)
    span = max(float(sx.max() - sx.min()), float(sy.max() - sy.min()), 1e-9)
    k = px * 0.88 / span
    X = ((sx - (sx.max() + sx.min()) / 2) * k + px / 2).astype(np.float32)
    Y = (px / 2 - (sy - (sy.max() + sy.min()) / 2) * k).astype(np.float32)
    Z = sz.astype(np.float32)
    v = verts.astype(np.float32)
    n = np.cross(v[faces[:, 1]] - v[faces[:, 0]], v[faces[:, 2]] - v[faces[:, 0]])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    light = np.array([-0.3, -0.7, 1.0], np.float32)
    light /= np.linalg.norm(light)
    lit = (0.35 + 0.65 * np.abs(n @ light)) * 255         # either winding: models from the web are not always outward
    tx, ty = X[faces], Y[faces]
    edge = np.max(np.hypot(tx - np.roll(tx, 1, 1), ty - np.roll(ty, 1, 1)), axis=1)
    steps = np.minimum(np.ceil(edge / STEP), 512).astype(np.int32)
    big = steps > 16                                       # few grids: exact up to 16 steps, powers of two above
    steps[big] = 2 ** np.ceil(np.log2(steps[big])).astype(np.int32)
    # one sort per pass: pixel, depth and triangle packed in a uint64 (a pixel's nearest point sorts last)
    kb = max(1, int(np.ceil(np.log2(px * px))))
    tb = max(1, int(np.ceil(np.log2(len(faces) + 1))))
    zb = min(24, 64 - kb - tb)
    if zb < 12:
        raise ValueError("too many triangles to draw")
    z0, z1 = float(Z.min()), float(Z.max())
    Zq = ((Z - z0) / max(z1 - z0, 1e-9) * ((1 << zb) - 1)).astype(np.uint64)
    zbuf = np.full(px * px, -1, np.int64)
    out_e = np.zeros(px * px, np.uint8)
    out_s = np.zeros(px * px, np.uint8)
    U = np.uint64
    for s in np.unique(steps):
        w = _grid(int(s))
        idx = np.nonzero(steps == s)[0]
        per = max(1, POINTS // len(w))
        for a in range(0, len(idx), per):
            t = idx[a:a + per]
            f = faces[t]
            ix = (tx[t] @ w.T).ravel().astype(np.int64)
            iy = (ty[t] @ w.T).ravel().astype(np.int64)
            zq = (Zq[f].astype(np.float32) @ w.T).ravel().astype(np.uint64)
            tri = np.repeat(t.astype(np.uint64), len(w))
            ok = (ix >= 0) & (ix < px) & (iy >= 0) & (iy < px)
            key = (iy * px + ix)[ok].astype(np.uint64)
            packed = np.sort((key << U(zb + tb)) | (zq[ok] << U(tb)) | tri[ok])
            k = packed >> U(zb + tb)
            last = np.ones(len(k), bool)
            last[:-1] = k[1:] != k[:-1]
            packed, k = packed[last], k[last].astype(np.int64)
            zq = ((packed >> U(tb)) & U((1 << zb) - 1)).astype(np.int64)
            tri = (packed & U((1 << tb) - 1)).astype(np.int64)
            near = zq > zbuf[k]
            k, zq, tri = k[near], zq[near], tri[near]
            zbuf[k] = zq
            out_e[k] = ext[tri]
            out_s[k] = lit[tri].astype(np.uint8)
    e, s = out_e.reshape(px, px), out_s.reshape(px, px)
    for _ in range(2):                                     # pinholes between samples: from the neighbours
        hole = e == 0
        pad_e, pad_s = np.pad(e, 1), np.pad(s, 1)
        near_e = [pad_e[1 + dy:px + 1 + dy, 1 + dx:px + 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
        near_s = [pad_s[1 + dy:px + 1 + dy, 1 + dx:px + 1 + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
        full = sum((n > 0).astype(np.int32) for n in near_e)
        fill = hole & (full >= 6)
        if not fill.any():
            break
        best_e = np.max(np.stack(near_e), 0)
        best_s = np.max(np.stack(near_s), 0)
        e = np.where(fill, best_e, e)
        s = np.where(fill, best_s, s)
    used = sorted({int(x) - 1 for x in np.unique(ext) if x > 0})
    return Raster(e.astype(np.uint8), s.astype(np.uint8), used)


def rgb(c: str | None) -> tuple[int, int, int]:
    c = (c or "").strip()
    if not HEX.fullmatch(c):
        c = DEFAULT
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def colourise(r: Raster, colours: list, size: int) -> bytes:
    """The raster in these colours (T0, T1, …; a filament past the list: the last one), `size` px square, PNG."""
    from PIL import Image
    top = int(r.ext.max()) if r.ext.size else 0
    pal = np.zeros((max(top, 1) + 1, 3), np.float32)
    pal[0] = BG
    cols = [rgb(c) for c in colours] or [rgb(DEFAULT)]
    for k in range(1, len(pal)):
        base = np.array(cols[min(k - 1, len(cols) - 1)], np.float32)
        pal[k] = 34 + base * (221 / 255)                   # lifted a little: a black spool keeps its shape
    img = pal[r.ext] * np.where(r.ext > 0, r.shade / 255.0, 1.0)[..., None]
    pic = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB")
    if pic.size[0] != size:
        pic = pic.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    pic.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def draw(verts, faces, ext, colours: list, size: int) -> bytes:
    return colourise(raster(verts, faces, ext, size * SS), colours, size)


def _paths(cfg, user, item) -> tuple[Path, Path]:
    from . import prt_library, prt_thumb
    root = prt_library.folder(cfg, user)
    return root / item["rel"], root / prt_thumb.THUMBS


def prepared(cfg, user: str | None, item: dict) -> tuple[Raster, list]:
    """The model's raster and its project colours, read once per file change (Unreadable: no picture)."""
    from . import prt_thumb
    src, d = _paths(cfg, user, item)
    npz = d / f"{item['id']}.paint.npz"
    mtime = src.stat().st_mtime
    try:
        if npz.is_file() and npz.stat().st_mtime >= mtime:
            with np.load(npz, allow_pickle=False) as z:
                if int(z["version"]) == VERSION:
                    return Raster(z["ext"], z["shade"], [int(x) for x in z["used"]]), [str(c) for c in z["colours"]]
    except (OSError, ValueError, KeyError) as e:
        log.info("paint cache of %s: %s", item.get("name"), e)
    with prt_thumb._drawing:                               # one at a time: never a CPU storm
        verts, faces, ext, cols = prt_thumb.painted(src)
        r = raster(verts, faces, ext, PREP * SS)
    d.mkdir(exist_ok=True, mode=0o770)                     # never setgid (C1024)
    tmp = npz.with_name(npz.name + ".tmp.npz")
    np.savez_compressed(tmp, ext=r.ext, shade=r.shade, used=np.array(r.used, np.int16),
                        colours=np.array(cols, dtype="U9"),
                        version=np.array(VERSION))
    os.chmod(tmp, 0o664)
    os.replace(tmp, npz)
    return r, cols


def preview(cfg, user: str | None, item: dict, colours: list, size: int = PREP) -> Path:
    """The model in these colours, a PNG kept in `.thumbs/colours/` (key: id, file time, colours)."""
    src, d = _paths(cfg, user, item)
    cols = [("#" + c.lstrip("#").upper()[:6]) if c else "" for c in colours]
    key = hashlib.sha1(f"{item['id']}|{src.stat().st_mtime_ns}|{size}|{VERSION}|{','.join(cols)}".encode()).hexdigest()[:16]
    out = d / "colours" / f"{item['id']}-{key}.png"
    if out.is_file():
        return out
    r, project = prepared(cfg, user, item)
    full = [cols[k] if k < len(cols) and cols[k] else (project[k] if k < len(project) else DEFAULT)
            for k in range(max(len(cols), len(project), 1))]
    png = colourise(r, full, size)
    out.parent.mkdir(exist_ok=True, mode=0o770)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_bytes(png)
    os.chmod(tmp, 0o664)
    os.replace(tmp, out)
    _trim(out.parent)
    return out


def _trim(d: Path) -> None:
    """At most KEEP previews: the oldest go (they are drawn again in milliseconds from the .npz)."""
    try:
        files = sorted(d.glob("*.png"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return
    for old in files[:-KEEP]:
        try:
            old.unlink()
        except OSError:
            pass
