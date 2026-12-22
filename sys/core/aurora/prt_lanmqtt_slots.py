# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The LAN MQTT printer's multi-material unit, read (the owner's request of 20 Dec: «che Aurora sappia quali bobine sono
caricate leggendole dalla stampante»): the answer of method 2005, a read — nothing moves, heats or loads — made into
the vendor-neutral slots of prt_driver.Driver.slots. prt_lanmqtt asks; prt_spools.sync uses them."""
from __future__ import annotations

import re

# The answer's form is the community protocol document's and an independent client's (docs/local/N180_ricerca.md §9):
# canvas_info.canvas_list[].tray_list[] with tray_id (0-based), filament_type, filament_name, brand, filament_color
# "#RRGGBB", status 0 empty / 1 loaded / 2 in use; "?" or a leading "—" means not known. Asked again after SLOTS_S;
# a printer without the unit answers 1001 and is not asked again before NO_UNIT_S.
SLOTS_S, NO_UNIT_S, SLOTS_ANSWER_S = 30.0, 600.0, 3.0
_LABEL = re.compile(r"[^\x00-\x1f<>]{1,60}")


def _label(v, most: int = 60) -> str:
    s = str(v or "").strip()
    return "" if s in ("?", "-") or s.startswith("—") or not _LABEL.fullmatch(s) else s[:most]


def _colour(v) -> str:
    s = str(v or "").strip().lstrip("#")
    return "#" + s.upper() if re.fullmatch(r"[0-9A-Fa-f]{6}", s) else ""


def _int(v) -> int | None:
    try:
        return int(v) if not isinstance(v, bool) else None
    except (TypeError, ValueError):
        return None


def slots_of(info) -> list[dict] | None:
    """The unit's slots out of `canvas_info`: [{"slot" (1-based, unit after unit), "unit", "tray", "loaded",
    "material", "hex", "name", "brand", "active"}]; None when there is no connected unit."""
    if not isinstance(info, dict) or not isinstance(info.get("canvas_list"), list):
        return None
    active = (_int(info.get("active_canvas_id")), _int(info.get("active_tray_id")))
    out = []
    for unit in info["canvas_list"][:4]:
        cid = _int(unit.get("canvas_id")) if isinstance(unit, dict) else None
        if cid is None or not 0 <= cid < 4 or not _on(unit.get("connected")):
            continue
        for t in (unit.get("tray_list") or [])[:8] if isinstance(unit.get("tray_list"), list) else []:
            tid = _int(t.get("tray_id")) if isinstance(t, dict) else None
            if tid is None or not 0 <= tid < 4:
                continue
            st = _int(t.get("status"))
            loaded = st is not None and st >= 1
            out.append({"slot": cid * 4 + tid + 1, "unit": cid, "tray": tid, "loaded": loaded,
                        "material": _label(t.get("filament_type"), 20) if loaded else "",
                        "hex": _colour(t.get("filament_color")) if loaded else "",
                        "name": _label(t.get("filament_name")) if loaded else "",
                        "brand": _label(t.get("brand"), 40) if loaded else "", "active": (cid, tid) == active or st == 2})
    return sorted(out, key=lambda s: s["slot"]) if out else None


def _on(v) -> bool:
    i = _int(v)
    return bool(i) if i is not None else v is True
