"""C1070: the settings a model's author saved in a 3MF (Metadata/project_settings.config), read so that «Prepara e
stampa» can offer them — the articulated dolphin carried «Strength», 5 walls and 210 °C, and Aurora sliced it with
its own presets. Only what Aurora can pass on to its slicer: process name, nozzle temperature, supports, walls,
infill density. Nothing found (an STL, a file with no settings, a broken zip) = {}."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

CONFIG = "Metadata/project_settings.config"
MOST_BYTES = 4 << 20                       # the settings are some tens of kB: anything bigger is not read


def _first(v):
    return v[0] if isinstance(v, list) and v else v


def read(path: Path) -> dict:
    """{process?, nozzle_temp?, supports?, walls?, density?} from the 3MF's own settings."""
    if Path(path).suffix.lower() != ".3mf":
        return {}
    try:
        with zipfile.ZipFile(path) as z:
            info = z.getinfo(CONFIG)
            if info.file_size > MOST_BYTES:
                return {}
            d = json.loads(z.read(info))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return {}
    if not isinstance(d, dict):
        return {}
    out: dict = {}
    proc = _first(d.get("print_settings_id"))
    if isinstance(proc, str) and proc.strip():
        out["process"] = proc.strip()
    try:
        t = int(float(_first(d.get("nozzle_temperature"))))
        if 180 <= t <= 260:
            out["nozzle_temp"] = t
    except (TypeError, ValueError):
        pass
    if str(d.get("enable_support")) in ("0", "1"):
        out["supports"] = "off" if str(d["enable_support"]) == "0" else (
            "plate" if str(d.get("support_on_build_plate_only")) == "1" else "everywhere")
    try:
        w = int(_first(d.get("wall_loops")))
        if 1 <= w <= 20:
            out["walls"] = w
    except (TypeError, ValueError):
        pass
    try:
        dens = float(str(_first(d.get("sparse_infill_density"))).rstrip("%"))
        if 0 <= dens <= 100:
            out["density"] = dens
    except (TypeError, ValueError):
        pass
    return out


def overrides(author: dict) -> dict:
    """The part of the author's settings that goes to prt_slice.values (supports, walls, density)."""
    return {k: author[k] for k in ("supports", "walls", "density") if k in author}
