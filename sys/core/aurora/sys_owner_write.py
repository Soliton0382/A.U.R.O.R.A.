# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1137 (security audit 27 Dec): a file the OWNER's scripts write inside the installation (i18n_align's languages,
doc_callmap's CALL_MAP.md), never through a link.

The folders there are the owner's but the services' account writes them too (group aurora, setgid, no sticky bit), so
it could put a link where the owner's script writes — a fixed «it_IT.tmp», or CALL_MAP.md itself — and the owner's
process would write through it, into ~/.bashrc for one. Here every folder from the installation's root down is opened
with O_NOFOLLOW, the text goes into a new file of a random name (O_CREAT|O_EXCL|O_NOFOLLOW) and is renamed over the
target inside that folder: a link at the target is replaced, never followed."""
from __future__ import annotations

import os
import secrets
import stat
from pathlib import Path

# the installation's root (sys/core/aurora/ → three up); INSTALL_ROOT when the code runs from the publication's
# verified copy (C1116) and writes into the real folder
ROOT = Path(os.environ.get("INSTALL_ROOT") or Path(__file__).resolve().parents[3])
NOFOLLOW_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def _folder(path: Path, root: Path) -> int:
    """The folder of `path` as a descriptor, every step under `root` opened without following a link."""
    rel = path.parent.relative_to(root)                # lexical: nothing on the way is resolved (followed)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        for name in rel.parts:
            nxt = os.open(name, NOFOLLOW_DIR, dir_fd=fd)
            os.close(fd)
            fd = nxt
    except BaseException:
        os.close(fd)
        raise
    return fd


def write_text(path: Path, text: str, root: Path | None = None, mode: int = 0o664) -> None:
    """Write `text` to `path` (under `root`, the installation's by default) without following any link; the target's
    mode kept when it is a plain file already."""
    root = (root or ROOT).resolve()
    path = Path(os.path.normpath(path if Path(path).is_absolute() else root / path))
    try:
        d = _folder(path, root)                        # ValueError outside root; OSError (ELOOP) at a link
    except ValueError:
        raise ValueError(f"{path}: outside {root}") from None
    tmp = f".{path.name}.{secrets.token_hex(6)}.tmp"
    try:
        try:
            st = os.stat(path.name, dir_fd=d, follow_symlinks=False)
            if stat.S_ISREG(st.st_mode):
                mode = stat.S_IMODE(st.st_mode)
        except FileNotFoundError:
            pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=d)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                out.write(text)
                os.fchmod(out.fileno(), mode)
        except BaseException:
            os.unlink(tmp, dir_fd=d)
            raise
        os.replace(tmp, path.name, src_dir_fd=d, dst_dir_fd=d)
    finally:
        os.close(d)
