# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C876 (N176 H1): the .venv is the owner's code (C556) — the services' account must never be able to write it.

The owner's umask 002 under a setgid «aurora» folder made every new file of a pip run group-writable (opentelemetry,
which mcp imports, and pip itself: 1207 entries on 4 Dec). C556 removed group write once, at `aurora-root account`, and
nothing looked again. Now `aurora-root verify` (what publish.sh, install.sh and uninstall.sh ask before running the
folder's code as the owner) and the health page check it every time.

problems(venv)  (how many entries are group- or world-writable, the first few of them); links are not counted (their
                mode means nothing), what they point to is counted where it lies inside the .venv.
FIX             the command that puts it right, said where a problem is shown (sys_health, aurora-root verify).
"""
from __future__ import annotations

import os
import stat
from pathlib import Path

FIX = "chmod -R g-w,o-w .venv"
WRITABLE = stat.S_IWGRP | stat.S_IWOTH


def problems(venv: Path, show: int = 5) -> tuple[int, list[str]]:
    venv = Path(venv)
    if not venv.is_dir() or venv.is_symlink():
        return 0, []
    found, first = 0, []

    def mark(p: str) -> None:
        nonlocal found
        found += 1
        if len(first) < show:
            first.append(os.path.relpath(p, venv))

    try:
        if os.lstat(venv).st_mode & WRITABLE:
            mark(str(venv))
    except OSError:
        return 0, []
    for top, dirs, files in os.walk(venv, followlinks=False):
        for name in (*dirs, *files):
            p = os.path.join(top, name)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if not stat.S_ISLNK(st.st_mode) and st.st_mode & WRITABLE:
                mark(p)
    return found, first



def refusal(repo: Path) -> str:
    """aurora-root verify's line: "" when the .venv is the owner's alone, else what and the command (in Italian, as
    the launcher speaks)."""
    n, first = problems(Path(repo) / ".venv")
    return f"✗ .venv: {n} file scrivibili dal gruppo o da tutti ({', '.join(first[:3])}): cd {repo} && {FIX}" if n else ""
