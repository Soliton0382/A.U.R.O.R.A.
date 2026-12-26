# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Vector index of the vault: one per (section, domain), rebuildable from the vault.

    <AURORA_INDEX_DIR>/<section>/<domain>/vectors.f16     float16 matrix, append-only, read through mmap
                                         /sids.bin        sid of row i = bytes [32i, 32i+32)
                                         /hnsw.faiss      HNSW graph, only above AURORA_INDEX_EXACT_MAX
                                         /manifest.json   encoder, dimension, count, vault position

Rules, each from a failure of the previous installation:
- The index belongs to one encoder. If the encoder changes, updating refuses to
  mix vector spaces and asks for a rebuild (a 768-d vs 1536-d mismatch there
  degraded retrieval silently for weeks).
- The manifest is rewritten atomically after every batch; rows past its count
  are leftovers of a crash and are cut before appending. An update resumes
  where the last one stopped.
- If the HNSW graph covers fewer rows than the matrix, the rows it does not
  cover are searched exactly: no soliton is ever invisible (the previous
  installation had 14,485 solitons that could never be retrieved, B35).
"""
from __future__ import annotations

import json
import os
import threading
import time
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Protocol

import numpy as np

from . import sol_vault, sys_config, sys_log
from .sol_reader import VaultReader

SID_BYTES = 32
BATCH = 256
# one writer per domain's index in this process: an import of the harvest and a run that acquires sources may index
# the same domain at once (C219: imports no longer wait for the answers' lock); two appends would interleave
_folder_locks: dict[Path, threading.Lock] = {}
_folder_locks_guard = threading.Lock()


def _writing(folder: Path) -> threading.Lock:
    with _folder_locks_guard:
        return _folder_locks.setdefault(folder, threading.Lock())


class Encoder(Protocol):
    name: str
    dim: int

    def encode_documents(self, texts: list[str]) -> np.ndarray: ...


class IndexMismatch(Exception):
    """The index on disk was built with another encoder or dimension."""


def _write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1), encoding="utf-8")
    os.replace(tmp, path)


@dataclass
class DomainFiles:
    folder: Path

    @property
    def vectors(self) -> Path: return self.folder / "vectors.f16"
    @property
    def sids(self) -> Path: return self.folder / "sids.bin"
    @property
    def hnsw(self) -> Path: return self.folder / "hnsw.faiss"
    @property
    def manifest(self) -> Path: return self.folder / "manifest.json"

    def read_manifest(self) -> dict | None:
        return json.loads(self.manifest.read_text(encoding="utf-8")) if self.manifest.exists() else None


def _ctr(cfg: sys_config.Config, m: dict, offset: int, data: bytes) -> bytes:
    """A user's memory vectors sealed (N64: from the vectors much of a turn's text can be found again): AES-CTR keyed by
    the user's «memory_index» key, its counter the byte's place in the file — appending stays appending; a full
    rewrite takes a new nonce (manifest «sealed»). The same call seals and opens."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from . import sys_seal
    s = m["sealed"]
    block, skip = divmod(offset, 16)
    iv = ((int(s["nonce"], 16) + block) % (1 << 128)).to_bytes(16, "big")
    enc = Cipher(algorithms.AES(sys_seal._key(cfg, s["user"] or None, "memory_index")), modes.CTR(iv)).encryptor()
    return enc.update(bytes(skip) + data)[skip:]


def _vectors(cfg: sys_config.Config, f: "DomainFiles", m: dict):
    """The matrix: mapped as it is, or a sealed one opened in memory (a user's memory is small)."""
    shape = (m["count"], m["dim"])
    if not m.get("sealed"):
        return np.memmap(f.vectors, dtype=np.float16, mode="r", shape=shape)
    with open(f.vectors, "rb") as h:
        raw = h.read(m["count"] * m["dim"] * 2)
    from . import sol_index_seal                      # C572, C593: never opened unless vectors and sids are the tagged ones
    sol_index_seal.check(cfg, raw, m, f.sids.read_bytes()[: m["count"] * SID_BYTES] if f.sids.exists() else b"")
    return np.frombuffer(_ctr(cfg, m, 0, raw), dtype=np.float16).reshape(shape)


def memory_index(cfg: sys_config.Config, user: str | None) -> Path:
    """The memory index of a user (multi-user, U3): today's index/memory until the migration."""
    from . import sys_users_layout
    return sys_users_layout.place(cfg, "memory_index", user)     # no user after the migration: the admin's


def _index_dirs(cfg: sys_config.Config, user: str | None = None) -> list[tuple[str, str, DomainFiles]]:
    root = cfg.path("AURORA_INDEX_DIR")
    out = []
    for section in sol_vault.SECTIONS:
        base = memory_index(cfg, user) if section == "memory" else root / section
        if base.is_dir():
            out += [(section, d.name, DomainFiles(d)) for d in sorted(base.iterdir()) if (d / "manifest.json").exists()]
    return out


class Indexer:
    """Writer side: brings the index of a domain up to date with the vault."""

    def __init__(self, encoder: Encoder, cfg: sys_config.Config | None = None, component: str = "index",
                 user: str | None = None):
        self.cfg = cfg or sys_config.get()
        self.encoder = encoder
        self.user = user
        self.reader = VaultReader(self.cfg, user=user)
        self.log = sys_log.get_logger(component)
        self.component = component

    def files(self, domain: str) -> DomainFiles:
        section = self.reader.layout.section_of(domain)
        base = memory_index(self.cfg, self.user) if section == "memory" else self.cfg.path("AURORA_INDEX_DIR") / section
        return DomainFiles(base / domain)

    def update(self, domain: str, extend_hnsw: bool = True, run_id: str | None = None) -> int:
        """Index the solitons of `domain` not indexed yet. Returns how many were added."""
        with _writing(self.files(domain).folder):
            added = self._update(domain, extend_hnsw, run_id)
        try:                                              # the words' index follows the vectors (hybrid search, M200)
            from . import sol_lexical
            sol_lexical.update(self.cfg, self.reader, domain)
        except Exception as e:                            # noqa: BLE001 — never a cost to the vectors
            self.log.warning("lexical index %s: update failed: %s", domain, e)
        return added

    def _update(self, domain: str, extend_hnsw: bool, run_id: str | None) -> int:
        f = self.files(domain)
        f.folder.mkdir(parents=True, exist_ok=True)
        dim = self.encoder.dim
        m = f.read_manifest() or {"encoder": self.encoder.name, "dim": dim, "count": 0,
                                  "position": None, "hnsw_count": 0,
                                  **({"sealed": {"user": self.user or "", "nonce": os.urandom(16).hex()}}
                                     if self.reader.layout.section_of(domain) == "memory" else {})}
        if m["encoder"] != self.encoder.name or m["dim"] != dim:
            raise IndexMismatch(f"index of {domain} was built with {m['encoder']} ({m['dim']}-d), the encoder is "
                                f"{self.encoder.name} ({dim}-d): rebuild it with rebuild('{domain}')")
        cut = False
        for path, width in ((f.vectors, dim * 2), (f.sids, SID_BYTES)):   # cut crash leftovers
            if path.exists() and path.stat().st_size > m["count"] * width:
                with open(path, "r+b") as fh:
                    fh.truncate(m["count"] * width)
                cut = cut or path == f.vectors
                self.log.warning("%s: cut %s back to %d rows (leftover of an interrupted update)",
                                 domain, path.name, m["count"])
        tag = None
        if m.get("sealed"):                              # C572: its integrity tag, and never a keystream used twice
            from . import sol_index_seal
            try:
                tag = self._sealed_start(f, m, cut)
            except sol_index_seal.Tampered as e:         # derived data: built again from the sealed memory, said
                self.log.error("audit: index %s: %s — built again from the memory", domain, e)
                self._clear(f)
                return self._update(domain, extend_hnsw, run_id)
        t0, added = time.time(), 0
        batch: list = []

        def flush():
            nonlocal added
            vecs = self.encoder.encode_documents([s.text for _, _, s in batch])
            assert vecs.shape == (len(batch), dim), f"encoder returned {vecs.shape}"
            data = np.ascontiguousarray(vecs, dtype=np.float16).tobytes()
            if m.get("sealed"):
                data = _ctr(self.cfg, m, m["count"] * dim * 2, data)
            sids = "".join(s.sid for _, _, s in batch).encode("ascii")
            with open(f.vectors, "ab") as fv, open(f.sids, "ab") as fs:
                fv.write(data)
                fs.write(sids)
            m["count"] += len(batch)
            if tag is not None:
                sol_index_seal.stamp(m, tag.feed(data, sids).at(m["count"]))
            m["position"] = [batch[-1][0], batch[-1][1]]
            m["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            _write_json_atomic(f.manifest, m)
            added += len(batch)
            batch.clear()

        after = tuple(m["position"]) if m["position"] else None
        for item in self.reader.iter_domain(domain, after=after):
            batch.append(item)
            if len(batch) >= BATCH:
                flush()
        if batch:
            flush()
        # no graph for a sealed matrix: it would hold the vectors in plaintext (a memory is searched exactly)
        if extend_hnsw and not m.get("sealed") and m["count"] > self.cfg["AURORA_INDEX_EXACT_MAX"] \
                and m["hnsw_count"] < m["count"]:
            self._extend_hnsw(f, m)
        secs = time.time() - t0
        if added:
            self.log.info("index %s: +%d solitons (%d total) in %.1f s, %.1f/s", domain, added, m["count"],
                          secs, added / max(secs, 1e-9))
        sys_log.trace(self.component, "index.update", {"domain": domain, "added": added, "total": m["count"],
                                                       "seconds": round(secs, 2)}, run_id=run_id)
        return added

    @staticmethod
    def _clear(f: DomainFiles) -> None:
        for p in (f.vectors, f.sids, f.hnsw, f.manifest):
            if p.exists():
                os.remove(p)

    def _sealed_start(self, f: DomainFiles, m: dict, cut: bool):
        """A sealed vector file before an append (C572): its tag checked — Tampered when it does not match, and (C593)
        when the file has rows and no tag of today's format: never tagged as it is —, and one that was just cut back
        sealed again whole under a new nonce: the bytes cut were written with this keystream, the next rows must not
        be. Returns the running tag the appends go on from."""
        from . import sol_index_seal as S
        size = m["count"] * m["dim"] * 2
        raw = f.vectors.read_bytes()[:size] if f.vectors.exists() else b""
        sids = f.sids.read_bytes()[: m["count"] * SID_BYTES] if f.sids.exists() else b""
        if len(raw) != size or len(sids) != m["count"] * SID_BYTES:
            raise S.Tampered(f"sealed vectors: {len(raw)} bytes where the manifest counts {size}")
        if size:                                         # an index just begun has no rows and no tag yet
            S.check(self.cfg, raw, m, sids)
        if cut:
            plain = _ctr(self.cfg, m, 0, raw)
            m["sealed"] = S.fresh(m["sealed"]["user"])
            raw = _ctr(self.cfg, m, 0, plain)
            if size:
                tmp = f.vectors.with_suffix(".tmp")
                tmp.write_bytes(raw)
                forget(f.folder)
                os.replace(tmp, f.vectors)
        tag = S.Tag(self.cfg, m["sealed"], m["dim"]).feed(raw, sids)
        if cut or not S.tagged(m):                       # sealed again, or an index just begun: its tag from now on
            S.stamp(m, tag.at(m["count"]))
            _write_json_atomic(f.manifest, m)
        return tag

    def _extend_hnsw(self, f: DomainFiles, m: dict) -> None:
        import faiss
        dim, start = m["dim"], m["hnsw_count"]
        if f.hnsw.exists() and start:
            index = faiss.read_index(str(f.hnsw))
        else:
            index = faiss.IndexHNSWSQ(dim, faiss.ScalarQuantizer.QT_fp16, self.cfg["AURORA_INDEX_HNSW_M"],
                                      faiss.METRIC_INNER_PRODUCT)
            index.hnsw.efConstruction = self.cfg["AURORA_INDEX_HNSW_EF_CONSTRUCTION"]
            start = 0
        vecs = np.memmap(f.vectors, dtype=np.float16, mode="r", shape=(m["count"], dim))
        t0 = time.time()
        if not index.is_trained:
            index.train(np.asarray(vecs[: min(m["count"], 100_000)], dtype=np.float32))
        for i in range(start, m["count"], 65536):
            index.add(np.asarray(vecs[i:min(i + 65536, m["count"])], dtype=np.float32))
        tmp = f.hnsw.with_suffix(".tmp")
        faiss.write_index(index, str(tmp))
        os.replace(tmp, f.hnsw)
        m["hnsw_count"] = m["count"]
        _write_json_atomic(f.manifest, m)
        self.log.info("hnsw %s: %d -> %d rows in %.1f s", f.folder.name, start, m["count"], time.time() - t0)

    def update_all(self, run_id: str | None = None) -> dict[str, int]:
        out = {}
        for section in sol_vault.SECTIONS:
            for domain in self.reader.layout.domains(section):
                out[domain] = self.update(domain, run_id=run_id)
        return out

    def drop(self, domain: str, sids: Iterable[str]) -> int:
        """Remove the vectors of `sids` from the index of `domain`, without encoding anything again.

        Vectors and sids are rewritten without those rows; the HNSW graph (which cannot delete)
        is built again from the kept vectors. Returns how many rows were removed."""
        sids = list(sids)
        if self.reader.layout.section_of(domain) == "knowledge":
            try:
                from . import sol_lexical
                sol_lexical.drop(self.cfg, sids)
            except Exception as e:                        # noqa: BLE001
                self.log.warning("lexical index %s: drop failed: %s", domain, e)
        with _writing(self.files(domain).folder):
            return self._drop(domain, sids)

    def _drop(self, domain: str, sids: Iterable[str]) -> int:
        f = self.files(domain)
        m = f.read_manifest()
        drop = set(sids)
        if not m or not drop:
            return 0
        dim, n = m["dim"], m["count"]
        raw = f.sids.read_bytes()[: n * SID_BYTES].decode("ascii")
        all_sids = [raw[i * SID_BYTES:(i + 1) * SID_BYTES] for i in range(n)]
        keep = np.array([x not in drop for x in all_sids], dtype=bool)
        removed = int((~keep).sum())
        if not removed:
            return 0
        try:
            vecs = _vectors(self.cfg, f, m)
        except Exception as e:                           # noqa: BLE001 — only the tag's refusal, by its name
            if type(e).__name__ != "Tampered":
                raise
            self.log.error("audit: index %s: %s — dropped whole, built again from the memory", domain, e)
            self._clear(f)                               # C593: the next update indexes what the memory still holds
            return 0
        tmp_v, tmp_s = f.vectors.with_suffix(".tmp"), f.sids.with_suffix(".tmp")
        if m.get("sealed"):
            m["sealed"] = {**m["sealed"], "nonce": os.urandom(16).hex()}           # a rewrite: a new nonce
        tag = None
        if m.get("sealed"):                              # C572: the rewritten file's own tag
            from . import sol_index_seal
            tag = sol_index_seal.Tag(self.cfg, m["sealed"], dim)
        with open(tmp_v, "wb") as fv:
            at = 0
            for i in range(0, n, 65536):
                data = np.ascontiguousarray(vecs[i:i + 65536][keep[i:i + 65536]]).tobytes()
                data = _ctr(self.cfg, m, at, data) if m.get("sealed") else data
                fv.write(data)
                if tag is not None:
                    tag.feed(data)
                at += len(data)
        kept = "".join(x for x, k in zip(all_sids, keep) if k).encode("ascii")
        if tag is not None:
            sol_index_seal.stamp(m, tag.feed(b"", kept).at(n - removed))
        tmp_s.write_bytes(kept)
        del vecs
        forget(f.folder)                              # the readers' maps of these files: Windows replaces no mapped file
        os.replace(tmp_v, f.vectors)
        os.replace(tmp_s, f.sids)
        m["count"], m["hnsw_count"] = n - removed, 0
        m["updated"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        if f.hnsw.exists():
            f.hnsw.unlink()
        _write_json_atomic(f.manifest, m)
        if m["count"] > self.cfg["AURORA_INDEX_EXACT_MAX"] and not m.get("sealed"):
            self._extend_hnsw(f, m)
        self.log.info("audit: index %s: dropped %d rows, %d left", domain, removed, m["count"])
        sys_log.trace(self.component, "index.drop", {"domain": domain, "removed": removed, "total": m["count"]})
        return removed

    def rebuild(self, domain: str) -> int:
        """Drop the index of `domain` and index it again from the vault."""
        f = self.files(domain)
        for p in (f.vectors, f.sids, f.hnsw, f.manifest):
            if p.exists():
                p.unlink()
        self.log.warning("index %s dropped for rebuild with %s", domain, self.encoder.name)
        from . import sol_lexical
        sol_lexical.reset(self.cfg, domain)
        return self.update(domain)


_sets: "weakref.WeakSet[IndexSet]" = weakref.WeakSet()


def forget(folder: Path) -> int:
    """Drop every loaded index of a domain under `folder` (its vectors are mapped in memory, its HNSW read): before the
    folder is deleted — Windows does not delete a mapped file (C207). The next search loads it again if it is back."""
    folder, n = Path(folder).resolve(), 0
    for s in list(_sets):
        for f in [f for f in list(s._loaded) if Path(f).resolve().is_relative_to(folder)]:
            s._loaded.pop(f, None)
            n += 1
    import gc
    gc.collect()                                     # a mapping is unmapped when its last view is gone
    return n


class IndexSet:
    """Reader side: searches every domain index of both sections; reloads a domain when it changes."""

    def __init__(self, cfg: sys_config.Config | None = None):
        self.cfg = cfg or sys_config.get()
        self.log = sys_log.get_logger("index")
        self._loaded: dict[Path, dict] = {}
        _sets.add(self)

    def _load(self, f: DomainFiles) -> dict | None:
        mtime = f.manifest.stat().st_mtime_ns
        cached = self._loaded.get(f.folder)
        if cached and cached["mtime"] == mtime:
            return cached
        m = f.read_manifest()
        if not m or not m["count"]:
            return None
        try:
            vectors = _vectors(self.cfg, f, m)
        except Exception as e:                           # noqa: BLE001 — only the tag's refusal is caught, by its name
            if type(e).__name__ != "Tampered":
                raise
            self.log.error("audit: index %s: %s — not searched until the indexer builds it again", f.folder.name, e)
            return None                                  # C572: closed, never a guess; the next update builds it again
        entry = {"mtime": mtime, "manifest": m,
                 "vectors": vectors,
                 "sids": np.memmap(f.sids, dtype=f"S{SID_BYTES}", mode="r", shape=(m["count"],)),
                 "hnsw": None}
        if m["hnsw_count"] and f.hnsw.exists():
            import faiss
            entry["hnsw"] = faiss.read_index(str(f.hnsw))
            entry["hnsw"].hnsw.efSearch = self.cfg["AURORA_INDEX_HNSW_EF_SEARCH"]
        self._loaded[f.folder] = entry
        return entry

    @staticmethod
    def _exact(vectors: np.ndarray, qs: np.ndarray, start: int, k: int) -> tuple[np.ndarray, np.ndarray]:
        """The k best rows from `start` on for every query of `qs` (n, d): scores and rows (n, <=k), best first.
        C1020: one pass over the vectors for all the queries — they were read and converted once per query, and a
        synapse growth of 30 passages over 1.6 million exact rows held the API's CPU for hours."""
        qs = np.atleast_2d(np.asarray(qs, dtype=np.float32))
        best_s, best_i = np.empty((len(qs), 0), np.float32), np.empty((len(qs), 0), np.int64)
        for i in range(start, vectors.shape[0], 65536):
            block = qs @ np.asarray(vectors[i:i + 65536], dtype=np.float32).T
            top = np.argpartition(-block, min(k, block.shape[1]) - 1, axis=1)[:, :k]
            best_s = np.concatenate([best_s, np.take_along_axis(block, top, axis=1)], axis=1)
            best_i = np.concatenate([best_i, top + i], axis=1)
        keep = np.argsort(-best_s, axis=1)[:, :k]
        return np.take_along_axis(best_s, keep, axis=1), np.take_along_axis(best_i, keep, axis=1)

    def search(self, queries: np.ndarray, k: int, sections: set[str] | None = None,
               user: str | None = None, domains: frozenset | set | None = None) -> list[list[tuple[str, float, str, str]]]:
        """For each query vector: the k best (sid, cosine, section, domain) over every domain (of `sections`); the
        memory is `user`'s. One IndexSet serves every user: the knowledge stays loaded once."""
        queries = np.asarray(queries, dtype=np.float32)
        results: list[list[tuple[str, float, str, str]]] = [[] for _ in range(len(queries))]
        for section, domain, f in _index_dirs(self.cfg, user):
            if sections and section not in sections:
                continue
            if domains is not None and section == "knowledge" and domain not in domains:
                continue                                 # a 📚 choice (kno_scope): only its knowledge domains
            e = self._load(f)
            if e is None:
                continue
            m, count = e["manifest"], e["manifest"]["count"]
            covered = m["hnsw_count"] if e["hnsw"] is not None else 0
            exact = self._exact(e["vectors"], queries, covered, k) if covered < count else None   # C1020: one pass
            for qi, q in enumerate(queries):
                scores, rows = np.empty(0, np.float32), np.empty(0, np.int64)
                if covered:
                    # C1131: the writer replaces hnsw.faiss before the manifest; a search between the two read the
                    # new graph with the old count, and rows past it failed (index 994714, size 994671). Only the
                    # rows this manifest covers (the rest are the exact pass's, or the next load's), asked for with
                    # room for the ones dropped, so k still come back
                    extra = max(0, int(e["hnsw"].ntotal) - covered)
                    s, r = e["hnsw"].search(q[None, :], min(k + extra, int(e["hnsw"].ntotal)))
                    ok = (r[0] >= 0) & (r[0] < covered)
                    scores, rows = s[0][ok].astype(np.float32), r[0][ok].astype(np.int64)
                if exact is not None:
                    scores, rows = np.concatenate([scores, exact[0][qi]]), np.concatenate([rows, exact[1][qi]])
                results[qi] += [(e["sids"][r].decode("ascii"), float(s), section, domain) for s, r in zip(scores, rows)]
        return [sorted(r, key=lambda x: -x[1])[:k] for r in results]
