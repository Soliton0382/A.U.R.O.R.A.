# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🦠 The antivirus page's account (owner, 28 Dec: «un resoconto delle esclusioni presenti, dei rilevamenti fatti e
risolti o attivi, eventuali scansioni fatte da Aurora… AV rilevato»), and the antivirus in «Incidents and defence».

    record_scan(cfg, label, got, ms)  every file Aurora had checked: AURORA_STATUS_DIR/avscan_scans.jsonl (last KEEP)
    scans(cfg)                        those records, newest first
    is_detection(line)                a line of the antivirus' logs that tells a detection or a quarantine, not a
                                      state («Threat health changed…» is news, not an incident)
    incident(cfg, source, title, what, label)
                                      an incident of kind «antivirus» (high), merged with an open one of the same source
                                      within a day (sec_incidents): closed by the owner like any other
    report(cfg)                       the whole account: product found, its health, its exclusions, its own scans,
                                      Aurora's scans, the detections (open and closed incidents), the news of its logs

The antivirus' own state comes from root's helper (sys/deploy/avscan: «engine», «health», «exclusions», «scans»):
whatever the product, each driver reads its own files.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time

from . import sys_avscan

KEEP = 500
_lock = threading.Lock()
DETECTION = re.compile(r"infection discovered|\bdetected\b|threat '|\bquarantined\b|cannot quarantine|quarantine failed|"
                       r"\bFOUND\s*$|malware found|virus found|restored", re.I)
# the quarantine's own upkeep (C1171, seen live: SafeStore rescans what it holds every few hours, «Number of quarantined
# files to Rescan», «metadata rescan of quarantined file»): a file already caught, looked at again, is not a new finding
UPKEEP = re.compile(r"\brescan", re.I)
SOURCE_AURORA = "antivirus · Aurora"           # a file Aurora received, refused
SOURCE_LOG = "antivirus · "                    # + the log: what the antivirus found by itself on the machine


def _base(cfg):
    return cfg.base or cfg


def _file(cfg):
    return _base(cfg).path("AURORA_STATUS_DIR") / "avscan_scans.jsonl"


def record_scan(cfg, label: str, got: dict, ms: float) -> None:
    rec = {"at": int(time.time()), "file": str(label or "file")[:120], "verdict": got.get("verdict"),
           "said": str(got.get("said") or "")[:300], "ms": round(ms, 1)}
    f = _file(cfg)
    with _lock:
        try:
            with open(f, "a", encoding="utf-8") as out:
                out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if f.stat().st_size > 400_000:                    # trimmed to the last KEEP
                lines = f.read_text(encoding="utf-8").splitlines()[-KEEP:]
                tmp = f.with_suffix(".tmp")
                tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
                os.replace(tmp, f)
        except OSError:
            pass


def scans(cfg, n: int = 200) -> list[dict]:
    try:
        lines = _file(cfg).read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in reversed(lines[-KEEP:]):
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
        if len(out) >= n:
            break
    return out


def is_detection(line: str) -> bool:
    """A detection by the antivirus' own words: quoted names and paths taken out first (C1165: a file called
    «detected.txt» in a log line is not a detection)."""
    t = re.sub(r"'[^']*'", "''", line or "")
    t = re.sub(r'"[^"]*"', '""', t)
    t = re.sub(r"(?<![\w])/\S+", "/", t)
    return bool(DETECTION.search(t)) and not UPKEEP.search(t)


def upkeep_only(inc: dict) -> bool:
    """An incident opened, before C1171, by the quarantine's own rescans only: every line of it is upkeep, none a
    finding (C1180: the closed ones still headed the page's detections). Aurora's own refusals always stay."""
    if inc.get("source") == SOURCE_AURORA:
        return False
    lines = [(inc.get("detail") or {}).get("what") or ""] + [str(s) for s in inc.get("samples") or []]
    return all(UPKEEP.search(ln) for ln in lines if ln) and any(lines)


def incident(cfg, source: str, title: str, what: str, label: str = "") -> dict | None:
    from .sec_incidents import Incidents
    try:
        return Incidents(_base(cfg)).add({"kind": "antivirus", "source": source, "count": 1,
                                          "last": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                          "detail": {"title": title, "what": what[:300], "file": label[:120]},
                                          "samples": [what[:300]]})
    except (OSError, ValueError):
        return None


def _ask(verb: str, sock: str) -> list[str]:
    if not os.path.exists(sock):
        return []
    try:
        lines, rc = sys_avscan._ask_lines(verb, sock)
    except OSError:
        return []
    return lines if rc == 0 else []


def report(cfg, sock: str | None = None) -> dict:
    sock = sock or sys_avscan.SOCKET
    from .sec_incidents import Incidents
    health = {"state": "unknown", "since": ""}
    for ln in _ask("health", sock)[:1]:
        w = ln.split()
        if len(w) >= 2 and w[0] == "health":
            health = {"state": w[1], "since": w[2] if len(w) > 2 else ""}
    excl: dict[str, list[str]] = {}                 # one row per exclusion, every file that holds it (seen live:
    for ln in _ask("exclusions", sock):              # Sophos keeps the same list in policy.json and on_access_policy.json)
        w = ln.split(" ", 2)
        if len(w) == 3 and w[0] == "exclusion":
            where = excl.setdefault(w[2], [])
            if w[1] not in where:
                where.append(w[1])
    excl = [{"what": k, "where": ", ".join(v)} for k, v in excl.items()]
    own = []
    for ln in _ask("scans", sock):
        m = re.match(r"scan (\d+) (.*?) \| ?(.*)$", ln)
        if m and not m[2].endswith("_controller"):  # the scheduler's own log (seen live), not a scan
            own.append({"at": int(m[1]), "name": m[2], "last": m[3]})
    mine = scans(cfg)
    found = [i for i in Incidents(_base(cfg)).list(None, True) if i.get("kind") == "antivirus" and not upkeep_only(i)]
    news = sys_avscan.news(cfg)
    from . import sys_avscan_icon
    engine = sys_avscan.engine(sock)
    icon = sys_avscan_icon.meta(cfg, engine.get("driver", "")).get("sha", "")
    return {"installed": os.path.exists(sock), "mode": sys_avscan.mode(cfg), "engine": {**engine, "icon": icon},
            "health": health, "exclusions": excl, "engine_scans": own[::-1], "scans": mine,
            "detections": found[:200], "news": news[::-1][:100],
            "counts": {"scans": len(mine), "clean": sum(1 for s in mine if s.get("verdict") == "clean"),
                       "threats": sum(1 for s in mine if s.get("verdict") == "threat"),
                       "open": sum(1 for i in found if i.get("status") == "open"),
                       "closed": sum(1 for i in found if i.get("status") != "open"), "exclusions": len(excl)}}
