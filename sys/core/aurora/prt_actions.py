# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""What the API does with a user's printer (N180 phases A, B): the reachability check, the state, the files, the
upload, the commands — start only through the user's approval (a physical action: the Approvals card, executed by
api/agents.decide), pause, resume and stop at once (they make things safer).

Every call: the user's own record (prt_store), its address pinned now (prt_net), the one driver of that printer
(prt_driver.session). A printer the server cannot reach is saved and marked so; a cloud installation will reach it
through the user's own Aurora Desktop (N177, phase D): nothing is sent meanwhile.
"""
from __future__ import annotations

import json
import re
import time

from . import prt_driver, prt_net, prt_store, sys_config, sys_log
from .prt_driver import PrinterError
from .sys_lang import say as _t   # the reader's language (C955)

log = sys_log.get_logger("printers")
FILE = re.compile(r"[^/\\\x00-\x1f]{1,200}")


class NotFound(KeyError):
    """No printer of this user with that id (another user's is the same: not found)."""


def _driver(cfg: sys_config.Config, user: str | None, pid: str) -> tuple[dict, prt_driver.Driver]:
    rec = prt_store.get(cfg, user, pid)
    if rec is None:
        raise NotFound(pid)
    from . import sys_age_gate                               # N197 F3b: a minor's printer only at level 2
    if user and sys_age_gate.level(cfg, user, "home") < 2:
        raise prt_net.Refused("this profile's age band does not allow the printers (the parent can change it)")
    ip = prt_net.pinned(rec)                                 # Refused: the caller says why, nothing sent
    from . import prt_policy
    prt_policy.at_call(cfg, user, ip)                        # C898: a user's address only while the admin approves it
    return rec, prt_driver.session(user, rec, ip, str(rec.get("code") or ""))


def driver(cfg: sys_config.Config, user: str | None, pid: str) -> prt_driver.Driver:
    """The driver of the user's own printer, by the same checks as every call (N180 D4: prt_camera, prt_timelapse)."""
    return _driver(cfg, user, pid)[1]


def check(cfg: sys_config.Config, user: str | None, pid: str, timeout: float = 3.0) -> dict:
    """«Raggiungibile da questo server?» — UDP discovery, else an MQTT connect, within `timeout`; kept with it."""
    rec, drv = _driver(cfg, user, pid)
    t0 = time.monotonic()
    p = drv.probe(timeout)
    reach = {"ok": bool(p["reachable"]), "how": p["how"], "auth": p["auth"], "lan_only": p["lan_only"],
             "code_on": p["code_on"], "ms": round((time.monotonic() - t0) * 1000), "at": int(time.time()),
             "detail": p["detail"], "relay": None if p["reachable"] else "desktop"}
    prt_store.set_reach(cfg, user, pid, reach, str(p.get("serial") or ""))
    log.info("printer %s checked: %s", pid, "reachable" if reach["ok"] else "not reachable from this server")
    return reach


def status(cfg: sys_config.Config, user: str | None, pid: str) -> dict:
    drv = _driver(cfg, user, pid)[1]
    st = drv.status()
    _sync(cfg, user, pid, st.get("slots"))
    from . import prt_usage                                  # owner, 20 Dec: the grams of the prints that ended
    prt_usage.seen(cfg, user, pid, st, drv)
    return st


_synced: dict[tuple, str] = {}          # (user, printer) → the slots last put into the spools: a read that changed none


def _sync(cfg: sys_config.Config, user: str | None, pid: str, slots, force: bool = False) -> dict | None:
    """The slots read into the user's spools (prt_spools.sync, owner 20 Dec); never fails the state that read them.
    The same slots again are not synced again (a spool the user changed by hand stays until the printer changes)."""
    if not isinstance(slots, list):
        return None
    key, seen = (user or "", pid), json.dumps(slots, sort_keys=True)
    if not force and _synced.get(key) == seen:
        return None
    from . import prt_spools
    try:
        out = prt_spools.sync(cfg, user, pid, slots)
    except Exception as e:                                   # noqa: BLE001 — the state is answered anyway
        log.info("printer %s: spools not synced (%s)", pid, type(e).__name__)
        return None
    _synced[key] = seen
    if any(out[k] for k in ("assigned", "created", "freed")):
        log.info("printer %s: spools from the unit: %s", pid, {k: len(v) for k, v in out.items() if v})
    return out


def read_slots(cfg: sys_config.Config, user: str | None, pid: str) -> dict:
    """«🔄 Leggi dalla stampante»: the unit's slots asked now (a read) and put into the user's spools; the printer's
    history accounted too (prt_usage: the prints not yet taken off the spools), unless it is printing."""
    from . import prt_usage
    drv = _driver(cfg, user, pid)[1]
    slots = drv.slots(fresh=True)
    out = {"slots": slots, "spools": _sync(cfg, user, pid, slots, force=True), "usage": None}
    if drv.status().get("state") not in prt_usage.PRINTING:
        out["usage"] = prt_usage.account(cfg, user, pid, drv.history())
    return out


def files(cfg: sys_config.Config, user: str | None, pid: str) -> list[dict]:
    return _driver(cfg, user, pid)[1].files()


def command(cfg: sys_config.Config, user: str | None, pid: str, what: str) -> dict:
    if what not in ("pause", "resume", "stop"):
        raise ValueError("pause, resume or stop")
    out = getattr(_driver(cfg, user, pid)[1], what)()
    log.info("audit: printer %s %s%s", pid, what, " (sent, answer pending)" if out.get("pending") else "")  # C1067
    return out


def light(cfg: sys_config.Config, user: str | None, pid: str, on: bool) -> dict:
    """The printer's light on or off (owner, 20 Dec): at once, no approval — nothing moves, nothing heats."""
    out = _driver(cfg, user, pid)[1].light(bool(on))
    log.info("audit: printer %s light %s", pid, "on" if on else "off")
    return {"on": bool(out.get("on"))}


def _slots(raw) -> list[dict]:
    if raw in (None, []):
        return []
    if not isinstance(raw, list) or len(raw) > 16:
        raise ValueError("slot_map: a list of at most 16 {t, tray_id, canvas_id}")
    out = []
    for s in raw:
        try:
            t, tray, canvas = int(s["t"]), int(s["tray_id"]), int(s.get("canvas_id", 0))
        except (KeyError, TypeError, ValueError):
            raise ValueError("slot_map: each {t, tray_id, canvas_id} a number") from None
        if not (0 <= t < 16 and 0 <= tray < 16 and 0 <= canvas < 4):
            raise ValueError("slot_map: tool 0–15, tray 0–15, unit 0–3")
        out.append({"t": t, "tray_id": tray, "canvas_id": canvas})
    return out


def upload(cfg: sys_config.Config, user: str | None, pid: str, path, name: str) -> dict:
    """A file sent to the user's printer (phase B): one whole upload, and once more from the first byte if it stopped
    (a piece is never sent twice: prt_upload)."""
    from . import prt_upload
    if not FILE.fullmatch(name or "") or name.startswith("."):
        raise ValueError("a plain file name")
    _, drv = _driver(cfg, user, pid)
    try:
        out = drv.upload(path, name)
    except prt_upload.Restart as e:
        log.info("printer %s upload stopped (%s): started again", pid, e)
        try:
            out = drv.upload(path, name)
        except prt_upload.Restart as e2:
            raise PrinterError(f"upload failed twice: {e2}") from None
    log.info("audit: printer %s got %s (%s bytes)", pid, name, out.get("bytes"))
    return out


def request_start(cfg: sys_config.Config, user: str | None, pid: str, body: dict) -> dict:
    """A print asked: never sent now — an approval card for the user, with what will be printed and where."""
    rec = prt_store.get(cfg, user, pid)
    if rec is None:
        raise NotFound(pid)
    name = str((body or {}).get("file") or "")
    if not FILE.fullmatch(name) or name.startswith("."):
        raise ValueError("file: the name of a file already on the printer")
    slots = _slots((body or {}).get("slot_map"))
    o = (body or {}).get("options") or {}
    opts = {"timelapse": bool(o.get("timelapse", False)), "level": bool(o.get("level", False)),   # off unless asked (owner, 20 Dec)
           
            "plate": "B" if o.get("plate") == "B" else "A"}
    summary = (body or {}).get("summary")                   # phase B: the job's parts, spools, time and grams
    summary = summary if isinstance(summary, dict) and len(json.dumps(summary)) <= 20000 else None
    size = _size_on(cfg, user, pid, name)                   # C1098: the approval is for this file, as it is now
    from .sys_approvals import Approvals
    item = Approvals(cfg).request(
        "printer_start", "external", f"🖨️ {name} → {rec['name']}"[:200],
        _t("Avviare la stampa di un file già sulla stampante (un'azione fisica: la approva l'utente).",
           "Start printing a file already on the printer (a physical action: the user approves it)."),
        {"printer": rec["name"], "address": rec["address"], "file": name, "slot_map": slots, "options": opts,
         **({"job": summary} if summary else {})},
        {"printer": pid, "address": rec["address"], "file": name, "slot_map": slots, "options": opts, "size": size})
    log.info("audit: printer %s start requested (approval %s)", pid, item["id"])
    return {"approval": item["id"], "status": item["status"]}


def _size_on(cfg: sys_config.Config, user: str | None, pid: str, name: str):
    """C1098 (audit 26 Dec): the file's size on the printer, or None (not listed, the printer silent). The approval
    named a file only: replaced on the printer between the card and the yes (an upload by another user, a plugin),
    another file was printed under the approved name."""
    try:
        _, drv = _driver(cfg, user, pid)
        for f in drv.files():
            if f.get("name") == name and isinstance(f.get("size"), int):
                return f["size"]
    except Exception:  # noqa: BLE001 — the card is still made; the yes then finds the file as it is
        return None
    return None


def approved_start(cfg: sys_config.Config, user: str | None, action: dict) -> dict:
    """The approved print, run by the Approvals' executor: the same printer at the same address, or nothing."""
    pid = str(action.get("printer") or "")
    rec = prt_store.get(cfg, user, pid)
    if rec is None:
        return {"ok": False, "error": "the printer is no longer in your settings"}
    if rec.get("address") != action.get("address"):
        return {"ok": False, "error": "the printer's address changed after the request: ask again"}
    if isinstance(action.get("size"), int) and _size_on(cfg, user, pid, str(action.get("file") or "")) != action["size"]:
        return {"ok": False, "error": "the file on the printer changed after the request: ask again"}   # C1098
    try:
        _, drv = _driver(cfg, user, pid)
        out = drv.start(str(action.get("file") or ""), _slots(action.get("slot_map")), action.get("options") or {})
    except (PrinterError, prt_net.Refused, ValueError) as e:
        return {"ok": False, "error": str(e)}
    log.info("audit: printer %s started (approved)", pid)
    from . import prt_maint                                  # 📏 N192: prints since the last levelling
    prt_maint.level_counted(cfg, user, pid, bool((action.get("options") or {}).get("level")))
    try:                                                     # C1027: Aurora's own frames of it, from the start
        from . import prt_tlcap
        prt_tlcap.begin(cfg, user, pid, str(action.get("file") or ""))
    except Exception:
        log.exception("printer %s: capture not begun", pid)
    return {"ok": True, **out}
