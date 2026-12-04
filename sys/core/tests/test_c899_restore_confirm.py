# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C899 (N176 M4, the owner's default of 4 Dec): a restore asked from the page writes past the services' own reach
(sys/app/keys, the signed MANIFEST, .env, anything the account's modes do not let it write) only when the owner's
paired phone signed that very request; the owner's terminal restore is never limited. A temporary tree, a test key
made here, no unit stopped (systemctl is a stand-in)."""
import base64
import importlib.util
import json
import os
import secrets
import subprocess
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _R():
    spec = importlib.util.spec_from_file_location("sys_restore", ROOT / "script" / "sys_restore.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _restore(cfg, monkeypatch, full_kw: dict) -> dict:
    """apply_parts on a temporary tree: today's two files, the snapshot's two (a note of a user, an app key)."""
    R = _R()
    root = cfg.root.resolve()
    today = {"usr/anna/notes/a.md": b"today", "sys/app/keys/release.jks": b"today's key"}
    for rel, b in today.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b)
    status = cfg.path("AURORA_STATUS_DIR")
    status.mkdir(parents=True, exist_ok=True)
    stage, aside = status / "backup" / "restore-x", status / "backup" / "before-restore-x"

    def fake_restore(c, st, snap, parts=(), users=()):
        for rel in today:
            (st / rel).parent.mkdir(parents=True, exist_ok=True)
            (st / rel).write_bytes(b"backup")
        return {"files": 2, "bytes": 12}
    monkeypatch.setattr(R.sys_backup, "restore", fake_restore)
    monkeypatch.setattr(R.sys_backup, "files", lambda c: [(rel, root / rel) for rel in today])
    monkeypatch.setattr(R.sys_backup_parts, "part_of", lambda c, rel: "files")
    monkeypatch.setattr(R, "covered", lambda c, r, rel: True)
    monkeypatch.setattr(R.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 0, "inactive", ""))
    p = {"stage": str(stage), "aside": str(aside), "snapshot": "20261204-000000",
         "compat": {"verdict": "same", "why": ""}, "formats": {}}
    R.apply_parts(cfg, p, ("files",), **full_kw)
    return {rel: (root / rel).read_bytes() for rel in today}


def test_a_plain_page_request_keeps_what_is_past_the_account(cfg, monkeypatch):
    got = _restore(cfg, monkeypatch, {"full": False})
    assert got == {"usr/anna/notes/a.md": b"backup", "sys/app/keys/release.jks": b"today's key"}


def test_the_terminal_restores_everything(cfg, monkeypatch):
    got = _restore(cfg, monkeypatch, {})
    assert got == {"usr/anna/notes/a.md": b"backup", "sys/app/keys/release.jks": b"backup"}


def _keys():
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    k = ec.generate_private_key(ec.SECP256R1())
    pem = k.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    return (lambda data: base64.b64encode(k.sign(data, ec.ECDSA(hashes.SHA256()))).decode()), pem


def _signed(sign, **over):
    r = {"kind": "aurora", "snapshot": "20261204-000000", "parts": ["files"], "users": [],
         "nonce": secrets.token_hex(16), "signed_at": time.time()}
    from aurora import sys_restore_gate as G
    return {**r, "phone_sig": sign(G.message(r)), **over}


def test_the_phone_s_signature_is_checked_once(tmp_path):
    from aurora import sys_restore_gate as G
    sign, pem = _keys()
    key = tmp_path / "app_key.pem"
    key.write_bytes(pem)
    r = _signed(sign)
    assert G.confirmed(r, key, tmp_path / "seen.json")
    assert not G.confirmed(r, key, tmp_path / "seen.json")                     # never twice
    other, _ = _keys()
    assert not G.confirmed(_signed(other), key, tmp_path / "seen.json")         # another key
    assert not G.confirmed({**_signed(sign), "snapshot": "latest"}, key, tmp_path / "seen.json")   # another request
    assert not G.confirmed(_signed(sign, signed_at=time.time() - 3600), key, tmp_path / "seen.json")   # too old


def test_the_fixed_list_and_the_modes(cfg):
    from aurora import sys_restore_gate as G
    root = cfg.root.resolve()
    who = (os.getuid(), set(os.getgroups()) | {os.getgid()})
    for rel in (".env", "sys/core/ethics/MANIFEST.json", "sys/app/keys/x.jks"):
        assert G.beyond(root, rel, who), rel
    (root / "usr" / "anna").mkdir(parents=True)
    assert not G.beyond(root, "usr/anna/new/note.md", who)
    locked = root / "owner_only"
    locked.mkdir()
    os.chmod(locked, 0o555)
    try:
        assert G.beyond(root, "owner_only/x", who)
    finally:
        os.chmod(locked, 0o755)


def test_read_request_moved_unchanged(cfg):
    R = _R()
    folder = cfg.path("AURORA_STATUS_DIR") / "backup"
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "restore-request.json"
    f.write_text(json.dumps({"kind": "aurora", "snapshot": "20261127-230000", "parts": ["memory"], "users": ["ann"],
                             "at": time.time(), "by": "boss"}))
    os.chmod(f, 0o600)
    assert R.read_request(cfg) == {"kind": "aurora", "snapshot": "20261127-230000", "parts": ("memory",),
                                   "users": ("ann",), "by": "boss"}
    with pytest.raises(OSError):
        R.read_request(cfg)
