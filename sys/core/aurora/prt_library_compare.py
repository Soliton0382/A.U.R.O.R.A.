# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""⚖️ A model sliced in a few ways, side by side, before printing (owner, 26 Dec, after a 20-hour print: «la prossima
volta 2–3 varianti… per confrontare ore e grammi»).

    compare(cfg, user, model_id, {"nozzle", "process", "spools", "overrides"?, "nozzle_temp"?, "variants"?: [...]})

Each variant — {"label", "nozzle"?, "process"?, "overrides"?} over the base choice — is sliced as a real job
(prt_library_job.make: the same presets, the same checks), so the one chosen is sent from its own card. Without
«variants», `defaults` proposes: the choice as it is, two walls, the coarsest layer of the same nozzle (its «Draft»
presets), and the next bigger nozzle's «Standard» (a nozzle to change by hand: said on the row).
At most MOST variants; one slicer at a time, one after the other.
"""
from __future__ import annotations

import re
import threading

from . import prt_library_job, prt_slice, sys_config

MOST = 4
_one = threading.Lock()             # C1162: one comparison at a time on the machine (each up to MOST slicers)
Invalid = prt_library_job.Invalid


def _layer(name: str) -> float:
    m = re.match(r"\s*(\d+(?:\.\d+)?)\s*mm", name)
    return float(m[1]) if m else 0.0


def _num(n: str) -> float:
    try:
        return float(n)
    except ValueError:
        return 0.0


def defaults(cfg: sys_config.Config, nozzle: str, process: str) -> list[dict]:
    have = prt_slice.presets(cfg)
    out = [{"label": "as chosen", "key": "base"}, {"label": "2 walls", "key": "walls", "overrides": {"walls": 2}}]
    procs = (have.get(nozzle) or {}).get("process") or []
    coarse = max((p for p in procs if "Draft" in p), key=_layer, default=None)
    if coarse and coarse != process and _layer(coarse) > _layer(process):
        out.append({"label": f"{_layer(coarse):g} mm layers", "key": "layers", "process": coarse})
    bigger = sorted((n for n in have if _num(n) > _num(nozzle)), key=_num)
    if bigger:
        std = next((p for p in have[bigger[0]].get("process") or [] if "Standard" in p), None)
        if std:
            out.append({"label": f"{bigger[0]} mm nozzle", "key": "nozzle", "nozzle": bigger[0], "process": std,
                        "by_hand": True})
    return out[:MOST]


def compare(cfg: sys_config.Config, user: str | None, mid: str, body: dict) -> dict:
    body = body if isinstance(body, dict) else {}
    nozzle, process = str(body.get("nozzle") or ""), str(body.get("process") or "")
    variants = body.get("variants")
    if variants is None:
        variants = defaults(cfg, nozzle, process)
    if not isinstance(variants, list) or not 1 <= len(variants) <= MOST:
        raise Invalid(f"variants: 1 to {MOST}")
    if not _one.acquire(blocking=False):
        raise Invalid("another comparison is slicing now: try again when it ends")
    try:
        return _rows(cfg, user, mid, body, variants, nozzle, process)
    finally:
        _one.release()


def _rows(cfg, user, mid, body, variants, nozzle, process) -> dict:
    base_ov = body.get("overrides") if isinstance(body.get("overrides"), dict) else {}
    rows = []
    for v in variants:
        if not isinstance(v, dict):
            raise Invalid("each variant an object")
        ov = {**base_ov, **(v.get("overrides") if isinstance(v.get("overrides"), dict) else {})}
        one = {k: body[k] for k in ("spools", "nozzle_temp") if k in body}
        one.update(nozzle=str(v.get("nozzle") or nozzle), process=str(v.get("process") or process))
        if ov:
            one["overrides"] = ov
        label = str(v.get("label") or "")[:60]
        try:
            job = prt_library_job.make(cfg, user, mid, one)
        except (Invalid, prt_slice.Refused, prt_slice.SliceError) as e:
            rows.append({"label": label, "key": v.get("key"), "error": str(e)[:300]})
            continue
        plates = job["plates"]
        rows.append({"label": label, "key": v.get("key"), "by_hand": bool(v.get("by_hand")),
                     "nozzle": job["nozzle"], "process": job["process"], "overrides": ov,
                     "time_s": round(sum(float(p["stats"].get("time_s") or 0) for p in plates), 1),
                     "weight_g": round(sum(float(p["stats"].get("weight_g") or 0) for p in plates), 2),
                     "layers": sum(int(p["stats"].get("layers") or 0) for p in plates), "job": job})
    ok = [r for r in rows if "error" not in r]
    best = {"fastest": min(ok, key=lambda r: r["time_s"])["key"] if ok else None,
            "lightest": min(ok, key=lambda r: r["weight_g"])["key"] if ok else None}
    return {"variants": rows, "best": best}
