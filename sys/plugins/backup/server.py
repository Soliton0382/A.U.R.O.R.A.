# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Plugin "backup": where the owner's data is copied every night, and how the last copies went, read only.
The settings of its card (folder, NAS user and password, mount at every start, time, retention) are saved by the API,
which mounts a NAS folder by itself (aurora-mount); the backup runs from its own unit (svc_backup.py)."""
from __future__ import annotations

import json
import time

from aurora import sys_config
from mcp.server.mcpserver import MCPServer

cfg = sys_config.get()
server = MCPServer("backup", version="1.0")


def _read(name: str):
    f = cfg.path("AURORA_STATUS_DIR") / "backup" / name
    try:
        return json.loads(f.read_text()) if f.exists() else None
    except ValueError:
        return None


def _backup_num(data: dict, key: str) -> float:
    """Number read from the state file, 0 when missing or unreadable."""
    try:
        return float(data.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0

def _backup_expected_run(at_text: object, now: float, grace_hours: float) -> float | None:
    """Timestamp of the latest nightly run that should be finished by now (local time), None if the time is unreadable."""
    try:
        hh, mm = (int(p) for p in str(at_text).strip().split(":")[:2])
    except (TypeError, ValueError):
        return None
    if not (0 <= hh < 24 and 0 <= mm < 60):
        return None
    lt = time.localtime(now)
    slot = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1))
    if slot > now:
        slot -= 86400
    # a run that started only a little while ago may still be going: expect the one before
    if now - slot < grace_hours * 3600:
        slot -= 86400
    return slot


@server.tool()
def backup_status(max_hours: float = 30, grace_hours: float = 3) -> str:
    """Where the backup goes, the last run (files, size, what was new, copies checked) and the NAS mount.

    The last line is always a verdict: "Esito: ✅ tutto ok" or "Esito: ⚠️ PROBLEMA — …" listing why
    (last run failed, too old, nightly run skipped, NAS not mounted, no backup at all).
    max_hours: a backup older than this is always a problem. grace_hours: time a nightly run gets to finish.
    """
    folder = str(cfg["AURORA_BACKUP_DIR"] or "")
    if not folder:
        return ("Nessun backup configurato: scegli la cartella nella scheda del plugin backup.\n"
                "Esito: ⚠️ PROBLEMA — nessun backup configurato")
    now = time.time()
    problems: list[str] = []
    rows = [f"Cartella: {folder.split('://')[0] + '://…' if '://' in folder else folder} · ogni notte alle "
            f"{cfg['AURORA_BACKUP_TIME']}"]
    nas = _read("nas.json")
    if folder.startswith("smb://"):
        if nas and nas.get("ok"):
            rows.append("NAS: montato ✅")
        else:
            err = (nas or {}).get("error", "")
            rows.append(f"NAS: non montato ⚠️ {err}")
            problems.append("NAS non montato" + (f" ({err})" if err else ""))
    last = _read("last.json")
    if last:
        at = _backup_num(last, "at")
        if not at:
            rows.append("Ultimo backup: data sconosciuta ⚠️")
            problems.append("data dell'ultimo backup sconosciuta")
            hours = None
        else:
            hours = (now - at) / 3600
            rows.append(f"Ultimo backup {hours:.0f} h fa ({time.strftime('%d/%m %H:%M', time.localtime(at))}): "
                        f"{_backup_num(last, 'files'):.0f} file, {_backup_num(last, 'bytes') / 1e9:.1f} GB, "
                        f"{_backup_num(last, 'bytes_written') / 1e9:.2f} GB nuovi, "
                        f"{_backup_num(last, 'checked_blobs'):.0f} parti verificate, "
                        f"{_backup_num(last, 'seconds'):.0f} s" + (" ⚠️ più di un giorno fa" if hours > max_hours else ""))
        # the run itself: failed if the state says so or carries an error
        err = last.get("error") or last.get("errors")
        if last.get("ok") is False or last.get("failed") or err:
            rows.append(f"Ultimo backup NON riuscito ⚠️ {err or ''}".rstrip())
            problems.append("ultimo backup non riuscito" + (f" ({err})" if err else ""))
        elif at and not _backup_num(last, "files"):
            problems.append("ultimo backup con 0 file")
        if hours is not None:
            if hours > max_hours:
                problems.append(f"ultimo backup troppo vecchio ({hours:.0f} h, limite {max_hours:.0f} h)")
            else:
                expected = _backup_expected_run(cfg["AURORA_BACKUP_TIME"], now, grace_hours)
                # 1 h of tolerance for clock / daylight-saving shifts
                if expected is not None and at < expected - 3600:
                    problems.append("il backup notturno dell'ultima notte non risulta eseguito")
    else:
        rows.append("Nessun backup ancora fatto.")
        problems.append("nessun backup ancora fatto")
    if problems:
        rows.append("Esito: ⚠️ PROBLEMA — " + "; ".join(problems))
    else:
        rows.append("Esito: ✅ tutto ok")
    return "\n".join(rows)


if __name__ == "__main__":
    server.run("stdio")
