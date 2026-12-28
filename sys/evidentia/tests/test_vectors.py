# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧭 The search by meaning: the vectors of the new passages made and found, the index cut and put in order again, the
API's state, refusals and hits. A made-up encoder (a word's hash, no weights): what is tested is the plumbing."""
import hashlib
import importlib
import sqlite3

import numpy as np
import pytest
from starlette.testclient import TestClient

from evidentia import inventory, store, vectors


class Words:
    """A text as the sum of its words' fixed random directions: the same words, the same vector."""
    calls = 0

    def _one(self, t):
        v = np.zeros(vectors.FULL, dtype=np.float32)
        for w in t.lower().split():
            seed = int(hashlib.sha256(w.strip(".,;:").encode()).hexdigest()[:8], 16)
            v += np.random.default_rng(seed).normal(size=vectors.FULL).astype(np.float32)
        return v / max(float(np.linalg.norm(v)), 1e-12)

    def encode_document(self, texts, **_):
        Words.calls += 1
        return np.stack([self._one(t) for t in texts])

    encode_query = encode_document


def corpus(tmp_path, texts):
    data = tmp_path / "data"
    store.create(data)
    con = store.connect(data, "corpus.db")
    for i, t in enumerate(texts, 1):
        con.execute("INSERT INTO passages (id, doc, page, start, end, text) VALUES (?, ?, 1, 0, ?, ?)",
                    (i, f"ABCD:ABCD{i:08d}", len(t), t))
    con.commit()
    return data, con


TEXTS = ["the wire transfer reached the island bank", "a flight log with the passenger names",
         "the clerk filed the deposition", "the pallets were loaded at the hangar"]


def test_the_new_passages_get_their_vectors_and_only_those(tmp_path, monkeypatch):
    data, con = corpus(tmp_path, TEXTS)
    where = vectors.folder(data, "m")
    monkeypatch.setattr(vectors, "CHUNK", 3)
    out = vectors.make(con, where, Words(), say=lambda *_: None)
    assert out["vectors"] == 4 and out["pending"] == 0
    assert len(list(where.glob("new-*.npz"))) == 2                   # 3 + 1: a file per chunk
    assert vectors.state(where)["running"] is False and vectors.state(where)["done"] == 4
    con.execute("INSERT INTO passages (id, doc, page, start, end, text) VALUES (9, 'ABCD:ABCD00000009', 1, 0, 5, 'a new page read by OCR')")
    con.commit()
    assert list(vectors.pending(con, where)) == [9]
    assert vectors.make(con, where, Words(), say=lambda *_: None)["vectors"] == 1
    assert not len(vectors.pending(con, where))


def test_a_stop_ends_after_the_file_being_written(tmp_path, monkeypatch):
    data, con = corpus(tmp_path, TEXTS)
    where = vectors.folder(data, "m")
    monkeypatch.setattr(vectors, "CHUNK", 1)
    seen = []
    out = vectors.make(con, where, Words(), say=lambda *_: None, stop=lambda: seen.append(1) or len(seen) > 2)
    assert out["vectors"] == 2 and out["pending"] == 2 and vectors.state(where)["stopped"] is True


def test_the_index_finds_by_meaning_and_reads_the_whole_vector_where_it_lies(tmp_path):
    data, con = corpus(tmp_path, TEXTS)
    where = vectors.folder(data, "m")
    vectors.make(con, where, Words(), say=lambda *_: None)
    ix = vectors.Index(where)
    assert ix.refresh() == 4
    full = ix.parts[0][2]
    assert isinstance(full, np.memmap) and full.shape == (4, vectors.FULL)      # never the whole file in memory
    found = ix.search(Words().encode_query(["transfer to the island bank"])[0], 2)
    assert found[0][0] == 1 and found[0][1] > found[1][1]
    con.execute("INSERT INTO passages (id, doc, page, start, end, text) VALUES (5, 'ABCD:ABCD00000005', 1, 0, 5, 'passenger names on the flight')")
    con.commit()
    vectors.make(con, where, Words(), say=lambda *_: None)
    assert ix.refresh() == 5                                         # the file written since, added; the others kept
    assert ix.search(Words().encode_query(["passenger names"])[0], 1)[0][0] in (2, 5)


def test_a_block_made_on_the_gpu_counts_and_a_compressed_one_is_read_whole(tmp_path):
    data, con = corpus(tmp_path, TEXTS)
    where = vectors.folder(data, "m")
    where.mkdir(parents=True)
    v = Words().encode_document(TEXTS[:2]).astype(np.float16)
    np.savez_compressed(where / "block-0000.npz", ids=np.array([1, 2]), vectors=v)
    assert list(vectors.pending(con, where)) == [3, 4]
    ix = vectors.Index(where)
    ix.refresh()
    assert ix.search(Words().encode_query(["the wire transfer"])[0], 1)[0][0] == 1


def client(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(f"EVD_DATA_DIR={tmp_path / 'data'}\nEVD_EMBED_MODEL=m\n")
    monkeypatch.setenv("EVD_ENV_FILE", str(env))
    from evidentia import api, api_vectors
    importlib.reload(api)
    importlib.reload(api_vectors)
    return TestClient(api.app), api_vectors


def test_the_api_says_the_state_finds_by_meaning_and_skips_a_passage_removed(tmp_path, monkeypatch):
    data, con = corpus(tmp_path, TEXTS + ["the wire transfer reached the island bank"])   # the same text released twice
    c, av = client(tmp_path, monkeypatch)
    st = c.get("/vectors").json()
    assert st["vectors"] == 0 and st["passages"] == 5 and st["pending"] == 5 and st["index"]["loaded"] is False
    vectors.make(con, vectors.folder(data, "m"), Words(), say=lambda *_: None)
    monkeypatch.setattr(av, "_encoder", lambda: Words())
    monkeypatch.setattr(av.threading, "Thread", lambda target, daemon: type("T", (), {"start": lambda s: target()})())
    first = c.get("/meaning", params={"q": "island bank transfer"})
    assert first.status_code == 503 and first.json()["loading"] is True            # the index read the first time
    hits = c.get("/meaning", params={"q": "island bank transfer", "n": 3}).json()["hits"]
    assert hits[0]["cite"] == "ABCD00000001 p. 1" and hits[0]["copies"] == ["ABCD00000005 p. 1"]
    assert 0 < hits[0]["score"] <= 1.0001 and "island" in hits[0]["snippet"]
    con.execute("DELETE FROM passages WHERE id IN (1, 5)")                         # read again by OCR: new ids
    con.commit()
    again = c.get("/meaning", params={"q": "island bank transfer", "n": 3}).json()["hits"]
    assert all(h["doc"] not in ("ABCD:ABCD00000001", "ABCD:ABCD00000005") for h in again)
    assert c.get("/meaning", params={"q": "  "}).json() == {"hits": []}
    assert c.get("/vectors").json()["index"]["loaded"] is True


def test_the_making_is_refused_twice_and_while_a_folder_is_read_in(tmp_path, monkeypatch):
    corpus(tmp_path, TEXTS)
    c, av = client(tmp_path, monkeypatch)
    started = []

    class Proc:
        pid = 4242

        def poll(self):
            return None
    monkeypatch.setattr(av.subprocess, "Popen", lambda cmd, **kw: started.append((cmd, kw["env"])) or Proc())
    monkeypatch.setattr(av._src, "status", lambda: {"running": True})
    assert c.post("/vectors/run").status_code == 409 and not started
    monkeypatch.setattr(av._src, "status", lambda: {"running": False})
    assert c.post("/vectors/run").json() == {"started": True, "pid": 4242}
    assert started[0][0][-1].endswith("evd_vectors.py") and started[0][1]["EVD_DATA_OVERRIDE"] == str(tmp_path / "data")
    assert "already" in c.post("/vectors/run").json()["detail"]
    assert c.post("/vectors/stop").json()["stopped"] is False                     # its state not written: nothing running


def test_the_script_says_when_every_passage_has_its_vector(tmp_path, monkeypatch, capsys):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(vectors.__file__).resolve().parents[1] / "script"))
    import evd_vectors
    data, _ = corpus(tmp_path, [])
    env = tmp_path / ".env"
    env.write_text(f"EVD_DATA_DIR={data}\nEVD_EMBED_MODEL=m\n")
    monkeypatch.setenv("EVD_ENV_FILE", str(env))
    monkeypatch.setattr(sys, "argv", ["evd_vectors.py"])
    monkeypatch.setattr(vectors, "encoder", lambda *a: pytest.fail("no model loaded when nothing is pending"))
    assert evd_vectors.main() == 0 and "every passage" in capsys.readouterr().out


def test_a_case_search_gives_the_meaning_beside_the_words_and_says_when_it_cannot(tmp_path, monkeypatch):
    data, con = corpus(tmp_path, TEXTS)
    c, av = client(tmp_path, monkeypatch)
    case = c.post("/cases", json={"title": "Bonifici"}).json()
    out = c.post(f"/cases/{case['id']}/search", json={"q": "island bank"}).json()
    assert out["hits"] and out["meaning"] == {"hits": [], "unavailable": "no vectors yet"}     # the words' answer kept
    vectors.make(con, vectors.folder(data, "m"), Words(), say=lambda *_: None)
    monkeypatch.setattr(av, "_encoder", lambda: Words())
    monkeypatch.setattr(av.threading, "Thread", lambda target, daemon: type("T", (), {"start": lambda s: target()})())
    assert c.post(f"/cases/{case['id']}/search", json={"q": "island bank"}).json()["meaning"]["loading"] is True
    got = c.post(f"/cases/{case['id']}/search", json={"q": "island bank"}).json()["meaning"]["hits"]
    assert got[0]["doc"] == "ABCD:ABCD00000001"
    assert c.post(f"/cases/{case['id']}/search", json={"q": "island bank", "offset": 20}).json()["meaning"] == {"hits": []}


def test_a_folder_is_not_read_in_while_the_vectors_are_made(tmp_path, monkeypatch):
    import os
    from evidentia import config, sources
    data, _ = corpus(tmp_path, TEXTS)
    env = tmp_path / ".env"
    env.write_text(f"EVD_DATA_DIR={data}\nEVD_EMBED_MODEL=m\nEVD_SOURCES_DIR={tmp_path}\n")
    monkeypatch.setenv("EVD_ENV_FILE", str(env))
    where = vectors.folder(data, "m")
    where.mkdir(parents=True)
    (where / "making.json").write_text(f'{{"running": true, "pid": {os.getpid()}}}')
    monkeypatch.setattr(sources, "_proc", [])
    with pytest.raises(RuntimeError, match="vectors are being made"):
        sources.start(config.load(), 0, "", False)


def test_while_a_folder_is_read_in_the_index_is_let_go_and_the_search_says_why(tmp_path, monkeypatch):
    data, con = corpus(tmp_path, TEXTS)
    c, av = client(tmp_path, monkeypatch)
    vectors.make(con, vectors.folder(data, "m"), Words(), say=lambda *_: None)
    monkeypatch.setattr(av, "_encoder", lambda: Words())
    monkeypatch.setattr(av.threading, "Thread", lambda target, daemon: type("T", (), {"start": lambda s: target()})())
    c.get("/meaning", params={"q": "island bank"})
    assert av._index
    monkeypatch.setattr(av._src, "status", lambda: {"running": True})
    out = c.get("/meaning", params={"q": "island bank"}).json()
    assert out == {"hits": [], "unavailable": "a folder is being read in"} and not av._index


def test_the_ids_are_read_once_while_their_file_stays_the_same(tmp_path, monkeypatch):
    data, con = corpus(tmp_path, TEXTS)
    where = vectors.folder(data, "m")
    vectors.make(con, where, Words(), say=lambda *_: None)
    vectors.known_ids(where)
    monkeypatch.setattr(vectors.np, "load", lambda *a, **k: pytest.fail("read again"))
    assert sorted(vectors.known_ids(where)) == [1, 2, 3, 4]
