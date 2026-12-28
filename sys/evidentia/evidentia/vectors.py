# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧭 The search by meaning (owner, 29 Dec 2026: «passo da eseguire automaticamente quando si aggiungono i documenti…
non voglio niente da lanciare a mano»). The archive's passages as vectors (EmbeddingGemma), a question as one, the
nearest passages found.

    vectors/<model>/block-NNNN.npz   the first run's, 100,000 passages each (script/evd_embed.py, on the GPU)
    vectors/<model>/new-<t>-<id>.npz the passages added since (a folder read in, a page read by OCR): made here, on
                                     the processor, a few hundred at a time — never a block made again
    vectors/<model>/making.json      the run's progress, for the page

    pending(data, model)            the passages without a vector
    make(data, models, model, …)    their vectors, written as they are done (a stop loses at most one file)
    Index(folder).search(q, n)      the nearest passages: every vector cut to its first DIM numbers (EmbeddingGemma is
                                    trained so that its first numbers carry the most), then the RERANK best put in
                                    order by the whole vector, read from the file where it lies

Measured 29 Dec on this archive (4,057,158 passages): the processor 4.4 passages/s with 8 threads (16: 2.9/s, the
machine shared with Aurora's model), its vectors as the GPU's (cosine 0.998); a question 27 ms; the 4 M vectors at
256 numbers 4.15 GB, a search 161 ms; with 200 put in order by the whole vector, 98 % of the exact first ten (40
passages slightly moved taken as questions). A vector of a passage removed (a page read again by OCR) is left in its
file and skipped when found."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
import zipfile
from pathlib import Path

import numpy as np

DIM = 256                    # the first numbers kept in memory (measured: 98 % of the exact first ten after RERANK)
RERANK = 200
FULL = 768
THREADS = 8                  # measured: 4.4/s with 8, 2.9/s with 16 (the processor shared)
CHUNK = 256                  # passages per file written: ~1 min of work, the most a stop loses
SCRIPTS = Path(__file__).resolve().parents[1] / "script"


def folder(data: Path, model: str) -> Path:
    return Path(data) / "vectors" / model


def _vectors_of(path: Path):
    """The «vectors» array of an .npz read where it lies (np.savez stores without compressing): a memory map, never
    the whole file in memory; a compressed file is read whole."""
    with zipfile.ZipFile(path) as z:
        info = z.getinfo("vectors.npy")
        if info.compress_type != zipfile.ZIP_STORED:
            return np.load(path)["vectors"]
    with open(path, "rb") as f:
        f.seek(info.header_offset)
        head = f.read(30)
        start = info.header_offset + 30 + int.from_bytes(head[26:28], "little") + int.from_bytes(head[28:30], "little")
        f.seek(start)
        version = np.lib.format.read_magic(f)
        shape, fortran, dtype = (np.lib.format.read_array_header_1_0(f) if version == (1, 0)
                                 else np.lib.format.read_array_header_2_0(f))
        offset = f.tell()
    return np.memmap(path, dtype=dtype, mode="r", offset=offset, shape=shape, order="F" if fortran else "C")


def files(where: Path) -> list[Path]:
    if not where.is_dir():
        return []
    return sorted(where.glob("block-*.npz")) + sorted(where.glob("new-*.npz"))


_ids: dict[tuple[str, float, int], np.ndarray] = {}


def _ids_of(f: Path) -> np.ndarray:
    """A file's ids, kept while the file is the same (the state asked every 5 s read 4 M ids in 16 s, 29 Dec)."""
    st = f.stat()
    key = (str(f), st.st_mtime, st.st_size)
    if key not in _ids:
        with np.load(f) as z:
            _ids[key] = z["ids"]
    return _ids[key]


def known_ids(where: Path) -> np.ndarray:
    parts = [_ids_of(f) for f in files(where)]
    return np.concatenate(parts) if parts else np.zeros(0, dtype=np.int64)


def pending(corpus, where: Path) -> np.ndarray:
    """The passages of the archive that have no vector yet, in order."""
    ids = np.fromiter((r[0] for r in corpus.execute("SELECT id FROM passages ORDER BY id")), dtype=np.int64)
    return np.setdiff1d(ids, known_ids(where), assume_unique=False)


def _state(where: Path) -> Path:
    return where / "making.json"


def state(where: Path) -> dict:
    try:
        return json.loads(_state(where).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _say_state(where: Path, **kw) -> None:
    tmp = where / ".making.json"
    tmp.write_text(json.dumps({**state(where), **kw}), encoding="utf-8")
    os.replace(tmp, _state(where))


def encoder(models: Path, model: str, threads: int = THREADS):
    """The pinned model (B30: its files checked first, nothing unpinned loaded), on the processor."""
    import torch
    from sentence_transformers import SentenceTransformer
    sys.path.insert(0, str(SCRIPTS))
    import fetch_model
    torch.set_num_threads(threads)
    m = SentenceTransformer(str(fetch_model.check(model, Path(models))), device="cpu")
    m.max_seq_length = 512
    return m


def make(corpus, where: Path, enc, limit: int | None = None, say=print, stop=lambda: False) -> dict:
    """The vectors of the passages without one, CHUNK at a time, each file written whole or not at all."""
    where.mkdir(parents=True, exist_ok=True)
    todo = pending(corpus, where)
    if limit:
        todo = todo[:limit]
    t0, done = time.time(), 0
    _say_state(where, running=True, pid=os.getpid(), started=t0, total=int(len(todo)), done=0, rate=0.0, error="")
    say(f"🧭 {len(todo)} passages without a vector")
    try:
        for i in range(0, len(todo), CHUNK):
            if stop():
                break
            ids = [int(x) for x in todo[i:i + CHUNK]]
            rows = dict(corpus.execute(f"SELECT id, text FROM passages WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall())
            ids = [x for x in ids if x in rows]                 # removed meanwhile: no vector for it
            if ids:
                v = enc.encode_document([rows[x] for x in ids], batch_size=32, normalize_embeddings=True,
                                        convert_to_numpy=True)
                name = f"new-{int(time.time() * 1000)}-{ids[0]}.npz"
                tmp = where / f".{name}"
                with open(tmp, "wb") as out:
                    np.savez(out, ids=np.asarray(ids, dtype=np.int64), vectors=np.asarray(v, dtype=np.float16))
                os.replace(tmp, where / name)
            done += len(ids)
            rate = done / max(time.time() - t0, 1e-6)
            _say_state(where, done=done, rate=round(rate, 2))
            if (i // CHUNK) % 10 == 9:
                say(f"  {done}/{len(todo)} vectors, {rate:.1f} a second, ~{(len(todo) - done) / max(rate, 1e-6) / 60:.0f} min left")
    except Exception as e:  # noqa: BLE001 — said on the page, the next run goes on from here
        _say_state(where, running=False, finished=time.time(), error=f"{type(e).__name__}: {e}"[:300])
        raise
    _say_state(where, running=False, finished=time.time(), stopped=bool(stop()))
    return {"vectors": done, "pending": int(len(todo) - done), "seconds": round(time.time() - t0, 1)}


class Index:
    """Every vector of one archive cut to DIM, in memory, one array per file (a new file only adds an array); the whole
    vector read from its file for the RERANK best."""

    def __init__(self, where: Path):
        self.where, self.parts, self.names, self.lock = Path(where), [], set(), threading.Lock()
        self.loading = False

    def refresh(self) -> int:
        """Adds the files written since; returns how many vectors the index holds."""
        with self.lock:
            for f in files(self.where):
                if f.name in self.names:
                    continue
                with np.load(f) as z:                   # read once, cut, let go: the map would keep every page
                    ids, cut = z["ids"], np.asarray(z["vectors"][:, :DIM], dtype=np.float32)
                full = _vectors_of(f)                   # for the RERANK best only: a few pages touched
                cut = np.ascontiguousarray(cut)
                cut /= np.maximum(np.linalg.norm(cut, axis=1, keepdims=True), 1e-12)
                self.parts.append((ids, cut, full))
                self.names.add(f.name)
            return sum(len(p[0]) for p in self.parts)

    def size(self) -> int:
        return sum(len(p[0]) for p in self.parts)

    def search(self, q: np.ndarray, n: int = 20) -> list[tuple[int, float]]:
        """(passage id, cosine) of the n nearest, the best first; one id once (a block made again holds it twice)."""
        q = np.asarray(q, dtype=np.float32).ravel()
        q /= max(float(np.linalg.norm(q)), 1e-12)
        qc = q[:DIM] / max(float(np.linalg.norm(q[:DIM])), 1e-12)
        cand = []
        for k, (ids, cut, _) in enumerate(self.parts):
            s = cut @ qc
            top = np.argpartition(-s, min(RERANK, len(s) - 1))[:RERANK] if len(s) > RERANK else np.arange(len(s))
            cand += [(float(s[j]), k, int(j)) for j in top]
        cand.sort(reverse=True)
        scored, seen = [], set()
        for _, k, j in cand[:RERANK]:
            ids, _, full = self.parts[k]
            pid = int(ids[j])
            if pid in seen:
                continue
            seen.add(pid)
            v = np.asarray(full[j], dtype=np.float32)
            scored.append((pid, float(v @ q / max(float(np.linalg.norm(v)), 1e-12))))
        scored.sort(key=lambda t: (-round(t[1], 6), t[0]))   # a tie (the same text twice): the first released first
        return scored[:n]
