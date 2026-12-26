# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1068: a model painted in several colours, printed with ONE spool for every colour.

The slicer sees as many filaments as the painting uses and prints a purge tower and a flush at every change, even when
all of them are the same spool (owner's dolphin, 23 Dec: 54 changes, 38.8 g of filament for a 7 g model). Here the
3MF is copied with the painting taken off (`paint_color`, `slic3rpe:mmu_segmentation`) and every object and part on
filament 1, so it is sliced as one colour: no tower, no flushes. Geometry, plates and every other setting untouched."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

PAINT = re.compile(rb'\s(?:paint_color|slic3rpe:mmu_segmentation)="[^"]*"')
EXTRUDER = re.compile(rb'(<metadata\s+key="extruder"\s+value=")\d+(")')


def flatten(src: Path, dst: Path) -> int:
    """Copy `src` (a 3MF) to `dst` in one colour; the number of painted triangles taken off."""
    n = 0
    from .prt_3mf import check_zip
    with zipfile.ZipFile(src) as zin:
        check_zip(zin)                                 # C1101: before a byte is written
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            name = item.filename.lower()
            if name.endswith(".model"):
                data, k = PAINT.subn(b"", data)
                n += k
            elif name == "metadata/model_settings.config":
                data = EXTRUDER.sub(rb"\g<1>1\g<2>", data)
            zout.writestr(item, data)
    return n
