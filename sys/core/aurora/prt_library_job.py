# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ «Preparo e stampo?» — a model of the user's models folder (prt_library, N180 §13 D3) made into a print.

    make(cfg, user, model_id, {"nozzle": "0.4", "process": "<preset>", "spools": [<spool id>, …]})
slices the file as it is (prt_slice: Aurora's presets, the slicer without network) with one filament per spool, in
order (T0, T1, …: a model painted in colours uses them by its own filament numbers). A 3MF of several plates gives a
G-code per plate. The job lives inside the models folder (`.jobs/<id>/`: never backed up, like the model).

    send(cfg, user, job_id, printer_id, plate=1)
uploads that plate's G-code to the user's printer over the LAN (prt_actions.upload) and asks the print through the
Approvals card (prt_actions.request_start) with the model's licence on it: NEVER started without the user's approval.
Every spool of the job must be loaded in a slot of that printer (prt_job.slot_map, the same rule as a project's job).
"""
from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from pathlib import Path

from . import prt_job, prt_library, prt_onecolour, prt_slice, prt_spools, sys_config
from .sys_lang import say as _t   # the reader's language (C955)

KEEP = 10                                              # jobs kept per user (the oldest goes; a comparison makes 4)
Invalid = prt_job.Invalid


def _jobs(cfg: sys_config.Config, user: str | None) -> Path:
    return prt_library.ensure(cfg, user) / prt_library.JOBS


def licence_line(lic: dict | None) -> str:
    """The licence in one line for the card and the page; «unknown» said as such."""
    if not lic or lic.get("kind") in (None, "", "unknown"):
        return _t("sconosciuta: controllala sulla pagina del modello prima di stampare",
                  "unknown: check it on the model's page before printing")
    parts = [str(lic["kind"]).upper() if lic["kind"].startswith("cc")
             else _t("progetto tuo", "your own design") if lic["kind"] == "own" else lic["kind"]]   # own: N189
    if lic.get("author"):
        parts.append(_t("di", "by") + f" {lic['author']}")
    if lic.get("source"):
        parts.append(lic["source"])
    return " · ".join(parts)


def make(cfg: sys_config.Config, user: str | None, mid: str, body: dict) -> dict:
    """Slice a model of the user's folder; the job's record (job.json)."""
    body = body if isinstance(body, dict) else {}
    item, path = prt_library.get(cfg, user, mid)                       # KeyError: not this user's
    nozzle, process = str(body.get("nozzle") or ""), str(body.get("process") or "")
    have = prt_slice.presets(cfg).get(nozzle)
    if have is None:
        raise Invalid(f"no presets for a {nozzle or '?'} mm nozzle")
    sids = body.get("spools")
    if not isinstance(sids, list) or not 1 <= len(sids) <= prt_slice.MOST_FILAMENTS:
        raise Invalid(f"spools: 1 to {prt_slice.MOST_FILAMENTS} of yours, in the model's filament order")
    spools = prt_spools.resolve(cfg, user, {f"T{k}": s for k, s in enumerate(sids)})   # another's: refused
    warnings, presets = [], []
    for k in range(len(sids)):
        name, why = prt_job._preset_for(spools[f"T{k}"], have["filament"])
        presets.append(name)
        if why:
            warnings.append(why)
    jid = secrets.token_hex(4)
    out = _jobs(cfg, user) / jid
    merged = 0
    if len(sids) > 1 and len(set(map(str, sids))) == 1 and path.suffix.lower() == ".3mf":
        # C1068: every colour on the same spool = one colour (no purge tower, no flushes)
        out.mkdir(parents=True, exist_ok=True)
        flat = out / "one-colour.3mf"
        prt_onecolour.flatten(path, flat)
        path, merged, presets = flat, len(sids), presets[:1]
        sids, spools = sids[:1], {"T0": spools["T0"]}
        warnings.append(_t(f"modello a {merged} colori con una sola bobina: colori uniti, niente torre di spurgo",
                           f"a {merged}-colour model on one spool: colours merged, no purge tower"))
    try:
        temp = body.get("nozzle_temp")
        r = prt_slice.slice_models(cfg, [path], nozzle, process, presets, out=out, overrides=body.get("overrides"),
                                   nozzle_temp=int(temp) if isinstance(temp, (int, float)) else None)
    except prt_slice.Refused as e:
        raise Invalid(str(e)) from None
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(item["name"]).stem)[:80] or "model"
    plates = []
    for k, p in enumerate(r["plates"], 1):
        st = p["stats"]
        plates.append({"n": k, "gcode": p["gcode"].name, "stats": st,
                       "file": f"{stem}-{jid}" + (f"-p{k}" if len(r["plates"]) > 1 else "") + ".gcode"})
    grams: dict = {}
    for p in plates:
        for f in p["stats"].get("filaments", []):
            grams[f["id"]] = round(grams.get(f["id"], 0) + float(f.get("weight_g") or 0), 2)
    for k in range(len(sids)):
        s = spools[f"T{k}"]
        if grams.get(k + 1, 0) > float(s.get("remaining_g") or 0):
            warnings.append(f"«{prt_job._label(s)}»: {grams[k + 1]:g} g needed, {float(s.get('remaining_g') or 0):g} g left")
    job = {"id": jid, "model": mid, "name": item["name"], "licence": item.get("licence"), "created": int(time.time()),
           "nozzle": nozzle, "process": process, "plates": plates,
           **({"overrides": body["overrides"]} if body.get("overrides") else {}),
           **({"nozzle_temp": int(body["nozzle_temp"])} if isinstance(body.get("nozzle_temp"), (int, float)) else {}),
           "filaments": [{"t": k, "spool": prt_job._public(spools[f"T{k}"]), "preset": presets[k],
                          "weight_g": grams.get(k + 1, 0)} for k in range(len(sids))],
           "warnings": warnings + r["warnings"], "seconds": r["seconds"], **({"merged": merged} if merged else {})}
    (out / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    _trim(out.parent)
    return job


def _trim(folder: Path) -> None:
    jobs = sorted((p for p in folder.iterdir() if p.is_dir() and prt_job.JOB.fullmatch(p.name)),
                  key=lambda p: p.stat().st_mtime)
    for old in jobs[:-KEEP]:
        shutil.rmtree(old, ignore_errors=True)


def last_by_model(cfg: sys_config.Config, user: str | None) -> dict[str, dict]:
    """The newest job of each model: its grams and time, for the models page's tiles."""
    d = prt_library.folder(cfg, user) / prt_library.JOBS
    out: dict[str, dict] = {}
    for f in d.glob("*/job.json") if d.is_dir() else []:
        try:
            job = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        mid, when = job.get("model"), job.get("created") or 0
        if not isinstance(mid, str) or (mid in out and out[mid]["created"] >= when):
            continue
        st = [p.get("stats") or {} for p in job.get("plates") or []]
        fil = sorted((f for f in job.get("filaments") or [] if isinstance(f, dict)), key=lambda f: f.get("t") or 0)
        out[mid] = {"job": job.get("id"), "created": when, "plates": len(st),
                    "weight_g": round(sum(float(x.get("weight_g") or 0) for x in st), 2),
                    "time_s": round(sum(float(x.get("time_s") or 0) for x in st)),
                    # C1035: what the user chose last time, so «Prepara e stampa» opens with it
                    "nozzle": job.get("nozzle"), "process": job.get("process"),
                    "spools": [(f.get("spool") or {}).get("id") for f in fil],
                    # owner, 23 Dec (the dolphin): the fixes of the last print (supports, temperature) come back too
                    "overrides": job.get("overrides") or None, "nozzle_temp": job.get("nozzle_temp")}
    return out


def colours(path: Path) -> list[str]:
    """The filament colours a slicer project (.3mf) asks for, in its order (T0, T1, …); [] for anything else (C1035)."""
    import zipfile
    if path.suffix.lower() != ".3mf":
        return []
    try:
        with zipfile.ZipFile(path) as z:
            info = z.getinfo("Metadata/project_settings.config")
            if info.file_size > 4 * 2**20:
                return []
            got = json.loads(z.read(info)).get("filament_colour") or []
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        return []
    return [str(c)[:9] for c in got if isinstance(c, str)][:16]


def get(cfg: sys_config.Config, user: str | None, jid: str) -> tuple[dict, Path]:
    """A job of this user's and its folder; KeyError when there is none."""
    if not prt_job.JOB.fullmatch(jid or ""):
        raise KeyError(jid)
    d = prt_library.folder(cfg, user) / prt_library.JOBS / jid
    try:
        return json.loads((d / "job.json").read_text(encoding="utf-8")), d
    except (OSError, ValueError):
        raise KeyError(jid) from None


def send(cfg: sys_config.Config, user: str | None, jid: str, pid: str, plate: int = 1,
         options: dict | None = None) -> dict:
    """Upload one plate's G-code to the user's printer `pid`, then ask the print through the Approvals card."""
    from . import prt_actions, prt_store
    job, d = get(cfg, user, jid)
    p = next((x for x in job["plates"] if x["n"] == int(plate or 1)), None)
    if p is None:
        raise Invalid(f"plate: 1 to {len(job['plates'])}")
    rec = prt_store.get(cfg, user, pid)
    if rec is None:
        raise prt_actions.NotFound(pid)
    slots = prt_job.slot_map(cfg, user, job, pid, rec["name"])
    up = prt_actions.upload(cfg, user, pid, d / p["gcode"], p["file"])
    st = p.get("stats") or {}
    lic = licence_line(job.get("licence"))
    used = {f["id"] for f in st.get("filaments", [])}
    summary = {"model": job["name"], "licence": lic, "nozzle": job["nozzle"], "process": job["process"],
               "plate": p["n"], "time_s": st.get("time_s"), "weight_g": st.get("weight_g"), "layers": st.get("layers"),
               "filaments": [{"t": f["t"], "spool": prt_job._label(f["spool"]), "weight_g": f["weight_g"]}
                             for f in job["filaments"] if not used or f["t"] + 1 in used],
               "parts": [{"name": job["name"], "spool": prt_job._label(job["filaments"][0]["spool"]),
                          "role": f"plate {p['n']}", "weight_g": st.get("weight_g")}]}
    out = prt_actions.request_start(cfg, user, pid, {"file": p["file"], "slot_map": slots, "options": options or {},
                                                     "summary": summary})
    return {**out, "uploaded": up}
