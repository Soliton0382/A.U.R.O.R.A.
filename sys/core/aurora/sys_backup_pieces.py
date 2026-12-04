# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A large file backed up in pieces (N174; owner, 29 Nov: «posso capire un backup completo la prima volta, ma poi
conviene fare dei delta come si fa con aurora»). Before: a file was one blob, so a 10 GB database that changed a few
pages was written whole every night (M361: Evidentia 10.5 GB a night).

A file of at least MIN_SIZE is cut into fixed PIECE-long pieces, each one a blob named by the HMAC of its content (the
same key and folder as whole files): SQLite rewrites its pages in place, and its backup API copies them page by page,
so a day's change touches a few pieces and only those are written (a VACUUM moves every page: then all of them).
A snapshot's entry keeps, where a whole file keeps its blob's id, the list of its pieces' ids. Snapshots made before
(a string there) are read as before: both kinds sit side by side, and a blob nobody lists is pruned as ever.

ref        a str (one blob) or a list of str (the pieces, in order)
store()    the file's ref, its blobs written when missing: (ref, new blobs, bytes written), the file read once
present()  every blob of a ref is there
blobs_of() the blob ids a ref uses (prune, verify)
restore()  the file written back from its ref, each blob checked against its id as it is read
"""
from __future__ import annotations

import hashlib
import hmac
from pathlib import Path

PIECE = 4 * 2**20                  # SQLite pages are 4 KiB: a piece holds 1024 of them
MIN_SIZE = 64 * 2**20              # under this a file stays one blob: rewriting it whole costs at most 64 MiB


def blobs_of(ref) -> list[str]:
    return list(ref) if isinstance(ref, list) else [ref]


def present(dest: Path, ref) -> bool:
    from .sys_backup import _blob_path
    return all(_blob_path(dest, b).exists() for b in blobs_of(ref))


def _hmac(idkey: bytes, data: bytes) -> str:
    return hmac.new(idkey, data, hashlib.sha256).hexdigest()


def store(source: Path, dest: Path, idkey: bytes, enc: bytes, log, min_size: int | None = None,
          piece: int | None = None) -> tuple[str | list[str], int, int]:
    """The file kept: one blob under `min_size`, its pieces from it on. Only what is missing is written."""
    from .sys_backup import _blob_id, _blob_path, _write_blob
    min_size, piece = min_size or MIN_SIZE, piece or PIECE
    if source.stat().st_size < min_size:
        bid = _blob_id(source, idkey)
        bp = _blob_path(dest, bid)
        if bp.exists():
            return bid, 0, 0
        bp.parent.mkdir(parents=True, exist_ok=True)
        _write_blob(source, bp, enc, log)
        return bid, 1, source.stat().st_size
    ids, new, written = [], 0, 0
    with open(source, "rb") as f:
        for data in iter(lambda: f.read(piece), b""):
            bid = _hmac(idkey, data)
            ids.append(bid)
            bp = _blob_path(dest, bid)
            if not bp.exists():
                bp.parent.mkdir(parents=True, exist_ok=True)
                _write_blob(data, bp, enc, log)
                new, written = new + 1, written + len(data)
    return ids, new, written


def restore(dest: Path, ref, out, enc: bytes, idkey: bytes, what: str = "") -> None:
    """The content of `ref` written into the open file `out`; BackupError when a blob is not what its id says."""
    from .sys_backup import BackupError, _blob_path, blob_ad, decrypt_stream
    for bid in blobs_of(ref):
        h = hmac.new(idkey, digestmod=hashlib.sha256)

        class _Tee:
            def write(self, b):
                h.update(b)
                out.write(b)
        with open(_blob_path(dest, bid), "rb") as src:
            decrypt_stream(src, _Tee(), enc, blob_ad(bid))      # C841: a blob opens only under its own name
        if h.hexdigest() != bid:
            raise BackupError(f"{what or bid[:12]}: restored content does not match")
