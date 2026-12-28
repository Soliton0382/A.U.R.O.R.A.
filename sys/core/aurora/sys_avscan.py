# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🛡️ The machine's antivirus on the files Aurora receives (owner, 28 Dec: «esecuzione command line di scansioni…
utile per upload di file»; «av agnostica»: whatever antivirus is there).

Root's helper aurora-avscan (sys/deploy/avscan, `sudo aurora-root install avscan`) finds the machine's antivirus and
speaks it through a driver per product (Sophos Protection for Linux, ClamAV: their scanner, codes and logs); Aurora's
services cannot use sudo (NoNewPrivileges, C194), so it listens on /run/aurora-avscand.sock and scans ONE file of
Aurora's inbox, named by 32 hex characters — never a path. `engine()`: which product it found.

    guard(cfg, data=…, label=…) / guard(cfg, path=…, label=…)
        the received bytes (or file) copied into the inbox, scanned, the copy removed; {"verdict", "said"}:
        clean · threat (raises Threat: the caller keeps nothing) · encrypted · error · absent · off
    AURORA_AVSCAN  auto (scan when the helper is installed; unscanned files still accepted, logged)
                   required (a file not found clean is refused) · off

    events(cfg)  the antivirus' own news since the last look (N200, option A): the lines of its logs (main,
                 quarantine, onaccess: each driver's own files) that speak of a detection or a quarantine, read by root's helper from where
                 Aurora left off (the first look starts at the end: no old news); each one traced «security.antivirus»
                 (a notification to the admin, once an hour per log) and the last ones kept for the security page

Every file received and kept: the chat's attachments, the documents imported into the knowledge, the health documents
and the project tables (reputation and antivirus, C1172), the 3D models, the music, the covers and the plugins' icons
(antivirus before the decoder). The interpreter's speech is decoded and never kept. Photos are re-encoded from their pixels (prt_design, people) and never kept as sent.
"""
from __future__ import annotations

import os
import secrets
import shutil
import socket
import threading
import time
from pathlib import Path

from . import sys_log

SOCKET = "/run/aurora-avscand.sock"
TIMEOUT = 290                           # s: the helper stops avscanner at 240, systemd the request at 300
SLOTS = 4                               # C1165: the socket's MaxConnections: a fifth caller waits, never refused
_slots = threading.BoundedSemaphore(SLOTS)
QUARANTINE_WAIT = 15.0                  # s the antivirus gets to quarantine a threat's copy before Aurora removes it
INBOX = "sys/status/avscan"            # = sys/deploy/avscan/install.sh's (root's helper reads /etc/aurora/avscan-inbox)


def _log():
    return sys_log.get_logger("avscan")        # late: the logger reads the configuration


class Threat(ValueError):
    """The antivirus found something: the file is not kept."""


class Unscanned(ValueError):
    """AURORA_AVSCAN=required and the file could not be found clean."""


def mode(cfg) -> str:
    try:
        m = str(cfg["AURORA_AVSCAN"] or "auto").lower()
    except KeyError:
        m = "auto"
    return m if m in ("auto", "required", "off") else "auto"


def inbox(cfg) -> Path:
    return (getattr(cfg, "base", None) or cfg).root / INBOX


def _ask(name: str, sock: str = SOCKET) -> tuple[str, int]:
    """One request to root's helper: (its answer, avscanner's code)."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(TIMEOUT)
    try:
        s.connect(sock)
        s.sendall(name.encode() + b"\n")
        s.shutdown(socket.SHUT_WR)
        out = b""
        while chunk := s.recv(65536):
            out += chunk
            if len(out) > 65536:
                break
    finally:
        s.close()
    lines = out.decode("utf-8", "replace").strip().splitlines()
    rc = int(lines[-1][4:]) if lines and lines[-1].startswith("#rc ") and lines[-1][4:].strip().lstrip("-").isdigit() else -1
    return (lines[0] if lines else "error no answer"), rc


def scan(cfg, *, data: bytes | None = None, path: Path | None = None, sock: str = SOCKET, label: str = "") -> dict:
    """The verdict on these bytes or this file, without judging it: {"verdict", "said", "rc"}; recorded for the
    antivirus page (sys_avscan_report) when the helper answered."""
    if not os.path.exists(sock):
        return {"verdict": "absent", "said": "the antivirus check is not installed (sudo aurora-root install avscan)",
                "rc": -1}
    box = inbox(cfg)
    if not box.is_dir() or box.is_symlink():
        return {"verdict": "error", "said": f"no inbox {box}", "rc": -1}
    name = secrets.token_hex(16)
    f = box / name
    t0 = time.monotonic()
    try:
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o640)
        with os.fdopen(fd, "wb") as out:
            if data is not None:
                out.write(data)
            else:
                with open(path, "rb") as src:
                    shutil.copyfileobj(src, out, 1 << 20)
        if not _slots.acquire(timeout=TIMEOUT):          # C1165: four slow archives would else make the fifth «error»
            raise OSError("the antivirus is busy with four other files")
        try:
            answer, rc = _ask(name, sock)
        finally:
            _slots.release()
    except OSError as e:
        answer, rc = f"error {type(e).__name__}: {e}", -1
    if answer.startswith("threat"):
        # live 28 Dec (EICAR): the antivirus quarantines the copy just after its answer; removed at once, its
        # quarantine failed and it told its console the machine was «suspicious». Left to it a while, then removed.
        for _ in range(int(QUARANTINE_WAIT / 0.25)):
            if not f.exists():
                break
            time.sleep(0.25)
    try:
        f.unlink()
    except OSError:
        pass                                    # taken by the antivirus (a threat), or never made
    word, _, said = answer.partition(" ")
    verdict = word if word in ("clean", "threat", "encrypted", "error") else "error"
    got = {"verdict": verdict, "said": (said or answer)[:300], "rc": rc}
    from . import sys_avscan_report
    sys_avscan_report.record_scan(cfg, label or "file", got, (time.monotonic() - t0) * 1000)
    return got


def guard(cfg, *, label: str, data: bytes | None = None, path: Path | None = None, sock: str = SOCKET) -> dict:
    """The check before a received file is kept: Threat raised on a detection (the caller keeps nothing), Unscanned
    when the setting is «required» and it was not found clean; otherwise the verdict, logged when it is not clean."""
    m = mode(cfg)
    if m == "off":
        return {"verdict": "off", "said": "", "rc": -1}
    label = str(label or "file")[:120]
    got = scan(cfg, data=data, path=path, sock=sock, label=label)
    if got["verdict"] == "threat":
        _log().warning("antivirus: %s refused — %s", label, got["said"])
        from . import sys_avscan_report                # 🚨 in «Incidents and defence» too (owner, 28 Dec)
        sys_avscan_report.incident(cfg, sys_avscan_report.SOURCE_AURORA, f"refused: {label}", got["said"], label)
        raise Threat(f"the antivirus found a threat in «{label}»: {got['said'] or 'malicious file'} — not kept")
    if got["verdict"] != "clean":
        _log().warning("antivirus: %s not found clean (%s: %s)", label, got["verdict"], got["said"])
        if m == "required":
            raise Unscanned(f"«{label}» could not be checked by the antivirus ({got['verdict']}: {got['said']}); "
                            "AURORA_AVSCAN=required keeps only files found clean")
    return got


LOGS = ("main", "quarantine", "onaccess")      # the helper's generic names, each driver its own files
KEEP = 100                                   # news kept for the page


def _state(cfg) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "avscan_news.json"


def _read_state(cfg) -> dict:
    import json
    try:
        d = json.loads(_state(cfg).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def engine(sock: str = SOCKET) -> dict:
    """{"driver", "name"} of the antivirus root's helper found ({"driver": "none"}); {} when the helper is not there."""
    if not os.path.exists(sock):
        return {}
    try:
        lines, _ = _ask_lines("engine", sock)
    except OSError:
        return {}
    words = (lines[0] if lines else "").split(" ", 2)
    if len(words) < 2 or words[0] != "engine":
        return {}
    return {"driver": words[1], "name": words[2] if len(words) > 2 else ""}


def news(cfg) -> list[dict]:
    """The last news kept, newest last: {at, log, line}."""
    return list(_read_state(cfg).get("news") or [])


def events(cfg, sock: str = SOCKET) -> list[dict]:
    """New lines of the antivirus' logs since the last look; [] when the helper is not there."""
    import json
    import time
    from . import sys_log
    if not os.path.exists(sock):
        return []
    st = _read_state(cfg)
    cur, kept, new = dict(st.get("cursor") or {}), list(st.get("news") or []), []
    for key in LOGS:
        ino, off = (cur.get(key) or [0, -1])
        try:
            answer, rc = _ask_lines(f"events {key} {int(ino)} {int(off)}", sock)
        except OSError:
            continue
        if rc != 0 or not answer or not answer[0].startswith("at "):
            continue
        _, i, size = answer[0].split()[:3]
        cur[key] = [int(i), int(size)]
        if off == -1:                                         # the first look: from now on
            continue
        from . import sys_avscan_report
        for line in answer[1:]:
            hit = sys_avscan_report.is_detection(line)
            item = {"at": int(time.time()), "log": key, "line": line[:400], "detection": hit}
            new.append(item)
            if hit:                                          # a state line («health changed») is news, not an alarm
                sys_log.trace("security", "security.antivirus", {"log": key, "what": line[:300]})
                sys_avscan_report.incident(cfg, sys_avscan_report.SOURCE_LOG + key, f"found by the antivirus ({key})",
                                           line)
    if new or cur != st.get("cursor"):
        tmp = _state(cfg).with_suffix(".tmp")
        tmp.write_text(json.dumps({"cursor": cur, "news": (kept + new)[-KEEP:]}, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, _state(cfg))
    return new


def _ask_lines(request: str, sock: str) -> tuple[list[str], int]:
    """A request whose answer has many lines (the news): (lines without «#rc», code)."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(60)
    try:
        s.connect(sock)
        s.sendall(request.encode() + b"\n")
        s.shutdown(socket.SHUT_WR)
        out = b""
        while chunk := s.recv(65536):
            out += chunk
            if len(out) > 512 * 1024:
                break
    finally:
        s.close()
    lines = out.decode("utf-8", "replace").splitlines()
    rc = -1
    if lines and lines[-1].startswith("#rc "):
        rc = int(lines.pop()[4:].strip() or -1)
    return lines, rc

