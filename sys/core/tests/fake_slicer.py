# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A stand-in for the slicer's command line (N180 phase B tests: no Flatpak, no slicer installed). It answers the
options prt_slice uses, writes what the real one writes (measured 4 Dec, M418: plate_1.gcode, plate_1.statistics.json,
result.json; --export-3mf a 3MF with Metadata/model_settings.config) and records every call.

    fake_slicer.py --record <file.jsonl> [--mode ok|fail|sleep|nohelp] [--scale F] <the slicer's options and models>
--scale (N180 C, a «new version» in the update's trial): time and grams times F.
The grams are invented but follow the settings: each object 2 g + 0.05 g per % of its infill, a change at a height
moves half of the object to the other filament, each filament change 0.5 g of purge."""
import json
import sys
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET


def opts(argv):
    o, files, i = {}, [], 0
    flags = {"--help", "--export-statistics"}
    while i < len(argv):
        a = argv[i]
        if a in flags:
            o[a] = True
        elif a.startswith("--"):
            o[a] = argv[i + 1]
            i += 1
        else:
            files.append(a)
        i += 1
    return o, files


def density(proc: dict) -> float:
    return float(str(proc.get("sparse_infill_density", "15%")).rstrip("%"))


def main() -> int:
    o, files = opts(sys.argv[1:])
    rec = Path(o.pop("--record"))
    mode = o.pop("--mode", "ok")
    scale = float(o.pop("--scale", 1))
    with rec.open("a") as fh:
        fh.write(json.dumps({"argv": sys.argv[1:], "mode": mode}) + "\n")
    Path("result.json").write_text(json.dumps({"return_code": 0}))   # the real one writes it where it runs (C866)
    if "--help" in o:
        if mode == "nohelp":
            print("error: app/org.example.Slicer/x86_64/stable not installed", file=sys.stderr)
            return 1
        print("Usage: slicer [ OPTIONS ] [ file.3mf/file.stl ... ]\n --slice\n --load-settings\n --load-filaments")
        return 0
    if mode == "sleep":
        time.sleep(60)
    out = Path(o["--outputdir"])
    if mode == "fail":
        (out / "result.json").write_text(json.dumps({"return_code": -62, "error_string": "The temperature difference "
                                                     "of the filaments used is too large."}))
        return 194
    settings = o["--load-settings"].split(";")
    proc = json.loads(Path(settings[1]).read_text())
    nfil = len(o["--load-filaments"].split(";"))
    if "--export-3mf" in o:                                   # the first run: the slicer's own 3MF
        ids = [int(x) for x in o.get("--load-filament-ids", "").split(",") if x] or [1] * len(files)
        objs = "".join(f'  <object id="{2 * k + 2}" auto_drop="1">\n    <metadata key="name" value="{Path(f).name}"/>\n'
                       f'    <metadata key="extruder" value="{ids[k]}"/>\n    <part id="{2 * k + 1}" '
                       f'subtype="normal_part">\n      <metadata key="name" value="{Path(f).name}"/>\n    </part>\n'
                       '  </object>\n' for k, f in enumerate(files))
        with zipfile.ZipFile(out / o["--export-3mf"], "w") as z:
            z.writestr("3D/3dmodel.model", "<model/>")
            z.writestr("Metadata/model_settings.config", f'<?xml version="1.0" encoding="UTF-8"?>\n<config>\n{objs}</config>\n')
        (out / "result.json").write_text(json.dumps({"return_code": 0, "error_string": "Success."}))
        return 0
    model = Path(files[0])
    objects, change = [], None
    if model.suffix == ".3mf":
        with zipfile.ZipFile(model) as z:
            names = z.namelist()
            ms = ET.fromstring(z.read("Metadata/model_settings.config"))
            if "Metadata/custom_gcode_per_layer.xml" in names:
                layer = ET.fromstring(z.read("Metadata/custom_gcode_per_layer.xml")).find("plate/layer")
                change = {"z": float(layer.get("top_z")), "filament": int(layer.get("extruder"))}
            with rec.open("a") as fh:
                fh.write(json.dumps({"model_settings": z.read("Metadata/model_settings.config").decode(),
                                     "change": change}) + "\n")
        for obj in ms.findall("object"):
            meta = {m.get("key"): m.get("value") for m in obj.findall("metadata")}
            d = float(meta.get("sparse_infill_density", f"{density(proc)}%").rstrip("%"))
            objects.append({"name": meta["name"], "extruder": int(meta.get("extruder", 1)), "weight": 2 + 0.05 * d})
    else:
        objects.append({"name": model.name, "extruder": 1, "weight": 2 + 0.05 * density(proc)})
    per = [0.0] * nfil
    for ob in objects:
        if change:
            per[ob["extruder"] - 1] += ob["weight"] / 2
            per[change["filament"] - 1] += ob["weight"] / 2
        else:
            per[ob["extruder"] - 1] += ob["weight"]
    used = sorted({ob["extruder"] for ob in objects} | ({change["filament"]} if change else set()))
    changes = len(used) - 1
    per = [w * scale for w in per]
    total = sum(per) + 0.5 * changes * scale
    t = (600 + 60 * len(objects) + 120 * changes) * scale
    tools = "".join(f"T{u - 1}\nG1 X1 Y1 E1\n" for u in used)
    (out / "plate_1.gcode").write_text("; HEADER_BLOCK_START\n; generated by a fake slicer\n; total layer number: 100\n"
                                       f"; HEADER_BLOCK_END\n\n{tools}"
                                       f"; total filament used [g] = {total:.2f}\n")
    stats = {"summary": {"time": t, "weight": total, "layer_count": 100, "filament_changes": changes,
                         "filaments": [{"id": k + 1, "weight": w, "length": w * 330, "model": {"weight": w}}
                                       for k, w in enumerate(per) if w]},
             "objects": [{"name": ob["name"], "weight": ob["weight"]} for ob in objects]}
    (out / "plate_1.statistics.json").write_text(json.dumps(stats))
    (out / "result.json").write_text(json.dumps({"return_code": 0, "error_string": "Success.", "warnings": [],
                                                 "sliced_plates": [{"id": 1, "warning_message": ""}]}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
