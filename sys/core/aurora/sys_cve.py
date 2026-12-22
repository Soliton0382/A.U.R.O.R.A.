# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🛡️ N195: packages with a known vulnerability, found without waiting for a publish (owner, 23 Dec: «invece che
accorgersi quando mandiamo in pubblicazione, non potremmo fare aggiornare ad aurora automaticamente i pacchetti se
trova delle cve?» — road «b»: Aurora prepares and tries, the owner says yes).

Once a day (N139: «due» is a day since the last check, caught up whenever Aurora is on; aurora-rem asks at every tick,
POST /v1/aurora/updates/cve/check?if_due=true) the pins of requirements.lock (names and versions only: nothing of the
owner's) are asked to the public OSV database; each vulnerability's fixed versions read from its record. A new set of
findings → event update.cve with the packages, the fixes and the one command that does the rest as the owner
(COMMAND: the .venv's own python running sys/core/script/sys_venv_cve.py; a candidate lock with only those packages raised, installed in a trial copy of the .venv, the full suite there, and
only when it passes the real .venv brought to it by sys_venv_sync; the previous lock kept for --rollback). The
services never touch the .venv nor the lock: they are the owner's code (C556). The state: <AURORA_STATUS_DIR>/cve.json.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import sys_config

DAY_S = 86400
OSV = "https://api.osv.dev/v1"
# the system's way (the ports: Scripts\\python.exe on Windows)
_PY = Path(".venv", "Scripts" if os.name == "nt" else "bin", "python")
COMMAND = f"{_PY} {Path('sys/core/script/sys_venv_cve.py')}"
PYPI = "https://pypi.org/pypi"
PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s\;]+)", re.M)


def pins(lock_text: str) -> dict[str, str]:
    """requirements.lock → {normalised name: version}."""
    return {re.sub(r"[-_.]+", "-", n).lower(): v for n, v in PIN.findall(lock_text)}


def _version_key(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else -1 for x in re.split(r"[.+-]", v))


def fixes(record: dict, name: str, version: str) -> list[str]:
    """The fixed versions an OSV record gives for this PyPI package above `version` (the smallest first)."""
    out = set()
    for aff in record.get("affected") or []:
        pkg = aff.get("package") or {}
        if pkg.get("ecosystem") != "PyPI" or re.sub(r"[-_.]+", "-", str(pkg.get("name", ""))).lower() != name:
            continue
        for rng in aff.get("ranges") or []:
            for ev in rng.get("events") or []:
                f = ev.get("fixed")
                if f and _version_key(f) > _version_key(version):
                    out.add(f)
    return sorted(out, key=_version_key)


def ids_of(record: dict) -> list[str]:
    """Every name of the vulnerability (the record's id and its aliases: CVE, GHSA, PYSEC), CVEs first."""
    names = {str(a) for a in [record.get("id", "")] + list(record.get("aliases") or []) if a}
    return sorted(names, key=lambda a: (not a.startswith("CVE-"), a)) or ["?"]


def downloadable(name: str, version: str, get) -> bool:
    """The fixed version really published on PyPI, with files not yanked (owner, 23 Dec: pillow's fix was announced
    and not out yet — check before updating). Any error (404, no network) = not downloadable."""
    try:
        files = get(f"{PYPI}/{name}/{version}/json").get("urls") or []
    except Exception:                                       # noqa: BLE001 — httpx's 404 and the network alike
        return False
    return any(not f.get("yanked") for f in files)


def scan(lock_text: str, post, get) -> list[dict]:
    """[{name, version, ids, fix, ready}] for the pins with a known vulnerability. `ready`: the fixed version can be
    downloaded now; otherwise the package waits (no fix named, or named and not published) and is looked at again
    at every daily check — never a stop. `post(url, json)`, `get(url)`: parsed JSON (httpx, or fakes in tests)."""
    p = pins(lock_text)
    names = sorted(p)
    if not names:
        return []
    res = post(f"{OSV}/querybatch", {"queries": [{"package": {"ecosystem": "PyPI", "name": n}, "version": p[n]}
                                                 for n in names]})
    found = []
    for n, r in zip(names, res.get("results") or []):
        vids = [v.get("id") for v in (r or {}).get("vulns") or [] if v.get("id")]
        if not vids:
            continue
        ids, fix = set(), []
        for vid in vids:
            rec = get(f"{OSV}/vulns/{vid}")
            ids |= set(ids_of(rec))
            fix += fixes(rec, n, p[n])
        best = max(fix, key=_version_key) if fix else None
        found.append({"name": n, "version": p[n], "ids": sorted(ids, key=lambda a: (not a.startswith("CVE-"), a)),
                      "fix": best, "ready": bool(best) and downloadable(n, best, get)})
    return found


def _file(cfg: sys_config.Config) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "cve.json"


def load(cfg: sys_config.Config) -> dict:
    try:
        return json.loads(_file(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def due(st: dict, now: float | None = None) -> bool:
    return (now or time.time()) - float(st.get("checked") or 0) >= DAY_S


def key(found: list[dict]) -> str:
    """What was told: the packages and whether each was ready (waiting → ready is told again)."""
    return ";".join(f"{f['name']}=={f['version']}:{'ready' if f.get('ready') else 'wait'}" for f in found)


def text(found: list[dict]) -> str:
    """Ready ones with the command; waiting ones said as waiting (rechecked daily, nothing stopped)."""
    ready = [f"{f['name']} {f['version']} → {f['fix']} ({f['ids'][0]})" for f in found if f.get("ready")]
    wait = [f"{f['name']} {f['version']} ({f['ids'][0]})" for f in found if not f.get("ready")]
    out = ("pronto: " + "; ".join(ready) + f" — {COMMAND}") if ready else ""
    if wait:
        out += (" · " if out else "") + "in attesa di una correzione scaricabile, ricontrollo ogni giorno: " + "; ".join(wait)
    return out[:180]


def waiting_ignores(found: list[dict]) -> list[str]:
    """pip-audit's arguments for the vulnerabilities with no downloadable fix (dev_publish.sh: they wait, not stop)."""
    return [a for f in found if not f.get("ready") for i in f["ids"] for a in ("--ignore-vuln", i)]


def check(cfg: sys_config.Config, post=None, get=None, tell=None, now: float | None = None) -> dict:
    """One check: the state saved; told once per new set of findings (the same set is not told again)."""
    if post is None or get is None:
        import httpx
        post = post or (lambda u, j: httpx.post(u, json=j, timeout=30).raise_for_status().json())
        get = get or (lambda u: httpx.get(u, timeout=30).raise_for_status().json())
    lock = Path(cfg.root) / "requirements.lock"
    found = scan(lock.read_text(encoding="utf-8"), post, get)
    st = load(cfg)
    st.update(checked=now or time.time(), found=found, command=COMMAND if any(f.get("ready") for f in found) else "")
    told = False
    if found and key(found) != st.get("told"):
        if tell:
            tell("update.cve", {"text": text(found)})
        st["told"], told = key(found), True
    elif not found:
        st["told"] = ""
    f = _file(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return {"found": found, "told": told}
