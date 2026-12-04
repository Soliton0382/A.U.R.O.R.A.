# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C782's native helpers of root's copy, compiled there (moved out of sys_root.py as it was, C849: that file never grows)."""
from __future__ import annotations

import subprocess
from pathlib import Path


def native(c: Path, run=subprocess.run) -> bool:
    """C782 (29 Nov): a C helper beside its Python (lib<name>.so, loaded by ctypes when there, the Python otherwise)
    compiled from the signed source inside root's copy. The copy held only .py, so a module with a native helper ran
    in pure Python from root's units — about 200 times slower (M361). No compiler or a failed build: the Python stays,
    said aloud, the copy is made all the same."""
    so = c.with_name(f"lib{c.stem}.so")
    try:
        r = run(["cc", "-O3", "-fPIC", "-shared", "-std=c99", "-o", str(so), str(c)], capture_output=True, text=True,
                timeout=120)
        ok = r.returncode == 0 and so.is_file()
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    if not ok:
        print(f"  ({c.name}: non compilato, resta la versione Python)")
    return ok
