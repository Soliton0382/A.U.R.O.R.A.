# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖼️ A photo made into a lithophane (N191; owner, 20 Dec: «foto stampate sulla stampante 3D»): a white plate whose
thickness makes the picture when lit from behind — dark where it is thick, light where it is thin.

    stl(image_bytes, width_mm=100, thin_mm=0.8, thick_mm=3.0, frame_mm=3.0) → binary STL bytes, facts

The picture in grey, at most MOST_PX pixels across (a cell of width/px mm: ~0.3 mm at 100 mm, about the nozzle's
line), each pixel a column whose height follows its darkness; a frame at full thickness around it for strength; a
closed solid (top, bottom, four walls) ready for the slicer. Printed upright, in white, 100 % infill, is the usual
advice (not measured here). The image is read with Pillow inside its own pixel limit; nothing is kept but the model.
"""
from __future__ import annotations

import io
import struct

import numpy as np

MOST_PX = 330
MOST_BYTES = 20 << 20
MOST_PIXELS = 40_000_000            # C1162: checked on the header, before Pillow decodes anything
MOST_SIDES = 4                      # C1162: the longer side at most 4× the shorter


class Invalid(ValueError):
    """Not an image, or settings out of range."""


def _grey(data: bytes, px: int) -> np.ndarray:
    from PIL import Image, ImageOps
    if not data or len(data) > MOST_BYTES:
        raise Invalid(f"an image from 1 byte to {MOST_BYTES >> 20} MB")
    try:
        im = Image.open(io.BytesIO(data))               # the header only: nothing decoded yet
        w, h = im.size
        if w * h > MOST_PIXELS:                         # C1162: a small file can say a huge picture
            raise Invalid(f"a picture up to {MOST_PIXELS // 1_000_000} million pixels")
        if max(w, h) > MOST_SIDES * min(w, h):          # C1162: 8 × 1 000 000 px would be a plate km long
            raise Invalid(f"a picture at most {MOST_SIDES}× longer than wide")
        im.draft("L", (MOST_PX * 2, MOST_PX * 2))       # a JPEG decoded small at once (others: no effect)
        im = ImageOps.exif_transpose(im).convert("L")
    except Invalid:
        raise
    except Exception as e:                              # noqa: BLE001 — Pillow's errors are many
        raise Invalid(f"not an image Pillow can read ({type(e).__name__})") from None
    w, h = im.size
    if w < 8 or h < 8:
        raise Invalid("the image is too small")
    px = max(8, min(px, MOST_PX))
    im = im.resize((px, max(8, min(MOST_SIDES * px, round(h * px / w)))), Image.LANCZOS)
    return np.asarray(im, dtype=np.float64) / 255.0           # 0 black … 1 white


def heights(grey: np.ndarray, thin: float, thick: float, frame_px: int) -> np.ndarray:
    z = thin + (1.0 - grey) * (thick - thin)
    if frame_px > 0:
        z[:frame_px, :] = z[-frame_px:, :] = thick
        z[:, :frame_px] = z[:, -frame_px:] = thick
    return z[::-1]                                             # image rows top-down → y bottom-up


def _tris(z: np.ndarray, cell: float) -> np.ndarray:
    """A closed solid over the grid of vertex heights z (ny, nx): top, bottom at 0, four walls."""
    ny, nx = z.shape
    xs, ys = np.arange(nx) * cell, np.arange(ny) * cell
    X, Y = np.meshgrid(xs, ys)
    top = np.stack([X, Y, z], axis=-1)
    bot = np.stack([X, Y, np.zeros_like(z)], axis=-1)
    a, b, c, d = top[:-1, :-1], top[:-1, 1:], top[1:, 1:], top[1:, :-1]
    t = [np.stack([a, b, c], -2).reshape(-1, 3, 3), np.stack([a, c, d], -2).reshape(-1, 3, 3)]
    a, b, c, d = bot[:-1, :-1], bot[:-1, 1:], bot[1:, 1:], bot[1:, :-1]
    t += [np.stack([a, c, b], -2).reshape(-1, 3, 3), np.stack([a, d, c], -2).reshape(-1, 3, 3)]

    def wall(tp, bt, out):                                     # tp, bt: (n, 3) edge points; out: flip for the facing
        p0, p1, q0, q1 = tp[:-1], tp[1:], bt[:-1], bt[1:]
        w = [np.stack([p0, q0, q1], 1), np.stack([p0, q1, p1], 1)]
        if out:
            w = [x[:, ::-1] for x in w]
        t.extend(w)
    wall(top[0], bot[0], False)
    wall(top[-1], bot[-1], True)
    wall(top[:, 0], bot[:, 0], True)
    wall(top[:, -1], bot[:, -1], False)
    return np.concatenate(t).astype(np.float32)


def _binary(tris: np.ndarray) -> bytes:
    n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(ln > 0, n / np.where(ln > 0, ln, 1), 0).astype(np.float32)
    rec = np.zeros(len(tris), dtype=[("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")])
    rec["n"], rec["v"] = n, tris
    return b"Aurora lithophane".ljust(80, b" ") + struct.pack("<I", len(tris)) + rec.tobytes()


def stl(data: bytes, width_mm: float = 100.0, thin_mm: float = 0.8, thick_mm: float = 3.0,
        frame_mm: float = 3.0) -> tuple[bytes, dict]:
    try:
        width, thin, thick, frame = float(width_mm), float(thin_mm), float(thick_mm), float(frame_mm)
    except (TypeError, ValueError):
        raise Invalid("width, thin, thick and frame: numbers in mm") from None
    if not 20 <= width <= 250:
        raise Invalid("width: 20 to 250 mm")
    if not 0.4 <= thin < thick <= 10:
        raise Invalid("thicknesses: 0.4 ≤ thin < thick ≤ 10 mm")
    if not 0 <= frame <= 20:
        raise Invalid("frame: 0 to 20 mm")
    px = min(MOST_PX, round(width / 0.3))
    g = _grey(data, px)
    cell = width / (g.shape[1] - 1)
    z = heights(g, thin, thick, round(frame / cell))
    tris = _tris(z, cell)
    return _binary(tris), {"width_mm": round(width, 1), "height_mm": round(cell * (z.shape[0] - 1), 1),
                           "thin_mm": thin, "thick_mm": thick, "pixels": [int(z.shape[1]), int(z.shape[0])],
                           "triangles": int(len(tris))}
