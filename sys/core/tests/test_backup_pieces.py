# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N174: a large file backed up in pieces — a changed page of a database writes one piece, not the file; a snapshot
made before (one blob per file) is restored beside the new ones; a piece swapped for another is refused; prune keeps
the pieces a snapshot lists and drops the others. Sizes made small for the test (the module's are 64 MiB / 4 MiB)."""
import json
import sqlite3
import time

import pytest

from aurora import sys_backup as B
from aurora import sys_backup_pieces as P


@pytest.fixture
def small(cfg, tmp_path_factory, monkeypatch):
    monkeypatch.setattr(P, "MIN_SIZE", 256 * 1024)
    monkeypatch.setattr(P, "PIECE", 64 * 1024)
    monkeypatch.setattr(B, "LIBRARY_EVERY_S", 0)                  # C795: here the library is taken every night
    dest = tmp_path_factory.mktemp("other-disk")
    cfg.values.update(AURORA_BACKUP_DIR=str(dest), AURORA_BACKUP_KEY_FILE=str(tmp_path_factory.mktemp("key") / "k"),
                      AURORA_BACKUP_KEEP_DAILY=7, AURORA_BACKUP_KEEP_WEEKLY=4, AURORA_BACKUP_KEEP_MONTHLY=6)
    db = cfg.path("AURORA_VAULT_DIR") / "knowledge" / "big" / "0001.db"
    db.parent.mkdir(parents=True)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE s (id INTEGER PRIMARY KEY, text TEXT)")
    con.executemany("INSERT INTO s (text) VALUES (?)", [(f"passaggio {i} " + "x" * 400,) for i in range(4000)])
    con.commit()
    con.close()
    B.init_key(cfg)
    yield cfg, dest, db


def _snap(cfg, dest, i=-1):
    return B.read_snapshot(B.snapshots(dest)[i], B._subkeys(B.load_key(cfg))[0])


def _entry(snap, tail):
    return next(e for e in snap["files"] if e[0].endswith(tail))


def test_a_changed_page_writes_one_piece_not_the_file(small, tmp_path_factory):
    cfg, dest, db = small
    first = B.run(cfg)
    ref = _entry(_snap(cfg, dest), "big/0001.db")[4]
    assert isinstance(ref, list) and len(ref) == -(-db.stat().st_size // P.PIECE) and _snap(cfg, dest)["version"] == 2
    time.sleep(1.1)
    con = sqlite3.connect(db)
    con.execute("UPDATE s SET text = 'cambiato' WHERE id = 2000")      # one page, in place
    con.commit()
    con.close()
    second = B.run(cfg)
    assert second["new_blobs"] == 1 and second["bytes_written"] == P.PIECE < first["bytes_written"] / 10
    new = _entry(_snap(cfg, dest), "big/0001.db")[4]
    assert sum(a != b for a, b in zip(ref, new)) == 1
    out = tmp_path_factory.mktemp("restored")
    B.restore(cfg, out)
    back = sqlite3.connect(out / "sys/vault/knowledge/big/0001.db")
    assert back.execute("SELECT text FROM s WHERE id = 2000").fetchone() == ("cambiato",)
    assert back.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    back.close()
    used = {b for e in _snap(cfg, dest)["files"] for b in P.blobs_of(e[4])}
    assert B.verify(cfg) == len(used)


def test_a_snapshot_made_before_pieces_is_restored_and_its_blobs_kept(small, tmp_path_factory, monkeypatch):
    cfg, dest, db = small
    monkeypatch.setattr(P, "MIN_SIZE", 2**40)                     # as before N174: every file one blob
    B.run(cfg)
    old = _snap(cfg, dest)
    whole = _entry(old, "big/0001.db")[4]
    assert isinstance(whole, str)
    s = B.snapshots(dest)[-1]                                     # made yesterday: retention keeps one a day
    snap = B.read_snapshot(s, B._subkeys(B.load_key(cfg))[0])     # (sealed again under that name: C841 binds it)
    snap["created"] = time.strftime("%Y%m%d", time.localtime(time.time() - 86400)) + s.stem[8:]
    (s.parent / f"{snap['created']}.snap").write_bytes(B.seal_snapshot(snap, B._subkeys(B.load_key(cfg))[0]))
    s.rename(tmp_path_factory.mktemp("aside") / s.name)
    monkeypatch.setattr(P, "MIN_SIZE", 256 * 1024)
    time.sleep(1.1)
    B.run(cfg)                                                    # the database again: now in pieces, beside
    assert isinstance(_entry(_snap(cfg, dest), "big/0001.db")[4], list)
    assert B._blob_path(dest, whole).exists()                     # the old snapshot still lists it: kept
    out = tmp_path_factory.mktemp("restored-old")
    B.restore(cfg, out, snapshot=B.snapshots(dest)[0].stem)
    back = sqlite3.connect(out / "sys/vault/knowledge/big/0001.db")   # SQLite's copy: its header counter differs
    assert back.execute("SELECT count(*), max(text) FROM s").fetchone() == sqlite3.connect(db).execute("SELECT count(*), max(text) FROM s").fetchone()
    back.close()


def test_a_piece_swapped_for_another_is_refused_at_restore_and_at_verify(small, tmp_path_factory):
    cfg, dest, db = small
    B.run(cfg)
    ref = _entry(_snap(cfg, dest), "big/0001.db")[4]
    a, b = B._blob_path(dest, ref[0]), B._blob_path(dest, ref[1])
    a.write_bytes(b.read_bytes())                                  # well encrypted, another piece's content
    with pytest.raises(B.BackupError, match="does not match|not what its name says"):   # C841: refused at its frames
        B.restore(cfg, tmp_path_factory.mktemp("restored"))
    with pytest.raises(B.BackupError, match="does not match|not what its name says"):
        B.verify(cfg)


def test_a_piece_s_write_that_fails_once_is_tried_again(tmp_path, monkeypatch):
    calls = []
    real = B.encrypt_stream
    def flaky(src, dst, key, ad=b""):
        calls.append(1)
        if len(calls) == 1:
            raise OSError(14, "Bad address")
        real(src, dst, key, ad)
    monkeypatch.setattr(B, "encrypt_stream", flaky)
    monkeypatch.setattr(B.time, "sleep", lambda s: None)
    bp = tmp_path / "ab" / "piece"
    bp.parent.mkdir()
    B._write_blob(b"a piece of data", bp, b"k" * 32, B.sys_log.get_logger("backup"))
    import io
    out = io.BytesIO()
    B.decrypt_stream(io.BytesIO(bp.read_bytes()), out, b"k" * 32, B.blob_ad(bp.name))
    assert out.getvalue() == b"a piece of data" and len(calls) == 2 and not list(tmp_path.glob("ab/*.part"))


def test_evidentia_keeps_its_large_database_in_pieces_too(tmp_path, monkeypatch):
    import importlib.util
    import os
    from pathlib import Path
    root = Path(__file__).resolve().parents[3]
    spec = importlib.util.spec_from_file_location("evd_backup", root / "sys" / "evidentia" / "script" / "evd_backup.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m.P, "MIN_SIZE", 256 * 1024)
    monkeypatch.setattr(m.P, "PIECE", 64 * 1024)
    data, nas = tmp_path / "data", tmp_path / "nas"
    data.mkdir()
    nas.mkdir()
    con = sqlite3.connect(data / "cases.db")
    con.execute("CREATE TABLE c (id INTEGER PRIMARY KEY, x TEXT)")
    con.executemany("INSERT INTO c (x) VALUES (?)", [("fascicolo " + "y" * 400,) for _ in range(3000)])
    con.commit()
    con.close()
    key = tmp_path / "k"
    key.write_bytes(os.urandom(32))
    env = tmp_path / "evidentia.env"
    env.write_text(f"EVD_DATA_DIR={data}\nEVD_BACKUP_DIR={nas / 'evidentia'}\nEVD_BACKUP_KEY_FILE={key}\n"
                   f"EVD_ARCHIVE_DIR={tmp_path / 'archives'}\n")   # C972: never the machine's real archives' folder
    monkeypatch.setattr(m, "ENV", env)
    monkeypatch.setattr(m, "STATE", tmp_path / "state")
    monkeypatch.setattr(m, "STATUS", tmp_path / "status" / "backup.json")
    first = m.run()
    con = sqlite3.connect(data / "cases.db")
    con.execute("UPDATE c SET x = 'nuovo' WHERE id = 1500")
    con.commit()
    con.close()
    second = m.run()
    assert second["new_blobs"] == 1 and first["new_blobs"] > 10
    out = m.restore(tmp_path / "back")
    assert out["files"] == 1
    assert sqlite3.connect(tmp_path / "back" / "cases.db").execute("SELECT x FROM c WHERE id = 1500").fetchone() == ("nuovo",)
    assert m.verify(None) >= first["new_blobs"]
    assert json.loads((tmp_path / "status" / "backup.json").read_text())["ok"]


def test_c795_the_library_is_taken_once_a_week_the_rest_every_night(small, tmp_path_factory, monkeypatch):
    cfg, dest, db = small
    monkeypatch.setattr(B, "LIBRARY_EVERY_S", 7 * 86400)
    note = cfg.path("AURORA_STATUS_DIR") / "routines" / "note.json"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text('{"a": 1}')
    B.run(cfg)
    week = _entry(_snap(cfg, dest), "big/0001.db")
    note_before = _entry(_snap(cfg, dest), "routines/note.json")[4]
    time.sleep(1.1)
    con = sqlite3.connect(db)
    con.execute("UPDATE s SET text = 'cambiato' WHERE id = 2000")
    con.commit()
    con.close()
    note.write_text('{"a": 2}')
    night = B.run(cfg)
    assert night["new_blobs"] == 1                                 # the note only: the library keeps last week's copy
    assert _entry(_snap(cfg, dest), "big/0001.db")[1:] == week[1:]
    assert _entry(_snap(cfg, dest), "routines/note.json")[4] != note_before
    out = tmp_path_factory.mktemp("restored-week")
    B.restore(cfg, out)
    back = sqlite3.connect(out / "sys/vault/knowledge/big/0001.db")
    assert back.execute("SELECT text FROM s WHERE id = 2000").fetchone() != ("cambiato",)
    assert back.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    back.close()
    cf = B._state_dir(cfg) / "cache.json"                          # a week later: taken again
    cache = json.loads(cf.read_text())
    for v in cache.values():
        v[2] -= 8 * 86400
    cf.write_text(json.dumps(cache))
    later = B.run(cfg)
    assert later["new_blobs"] >= 1
    assert _entry(_snap(cfg, dest), "big/0001.db")[4] != week[4]
