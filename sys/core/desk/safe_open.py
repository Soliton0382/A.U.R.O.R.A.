# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 (audit 1 Dec, M375): how the runner opens the file a procedure writes — never by its path string.

From the allowed folder's own descriptor, one piece at a time, each with O_NOFOLLOW: a link anywhere below it, or the
allowed folder itself a link, makes the open fail (its parents are the owner's own, checked by the verifier); O_EXCL when the procedure says the file must not exist (a file made in
between is refused, not overwritten); what is opened must be a regular file with one link only (no hard link to a file
elsewhere). The verifier's check of the path string (desk/verifier.check_path) stays: this is what holds at the moment
of writing."""
from __future__ import annotations

import os
import stat
from pathlib import Path


class Unsafe(Exception):
    pass


def open_for_writing(allowed: Path, path: Path, must_not_exist: bool) -> int:
    """A descriptor open for writing at `path`, which must lie under `allowed`; the caller closes it."""
    allowed, path = Path(allowed), Path(path)
    try:
        rel = path.relative_to(allowed)
    except ValueError:
        raise Unsafe(f"{path}: outside {allowed}") from None
    parts = rel.parts
    if not parts or any(p in ("", ".", "..") for p in parts):
        raise Unsafe(f"{path}: not a plain path under {allowed}")
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    directory = getattr(os, "O_DIRECTORY", 0)
    try:
        dfd = os.open(allowed, os.O_RDONLY | directory | nofollow | os.O_CLOEXEC)
    except OSError as e:
        raise Unsafe(f"{allowed}: {e.strerror}") from None
    try:
        for part in parts[:-1]:
            try:
                nd = os.open(part, os.O_RDONLY | directory | nofollow | os.O_CLOEXEC, dir_fd=dfd)
            except OSError as e:
                raise Unsafe(f"{part}: {e.strerror} (a link, or not a folder)") from None
            os.close(dfd)
            dfd = nd
        # O_NONBLOCK: a FIFO put there would hold the open forever (review of 1 Dec); cleared once it is a plain file
        flags = (os.O_WRONLY | os.O_CREAT | nofollow | os.O_CLOEXEC | getattr(os, "O_NONBLOCK", 0)
                 | (os.O_EXCL if must_not_exist else 0))
        try:
            fd = os.open(parts[-1], flags, 0o600, dir_fd=dfd)
        except FileExistsError:
            raise Unsafe(f"{path}: exists already") from None
        except OSError as e:
            raise Unsafe(f"{path}: {e.strerror}") from None
    finally:
        os.close(dfd)
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        os.close(fd)
        raise Unsafe(f"{path}: not a plain file with one link")
    if hasattr(os, "set_blocking"):
        os.set_blocking(fd, True)
    os.ftruncate(fd, 0)                                  # written whole: no tail of the old content left
    return fd
