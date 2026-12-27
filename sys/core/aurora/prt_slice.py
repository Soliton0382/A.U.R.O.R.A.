# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ A model sliced for a 3D printer (N180 phase B): the slicer's own command line, run in a temporary folder with a
timeout, on Aurora's presets (prt_profiles: per nozzle, every process checked against its nozzle).

    slice_models(cfg, [model.stl, …], "0.4", "<process>", ["<filament 1>", …], ids=[1, 2], objects=[{…}, {…}],
                 change={"z": 10, "filament": 2}, out=<folder>)
gives the G-code of each plate, the slicer's statistics (time, grams per filament, layers, per object) and its warnings.

How (measured 4 Dec, M418): the command comes from AURORA_SLICER_CMD, whose {work} and {profiles} are this job's folder
and the presets' (a Flatpak sees only the folders it is given; the default switches its network off). The slicer needs a
data folder with a «system» folder in it: an empty one in the job's folder is enough, nothing of a user's own slicer is
read. One model and nothing per object: one run. Several parts, per-part settings or a colour change at a height: a
first run writes the slicer's own 3MF (the parts arranged, each with its filament), Aurora adds the per-object keys to
its Metadata/model_settings.config and the change to Metadata/custom_gcode_per_layer.xml, a second run slices it.
The slicer honours the per-object keys (a part's grams followed its infill); a change at a height it honours only
when every part is on one filament (with parts on different filaments it was ignored, M418): refused then, here.

A process that does not fit the nozzle is refused before anything runs. Never the network: the slicer gets only files.
"""
from __future__ import annotations

import getpass
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import prt_profiles, sys_config

PATTERNS = ("rectilinear", "grid", "gyroid", "honeycomb", "cubic", "adaptivecubic", "triangles", "3dhoneycomb",
            "lightning", "crosshatch", "zig-zag", "concentric")      # names the slicer 2.5.3 knows (its binary)
OVERRIDES = {"pattern": "sparse_infill_pattern", "density": "sparse_infill_density", "walls": "wall_loops",
             "top": "top_shell_layers", "bottom": "bottom_shell_layers"}
SUPPORTS = ("off", "plate", "everywhere")
# Owner, 23 Dec: where a colour change's purge goes — the tower, or hidden in the infill and supports first
PURGES = ("tower", "hidden")
NOZZLE_C = (180, 260)                                # a nozzle temperature asked for a job (PLA to PETG-ish)
MODELS = (".stl", ".3mf", ".obj", ".step", ".stp")   # OBJ/STEP: read by the slicer's loader (not measured here)
MOST_FILAMENTS = 16
_checked: dict[str, tuple[float, dict]] = {}
CHECK_FOR_S = 600.0


class SliceError(RuntimeError):
    """The slicer did not give a G-code; the text says why (the slicer's own words when it gave some)."""


class NotInstalled(SliceError):
    """The slicer's command does not run for the account Aurora runs as."""


class Refused(ValueError):
    """What was asked cannot be sliced as it is (a process for another nozzle, an unknown preset, a wrong value)."""


RECORD = Path("/var/lib/aurora-slicer/installed.json")   # root's record of the system-wide slicer (sys_root_slicer)
# the services' command once root installed the slicer system-wide (N180 C): the system's installation only (never a
# user's own), no network, only the job's folder — the presets are copied into it, root's folder is never exposed
SYSTEM_CMD = "flatpak run --system --unshare=network --filesystem={work} --command=orca-slicer com.orcaslicer.OrcaSlicer"


def system(record: Path | None = None) -> dict | None:
    """Root's record of the installed slicer {"active", "versions": {v: {"profiles", …}}}, or None: missing, not
    root's, writable by others, or unreadable (then the settings alone decide)."""
    f = record or RECORD
    try:
        st = os.lstat(f)
        if os.name == "posix" and (st.st_uid != 0 or st.st_mode & 0o022 or os.path.islink(f)):
            return None
        d = json.loads(f.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) and d.get("active") in (d.get("versions") or {}) else None
    except (OSError, ValueError):
        return None


def _default(cfg: sys_config.Config, key: str) -> bool:
    v = str(cfg[key] or "").strip()
    return not v or v == str(cfg.specs[key].get("recommended", ""))


def command(cfg: sys_config.Config) -> str:
    """The admin's own command, or — the setting at its default and the slicer installed by root — the system's."""
    if _default(cfg, "AURORA_SLICER_CMD") and system() is not None:
        return SYSTEM_CMD
    return str(cfg["AURORA_SLICER_CMD"] or "").strip()


def root(cfg: sys_config.Config) -> Path:
    """The presets: the admin's own folder, or — at the default and installed by root — root's for the active version."""
    rec = system() if _default(cfg, "AURORA_SLICER_PROFILES") else None
    if rec is not None and rec["versions"][rec["active"]].get("profiles"):
        return Path(rec["versions"][rec["active"]]["profiles"])
    return cfg.path("AURORA_SLICER_PROFILES")


def presets(cfg: sys_config.Config) -> dict:
    """{nozzle: {"process": [...], "filament": [...]}} from the presets' index (prt_profiles.build); {} without one."""
    try:
        idx = json.loads((root(cfg) / "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {tag: {"process": list(r.get("process") or []), "filament": list(r.get("filament") or []),
                  "machine": r.get("machine", "")} for tag, r in (idx.get("nozzles") or {}).items()}


def argv(cfg: sys_config.Config, work: Path) -> list[str]:
    """The slicer's command with this job's folder and the presets' folder put in."""
    raw = command(cfg)
    if not raw:
        raise NotInstalled("no slicer command (AURORA_SLICER_CMD is empty)")
    words = shlex.split(raw, posix=os.name != "nt")
    if os.name == "nt":                                    # Windows keeps a quoted path's quotes: the program's own
        words = [w[1:-1] if len(w) > 1 and w[0] == w[-1] == '"' else w for w in words]
    return [w.replace("{work}", str(work)).replace("{profiles}", str(root(cfg))) for w in words]


def available(cfg: sys_config.Config, refresh: bool = False) -> dict:
    """Does the slicer run for this account? {"ok", "why", "account"}; asked once per ten minutes."""
    rec = system()
    key = f"{command(cfg)}|{(rec or {}).get('active', '')}"
    hit = _checked.get(key)
    if hit and not refresh and time.monotonic() - hit[0] < CHECK_FOR_S:
        return hit[1]
    try:
        account = getpass.getuser()
    except (OSError, KeyError):
        account = "?"
    out = {"ok": False, "why": "", "account": account,     # the version root installed, when the system's runs
           "version": rec["active"] if rec is not None and command(cfg) == SYSTEM_CMD else ""}
    with tempfile.TemporaryDirectory(prefix="aurora-slicer-") as w:
        try:
            r = subprocess.run(argv(cfg, Path(w)) + ["--help"], capture_output=True, text=True, timeout=90,
                               stdin=subprocess.DEVNULL, cwd=w,       # C866: it writes result.json where it runs
                               preexec_fn=_no_core if os.name != "nt" else None)
            text = (r.stdout or "") + (r.stderr or "")
            if "--slice" in text and "--load-settings" in text:
                out.update(ok=True, why="")
            else:
                first = next((s.strip() for s in text.splitlines() if s.strip()), "no answer")
                out["why"] = f"the slicer is not installed for the account «{account}»: {first[:200]}"
        except NotInstalled as e:
            out["why"] = str(e)
        except FileNotFoundError:
            out["why"] = f"the slicer's program is not on this computer (AURORA_SLICER_CMD), account «{account}»"
        except (OSError, subprocess.SubprocessError) as e:
            out["why"] = f"the slicer did not answer ({type(e).__name__})"
    _checked[key] = (time.monotonic(), out)
    return out


def values(o: dict | None) -> dict:
    """Overrides {pattern, density, walls, top, bottom, supports, purge, brim} checked → the slicer's own keys and strings."""
    out = {}
    for k, v in (o or {}).items():
        if v in (None, ""):
            continue
        if k == "supports":                              # owner, 23 Dec: an overhang that needs holding (tree)
            if v not in SUPPORTS:
                raise Refused(f"supports: one of {', '.join(SUPPORTS)}")
            out.update({"enable_support": "0" if v == "off" else "1", "support_type": "tree(auto)",
                        "support_on_build_plate_only": "1" if v == "plate" else "0"})
            continue
        if k == "brim":                                  # N196: a brim around a small foot (the slicer's brim_type)
            if v not in ("on", "off"):
                raise Refused("brim: on or off")
            out["brim_type"] = "outer_only" if v == "on" else "no_brim"
            continue
        if k == "purge":
            if v not in PURGES:
                raise Refused(f"purge: one of {', '.join(PURGES)}")
            on = "1" if v == "hidden" else "0"
            out.update({"flush_into_infill": on, "flush_into_support": on})
            continue
        if k not in OVERRIDES:
            raise Refused(f"unknown setting {k!r}")
        if k == "pattern":
            if v not in PATTERNS:
                raise Refused(f"pattern: one of {', '.join(PATTERNS)}")
            out[OVERRIDES[k]] = str(v)
            continue
        try:
            n = float(v) if k == "density" else int(v)
        except (TypeError, ValueError):
            raise Refused(f"{k}: a number") from None
        top = 100 if k == "density" else 20
        if not 0 <= n <= top or (k == "walls" and n < 1):
            raise Refused(f"{k}: {1 if k == 'walls' else 0} to {top}")
        out[OVERRIDES[k]] = f"{n:g}%" if k == "density" else str(n)
    return out


def _preset(cfg, nozzle: str, kind: str, name: str) -> Path:
    have = presets(cfg).get(nozzle)
    if have is None:
        raise Refused(f"no presets for a {nozzle} mm nozzle")
    if name not in have[kind]:
        raise Refused(f"{kind} «{name}» is not a preset for the {nozzle} mm nozzle")
    return root(cfg) / nozzle / kind / f"{name}.json"


def _edit(src: Path, dst: Path, objects: list[dict], names: list[str], change: dict | None) -> None:
    """The slicer's own 3MF with the per-object keys and the change at a height added; nothing else touched."""
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "Metadata/model_settings.config" and any(objects):
                tree = ET.ElementTree(ET.fromstring(data))
                seen = 0
                for obj in tree.getroot().findall("object"):
                    name = next((m.get("value") for m in obj.findall("metadata") if m.get("key") == "name"), "")
                    if name in names and objects[names.index(name)]:
                        seen += 1
                        at = max(i for i, c in enumerate(list(obj)) if c.tag == "metadata") + 1
                        for k, v in objects[names.index(name)].items():
                            m = ET.Element("metadata", {"key": k, "value": v})
                            m.tail = "\n    "
                            obj.insert(at, m)
                            at += 1
                if seen != sum(1 for o in objects if o):
                    raise SliceError("the slicer's 3MF does not hold every part")
                data = ET.tostring(tree.getroot(), encoding="UTF-8", xml_declaration=True)
            zout.writestr(item, data)
        if change:
            zout.writestr("Metadata/custom_gcode_per_layer.xml",
                          '<?xml version="1.0" encoding="utf-8"?>\n<custom_gcodes_per_layer>\n<plate>\n'
                          '<plate_info id="1"/>\n'
                          f'<layer top_z="{float(change["z"]):g}" type="2" extruder="{int(change["filament"])}" '
                          'color="" extra="" gcode="tool_change"/>\n<mode value="MultiAsSingle"/>\n</plate>\n'
                          '</custom_gcodes_per_layer>\n')


def _no_core() -> None:
    """In the child: no core dump, so a crashing slicer never reaches the desktop's crash reporter (C858)."""
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


POST_PROCESS = re.compile(rb'<metadata\s+key="(?:post_process|filename_format)"[^>]*/>\s*')


def _project_settings_off(src: Path, dst: Path) -> None:
    """C1102 (audit 26 Dec): a 3MF carries its maker's settings (Metadata/project_settings.config, a plate's config,
    «post_process»: scripts the slicer RUNS after slicing) — copied without them; the presets Aurora chose are the
    settings. Each object's own keys stay, but never post_process. Bombs refused first (C1101)."""
    from .prt_3mf import check_zip
    with zipfile.ZipFile(src) as zin:
        check_zip(zin)
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                low = item.filename.lower().lstrip("/")
                if low.startswith("metadata/") and low.endswith(".config") and low != "metadata/model_settings.config":
                    continue
                data = zin.read(item.filename)
                if low == "metadata/model_settings.config":
                    data = POST_PROCESS.sub(b"", data)
                zout.writestr(item, data)


def _run(cmd: list[str], timeout: float, log: Path) -> int:
    """One run of the slicer, its output in `log`; stopped (with its children) after `timeout`."""
    posix = os.name != "nt"
    with log.open("ab") as fh:
        p = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             start_new_session=posix, cwd=log.parent,    # C866: never in the caller's folder
                             preexec_fn=_no_core if posix else None)
        try:
            return p.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if posix:
                try:
                    os.killpg(p.pid, 9)
                except OSError:
                    p.kill()
            else:
                p.kill()
            p.wait(5)
            raise SliceError(f"the slicer took more than {timeout:g} s: stopped") from None


def _stats(f: Path) -> dict:
    d = json.loads(f.read_text(encoding="utf-8"))
    s = d.get("summary") or {}
    return {"time_s": round(float(s.get("time") or 0), 1), "weight_g": round(float(s.get("weight") or 0), 2),
            "layers": int(s.get("layer_count") or 0), "filament_changes": int(s.get("filament_changes") or 0),
            "filaments": [{"id": int(x.get("id", 0)), "weight_g": round(float(x.get("weight") or 0), 2),
                           "length_mm": round(float(x.get("length") or 0), 1),
                           "model_g": round(float((x.get("model") or {}).get("weight") or 0), 2)}
                          for x in s.get("filaments") or []],
            "objects": [{"name": str(o.get("name", "")), "weight_g": round(float(o.get("weight") or 0), 2)}
                        for o in d.get("objects") or []]}


def slice_models(cfg: sys_config.Config, models: list, nozzle: str, process: str, filaments: list[str], *, out: Path,
          ids: list[int] | None = None, overrides: dict | None = None, objects: list[dict] | None = None,
          change: dict | None = None, timeout: float | None = None, nozzle_temp: int | None = None) -> dict:
    """Slice `models` (STL or 3MF files) into `out`: {"plates": [{"gcode", "stats"}], "warnings", "seconds"}."""
    models = [Path(m) for m in models]
    if not models or any(m.suffix.lower() not in MODELS or not m.is_file() for m in models):
        raise Refused("one or more STL or 3MF files")
    if not 1 <= len(filaments) <= MOST_FILAMENTS:
        raise Refused(f"1 to {MOST_FILAMENTS} filaments")
    ids = list(ids or [1] * len(models))
    if len(ids) != len(models) or any(not 1 <= int(i) <= len(filaments) for i in ids):
        raise Refused("each model a filament among those given")
    objects = [values(o) for o in (objects or [None] * len(models))]
    if len(objects) != len(models):
        raise Refused("per-object settings: one per model")
    if change:
        if len(set(ids)) != 1:
            raise Refused("a change at a height needs every part on one filament (the slicer ignores it otherwise)")
        if not 1 <= int(change.get("filament", 0)) <= len(filaments) or not float(change.get("z", 0)) > 0:
            raise Refused("change: a height above 0 and a filament among those given")
    if nozzle_temp is not None and not (isinstance(nozzle_temp, int) and NOZZLE_C[0] <= nozzle_temp <= NOZZLE_C[1]):
        raise Refused(f"nozzle temperature: {NOZZLE_C[0]} to {NOZZLE_C[1]} °C")
    machine = root(cfg) / nozzle / "machine.json"
    proc_file = _preset(cfg, nozzle, "process", process)
    fil_files = [_preset(cfg, nozzle, "filament", f) for f in filaments]
    proc = json.loads(proc_file.read_text(encoding="utf-8"))
    why = prt_profiles.check_process(proc, float(nozzle))
    if why:
        raise Refused(f"«{process}» does not fit the {nozzle} mm nozzle: " + "; ".join(why))
    timeout = float(timeout or cfg["AURORA_SLICER_TIMEOUT_S"])
    t0 = time.monotonic()
    work = Path(tempfile.mkdtemp(prefix="aurora-slice-"))
    try:
        (work / "data" / "system").mkdir(parents=True)
        names = []
        for k, m in enumerate(models):
            names.append(f"part_{k}{m.suffix.lower()}")
            if m.suffix.lower() == ".3mf":
                _project_settings_off(m, work / names[-1])   # C1102: a project's own settings never reach the slicer
            else:
                shutil.copyfile(m, work / names[-1])
        plate_proc = {**proc, **values(overrides)}
        (work / "process.json").write_text(json.dumps(plate_proc, ensure_ascii=False), encoding="utf-8")
        # N180 C: the presets copied into the job's folder, so the slicer needs no other folder (root's is not exposed)
        (work / "presets" / "filament").mkdir(parents=True)
        shutil.copyfile(machine, work / "presets" / "machine.json")
        fil_local = []
        for f in fil_files:
            fil_local.append(work / "presets" / "filament" / f.name)
            shutil.copyfile(f, fil_local[-1])
            if nozzle_temp is not None:                  # the job's own temperature, on the copy only
                d = json.loads(fil_local[-1].read_text(encoding="utf-8"))
                d["nozzle_temperature"] = d["nozzle_temperature_initial_layer"] = [str(int(nozzle_temp))]
                fil_local[-1].write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        base = argv(cfg, work) + ["--datadir", str(work / "data"),
                                  "--load-settings", f"{work / 'presets' / 'machine.json'};{work / 'process.json'}",
                                  "--load-filaments", ";".join(str(f) for f in fil_local)]
        log, res = work / "slicer.log", work / "out"
        res.mkdir()
        (work / "first").mkdir()                       # the slicer does not make the 3MF's folder (M418)
        if len(models) == 1 and not any(objects) and not change:
            code = _run(base + ["--arrange", "1", "--slice", "0", "--export-statistics", "--outputdir", str(res),
                                str(work / names[0])], timeout, log)
        else:
            code = _run(base + ["--load-filament-ids", ",".join(str(int(i)) for i in ids), "--arrange", "1",
                                "--export-3mf", "plate.3mf", "--outputdir", str(work / "first"),
                                *(str(work / n) for n in names)], timeout, log)
            if code != 0 or not (work / "first" / "plate.3mf").is_file():
                raise SliceError(_said(work / "first", log, code))
            _edit(work / "first" / "plate.3mf", work / "plate.3mf", objects, names, change)
            code = _run(base + ["--slice", "0", "--export-statistics", "--outputdir", str(res),
                                str(work / "plate.3mf")], max(1.0, timeout - (time.monotonic() - t0)), log)
        gcodes = sorted(res.glob("plate_*.gcode")) if res.is_dir() else []
        if code != 0 or not gcodes:
            raise SliceError(_said(res, log, code))
        result = _result(res)
        out.mkdir(parents=True, exist_ok=True)
        plates = []
        for g in gcodes:
            st = g.with_name(g.stem + ".statistics.json")
            shutil.move(str(g), str(out / g.name))
            plates.append({"gcode": out / g.name, "stats": _stats(st) if st.is_file() else {}})
            if st.is_file():                               # kept beside the G-code: every print becomes knowledge (§6)
                shutil.move(str(st), str(out / st.name))
        from . import prt_thumb                           # C1028: the slicer without a window draws no thumbnail
        prt_thumb.for_slice([p["gcode"] for p in plates], models)
        return {"plates": plates, "warnings": result, "seconds": round(time.monotonic() - t0, 2)}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _result(res: Path) -> list[str]:
    try:
        r = json.loads((res / "result.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    said = [str(w) for w in r.get("warnings") or []]
    said += [str(p.get("warning_message")) for p in r.get("sliced_plates") or [] if p.get("warning_message")]
    return said


def _said(res: Path, log: Path, code: int) -> str:
    """The slicer's own reason (its result.json), else the last line of its output."""
    try:
        r = json.loads((res / "result.json").read_text(encoding="utf-8"))
        if r.get("error_string") and r.get("return_code", 0) != 0:
            return f"the slicer said: {r['error_string']}"
    except (OSError, ValueError):
        pass
    try:
        last = [s for s in log.read_text(encoding="utf-8", errors="replace").splitlines() if s.strip()][-1:]
    except OSError:
        last = []
    return f"the slicer stopped (code {code})" + (f": {last[0][:200]}" if last else "")
