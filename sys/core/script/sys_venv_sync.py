# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1064: the one command that brings Aurora's .venv to requirements.lock and leaves it the owner's alone (C876).

A pip run by the owner (umask 002, under the setgid «aurora» folder) leaves every new file group-writable: the health
page then turns red (.venv: N files writable by the group) and aurora-root verify refuses to run. This does the two
steps together, the right way round: the install with umask 022 and hashes required, then group and world write
removed from what is still writable, then the check said.

    .venv/bin/python sys/core/script/sys_venv_sync.py          # install the lock, fix the modes, check
    .venv/bin/python sys/core/script/sys_venv_sync.py --modes  # only fix the modes and check (no pip)

Run as the owner, from anywhere (the folder is found from this file). The services never run it: the .venv is the
owner's code (C556)."""
from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "sys" / "core"))

from aurora import sys_venv_modes  # noqa: E402


def venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def install(root: Path) -> int:
    """pip install --require-hashes -r requirements.lock with the venv's own Python, umask 022 (C876)."""
    os.umask(0o022)
    lock = root / "requirements.lock"
    if not lock.is_file():
        print(f"✗ {lock} not found")
        return 1
    return subprocess.call([str(venv_python(root / ".venv")), "-m", "pip", "install", "--require-hashes", "-r", str(lock)])


def fix_modes(venv: Path) -> int:
    """Group and world write removed from every entry of the .venv (links skipped: their mode means nothing)."""
    if os.name == "nt" or not venv.is_dir():
        return 0
    changed = 0
    for top, dirs, files in os.walk(venv, followlinks=False):
        for p in (top, *(os.path.join(top, n) for n in (*dirs, *files))):
            try:
                st = os.lstat(p)
                if not stat.S_ISLNK(st.st_mode) and st.st_mode & sys_venv_modes.WRITABLE:
                    os.chmod(p, stat.S_IMODE(st.st_mode) & ~sys_venv_modes.WRITABLE)
                    changed += 1
            except OSError:
                continue
    return changed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modes", action="store_true", help="only fix the modes and check (no pip)")
    a = ap.parse_args(argv)
    venv = ROOT / ".venv"
    rc = 0 if a.modes else install(ROOT)
    n = fix_modes(venv)
    left, first = sys_venv_modes.problems(venv)
    print(f"{'✓' if not left else '✗'} .venv: {n} entries made owner-only, {left} still writable by the group or by all"
          + (f" ({', '.join(first[:3])})" if left else ""))
    print("  restart the services when the GPU is free, so they load the new packages" if not a.modes and rc == 0 else "",
          end="\n" if not a.modes and rc == 0 else "")
    return rc or (1 if left else 0)


if __name__ == "__main__":
    sys.exit(main())
