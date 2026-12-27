# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧵 The grams each print took off its spools (owner, 20 Dec: «che aggiornasse da sola il peso dei fili rimasti … leggi
la history della stampante così capisce cosa è stato fatto»).

The printer's history (prt_driver.history, method 1036) says which prints ended and how (1 done, 2/3 stopped) but not
how much filament they used, nor which slot (N180_ricerca §9). So only Aurora's own prints are counted: the history's
name is matched to a job's G-code file (prt_library_job: plates[].stats.filaments + filaments[].spool; prt_job:
filaments[].weight_g + spool), and the job's grams per spool are taken off `remaining_g` (prt_spools.use). A stopped
print counts in proportion: the last layer or progress Aurora saw of it (a state read), else the time it ran over the
slicer's time (an over-estimate: the heating and the levelling are inside). A print started from the display or the
app is listed «not counted» with why — nothing is invented. Each print once: the ledger (spool_usage.json, sealed,
in the user's state folder) keeps every history entry already looked at, counted or not.

When: when a state read sees a printer go from printing to anything else, at most every ACCOUNT_S at other state
reads, and with «🔄 Leggi dalla stampante» (prt_actions.read_slots). The printer reports no grams left of its own
(no RFID remaining in the answer): if it ever does, that value should win over this count.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from . import sys_config, sys_log, sys_seal, sys_users_layout as L

FILE = "spool_usage.json"
PRINTING = ("printing", "paused", "pausing", "stopping")
ACCOUNT_S = 30 * 60
MOST = 2000                                             # ledger entries kept (the oldest go)
_lock = threading.Lock()
_now: dict[tuple, dict] = {}                            # (user, printer) → the print seen last: file, progress, layers
_last: dict[tuple, float] = {}                          # (user, printer) → when the history was last accounted
_running: set = set()


def _base(cfg: sys_config.Config) -> sys_config.Config:
    return cfg.base or cfg


def _file(cfg, user) -> Path:
    return L.place(_base(cfg), "state", user) / FILE


def _load(cfg, user) -> dict:
    f = _file(cfg, user)
    if not f.exists():
        return {}
    d = json.loads(sys_seal.read_any(_base(cfg), f, user, "state"))
    return d.get("prints") if isinstance(d, dict) and isinstance(d.get("prints"), dict) else {}


def _save(cfg, user, prints: dict) -> None:
    if len(prints) > MOST:
        prints = dict(sorted(prints.items(), key=lambda kv: kv[1].get("at") or 0)[-MOST:])
    sys_seal.write(_base(cfg), _file(cfg, user), json.dumps({"prints": prints}, ensure_ascii=False).encode("utf-8"),
                   user, "state")


def ledger(cfg: sys_config.Config, user: str | None) -> list[dict]:
    """What was looked at, newest first: [{"key", "printer", "name", "result", "counted", "how" (done, layers,
    progress, time), "fraction", "why" (not_aurora, no_progress, spool_gone), "spools": {id: grams}}]."""
    with _lock:
        got = _load(cfg, user)
    return sorted(({"key": k, **v} for k, v in got.items()), key=lambda x: -(x.get("at") or 0))


def _stem(name) -> str:
    return re.sub(r"\.gcode$", "", str(name or "").strip().rsplit("/", 1)[-1], flags=re.I)


def jobs(cfg: sys_config.Config, user: str | None) -> dict[str, dict]:
    """Aurora's jobs by their G-code file (without .gcode): {"uses": [(spool id, label, grams)], "layers", "time_s"}."""
    out: dict[str, dict] = {}
    from . import prt_library
    for f in (prt_library.folder(cfg, user) / prt_library.JOBS).glob("*/job.json"):
        try:
            job = json.loads(f.read_text(encoding="utf-8"))
            by_t = {int(x["t"]): x.get("spool") or {} for x in job.get("filaments") or []}
            for p in job.get("plates") or []:
                st = p.get("stats") or {}
                uses = [(by_t.get(int(u["id"]) - 1, {}).get("id"), _label(by_t.get(int(u["id"]) - 1, {})),
                         float(u.get("weight_g") or 0)) for u in st.get("filaments") or []]
                out[_stem(p.get("file"))] = {"uses": uses, "layers": st.get("layers"), "time_s": st.get("time_s")}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    for f in (L.place(_base(cfg), "state", user) / "print_jobs").glob("*/*/job.json"):
        try:
            job = json.loads(f.read_text(encoding="utf-8"))
            st = job.get("stats") or {}
            uses = [((x.get("spool") or {}).get("id"), _label(x.get("spool") or {}), float(x.get("weight_g") or 0))
                    for x in job.get("filaments") or []]
            out[_stem(job.get("file"))] = {"uses": uses, "layers": st.get("layers"), "time_s": st.get("time_s")}
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def _label(s: dict) -> str:
    return f"{s.get('material') or ''} {s.get('colour') or ''}".strip()


def now_using(cfg: sys_config.Config, user: str | None, file) -> list[dict]:
    """The filaments of the job being printed, for the «In stampa» tab when the printer does not say which is in use."""
    job = jobs(cfg, user).get(_stem(file)) if file else None
    return [{"spool": sid, "label": lab, "grams": round(g, 1)} for sid, lab, g in (job or {}).get("uses") or []]


def _fraction(h: dict, job: dict, seen: dict | None) -> tuple[float | None, str]:
    if h.get("result") == 1:
        return 1.0, "done"
    if seen and _stem(seen.get("file")) == _stem(h.get("name")):
        lay, lays = seen.get("layer"), seen.get("layers")
        if isinstance(lay, (int, float)) and isinstance(lays, (int, float)) and lays > 0:
            return min(1.0, max(0.0, lay / lays)), "layers"
        if isinstance(seen.get("progress"), (int, float)):
            return min(1.0, max(0.0, seen["progress"] / 100)), "progress"
    b, e, total = h.get("begin"), h.get("end"), job.get("time_s")
    if isinstance(b, (int, float)) and isinstance(e, (int, float)) and e > b and isinstance(total, (int, float)) \
            and total > 0:
        return min(1.0, (e - b) / total), "time"             # time run / slicer's: an over-estimate
    return None, "no_progress"                          # stopped: how far it went is not known


def account(cfg: sys_config.Config, user: str | None, pid: str, history: list[dict]) -> dict:
    """The printer's history into the ledger and the spools; what was counted now and what not."""
    from . import prt_spools
    out = {"counted": [], "not_counted": []}
    with _lock:
        prints = _load(cfg, user)
        known = jobs(cfg, user)
        changed = False
        for h in history or []:
            task, result = str(h.get("task") or ""), h.get("result")
            if not task or result not in (1, 2, 3):                      # still going, or a state not documented
                continue
            key = f"{pid}:{task}"
            if key in prints:
                continue
            rec = {"printer": pid, "name": str(h.get("name") or "")[:200], "result": result, "end": h.get("end"),
                   "at": int(time.time()), "counted": False, "spools": {}}
            job = known.get(_stem(h.get("name")))
            if job is None:
                rec["why"] = "not_aurora"            # or its job is gone: the printer does not say the grams
            else:
                frac, how = _fraction(h, job, _now.get((user or "", pid)))
                if frac is None:
                    rec["why"] = how
                else:
                    grams = {}
                    for sid, _lab, g in job["uses"]:
                        if sid and g > 0:
                            grams[sid] = round(grams.get(sid, 0) + g * frac, 1)
                    took = prt_spools.use(cfg, user, grams, {"kind": "print", "name": rec["name"],
                                                             "at": h.get("end") or rec["at"]})
                    rec.update(counted=True, how=how, fraction=round(frac, 3), spools=took)
                    missing = sorted(set(grams) - set(took))
                    if missing:
                        rec["why"] = "spool_gone"          # a spool of the job no longer in the list
            prints[key] = rec
            (out["counted"] if rec["counted"] else out["not_counted"]).append({"key": key, **rec})
            changed = True
        if changed:
            _save(cfg, user, prints)
    if out["counted"]:
        sys_log.get_logger("printers").info("printer %s: %d print(s) taken off the spools", pid, len(out["counted"]))
    from . import prt_maint                              # 🔧 N198: the same history, its printing hours
    prt_maint.after_history(cfg, user, pid, history)
    return out


def seen(cfg: sys_config.Config, user: str | None, pid: str, st: dict, drv=None) -> None:
    """A state read: the print going is remembered (a stopped one counts by it); a print just ended, or ACCOUNT_S
    passed, accounts the history in the background. Never raises."""
    key = (user or "", pid)
    going = st.get("state") in PRINTING
    was = _now.get(key, {}).get("going")
    if going:
        _now[key] = {"going": True, "file": st.get("file"), "progress": st.get("progress"), "layer": st.get("layer"),
                     "layers": st.get("layers")}
        return
    if key in _now:
        _now[key]["going"] = False
    if drv is None or key in _running or (not was and time.time() - _last.get(key, 0) < ACCOUNT_S):
        return
    _running.add(key)
    _last[key] = time.time()

    def job() -> None:
        try:
            account(cfg, user, pid, drv.history())
        except Exception as e:                                           # noqa: BLE001 — the next read tries again
            sys_log.get_logger("printers").info("printer %s: history not accounted (%s)", pid, type(e).__name__)
        finally:
            _running.discard(key)
    threading.Thread(target=job, daemon=True, name=f"prt-usage-{pid}").start()
