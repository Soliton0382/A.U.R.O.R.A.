# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ The 3-D printer section in the chat (owner, 30 Dec: «se in chat chiedo ad aurora di creare un pezzo per la
stampa o di dirmi a che punto è, lei deve poter sfruttare la sezione stampante 3d»; «se avvio qualcosa nella sezione
specifica, è normale che in chat potrei chiedere… e viceversa»).

The agent's tools call the same functions as the 🖨️ Printers page, for the user of the conversation only:

    printer_status   the user's printers now: state, file, progress, layer, times, temperatures, slots, errors
    printer_library  the models, the designs and the spools (what can be printed, with what)
    printer_prepare  a model sliced into a job (prt_library_job.make): time, grams, warnings — nothing sent
    printer_print    a job sent to a printer (prt_library_job.send): the file uploaded, then the Approvals card;
                     the print starts ONLY when the user approves it (never here)
    printer_command  pause, resume or stop a print (as the page does at once: they make things safer), only when
                     the user's own words in this conversation ask for it
    printer_design   a new piece from a description and measures (prt_design, «Progetta da foto» without photos),
                     a correction of its last version, its state, or a version put in the library

Never an address or the printer's code in an answer; nothing in the anonymous chat; a minor's band as the page."""
from __future__ import annotations

import json
import re

from . import sys_config, sys_context, sys_log

STATUS, LIBRARY, PREPARE, PRINT, COMMAND, DESIGN = ("printer_status", "printer_library", "printer_prepare",
                                                    "printer_print", "printer_command", "printer_design")
NAMES = (STATUS, LIBRARY, PREPARE, PRINT, COMMAND, DESIGN)
ACTS = (PREPARE, PRINT, COMMAND, DESIGN)        # they make a file or move the printer: never in the anonymous chat
WANTS = re.compile(r"(?i)\b(stamp\w*|printer\w*|print(s|ing|ed)?|3d|3-d|filament\w*|bobin\w*|spool\w*|ugell\w*|"
                   r"nozzle|piatto|plate|slic\w*|g-?code|stl|3mf|scad|pezzo|pezzi|part|parts|layer|strat[oi]|"
                   r"progetta\w*|modell[oi]|model(s)?|porta\s*\w+|supporto|staffa|bracket|holder)\b")
MOST = 4000                                      # characters of one answer

_P = {"type": "string", "description": "the printer's name or id (only one printer: may be left out)"}
TOOLS = [
    {"name": STATUS, "description": "The user's 3-D printers now, read from them: state (printing, paused, idle, "
     "error), the file printing, progress %, layer of layers, elapsed and remaining time, nozzle/bed/chamber "
     "temperatures, the filament in each slot, errors. Use it for «a che punto è la stampa?», «la stampante è "
     "libera?».", "input_schema": {"type": "object", "properties": {"printer": _P}}},
    {"name": LIBRARY, "description": "What the user can print and with what: the models of their folder (id, name, "
     "last slicing's time and grams), the designs made with Aurora (id, state, versions) and the spools (id, material, "
     "colour, grams left, slot). Call it before printer_prepare to find the model's and the spool's ids.",
     "input_schema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "words of the model's name to keep (optional)"}}}},
    {"name": PREPARE, "description": "Slice a model of the user's folder into a print job (the slicer, seconds to "
     "minutes): returns the job id, time, grams per spool, layers and warnings. Nothing is sent to a printer. Defaults: "
     "the 0.4 nozzle and its standard process; walls, bottom layers, infill and supports only when the user asks.",
     "input_schema": {"type": "object", "properties": {
         "model": {"type": "string", "description": "the model's id from printer_library"},
         "spools": {"type": "array", "items": {"type": "string"},
                    "description": "spool ids, one per filament of the model, in order (from printer_library)"},
         "nozzle": {"type": "string", "description": "e.g. 0.4"},
         "process": {"type": "string", "description": "a process preset's exact name (optional)"},
         "walls": {"type": "integer"}, "bottom": {"type": "integer"}, "top": {"type": "integer"},
         "infill": {"type": "integer", "description": "percent"},
         "supports": {"type": "string", "enum": ["off", "normal", "tree"]}},
         "required": ["model", "spools"]}},
    {"name": PRINT, "description": "Send a prepared job to a printer: the G-code is uploaded and an approval card is "
     "made. The print starts ONLY when the user approves the card (Approvals, or the card in the chat): say so. Only "
     "when the user asked to print.", "input_schema": {"type": "object", "properties": {
         "job": {"type": "string", "description": "the job id from printer_prepare"}, "printer": _P,
         "plate": {"type": "integer"}}, "required": ["job"]}},
    {"name": COMMAND, "description": "Pause, resume or stop the print now. Only when the user's own message asks for "
     "exactly that; stop ends the print for good.", "input_schema": {"type": "object", "properties": {
         "what": {"type": "string", "enum": ["pause", "resume", "stop"]}, "printer": _P}, "required": ["what"]}},
    {"name": DESIGN, "description": "Design a new printable piece (a parametric OpenSCAD model with preview and STL, "
     "built and checked by Aurora's designer in the background, a few minutes): action new (name, measures: every "
     "dimension in mm and what it is for), change (a correction of the last version), state (the versions, checks and "
     "the reviewer's notes; call it again until it is no longer working) or library (a version's STL into the models, "
     "then printer_prepare).", "input_schema": {"type": "object", "properties": {
         "action": {"type": "string", "enum": ["new", "change", "state", "library"]},
         "design": {"type": "string", "description": "the design's id (change, state, library)"},
         "name": {"type": "string"}, "measures": {"type": "string"},
         "request": {"type": "string", "description": "change: what to change"},
         "version": {"type": "integer", "description": "library: the version (default the last)"}},
         "required": ["action"]}},
]


def offered(cfg: sys_config.Config, goal: str) -> list[dict]:
    """When the request speaks of printing, the printer, a piece or its filament; never in the anonymous chat."""
    if sys_context.anonymous_now() or not WANTS.search(goal or ""):
        return []
    return TOOLS


def _user() -> str | None:
    """The conversation's user; the admin for work without one (as the API's me())."""
    if (u := sys_context.user()):
        return u
    from .sys_users import Users
    base = sys_config.get()
    return Users(base.base or base).admin_name()


def _out(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)[:MOST]


def _printer(cfg, user, which: str) -> dict:
    """The user's printer named (by id or name, any case); the only one when none is named."""
    from . import prt_store
    mine = prt_store.mine(cfg, user)
    if not mine:
        raise LookupError("no printer in this user's settings (the 🖨️ Printers page adds one)")
    w = str(which or "").strip().lower()
    if not w:
        if len(mine) == 1:
            return mine[0]
        raise LookupError("several printers: name one of " + ", ".join(p["name"] for p in mine))
    hit = [p for p in mine if p["id"].lower() == w or str(p["name"]).lower() == w] or \
          [p for p in mine if w in str(p["name"]).lower()]
    if len(hit) != 1:
        raise LookupError("no such printer; yours: " + ", ".join(p["name"] for p in mine))
    return hit[0]


def _hm(s) -> str | None:
    try:
        s = int(s)
    except (TypeError, ValueError):
        return None
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def status_of(st: dict) -> dict:
    """What the chat says of a printer's state (pure: tested offline)."""
    temps = st.get("temps") or {}
    out = {"state": st.get("state"), "file": st.get("file"), "progress_pct": st.get("progress"),
           "layer": st.get("layer"), "layers": st.get("layers"), "elapsed": _hm(st.get("elapsed_s")),
           "remaining": _hm(st.get("remaining_s")),
           "temps_c": {k: temps.get(k) for k in ("nozzle", "nozzle_target", "bed", "bed_target", "chamber")
                       if temps.get(k) is not None},
           "slots": [{"slot": s.get("slot"), "material": s.get("material"), "name": s.get("name"), "hex": s.get("hex"),
                      "loaded": s.get("loaded"), "in_use": s.get("active")} for s in st.get("slots") or []],
           "errors": st.get("exceptions") or []}
    if not st.get("file"):                            # idle: the last job's numbers would read as the present
        out = {k: v for k, v in out.items() if k not in ("progress_pct", "layer", "layers", "elapsed", "remaining")}
    return out


def _status(cfg, user, a: dict) -> str:
    from . import prt_actions, prt_store
    names = [_printer(cfg, user, a["printer"])] if a.get("printer") else prt_store.mine(cfg, user)
    if not names:
        return "No printer in this user's settings (the 🖨️ Printers page adds one)."
    res = []
    for p in names:
        try:
            res.append({"printer": p["name"], **status_of(prt_actions.status(cfg, user, p["id"]))})
        except Exception as e:                        # noqa: BLE001 — unreachable, refused: said, the others go on
            res.append({"printer": p["name"], "error": f"not read: {type(e).__name__}: {str(e)[:160]}"})
    return _out(res)


def _library(cfg, user, a: dict) -> str:
    from . import prt_design, prt_library, prt_library_job, prt_spools
    q = str(a.get("query") or "").lower().split()
    last = prt_library_job.last_by_model(cfg, user)
    models = [{"id": m["id"], "name": m["name"], **({"last_job": {k: last[m["id"]].get(k) for k in
                                                                ("job", "time_s", "weight_g", "nozzle", "process")}}
                                                     if m["id"] in last else {})}
              for m in prt_library.items(cfg, user) if all(w in m["name"].lower() for w in q)][:40]
    spools = [{k: s.get(k) for k in ("id", "material", "colour", "hex", "remaining_g", "slot")}
              for s in prt_spools.mine(cfg, user)]
    designs = [{k: d.get(k) for k in ("id", "name", "state", "versions", "last")} for d in prt_design.items(cfg, user)][:20]
    return _out({"models": models, "spools": spools, "designs": designs})


def _prepare(cfg, user, a: dict) -> str:
    from . import prt_library_job, prt_slice
    ok = prt_slice.available(cfg)
    if not ok["ok"]:
        return f"ERROR: the slicer is not available: {ok['why']}"
    nozzle = str(a.get("nozzle") or "0.4")
    have = prt_slice.presets(cfg).get(nozzle) or {}
    process = str(a.get("process") or "")
    if not process:
        std = [p for p in have.get("process", []) if "standard" in p.lower() and "0.20" in p] or have.get("process", [])
        process = std[0] if std else ""
    over = {k: a[k] for k in ("walls", "bottom", "top", "infill", "supports") if a.get(k) not in (None, "")}
    body = {"nozzle": nozzle, "process": process, "spools": [str(s) for s in a.get("spools") or []],
            **({"overrides": over} if over else {})}
    try:
        job = prt_library_job.make(cfg, user, str(a.get("model") or ""), body)
    except KeyError:
        return "ERROR: no such model of this user (printer_library lists them)"
    except (prt_library_job.Invalid, ValueError) as e:
        return f"ERROR: {e}"
    return _out({"job": job["id"], "model": job["name"], "nozzle": job["nozzle"], "process": job["process"],
                 "plates": [{"n": p["n"], "time": _hm((p.get("stats") or {}).get("time_s")),
                             "weight_g": (p.get("stats") or {}).get("weight_g"),
                             "layers": (p.get("stats") or {}).get("layers")} for p in job["plates"]],
                 "spools": [{"spool": (f.get("spool") or {}).get("id"), "weight_g": f.get("weight_g")}
                            for f in job["filaments"]], "warnings": job.get("warnings") or [],
                 "next": "printer_print with this job, if the user wants it printed"})


def _print(cfg, user, a: dict) -> str:
    from . import prt_library_job
    p = _printer(cfg, user, str(a.get("printer") or ""))
    try:
        out = prt_library_job.send(cfg, user, str(a.get("job") or ""), p["id"], int(a.get("plate") or 1))
    except KeyError:
        return "ERROR: no such job of this user (printer_prepare makes one)"
    except (prt_library_job.Invalid, ValueError) as e:
        return f"ERROR: {e}"
    return (f"SENT to {p['name']} and WAITING: approval card {out.get('approval')} ({out.get('status')}). The print "
            "starts only when the user approves it in the card; tell them so. Nothing is printing yet.")


def _command(agent, cfg, user, a: dict) -> str:
    from . import agt_asked, prt_actions
    what = str(a.get("what") or "")
    if not getattr(agent, "asked", False):
        return "ERROR: the printer is commanded only when the user asks for it in the conversation"
    if not agt_asked.covers(agent, COMMAND, a):           # after a page or a message was read: their words only
        return agt_asked.refusal(agent, f"printer {what}")
    p = _printer(cfg, user, str(a.get("printer") or ""))
    try:
        out = prt_actions.command(cfg, user, p["id"], what)
    except ValueError as e:
        return f"ERROR: {e}"
    return f"DONE: {what} sent to {p['name']}" + (" (the printer's answer is pending)" if out.get("pending") else "")


def _design(agent, cfg, user, a: dict) -> str:
    from . import prt_design
    act, did = str(a.get("action") or ""), str(a.get("design") or "")
    try:
        if act == "new":
            rec = prt_design.create(cfg, user, str(a.get("name") or "pezzo"), str(a.get("measures") or ""))
            did = rec["id"]
            prt_design.generate(cfg, user, did, agent.p.llm, "", _lang(agent))
            return (f"STARTED design {did}: the designer works in the background (a few minutes). Call {DESIGN} "
                    "state with this id to see it; it is also in the 🖨️ Printers page, «Progetta».")
        if act == "change":
            prt_design.generate(cfg, user, did, agent.p.llm, str(a.get("request") or ""), _lang(agent))
            return f"STARTED a new version of {did} with the change; {DESIGN} state shows it when ready."
        if act == "library":
            rec = prt_design.get(cfg, user, did)
            n = int(a.get("version") or (rec["versions"][-1]["n"] if rec.get("versions") else 0))
            m = prt_design.to_library(cfg, user, did, n)
            return _out({"model": m["id"], "name": m["name"], "next": "printer_library for the spools, then "
                                                                      "printer_prepare with this model"})
        if act == "state":
            rec = prt_design.get(cfg, user, did)
            vs = [{k: v.get(k) for k in ("n", "by", "request", "notes", "checks", "review", "weight", "error")
                   if v.get(k) not in (None, "", [])} for v in rec.get("versions", [])[-3:]]
            return _out({"design": did, "name": rec.get("name"), "state": rec.get("state"),
                         "error": rec.get("error"), "versions": vs})
    except (KeyError, FileNotFoundError):
        return "ERROR: no such design of this user (printer_library lists them)"
    except (prt_design.Invalid, ValueError, RuntimeError) as e:
        return f"ERROR: {e}"
    return "ERROR: action is new, change, state or library"


def _lang(agent) -> str:
    from . import sys_lang
    return str(sys_lang.reader(getattr(agent, "cfg", None)) or "it")[:2]


def agent_call(agent, name: str, a: dict) -> str:
    """One of TOOLS, for the conversation's user; every failure said to the agent, never raised."""
    if sys_context.anonymous_now():
        return f"ERROR: {name} is not available in the anonymous chat"
    cfg, user = agent.cfg, _user()
    a = a if isinstance(a, dict) else {}
    try:
        if name == STATUS:
            return _status(cfg, user, a)
        if name == LIBRARY:
            return _library(cfg, user, a)
        if name == PREPARE:
            return _prepare(cfg, user, a)
        if name == PRINT:
            return _print(cfg, user, a)
        if name == COMMAND:
            return _command(agent, cfg, user, a)
        if name == DESIGN:
            return _design(agent, cfg, user, a)
    except LookupError as e:
        return f"ERROR: {e}"
    except Exception as e:                            # noqa: BLE001 — the printer unreachable, refused by policy…
        sys_log.get_logger("printers").warning("chat printer tool %s: %s", name, e)
        return f"ERROR: {type(e).__name__}: {str(e)[:300]}"
    return f"ERROR: {name} is not a printer tool"
