# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔧 Printer maintenance by printing hours (N198; owner, 25 Dec, during a 20-hour print: «un timer per il check dei
componenti così raggiunte tot ore consiglia una verifica»).

    account(cfg, user, pid, history)   the printer's history → its printing hours (end − begin of every print that
                                       ended, Aurora's or not; each print once); called with prt_usage.account
    state(cfg, user, pid, model)       hours, the checks with their interval, hours since done, due or not
    configure(cfg, user, pid, body)    {"start_hours"?: hours done before Aurora counted, "checks": {key: hours|null}}
    done(cfg, user, pid, key)          ✅ done now: its count starts again
    later(cfg, user, pid, key, hours)  ⏰ ask again after that many hours

The checks per printer family come from the maker's own maintenance guide (CHECKS: the steps and the page they come
from). The maker states no interval for them (read 28 Dec): the interval is the user's, None until set — nothing is
due until then, never an invented number. A check the user adds by hand is allowed ({key: "own:<name>"}).
Kept per user in the state folder, sealed like the spools' ledger.
"""
from __future__ import annotations

import json
import re
import threading
import time

from . import sys_config, sys_seal, sys_users_layout as L

FILE = "printer_maintenance.json"
MOST_PRINTS = 5000
MOST_HOURS = 100_000
OWN = re.compile(r"own:[^\x00-\x1f<>]{1,40}")
_lock = threading.Lock()

ELEGOO_GUIDE = "https://wiki.elegoo.com/en/centauri-carbon-2-combo/printer-maintenance-guide"
# The Centauri Carbon 2 family's guide (read 28 Dec): the steps, no intervals
CHECKS = {"lan_mqtt": [
    {"key": "plate", "it": "Piatto PEI pulito", "en": "PEI plate cleaned",
     "how_it": "Acqua, detersivo per piatti e spugna (o alcol e panno senza pelucchi) su entrambi i lati; mai spazzole metalliche; non toccare la superficie con le dita.",
     "how_en": "Water, dish soap and a sponge (or alcohol and a lint-free cloth) on both sides; never a metal brush; do not touch the surface with your fingers."},
    {"key": "xy_shafts", "it": "Assi X/Y puliti e ingrassati", "en": "X/Y shafts cleaned and greased",
     "how_it": "Pulire gli assi con un panno senza pelucchi, stendere grasso bianco al litio, muovere a mano X e Y avanti e indietro.",
     "how_en": "Wipe the shafts with a lint-free cloth, apply lithium white grease, move X and Y back and forth by hand."},
    {"key": "z_axis", "it": "Asse Z e vite pulite e ingrassate", "en": "Z shaft and lead screw cleaned and greased",
     "how_it": "Pulire asta e vite dell'asse Z, grasso bianco al litio, muovere Z su e giù dallo schermo.",
     "how_en": "Wipe the Z shaft and lead screw, lithium white grease, move Z up and down from the screen."},
    {"key": "gearbox", "it": "Gearbox dell'estrusore pulito", "en": "Extruder gear box cleaned",
     "how_it": "Smontare il gearbox, togliere i residui di filamento con un pennello morbido; ingranaggi consumati: sostituirli subito.",
     "how_en": "Take the gear box apart, brush out the filament debris; worn gears: replace them at once."},
    {"key": "belts", "it": "Cinghie X/Y ritensionate", "en": "X/Y belts re-tensioned",
     "how_it": "Allentare le quattro viti dei tendicinghia, muovere la testina lungo X e Y (si tendono da soli), richiudere le viti.",
     "how_en": "Loosen the four tensioner screws, move the head along X and Y (they tighten by themselves), tighten the screws."},
    {"key": "feeder", "it": "Modulo di alimentazione automatica controllato", "en": "Auto-feeding module checked",
     "how_it": "Smontarlo, controllare gli ingranaggi: consumati si sostituiscono, sani si ingrassano; pulire i residui con un pennello.",
     "how_en": "Take it apart, check the gears: worn ones replaced, sound ones greased; brush off the debris."}]}


class Invalid(ValueError):
    """Not a setting that can be kept (said in the page)."""


def _base(cfg):
    return cfg.base or cfg


def _file(cfg, user):
    return L.place(_base(cfg), "state", user) / FILE


def _load(cfg, user) -> dict:
    f = _file(cfg, user)
    if not f.exists():
        return {}
    d = json.loads(sys_seal.read_any(_base(cfg), f, user, "state"))
    return d if isinstance(d, dict) else {}


def _save(cfg, user, d: dict) -> None:
    sys_seal.write(_base(cfg), _file(cfg, user), json.dumps(d, ensure_ascii=False).encode("utf-8"), user, "state")


def _printer(d: dict, pid: str) -> dict:
    return d.setdefault(pid, {"seconds": 0.0, "start_hours": 0.0, "prints": {}, "checks": {}})


def account(cfg: sys_config.Config, user: str | None, pid: str, history: list[dict]) -> float:
    """Seconds of printing added now (each ended print once: end − begin, when both are given)."""
    added = 0.0
    with _lock:
        d = _load(cfg, user)
        p = _printer(d, pid)
        for h in history or []:
            task, b, e = str(h.get("task") or ""), h.get("begin"), h.get("end")
            if not task or task in p["prints"] or h.get("result") not in (1, 2, 3):
                continue
            try:
                s = float(e) - float(b)
            except (TypeError, ValueError):
                continue
            if not 0 < s < 30 * 86400:                                   # a clock gone wrong: not counted
                continue
            p["prints"][task] = round(s)
            p["seconds"] = float(p["seconds"]) + s
            added += s
        if added:
            if len(p["prints"]) > MOST_PRINTS:                           # the oldest names go, the hours stay
                p["prints"] = dict(list(p["prints"].items())[-MOST_PRINTS:])
            _save(cfg, user, d)
    return added


def hours(p: dict) -> float:
    return round(float(p.get("start_hours") or 0) + float(p.get("seconds") or 0) / 3600, 1)


def _catalogue(driver: str, p: dict) -> list[dict]:
    own = [{"key": k, "it": k[4:], "en": v.get("en") or k[4:], "how_it": v.get("how_it", ""),
            "how_en": v.get("how_en", ""), **({"source": v["source"]} if v.get("source") else {})}
           for k, v in p.get("checks", {}).items() if k.startswith("own:")]     # 📘 the manual's ones carry how and page
    return [dict(c) for c in CHECKS.get(driver, [])] + own


def state(cfg: sys_config.Config, user: str | None, pid: str, driver: str) -> dict:
    with _lock:
        p = _printer(_load(cfg, user), pid)
    h = hours(p)
    out = []
    for c in _catalogue(driver, p):
        k = p["checks"].get(c["key"], {})
        every = k.get("every_h")
        since = round(h - float(k.get("done_h") or 0), 1)
        snooze = float(k.get("later_h") or 0)
        due = bool(every) and since >= float(every) and h >= snooze
        out.append({**c, "every_h": every, "since_h": since, "done_at": k.get("done_at"), "due": due,
                    "later_h": snooze or None})
    return {"hours": h, "counted_prints": len(p["prints"]), "start_hours": p.get("start_hours") or 0,
            "checks": out, "due": [c["key"] for c in out if c["due"]],
            "source": ELEGOO_GUIDE if driver in CHECKS else None}


def _known(driver: str, p: dict, key: str) -> bool:
    return key in {c["key"] for c in _catalogue(driver, p)} or bool(OWN.fullmatch(key))


def configure(cfg: sys_config.Config, user: str | None, pid: str, driver: str, body: dict) -> dict:
    body = body if isinstance(body, dict) else {}
    with _lock:
        d = _load(cfg, user)
        p = _printer(d, pid)
        if "start_hours" in body:
            try:
                sh = float(body["start_hours"])
            except (TypeError, ValueError):
                raise Invalid("start_hours: a number of hours") from None
            if not 0 <= sh <= MOST_HOURS:
                raise Invalid(f"start_hours: 0 to {MOST_HOURS}")
            p["start_hours"] = round(sh, 1)
        for key, every in (body.get("checks") or {}).items():
            if not _known(driver, p, str(key)):
                raise Invalid(f"unknown check {key!r}")
            c = p["checks"].setdefault(str(key), {"done_h": hours(p)})
            if every in (None, "", 0):
                if str(key).startswith("own:") and every is None:
                    p["checks"].pop(str(key))                          # an own check removed
                    continue
                c["every_h"] = None
                continue
            try:
                n = float(every)
            except (TypeError, ValueError):
                raise Invalid(f"{key}: hours between two checks") from None
            if not 1 <= n <= MOST_HOURS:
                raise Invalid(f"{key}: 1 to {MOST_HOURS} hours")
            c["every_h"] = round(n, 1)
        _save(cfg, user, d)
    return state(cfg, user, pid, driver)


def done(cfg: sys_config.Config, user: str | None, pid: str, driver: str, key: str) -> dict:
    with _lock:
        d = _load(cfg, user)
        p = _printer(d, pid)
        if not _known(driver, p, key):
            raise Invalid(f"unknown check {key!r}")
        c = p["checks"].setdefault(key, {})
        c.update(done_h=hours(p), done_at=int(time.time()), later_h=None)
        _save(cfg, user, d)
    return state(cfg, user, pid, driver)


def later(cfg: sys_config.Config, user: str | None, pid: str, driver: str, key: str, after_h: float) -> dict:
    try:
        n = float(after_h)
    except (TypeError, ValueError):
        raise Invalid("hours: a number") from None
    if not 1 <= n <= 1000:
        raise Invalid("hours: 1 to 1000")
    with _lock:
        d = _load(cfg, user)
        p = _printer(d, pid)
        if not _known(driver, p, key):
            raise Invalid(f"unknown check {key!r}")
        p["checks"].setdefault(key, {"done_h": hours(p)})["later_h"] = round(hours(p) + n, 1)
        _save(cfg, user, d)
    return state(cfg, user, pid, driver)


def after_history(cfg: sys_config.Config, user: str | None, pid: str, history: list[dict]) -> list[str]:
    """prt_usage's hook: the hours added, and a note for each check that became due now (once: not again until done
    or postponed). Never raises: the spools' accounting must not fail for this."""
    try:
        from . import prt_store
        rec = prt_store.get(cfg, user, pid) or {}
        driver = str(rec.get("driver") or "")
        before = set(state(cfg, user, pid, driver)["due"])
        if not account(cfg, user, pid, history):
            return []
        st = state(cfg, user, pid, driver)
        new = [c for c in st["checks"] if c["due"] and c["key"] not in before]
        if new:
            from .api.core import note
            from .sys_lang import say
            names = ", ".join(say(c["it"], c["en"], cfg) for c in new)
            note("printers", "printer.maintenance", {"text": f"{rec.get('name') or pid}: {names} "
                                                             f"({st['hours']:g} h)"[:180]})
        return [c["key"] for c in new]
    except Exception:                                    # noqa: BLE001 — told nothing rather than break the spools
        return []


# ---- 📏 N192: bed levelling every N prints instead of every print (owner, 20 Dec) ----
def level_plan(cfg: sys_config.Config, user: str | None, pid: str) -> dict:
    """{"every": N or 0 (the user ticks it each time), "since": prints since the last levelling, "due": level now}."""
    with _lock:
        p = _printer(_load(cfg, user), pid)
    every, since = int(p.get("level_every") or 0), int(p.get("since_level") or 0)
    return {"every": every, "since": since, "due": bool(every) and since + 1 >= every}


def set_level_every(cfg: sys_config.Config, user: str | None, pid: str, every) -> dict:
    try:
        n = int(every)
    except (TypeError, ValueError):
        raise Invalid("level_every: a whole number of prints (0: ask each time)") from None
    if not 0 <= n <= 100:
        raise Invalid("level_every: 0 to 100")
    with _lock:
        d = _load(cfg, user)
        _printer(d, pid)["level_every"] = n
        _save(cfg, user, d)
    return level_plan(cfg, user, pid)


def level_counted(cfg: sys_config.Config, user: str | None, pid: str, levelled: bool) -> None:
    """A print started (the approved one): the count starts again when it levelled, else it grows. Never raises."""
    try:
        with _lock:
            d = _load(cfg, user)
            p = _printer(d, pid)
            p["since_level"] = 0 if levelled else int(p.get("since_level") or 0) + 1
            _save(cfg, user, d)
    except Exception:                                    # noqa: BLE001 — the print is started: a count is not worth an error
        pass
