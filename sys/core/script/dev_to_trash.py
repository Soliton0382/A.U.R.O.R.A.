#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Move folders into the user's desktop trash (FreeDesktop Trash spec: ~/.local/share/Trash/files + info/*.trashinfo),
so they show in the file manager's Trash with their original path and can be restored or emptied there.
Nothing is deleted. Same filesystem only (a rename); a folder on another filesystem is refused, said.

    python3 sys/core/script/dev_to_trash.py <folder> [<folder> …]
"""
from __future__ import annotations

import os
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import quote


def trash(folder: Path, root: Path) -> str:
    folder = folder.resolve()
    if not folder.exists():
        return f"– {folder}: not there"
    files, info = root / "files", root / "info"
    for d in (files, info):
        d.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.stat(folder).st_dev != os.stat(files).st_dev:
        return f"✗ {folder}: another filesystem, not moved"
    name, n = folder.name, 1
    while (files / name).exists() or (info / f"{name}.trashinfo").exists():
        n += 1
        name = f"{folder.name}.{n}"
    note = info / f"{name}.trashinfo"
    fd = os.open(note, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)   # the spec: the info file first, atomically
    with os.fdopen(fd, "w", encoding="utf-8") as h:
        h.write(f"[Trash Info]\nPath={quote(str(folder))}\nDeletionDate={datetime.now():%Y-%m-%dT%H:%M:%S}\n")
    try:
        os.rename(folder, files / name)
    except OSError as e:
        note.replace(info / f".{name}.failed")          # never an orphan info file (no rm: set aside)
        return f"✗ {folder}: {e.strerror}"
    return f"🗑️ {folder} → Trash/files/{name}"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "Trash"
    for arg in sys.argv[1:]:
        print(trash(Path(arg), root))
