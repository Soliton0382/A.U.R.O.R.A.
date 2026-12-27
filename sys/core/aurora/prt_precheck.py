# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔍 A model checked before printing, corrections proposed and chosen (N196; owner, 23 Dec, after the dolphin failed
twice: «aurora dovrebbe verificarli prima di stamparlo… lei propone, l'utente sceglie… e poi si va in stampa»).

    check(cfg, user, model_id, {"overrides"?, "nozzle_temp"?})  → {"facts", "findings": [...]}

Read on the model's own triangles (prt_thumb.triangles; a 3MF's parts as its mesh lists them, its build placement
not applied — said in the facts), as it lies:
  • the first layer: the area resting on the bed against the footprint; a small foot under a tall part → a brim;
  • overhangs: downward faces steeper than OVERHANG_DEG from vertical, away from the bed, with supports off →
    supports from the plate (the dolphin's lesson: everywhere filled its joints; the plate first);
  • parts: pieces that share no vertex; one not resting on the bed floats → supports everywhere; several pieces whose
    boxes overlap look printed in place (joints) → said, with no automatic fix (supports would fill the joints);
  • the author's settings saved in the 3MF (prt_author) against the choice: supports, walls, nozzle temperature.
Each finding: its reason in both languages, the fix as the slicer's overrides (prt_slice.values) — ticked one by one
or all on the page, its cost measured by «⚖️ compare» (prt_library_compare: the choice and each fix side by side).
Nothing is changed by itself.
"""
from __future__ import annotations

import numpy as np

from . import sys_config

OVERHANG_DEG = 45.0
BED_MM = 0.2
MOST_TRIS = 2_000_000
MOST_READ = 4_000_000                # C1162: larger models are not checked at all
MOST_PARTS = 60
SAMPLE = 300
SUNK = 0.05
MOST_ROUNDS = 200                   # C1162: labelling rounds before giving up on the pieces
CELLS = 4_000_000                   # C1162: points × triangles in one pass of inside() (~32 MB a float array)
MOST_FACES = 2000                   # C1162: overhang faces tested one by one; past it a sample
JITTER = np.array([1.37e-4, 2.71e-4, 0.0])


def _facts(tris: np.ndarray) -> dict:
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    n = np.cross(b - a, c - a)
    area2 = np.linalg.norm(n, axis=1)
    ok = area2 > 0
    nz = np.zeros(len(tris))
    nz[ok] = n[ok, 2] / area2[ok]
    area = area2 / 2
    z0 = float(tris[:, :, 2].min())
    zmin = tris[:, :, 2].min(axis=1)
    on_bed = (tris[:, :, 2].max(axis=1) - z0 < 0.05) & (nz < -0.99)
    down = nz < -np.cos(np.radians(90 - OVERHANG_DEG))          # steeper than OVERHANG_DEG from the vertical
    over = down & (zmin > z0 + BED_MM)
    lo, hi = tris.reshape(-1, 3).min(axis=0), tris.reshape(-1, 3).max(axis=0)
    size = hi - lo
    return {"contact_mm2": round(float(area[on_bed].sum()), 1), "footprint_mm2": round(float(size[0] * size[1]), 1),
            "height_mm": round(float(size[2]), 1), "size_mm": [round(float(x), 1) for x in size],
            "overhang_mm2": round(float(area[over].sum()), 1), "area_mm2": round(float(area.sum()), 1),
            "z0": z0}


def _parts(tris: np.ndarray) -> list[dict] | None:
    """Pieces that share no vertex (vertices rounded to 1 µm): each one's box and lowest point; None past MOST_PARTS
    pieces or when the labelling does not settle (C1162: no per-piece mask built for 100 000 loose triangles)."""
    v = np.round(tris.reshape(-1, 3) * 1000).astype(np.int64)
    _, idx = np.unique(v, axis=0, return_inverse=True)
    idx = idx.reshape(-1, 3)
    lab = np.arange(idx.max() + 1)
    for _ in range(MOST_ROUNDS):                       # min-label spreading with pointer jumping, all in numpy
        new = lab.copy()
        m = lab[idx].min(axis=1)
        for k in range(3):
            np.minimum.at(new, idx[:, k], m)
        np.minimum.at(new, lab, new)                    # each old label's root takes the smallest it reached
        while True:
            nxt = new[new]
            if np.array_equal(nxt, new):
                break
            new = nxt
        if np.array_equal(new, lab):
            break
        lab = new
    else:
        return None
    roots, inv = np.unique(lab[idx[:, 0]], return_inverse=True)
    if len(roots) > MOST_PARTS:
        return None
    out = []
    for k in range(len(roots)):
        mask = inv == k
        sel = tris[mask].reshape(-1, 3)
        out.append({"lo": sel.min(axis=0), "hi": sel.max(axis=0), "tris": int(mask.sum()), "mask": mask})
    return out


def inside(pts: np.ndarray, tris: np.ndarray) -> np.ndarray:
    """Which points lie inside the closed surface `tris`: a ray straight up from each, its crossings counted (odd =
    inside). Enough for a CAD body; a surface with holes may answer wrong for a few points."""
    out = np.zeros(len(pts), bool)
    if not len(pts) or not len(tris):
        return out
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    d = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
    ok = np.abs(d) > 1e-12
    a, b, c, d = a[ok], b[ok], c[ok], d[ok]
    step = max(1, CELLS // max(1, len(a)))              # C1162: points × triangles per pass held to CELLS
    for k in range(0, len(pts), step):
        p = pts[k:k + step, None, :] + JITTER               # off the shared edges of a mesh's triangles
        l1 = ((b[:, 1] - c[:, 1]) * (p[..., 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (p[..., 1] - c[:, 1])) / d
        l2 = ((c[:, 1] - a[:, 1]) * (p[..., 0] - c[:, 0]) + (a[:, 0] - c[:, 0]) * (p[..., 1] - c[:, 1])) / d
        l3 = 1 - l1 - l2
        hit = (l1 >= 0) & (l2 >= 0) & (l3 > 0)
        z = l1 * a[:, 2] + l2 * b[:, 2] + l3 * c[:, 2]
        out[k:k + step] = ((hit & (z > p[..., 2])).sum(axis=1) % 2) == 1
    return out


def _sample(x: np.ndarray, most: int = SAMPLE) -> np.ndarray:
    return x if len(x) <= most else x[np.linspace(0, len(x) - 1, most).astype(int)]


def _touching(tris: np.ndarray, parts: list[dict]) -> np.ndarray:
    """share[i, j]: the share of piece i's (sampled) vertices inside piece j — a body sunk into another is not a
    loose piece (CAD bodies never merged); 0 for pieces apart, as print-in-place joints are."""
    n = len(parts)
    share = np.zeros((n, n))
    for i, p in enumerate(parts):
        for j, q in enumerate(parts):
            if i != j and _overlap(p, q):
                pts = _sample(np.unique(tris[p["mask"]].reshape(-1, 3), axis=0))
                share[i, j] = inside(pts, tris[q["mask"]]).mean()
    return share


def _overlap(p: dict, q: dict) -> bool:
    return bool(np.all(p["lo"] < q["hi"]) and np.all(q["lo"] < p["hi"]))


def _nested(p: dict, q: dict) -> bool:
    """One box wholly inside the other with nothing sunk: a cavity's wall or a part inside a shell, not a joint."""
    return bool((np.all(p["lo"] >= q["lo"]) and np.all(p["hi"] <= q["hi"])) or
                (np.all(q["lo"] >= p["lo"]) and np.all(q["hi"] <= p["hi"])))


def _overhang_free(tris: np.ndarray, parts: list[dict], share: np.ndarray, f: dict) -> float:
    """The overhang area left once faces inside another piece (a body sunk into another) are taken out."""
    a, b, c = tris[:, 0], tris[:, 1], tris[:, 2]
    n = np.cross(b - a, c - a)
    area2 = np.linalg.norm(n, axis=1)
    nz = np.where(area2 > 0, n[:, 2] / np.where(area2 > 0, area2, 1), 0)
    over = (nz < -np.cos(np.radians(90 - OVERHANG_DEG))) & (tris[:, :, 2].min(axis=1) > f["z0"] + BED_MM)
    keep = over.copy()
    spared, cut = 0.0, 0.0                          # sampled pieces: their area, and its hidden share
    for i, p in enumerate(parts):
        idx = np.flatnonzero(over & p["mask"])
        others = [j for j in range(len(parts)) if j != i and (share[i, j] > 0 or share[j, i] > 0)]
        if not len(idx) or not others:
            continue
        if len(idx) > MOST_FACES:                      # C1162: a sample of the faces, the hidden share applied to all
            got = _sample(idx, MOST_FACES)
            hidden = np.zeros(len(got), bool)
            for j in others:
                hidden |= inside(tris[got].mean(axis=1), tris[parts[j]["mask"]])
            w = area2[got]
            share_hidden = float(w[hidden].sum() / w.sum()) if w.sum() > 0 else 0.0
            cut += share_hidden * float(area2[idx].sum())
            keep[idx] = False
            spared += float(area2[idx].sum())
            continue
        cen = tris[idx].mean(axis=1)
        hidden = np.zeros(len(idx), bool)
        for j in others:
            hidden |= inside(cen, tris[parts[j]["mask"]])
        keep[idx[hidden]] = False
    return round(float((area2[keep].sum() + spared - cut) / 2), 1)


def findings(tris: np.ndarray, author: dict | None, choice: dict) -> tuple[dict, list[dict]]:
    f = _facts(tris)
    ov = choice.get("overrides") or {}
    parts, share = None, None
    if len(tris) <= MOST_TRIS:
        parts = _parts(tris)
        if parts is not None:
            share = _touching(tris, parts)
            f["overhang_mm2"] = _overhang_free(tris, parts, share, f)
    out = []
    small = f["contact_mm2"] < max(25.0, 0.10 * f["footprint_mm2"])
    if small and f["height_mm"] > 2 * max(1.0, f["contact_mm2"]) ** 0.5 and ov.get("brim") != "on":
        out.append({"key": "brim", "fix": {"overrides": {"brim": "on"}},
                    "it": f"Appoggio piccolo ({f['contact_mm2']:g} mm² sul piatto) per un pezzo alto {f['height_mm']:g} mm: un brim lo tiene giù.",
                    "en": f"Small foot ({f['contact_mm2']:g} mm² on the bed) under a {f['height_mm']:g} mm tall part: a brim holds it down."})
    sup = ov.get("supports") or "off"
    if f["overhang_mm2"] > max(20.0, 0.02 * f["area_mm2"]) and sup == "off":
        out.append({"key": "supports", "fix": {"overrides": {"supports": "plate"}},
                    "it": f"{f['overhang_mm2']:g} mm² di sbalzi oltre {OVERHANG_DEG:g}° senza niente sotto: supporti dal piatto (non ovunque: riempirebbero le giunture).",
                    "en": f"{f['overhang_mm2']:g} mm² of overhangs past {OVERHANG_DEG:g}° with nothing under them: supports from the plate (not everywhere: they would fill the joints)."})
    if parts is not None and share is not None:
        f["parts"] = len(parts)
        sunk = (share > SUNK) | (share.T > SUNK)                     # bodies sunk into each other: one solid
        floating = [p for i, p in enumerate(parts) if p["lo"][2] > f["z0"] + BED_MM and not sunk[i].any()]
        f["floating"] = len(floating)
        if floating and sup != "everywhere":
            out.append({"key": "floating", "fix": {"overrides": {"supports": "everywhere"}},
                        "it": f"{len(floating)} pezzo/i non toccano il piatto: senza supporti ovunque verrebbero stampati nel vuoto.",
                        "en": f"{len(floating)} piece(s) do not touch the bed: without supports everywhere they would be printed in the air."})
        if any(_overlap(p, q) and not sunk[i, i + 1 + k] and not _nested(p, q)
               for i, p in enumerate(parts) for k, q in enumerate(parts[i + 1:])):
            out.append({"key": "in_place", "fix": None,
                        "it": "Sembra stampato in posizione (pezzi incastrati l'uno nell'altro): niente supporti nelle giunture; pareti esterne lente e Z-hop aiutano (non li imposto io).",
                        "en": "It looks printed in place (pieces nested in each other): no supports in the joints; slow outer walls and Z-hop help (not set by me)."})
    a = author or {}
    for k, word_it, word_en in (("supports", "supporti", "supports"), ("walls", "pareti", "walls")):
        if a.get(k) not in (None, "") and str(a[k]) != str(ov.get(k, "off" if k == "supports" else a[k])):
            out.append({"key": f"author_{k}", "fix": {"overrides": {k: a[k]}},
                        "it": f"L'autore del modello ha salvato {word_it}: {a[k]} (tu: {ov.get(k, '—')}).",
                        "en": f"The model's author saved {word_en}: {a[k]} (yours: {ov.get(k, '—')})."})
    if a.get("nozzle_temp") and a["nozzle_temp"] != choice.get("nozzle_temp"):
        out.append({"key": "author_temp", "fix": {"nozzle_temp": a["nozzle_temp"]},
                    "it": f"L'autore stampa a {a['nozzle_temp']} °C (tu: {choice.get('nozzle_temp') or 'quella del filamento'}).",
                    "en": f"The author prints at {a['nozzle_temp']} °C (yours: {choice.get('nozzle_temp') or 'the filament’s'})."})
    f.pop("z0", None)
    return f, out


def check(cfg: sys_config.Config, user: str | None, mid: str, choice: dict) -> dict:
    from . import prt_author, prt_library, prt_thumb      # their loggers read the configuration at import
    choice = choice if isinstance(choice, dict) else {}
    item, path = prt_library.get(cfg, user, mid)                       # KeyError: not this user's
    tris = prt_thumb.triangles(path)
    if len(tris) > MOST_READ:                          # C1162: 8 M triangles in float64 would be gigabytes
        raise prt_thumb.Unreadable(f"{len(tris):,} triangles: the check reads models up to {MOST_READ:,}")
    tris = tris.astype(np.float64)
    facts, found = findings(tris, prt_author.read(path), choice)
    facts["placement"] = "as the 3MF's mesh lists its parts (build placement not applied)" if path.suffix.lower() == ".3mf" else "as the file lies"
    return {"facts": facts, "findings": found}
