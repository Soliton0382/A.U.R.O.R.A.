# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""An installation's own layer inside the backup's frames (sys_backup_crypto._layer) keeps its code beside the
snapshots, so that a new installation made from the published code can read them back. C846 (3 Dec 2026): that code
lay on the backup folder with nothing to say it was the one written there, and the emergency restore told to run it —
whoever could write the share could have their code run, with the recovery code in hand. Now it is exported with a
manifest whose HMAC comes from the backup's key; `svc_backup.py layer --from <folder> --code` (this module, from the
published code) checks every file against it and only then copies the checked bytes into sys/core/aurora/local.

    <backup>/local-layer/aurora_local/…   the layer's files (no key)
    <backup>/local-layer/RESTORE.txt      the layer's own restore note
    <backup>/local-layer/MANIFEST.json    {"files": {rel: sha256}, "note": sha256, "mac": HMAC-SHA256 of both}

The layer gives export_files() → {rel: bytes} and RESTORE (its note); a layer without them is not exported.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path

from .sys_backup import BackupError

FOLDER = "local-layer"
FILES = "aurora_local"


def mac_key(enc: bytes) -> bytes:
    return hmac.new(enc, b"aurora-backup-layer-export v1", hashlib.sha256).digest()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _mac(enc: bytes, files: dict[str, str], note: str) -> str:
    body = json.dumps({"files": files, "note": note}, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(mac_key(enc), body, hashlib.sha256).hexdigest()


def export(dest: Path, enc: bytes, layer=None) -> bool:
    """The layer's code beside the snapshots, with its manifest (written again only what changed; a file of an older
    export that the layer no longer has is removed: the check refuses any file the manifest does not name)."""
    if layer is None:
        from .sys_backup_crypto import _layer
        layer = _layer()
    if layer is None or not hasattr(layer, "export_files"):
        return False
    files = {str(k): bytes(v) for k, v in layer.export_files().items()}
    note = str(getattr(layer, "RESTORE", "")).encode()
    top = Path(dest) / FOLDER
    out = top / FILES
    for rel, data in files.items():
        if rel.startswith("/") or ".." in rel.split("/"):
            raise BackupError(f"the layer exports an unsafe path: {rel}")
        _put(out / rel, data)
    if out.is_dir():
        for p in sorted(out.rglob("*"), reverse=True):
            rel = p.relative_to(out).as_posix()
            if (p.is_file() or p.is_symlink()) and rel not in files:
                p.unlink()
            elif p.is_dir() and not p.is_symlink() and not any(p.iterdir()):
                p.rmdir()
    _put(top / "RESTORE.txt", note)
    hashes = {rel: _sha(b) for rel, b in sorted(files.items())}
    manifest = {"files": hashes, "note": _sha(note), "mac": _mac(enc, hashes, _sha(note))}
    _put(top / "MANIFEST.json", json.dumps(manifest, indent=1, sort_keys=True).encode())
    return True


def _put(p: Path, data: bytes) -> None:
    if p.is_file() and not p.is_symlink() and p.read_bytes() == data:
        return
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, p)


def check(folder: Path, enc: bytes) -> dict[str, bytes]:
    """The exported files, each read once and checked against the manifest and its HMAC; BackupError on any
    difference (a changed, missing or extra file, a link, a wrong key). The bytes returned are the ones checked."""
    folder = Path(folder)
    try:
        m = json.loads((folder / "MANIFEST.json").read_bytes())
        hashes, note_h, mac = dict(m["files"]), str(m["note"]), str(m["mac"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise BackupError(f"{folder}: no readable manifest: the layer's code is not used ({e})") from None
    if not hmac.compare_digest(_mac(enc, hashes, note_h), mac):
        raise BackupError(f"{folder}: the manifest is not this backup's (wrong key, or changed): not used")
    out, top = {}, folder / FILES
    found = set()
    for p in top.rglob("*") if top.is_dir() else []:
        rel = p.relative_to(top).as_posix()
        if p.is_symlink():
            raise BackupError(f"{rel}: a link in the layer's folder: not used")
        if p.is_file():
            found.add(rel)
    if found != set(hashes):
        extra, missing = sorted(found - set(hashes)), sorted(set(hashes) - found)
        raise BackupError(f"{folder}: files not as exported (extra: {extra[:5]}, missing: {missing[:5]}): not used")
    for rel in sorted(hashes):
        data = (top / rel).read_bytes()
        if not hmac.compare_digest(_sha(data), hashes[rel]):
            raise BackupError(f"{rel}: changed since it was exported: not used")
        out[rel] = data
    note = folder / "RESTORE.txt"
    if not note.is_file() or _sha(note.read_bytes()) != note_h:
        raise BackupError(f"{folder}: RESTORE.txt changed since it was exported: not used")
    return out


def install(folder: Path, enc: bytes, into: Path) -> int:
    """The checked files into `into` (sys/core/aurora/local of a new installation), which must be missing or empty."""
    files = check(folder, enc)
    into = Path(into)
    if into.is_symlink() or into.exists() and any(into.iterdir()):
        raise BackupError(f"{into} is not empty (or is a link): nothing copied")
    for rel, data in files.items():
        dst = into / rel
        dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    return len(files)
