# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ A print job from a project's model (N180 phase B; the owner's requests of 4 Dec, docs/local/N180_progetto.md §9,
§10): the parts the cad plugin built (prj_print), a spool of the user's own for each part (prt_spools.resolve), the
nozzle and the process, the infill by the part's role, optionally a colour change at a height; sliced (prt_slice) into
one G-code with the slicer's statistics.

A job lives in the user's state folder (print_jobs/<project>/<job>/: the G-code and job.json), never in the project's
folder (its commits) and never another user's. From there:
- `usb_zip`: the G-code and a short sheet (filament per spool, time, nozzle, process, infill) — no printer, no network;
- `send`: the G-code uploaded to one of the user's printers, then the print asked through the Approvals card
  (prt_actions.request_start): never started without the user's approval.

The spools become the slicer's filament slots in order of first use (T0, T1, …) and the slot map of the printer's
multi-material unit comes from where each spool is loaded (its slot 1–4 → tray 0–3). A job is sent only when every
spool it uses is loaded in that printer: a partial map's meaning is unknown (N180_ricerca, issue #435).
"""
from __future__ import annotations

import io
import json
import re
import secrets
import shutil
import time
import zipfile
from pathlib import Path

from . import prj_print, prj_policy, prt_slice, prt_spools, sys_config, sys_users_layout as L

# The infill by a part's job. Every value says where it comes from; «default, not measured» = a starting point to be
# checked by measurements (§9: published tests, the FEM tool, Aurora's own prints, the owner's test coupons).
STRENGTH = "vendor's «0.20mm Strength» process, v2.5.3 sources"
GUESS = "default, not measured"
ROLES = {
    "strutturale": {"pattern": ("gyroid", GUESS), "density": (40, GUESS), "walls": (5, STRENGTH),
                    "top": (6, STRENGTH), "bottom": (5, STRENGTH)},
    "rigida": {"pattern": ("grid", GUESS), "density": (30, GUESS), "walls": (4, GUESS), "top": (5, GUESS),
               "bottom": (4, GUESS)},
    "urti": {"pattern": ("gyroid", GUESS), "density": (20, GUESS), "walls": (3, GUESS), "top": (4, GUESS),
             "bottom": (4, GUESS)},
    "estetica": {},                                    # the chosen process as it is (the vendor's own values)
    "tenuta": {"pattern": ("gyroid", GUESS), "density": (25, GUESS), "walls": (4, GUESS), "top": (6, GUESS),
               "bottom": (6, GUESS)},
}
KEEP = 5                                               # jobs kept per project (the oldest goes)
JOB = re.compile(r"[0-9a-f]{8}")
SHEET = {
    "it": {"head": "{project} — {model}: lavoro di stampa {job}", "nozzle": "Ugello: {v} mm", "process": "Processo: {v}",
           "time": "Tempo stimato dallo slicer: {v}", "layers": "Strati: {v}", "total": "Filamento in tutto: {v} g "
           "(compresi spurgo e torre di pulizia: {w} g)", "fil": "Filamenti:", "parts": "Parti:",
           "frow": "- T{t}: {label} ({preset}), {g} g{slot}", "slot": ", nello slot {s} dell'unità",
           "prow": "- {name}: {label}, ruolo {role}, {infill}, {g} g", "change": "Cambio colore a {z} mm: {label}",
           "proc": "riempimento del processo", "note": "Stime dello slicer, non misure: controlla il primo strato. "
           "Su chiavetta: copia il file .gcode nella cartella principale e avvialo dal menu della stampante."},
    "en": {"head": "{project} — {model}: print job {job}", "nozzle": "Nozzle: {v} mm", "process": "Process: {v}",
           "time": "Time estimated by the slicer: {v}", "layers": "Layers: {v}", "total": "Filament in all: {v} g "
           "(purge and wipe tower included: {w} g)", "fil": "Filaments:", "parts": "Parts:",
           "frow": "- T{t}: {label} ({preset}), {g} g{slot}", "slot": ", in slot {s} of the unit",
           "prow": "- {name}: {label}, role {role}, {infill}, {g} g", "change": "Colour change at {z} mm: {label}",
           "proc": "the process's infill", "note": "The slicer's estimates, not measurements: watch the first layer. "
           "On a USB stick: copy the .gcode file to its top folder and start it from the printer's menu."},
}


class Invalid(ValueError):
    """The job cannot be made as asked."""


def roles() -> dict:
    """The table for the page: role → {key: {"value", "source"}}."""
    return {r: {k: {"value": v, "source": s} for k, (v, s) in d.items()} for r, d in ROLES.items()}


def infill(role: str, custom: dict | None = None) -> dict:
    """A part's settings: its role's values, then what the user set for that part."""
    if role not in ROLES:
        raise Invalid(f"role: one of {', '.join(ROLES)}")
    return {**{k: v for k, (v, _) in ROLES[role].items()}, **{k: v for k, v in (custom or {}).items() if v not in (None, "")}}


def _jobs(cfg: sys_config.Config, user: str | None, project: str) -> Path:
    if not prj_policy.NAME.fullmatch(project or ""):
        raise Invalid("bad name")
    return L.place(cfg.base or cfg, "state", user) / "print_jobs" / project


def _preset_for(spool: dict, have: list[str]) -> tuple[str, str]:
    """The spool's slicer preset: its own when the nozzle has it, else the shortest preset named with its material."""
    if spool.get("profile") in have:
        return spool["profile"], ""
    mat = str(spool.get("material") or "").strip().upper()
    hits = sorted((n for n in have if mat and mat in n.upper().replace("@", " ").split()), key=len)
    if not hits:
        raise Invalid(f"no {mat or '?'} preset for this nozzle: set the spool's slicer profile")
    return hits[0], f"«{_label(spool)}»: no profile of its own for this nozzle, «{hits[0]}» used (its material)"


def _label(s: dict) -> str:
    return " ".join(x for x in (str(s.get("material") or ""), str(s.get("colour") or "")) if x) or str(s.get("id"))


def make(cfg: sys_config.Config, user: str | None, project: str, model: str, body: dict) -> dict:
    """Plan, slice and keep a job; the job's record (job.json)."""
    body = body if isinstance(body, dict) else {}
    nozzle, process = str(body.get("nozzle") or ""), str(body.get("process") or "")
    have = prt_slice.presets(cfg).get(nozzle)
    if have is None:
        raise Invalid(f"no presets for a {nozzle or '?'} mm nozzle")
    folder = prj_print._folder(cfg, project, model)
    parts = {int(p["sign"]): p for p in prj_print._parts(folder)} if folder.is_dir() else {}
    asked = body.get("parts") or []
    if not isinstance(asked, list) or not asked or len(asked) > 64:
        raise Invalid("parts: 1 to 64 of the model's parts")
    chosen, seen = [], set()
    for a in asked:
        try:
            sign = int(a.get("sign"))
        except (TypeError, ValueError, AttributeError):
            raise Invalid("parts: each {sign, spool, role}") from None
        if sign not in parts or sign in seen:
            raise Invalid(f"part {sign}: not a printable part of «{model}»")
        seen.add(sign)
        chosen.append({**parts[sign], "spool_id": a.get("spool"), "role": str(a.get("role") or "estetica"),
                       "custom": a.get("infill") if isinstance(a.get("infill"), dict) else None})
    change = body.get("change") if isinstance(body.get("change"), dict) and body["change"].get("spool") else None
    assignment = {f"part {c['sign']}": c["spool_id"] for c in chosen}
    if change:
        assignment["change"] = change["spool"]
    spools = prt_spools.resolve(cfg, user, assignment)          # another user's id: refused there
    order: list[str] = []
    for k in assignment:
        if spools[k]["id"] not in order:
            order.append(spools[k]["id"])
    by_id = {s["id"]: s for s in spools.values()}
    warnings, presets = [], []
    for sid in order:
        name, why = _preset_for(by_id[sid], have["filament"])
        presets.append(name)
        if why:
            warnings.append(why)
    t_of = {sid: i + 1 for i, sid in enumerate(order)}
    ids = [t_of[spools[f"part {c['sign']}"]["id"]] for c in chosen]
    objects = [infill(c["role"], c["custom"]) for c in chosen]
    slicer_change = None
    if change:
        try:
            z = float(change.get("z"))
        except (TypeError, ValueError):
            raise Invalid("change: a height in mm") from None
        slicer_change = {"z": z, "filament": t_of[spools["change"]["id"]]}
    jid = secrets.token_hex(4)
    out = _jobs(cfg, user, project) / jid
    try:
        r = prt_slice.slice_models(cfg, [c["stl"] for c in chosen], nozzle, process, presets, out=out, ids=ids,
                                   objects=objects, overrides=body.get("overrides"), change=slicer_change)
    except prt_slice.Refused as e:
        raise Invalid(str(e)) from None
    if len(r["plates"]) != 1:
        shutil.rmtree(out, ignore_errors=True)
        raise Invalid("the parts need more than one plate: print fewer parts at a time")
    plate = r["plates"][0]
    st = plate["stats"]
    grams = {f["id"]: f["weight_g"] for f in st.get("filaments", [])}
    obj = {o["name"]: o["weight_g"] for o in st.get("objects", [])}
    for sid in order:
        s = by_id[sid]
        if grams.get(t_of[sid], 0) > float(s.get("remaining_g") or 0):
            warnings.append(f"«{_label(s)}»: {grams[t_of[sid]]:g} g needed, {float(s.get('remaining_g') or 0):g} g left")
    job = {"id": jid, "project": project, "model": model, "created": int(time.time()), "nozzle": nozzle,
           "process": process, "gcode": plate["gcode"].name,
           "file": re.sub(r"[^A-Za-z0-9._-]+", "-", f"{project}-{model}-{jid}")[:100] + ".gcode",
           "filaments": [{"t": t_of[sid] - 1, "spool": _public(by_id[sid]), "preset": p, "weight_g": grams.get(t_of[sid], 0)}
                         for sid, p in zip(order, presets)],
           "parts": [{"sign": c["sign"], "name": c["name"] or c["file"], "role": c["role"], "infill": o,
                      "t": i - 1, "spool": c["spool_id"], "weight_g": obj.get(f"part_{k}.stl")}
                     for k, (c, i, o) in enumerate(zip(chosen, ids, objects))],
           "change": {"z": slicer_change["z"], "t": slicer_change["filament"] - 1,
                      "spool": spools["change"]["id"]} if slicer_change else None,
           "stats": st, "warnings": warnings + r["warnings"], "seconds": r["seconds"]}
    (out / "job.json").write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding="utf-8")
    _trim(out.parent)
    return job


def _public(s: dict) -> dict:
    return {k: s.get(k) for k in ("id", "material", "colour", "hex", "slot", "printer", "remaining_g")}


def _trim(folder: Path) -> None:
    jobs = sorted((p for p in folder.iterdir() if p.is_dir() and JOB.fullmatch(p.name)), key=lambda p: p.stat().st_mtime)
    for old in jobs[:-KEEP]:
        shutil.rmtree(old, ignore_errors=True)


def get(cfg: sys_config.Config, user: str | None, project: str, jid: str) -> tuple[dict, Path]:
    """A job of this user's and its folder; KeyError when there is none."""
    if not JOB.fullmatch(jid or ""):
        raise KeyError(jid)
    d = _jobs(cfg, user, project) / jid
    try:
        return json.loads((d / "job.json").read_text(encoding="utf-8")), d
    except (OSError, ValueError):
        raise KeyError(jid) from None


def _hm(s: float) -> str:
    m = int(round(s / 60))
    return f"{m // 60} h {m % 60:02d} min" if m >= 60 else f"{m} min"


def sheet(job: dict, lang: str = "it") -> str:
    w = SHEET["it" if str(lang).startswith("it") else "en"]
    st = job.get("stats") or {}
    labels = {f["spool"]["id"]: _label(f["spool"]) for f in job["filaments"]}
    model_g = sum(f.get("model_g", 0) for f in st.get("filaments", []))
    out = [w["head"].format(project=job["project"], model=job["model"], job=job["id"]), "",
           w["nozzle"].format(v=job["nozzle"]), w["process"].format(v=job["process"]),
           w["time"].format(v=_hm(st.get("time_s", 0))), w["layers"].format(v=st.get("layers", "?")),
           w["total"].format(v=st.get("weight_g", "?"), w=round(st.get("weight_g", 0) - model_g, 2)), "", w["fil"]]
    for f in job["filaments"]:
        slot = w["slot"].format(s=f["spool"]["slot"]) if f["spool"].get("slot") else ""
        out.append(w["frow"].format(t=f["t"], label=labels[f["spool"]["id"]], preset=f["preset"], g=f["weight_g"],
                                    slot=slot))
    out += ["", w["parts"]]
    for p in job["parts"]:
        fill = ", ".join(f"{k} {v}" for k, v in p["infill"].items()) or w["proc"]
        out.append(w["prow"].format(name=p["name"], label=labels.get(p["spool"], "?"), role=p["role"], infill=fill,
                                    g=p.get("weight_g") if p.get("weight_g") is not None else "?"))
    if job.get("change"):
        out += ["", w["change"].format(z=job["change"]["z"], label=labels.get(job["change"]["spool"], "?"))]
    if job.get("warnings"):
        out += ["", *(f"! {x}" for x in job["warnings"])]
    return "\n".join(out + ["", w["note"], ""])


def usb_zip(cfg: sys_config.Config, user: str | None, project: str, jid: str, lang: str = "it") -> tuple[bytes, str]:
    """The G-code for the printer's USB port and the sheet, in one zip."""
    job, d = get(cfg, user, project, jid)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(d / job["gcode"], job["file"])
        z.writestr("LEGGIMI.txt" if str(lang).startswith("it") else "README.txt", sheet(job, lang))
    return buf.getvalue(), job["file"].removesuffix(".gcode") + ".zip"


def slot_map(cfg: sys_config.Config, user: str | None, job: dict, pid: str, printer: str) -> list[dict]:
    """The unit's slots for each filament of the job, from where the user's spools are loaded in printer `pid`."""
    own = {s["id"]: s for s in prt_spools.mine(cfg, user)}
    out = []
    for f in job["filaments"]:
        s = own.get(f["spool"]["id"])
        if s is None:
            raise Invalid(f"«{_label(f['spool'])}» is no longer among your spools")
        if not s.get("slot") or s.get("printer") != pid:
            raise Invalid(f"load «{_label(s)}» in a slot of «{printer}» first (and say so in the spools page)")
        out.append({"t": f["t"], "tray_id": int(s["slot"]) - 1, "canvas_id": 0})
    return out


def send(cfg: sys_config.Config, user: str | None, project: str, jid: str, pid: str, options: dict | None = None) -> dict:
    """Upload the job's G-code to the user's printer `pid`, then ask the print through the Approvals card."""
    from . import prt_actions, prt_store
    job, d = get(cfg, user, project, jid)
    rec = prt_store.get(cfg, user, pid)
    if rec is None:
        raise prt_actions.NotFound(pid)
    slots = slot_map(cfg, user, job, pid, rec["name"])
    up = prt_actions.upload(cfg, user, pid, d / job["gcode"], job["file"])
    st = job.get("stats") or {}
    summary = {"project": project, "model": job["model"], "nozzle": job["nozzle"], "process": job["process"],
               "time_s": st.get("time_s"), "weight_g": st.get("weight_g"), "layers": st.get("layers"),
               "filaments": [{"t": f["t"], "spool": _label(f["spool"]), "weight_g": f["weight_g"]} for f in job["filaments"]],
               "parts": [{"name": p["name"], "spool": next((_label(f["spool"]) for f in job["filaments"]
                                                            if f["t"] == p["t"]), "?"), "role": p["role"],
                          "weight_g": p.get("weight_g")} for p in job["parts"]]}
    out = prt_actions.request_start(cfg, user, pid, {"file": job["file"], "slot_map": slots, "options": options or {},
                                                     "summary": summary})
    return {**out, "uploaded": up}
