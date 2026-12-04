# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The backup's frame format 2 and the findings of its review (C841–C848, 3 Dec 2026): what a file is bound to its
frames, the frame length checked first, one key per file, a restore that never leaves part of a file under its name,
host and root in a snapshot, an installation's own layer exported with an HMAC, bulk folders and unreadable files."""
from __future__ import annotations

import json
import os
import struct
import time
import tracemalloc
from types import SimpleNamespace

import pytest

from aurora import sys_backup as B  # first: sys_backup_crypto is read back by it
from aurora import sys_backup_crypto as bc
from aurora import sys_backup_layer as BL
from aurora import sys_backup_util as U

KEY = os.urandom(32)


@pytest.fixture(autouse=True)
def _no_layer(monkeypatch):
    monkeypatch.setattr(bc, "_layer", lambda: None)
    bc._FIRST.clear()


def _enc(data, ad=b"", key=KEY):
    return bc._encrypt_bytes(data, key, ad)


def _v1(data, ad=b"", key=KEY, monkeypatch=None):
    monkeypatch.setattr(bc, "WRITE_FORMAT", 1)
    try:
        return bc._encrypt_bytes(data, key, ad)
    finally:
        monkeypatch.setattr(bc, "WRITE_FORMAT", 2)


def test_p0_new_files_are_format_2_and_format_1_still_reads(monkeypatch):
    new = _enc(b"after", bc.blob_ad("ab"))
    assert new.startswith(bc.MAGIC2) and bc._decrypt_bytes(new, KEY, bc.blob_ad("ab")) == b"after"
    old = _v1(b"before" * 1000, monkeypatch=monkeypatch)
    assert old.startswith(B.MAGIC)
    assert bc._decrypt_bytes_fmt(old, KEY, bc.blob_ad("anything")) == (b"before" * 1000, 1)


def _snap(folder, stamp, files=(), fmt=2, monkeypatch=None, created=None):
    s = {"version": 2, "created": created or stamp, "files": list(files)}
    folder.mkdir(parents=True, exist_ok=True)
    if fmt == 2:
        data = B.seal_snapshot(s, KEY)
    else:
        data = _v1(json.dumps(s).encode(), monkeypatch=monkeypatch)
    (folder / f"{stamp}.snap").write_bytes(data)
    return folder / f"{stamp}.snap"


def test_p1_a_renamed_snapshot_is_refused(tmp_path):
    p = _snap(tmp_path / "snapshots", "20261101-230000")
    assert B.read_snapshot(p, KEY)["created"] == "20261101-230000"
    newer = p.with_name("20261203-230000.snap")
    p.rename(newer)
    with pytest.raises(B.BackupError):
        B.read_snapshot(newer, KEY)


def test_p2_a_blob_holding_json_is_not_a_snapshot(tmp_path):
    body = json.dumps({"version": 2, "created": "20261203-230000", "files": [["x", 1, 0, 0o755, "ab"]]}).encode()
    d = tmp_path / "snapshots"
    d.mkdir()
    (d / "20261203-230000.snap").write_bytes(_enc(body, bc.blob_ad("ab" * 32)))
    with pytest.raises(B.BackupError):
        B.read_snapshot(d / "20261203-230000.snap", KEY)


def test_p3_format_1_snapshots_read_by_their_inner_name_and_only_before_format_2(tmp_path, monkeypatch):
    d = tmp_path / "snapshots"
    old = _snap(d, "20261101-230000", fmt=1, monkeypatch=monkeypatch)
    assert B.read_snapshot(old, KEY)["files"] == []                  # an old snapshot still opens
    renamed = _snap(d, "20261102-230000", fmt=1, monkeypatch=monkeypatch, created="20261001-230000")
    with pytest.raises(B.BackupError, match="another name"):
        B.read_snapshot(renamed, KEY)
    renamed.rename(tmp_path / "aside.snap")
    _snap(d, "20261203-230000")                                      # format 2 begins
    late = _snap(d, "20261204-230000", fmt=1, monkeypatch=monkeypatch)
    with pytest.raises(B.BackupError, match="old format"):
        B.read_snapshot(late, KEY)
    assert B.read_snapshot(old, KEY)["created"] == "20261101-230000"  # the older one still reads


def test_p4_a_huge_frame_length_is_refused_before_it_is_read():
    blob = bytearray(_enc(b"x" * 10))
    at = len(bc.MAGIC2) + bc.FID
    blob[at:at + 4] = struct.pack(">I", 0xFFFFFFFF)
    tracemalloc.start()
    t = time.monotonic()
    with pytest.raises(B.BackupError, match="more than the format allows"):
        bc._decrypt_bytes(bytes(blob), KEY)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert time.monotonic() - t < 0.5 and peak < 2**20


def test_p4_a_panic_of_the_aead_library_is_a_refusal(monkeypatch):
    class Panic(BaseException):
        pass

    class Boom:
        def __init__(self, k):
            pass

        def decrypt(self, *a):
            raise Panic("rust panicked")
    blob = _enc(b"data")
    import cryptography.hazmat.primitives.ciphers.aead as aead
    monkeypatch.setattr(aead, "AESGCM", Boom)
    with pytest.raises(B.BackupError):
        bc._decrypt_bytes(blob, KEY)


def test_p5_every_file_has_its_own_key_and_its_id_is_bound(monkeypatch):
    real = os.urandom
    monkeypatch.setattr(bc.os, "urandom", lambda n: b"\x07" * 8 + real(n - 8) if n == bc.FID else real(n))
    a, b = _enc(b"same" * 100), _enc(b"same" * 100)
    head = len(bc.MAGIC2) + bc.FID
    assert a[:13] == b[:13] and a[head:] != b[head:]                 # same old-style prefix, other ciphertexts
    monkeypatch.setattr(bc.os, "urandom", real)
    bad = bytearray(a)
    bad[len(bc.MAGIC2) + 20] ^= 1
    with pytest.raises(B.BackupError):
        bc._decrypt_bytes(bytes(bad), KEY)


def test_p6_a_failed_restore_leaves_nothing_under_the_file_s_name(tmp_path):
    top = os.open(tmp_path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        def bad(dst):
            dst.write(b"plain" * 1000)
            raise B.BackupError("frame 2 changed")
        with pytest.raises(B.BackupError):
            U._restore_one(top, "a/secret.txt", bad, 0o644, 1_000_000)
        assert not (tmp_path / "a" / "secret.txt").exists()
        aside = tmp_path / "a" / f"secret.txt{U.FAILED}"
        assert aside.is_file() and aside.stat().st_mode & 0o777 == 0o600
        assert not [p for p in (tmp_path / "a").iterdir() if p.name.endswith(U.PENDING)]
        U._restore_one(top, "a/ok.txt", lambda dst: dst.write(b"fine"), 0o4755, 1_000_000)
        ok = tmp_path / "a" / "ok.txt"
        assert ok.read_bytes() == b"fine" and ok.stat().st_mode & 0o7777 == 0o755 and ok.stat().st_mtime == 1_000_000
        assert sorted(p.name for p in (tmp_path / "a").iterdir()) == ["ok.txt", f"secret.txt{U.FAILED}"]
    finally:
        os.close(top)


@pytest.fixture
def small(cfg, tmp_path_factory, monkeypatch):
    monkeypatch.setattr(B, "LIBRARY_EVERY_S", 0)
    dest = tmp_path_factory.mktemp("other-disk")
    cfg.values.update(AURORA_BACKUP_DIR=str(dest), AURORA_BACKUP_KEY_FILE=str(tmp_path_factory.mktemp("key") / "k"),
                      AURORA_BACKUP_KEEP_DAILY=7, AURORA_BACKUP_KEEP_WEEKLY=4, AURORA_BACKUP_KEEP_MONTHLY=6)
    docs = cfg.path("AURORA_DOCUMENTS_DIR")
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "note.txt").write_text("kept")
    B.init_key(cfg)
    return cfg, dest


def test_p6_a_restore_with_a_changed_blob_leaves_no_partial_file(small, tmp_path_factory):
    cfg, dest = small
    B.run(cfg)
    snap = B.read_snapshot(B.snapshots(dest)[-1], B._subkeys(B.load_key(cfg))[0])
    bid = next(e[4] for e in snap["files"] if e[0].endswith("note.txt"))
    bp = B._blob_path(dest, bid)
    bad = bytearray(bp.read_bytes())
    bad[-1] ^= 1
    bp.write_bytes(bytes(bad))
    out = tmp_path_factory.mktemp("restored")
    with pytest.raises(B.BackupError):
        B.restore(cfg, out, prefix="usr/documents/note.txt")
    left = [p for p in out.rglob("*") if p.is_file()]
    assert [p.name for p in left] == [f"note.txt{U.FAILED}"]


def test_p7_a_new_snapshot_says_its_host_and_root(small):
    cfg, dest = small
    B.run(cfg)
    s = B.read_snapshot(B.snapshots(dest)[-1], B._subkeys(B.load_key(cfg))[0])
    assert s["host"] and s["root"] == str(cfg.root)


class _Toy:
    MAGIC, NONCE, FORMAT, RESTORE = b"AURBT", 4, 2, "toy note"
    key = staticmethod(lambda s: s[::-1])
    xor = staticmethod(lambda k, n, i, d: bytes(b ^ (k[0] ^ n[0] ^ i) & 0xFF for b in d))
    files = {"__init__.py": b"x = 1\n", "sub/mod.py": b"y = 2\n"}

    @classmethod
    def export_files(cls):
        return dict(cls.files)


def test_p8_the_exported_layer_is_checked_with_the_backup_key(tmp_path):
    enc = os.urandom(32)
    assert BL.export(tmp_path, enc, _Toy)
    top = tmp_path / BL.FOLDER
    assert BL.check(top, enc) == _Toy.files
    with pytest.raises(B.BackupError, match="not this backup's"):
        BL.check(top, os.urandom(32))                                # another key
    f = top / BL.FILES / "sub" / "mod.py"
    f.write_bytes(b"import os; os.system('evil')\n")
    with pytest.raises(B.BackupError, match="changed"):
        BL.check(top, enc)
    BL.export(tmp_path, enc, _Toy)                                   # the next night writes it back
    (top / BL.FILES / "evil.py").write_text("print('x')")
    with pytest.raises(B.BackupError, match="extra"):
        BL.check(top, enc)
    (top / BL.FILES / "evil.py").rename(tmp_path / "aside.py")
    (top / BL.FILES / "__init__.py").rename(tmp_path / "aside2.py")
    with pytest.raises(B.BackupError, match="missing"):
        BL.check(top, enc)
    BL.export(tmp_path, enc, _Toy)
    into = tmp_path / "new" / "local"
    assert BL.install(top, enc, into) == 2 and (into / "sub" / "mod.py").read_bytes() == b"y = 2\n"
    with pytest.raises(B.BackupError, match="not empty"):
        BL.install(top, enc, into)


def test_p8_a_layer_wraps_format_2_frames_and_a_layer_of_format_1_only_reads(monkeypatch):
    monkeypatch.setattr(bc, "_layer", lambda: _Toy)
    blob = _enc(b"z" * 100, bc.blob_ad("cd"))
    assert blob.startswith(_Toy.MAGIC) and bc._decrypt_bytes(blob, KEY, bc.blob_ad("cd")) == b"z" * 100
    old = SimpleNamespace(MAGIC=b"AURBT", NONCE=4, key=_Toy.key, xor=_Toy.xor)      # no FORMAT: format 1, read only
    monkeypatch.setattr(bc, "_layer", lambda: old)
    assert _enc(b"q").startswith(bc.MAGIC2)


def test_p10_bulk_folders_of_projects_are_skipped_and_counted(small):
    cfg, _ = small
    proj = cfg.root / "usr" / "someone" / "projects" / "sky"
    (proj / ".venv" / "lib").mkdir(parents=True)
    (proj / ".venv" / "lib" / "big.so").write_bytes(b"v" * 5000)
    (proj / "catalogue").mkdir()
    (proj / "catalogue" / B.NOBACKUP).write_text("")
    (proj / "catalogue" / "stars.fits").write_bytes(b"s" * 7000)
    (proj / "notes.md").write_text("kept")
    (cfg.root / "usr" / "someone" / ".venv").mkdir()                # a .venv outside a projects folder is kept
    (cfg.root / "usr" / "someone" / ".venv" / "keep.txt").write_text("k")
    skipped = {}
    rels = {r for r, _ in B.files(cfg, skipped)}
    assert "usr/someone/projects/sky/notes.md" in rels and "usr/someone/.venv/keep.txt" in rels
    assert not any(".venv/lib" in r or "catalogue" in r for r in rels)
    assert skipped["bytes"] >= 12000 and len(skipped["folders"]) == 2
    out = B.run(cfg)
    assert out["skipped_bytes"] >= 12000 and len(out["skipped_folders"]) == 2


def test_p11_an_unreadable_file_is_left_out_and_said_not_fatal(small):
    cfg, _ = small
    if os.geteuid() == 0:
        pytest.skip("root reads everything")
    p = cfg.path("AURORA_DOCUMENTS_DIR") / "locked.sec"
    p.write_text("secret")
    p.chmod(0)
    try:
        out = B.run(cfg)
    finally:
        p.chmod(0o600)
    assert out["unreadable"] == ["usr/documents/locked.sec"] and out["files"] >= 1
