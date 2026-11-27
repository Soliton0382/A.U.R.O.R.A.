# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The 2-D field as an SVG without any library: each triangle coloured by its mean value on a sequential ramp (one
hue family, light to dark: magnitude), a colour bar with the minimum and maximum, the shape's real proportions."""
from __future__ import annotations

from html import escape

RAMP = ["#f7fbff", "#deebf7", "#c6dbef", "#9ecae1", "#6baed6", "#4292c6", "#2171b5", "#08519c", "#08306b"]


def _hex(t: float) -> str:
    t = min(1.0, max(0.0, t)) * (len(RAMP) - 1)
    i = min(int(t), len(RAMP) - 2)
    a, b, w = RAMP[i], RAMP[i + 1], t - i
    return "#" + "".join(f"{round(int(a[k:k + 2], 16) * (1 - w) + int(b[k:k + 2], 16) * w):02x}" for k in (1, 3, 5))


def draw(field: dict, title: str, unit: str = "", size: int = 560) -> str:
    xy, tri, u = field["xy"], field["tri"], field["u"]
    xs, ys = [p[0] for p in xy], [p[1] for p in xy]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    span = max(x1 - x0, y1 - y0) or 1.0
    s = size / span
    w, h = (x1 - x0) * s, (y1 - y0) * s
    lo, hi = min(u), max(u)
    rng = (hi - lo) or 1.0
    pad, bar = 40, 90
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w + 2 * pad + bar:.0f} {h + 2 * pad:.0f}" '
           f'font-family="sans-serif" font-size="13"><rect width="100%" height="100%" fill="#ffffff"/>',
           f'<text x="{pad}" y="24" fill="#222">{escape(title)}</text><g>']
    for t in tri:
        pts = " ".join(f"{pad + (xy[i][0] - x0) * s:.1f},{pad + (y1 - xy[i][1]) * s:.1f}" for i in t)
        c = _hex((sum(u[i] for i in t) / 3 - lo) / rng)
        out.append(f'<polygon points="{pts}" fill="{c}" stroke="{c}" stroke-width="0.3"/>')
    out.append("</g>")
    bx = pad + w + 30
    for k in range(40):
        out.append(f'<rect x="{bx:.0f}" y="{pad + h * (1 - (k + 1) / 40):.1f}" width="16" height="{h / 40 + 0.5:.1f}" '
                   f'fill="{_hex((k + 0.5) / 40)}"/>')
    out.append(f'<text x="{bx + 22:.0f}" y="{pad + 10}" fill="#222">{hi:.4g} {escape(unit)}</text>')
    out.append(f'<text x="{bx + 22:.0f}" y="{pad + h:.0f}" fill="#222">{lo:.4g} {escape(unit)}</text></svg>')
    return "\n".join(out)
