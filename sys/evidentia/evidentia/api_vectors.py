# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧭 The search by meaning served by the API (evidentia/vectors): the vectors' state for the page, their making
started and stopped from it (one run at a time, as a folder read in), and the search itself.

    GET  /vectors          {model, vectors, passages, pending, making: {running, done, total, rate, …}, index}
    POST /vectors/run      the vectors of the passages without one (script/evd_vectors.py, on the processor)
    POST /vectors/stop     ends after the file being written
    GET  /meaning?q=&n=    the passages nearest in meaning: {hits: [{doc, page, snippet, cite, copies, score}]} —
                           503 {loading: true} while the index is read into memory (a few seconds, once)

The index stays in memory while it is used and is let go after IDLE seconds unused (4.2 GB for this archive)."""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from starlette.requests import Request

from . import api as A
from . import search, vectors
from . import sources as _src

IDLE = 1800                      # s: the index let go when nobody searched by meaning for half an hour
SCRIPT = Path(__file__).resolve().parents[1] / "script" / "evd_vectors.py"
_index: dict[str, vectors.Index] = {}
_used: dict[str, float] = {}
_enc: list = []
_lock = threading.Lock()
_proc: list[subprocess.Popen] = []
_pending: dict[str, tuple[float, int]] = {}


def _where() -> Path:
    return vectors.folder(A._data(), A.CFG["EVD_EMBED_MODEL"])


def _making(where: Path) -> dict:
    st = vectors.state(where)
    if st.get("running") and not _src._alive(st.get("pid", 0)):
        st["running"] = False                          # killed or the service restarted: not running any more
    return st


def _let_go() -> None:
    now = time.time()
    for k in [k for k, t in _used.items() if now - t > IDLE]:
        _index.pop(k, None)
        _used.pop(k, None)


def _count_pending(where: Path) -> int:
    """How many passages have no vector (a pass over every id: kept a minute)."""
    key = str(where)
    t, n = _pending.get(key, (0.0, -1))
    if time.time() - t > 60:
        n = int(len(vectors.pending(A._ro("corpus.db"), where)))
        _pending[key] = (time.time(), n)
    return n


def vectors_state(request: Request):
    where = _where()
    _let_go()
    try:
        made = int(len(vectors.known_ids(where)))
        passages = A._ro("corpus.db").execute("SELECT COUNT(*) FROM passages").fetchone()[0]
        pend = _count_pending(where)
    except Exception as e:  # noqa: BLE001
        return A._err(503, f"the archive is not ready: {type(e).__name__}")
    ix = _index.get(str(where))
    return A.JSONResponse({"model": A.CFG["EVD_EMBED_MODEL"], "vectors": made, "passages": passages, "pending": pend,
                           "files": len(vectors.files(where)), "making": _making(where),
                           "index": {"loaded": bool(ix and not ix.loading), "loading": bool(ix and ix.loading),
                                     "vectors": ix.size() if ix else 0}})


def start(data: Path) -> dict:
    """The making in a process of its own; refused while one runs, or while a folder is read in (it makes them)."""
    where = vectors.folder(data, A.CFG["EVD_EMBED_MODEL"])
    if any(p.poll() is None for p in _proc) or _making(where).get("running"):
        raise RuntimeError("the vectors are being made already")
    if _src.status().get("running"):
        raise RuntimeError("a folder is being read in: its vectors are made at its end")
    where.mkdir(parents=True, exist_ok=True)
    log = open(where / "making.log", "w", encoding="utf-8")
    p = subprocess.Popen([sys.executable, "-I", "-B", str(SCRIPT)], stdout=log, stderr=subprocess.STDOUT,
                         env={**os.environ, "PYTHONUNBUFFERED": "1", "EVD_DATA_OVERRIDE": str(data)},
                         start_new_session=True)
    log.close()
    _proc[:] = [p]
    _pending.pop(str(where), None)
    return {"started": True, "pid": p.pid}


async def vectors_run(request: Request):
    try:
        return A.JSONResponse(start(A._data()))
    except (RuntimeError, OSError) as e:
        return A._err(409, str(e)[:300])


async def vectors_stop(request: Request):
    st = _making(_where())
    pid = int(st.get("pid") or 0)
    if not st.get("running") or not pid:
        return A.JSONResponse({"stopped": False, "why": "nothing is being made"})
    try:
        os.kill(pid, signal.SIGTERM)                   # the script ends after the file it is writing
    except OSError as e:
        return A._err(409, str(e)[:200])
    return A.JSONResponse({"stopped": True})


def _encoder():
    with _lock:
        if not _enc:
            _enc.append(vectors.encoder(A.CFG.path("EVD_MODELS_DIR"), A.CFG["EVD_EMBED_MODEL"], threads=4))
        return _enc[0]


def _ready(where: Path) -> vectors.Index | None:
    """The index of this archive, read in a thread the first time (None meanwhile); new files added at each use."""
    key = str(where)
    with _lock:
        ix = _index.get(key)
        if ix is None:
            ix = _index[key] = vectors.Index(where)
            ix.loading = True

            def load():
                try:
                    ix.refresh()
                finally:
                    ix.loading = False
            threading.Thread(target=load, daemon=True).start()
            return None
    if ix.loading:
        return None
    ix.refresh()
    return ix


def nearest(q: str, n: int = 20) -> dict:
    """{hits} by meaning; {loading: true} while the index is read the first time; {unavailable: why} without vectors."""
    q = str(q or "").strip()[:500]
    if not q:
        return {"hits": []}
    where = _where()
    if not vectors.files(where):
        return {"hits": [], "unavailable": "no vectors yet"}
    if _src.status().get("running"):              # its OCR workers and the index together are over MemoryMax (29 Dec:
        _index.pop(str(where), None)             # 4.9 GB with the index, + 3 × 2 GB): the index let go meanwhile
        return {"hits": [], "unavailable": "a folder is being read in"}
    _used[str(where)] = time.time()
    ix = _ready(where)
    if ix is None:
        return {"hits": [], "loading": True}
    qv = _encoder().encode_query([q], normalize_embeddings=True, convert_to_numpy=True)[0]
    return {"hits": hits(A._ro("corpus.db"), ix.search(qv, n * 3), n)}


def meaning(request: Request):                    # sync: the search runs in a thread
    p = request.query_params
    n = max(1, min(A._int(p.get("n"), 20, "n"), search.MAX))
    try:
        out = nearest(p.get("q", ""), n)
    except Exception as e:  # noqa: BLE001
        return A._err(503, f"the search by meaning is not ready: {type(e).__name__}: {str(e)[:120]}")
    return A.JSONResponse(out, status_code=503 if out.get("loading") else 200)


def hits(corpus, found: list[tuple[int, float]], n: int) -> list[dict]:
    """The passages found, as the search by words gives them: the same text released twice is one hit, its other
    places in «copies»; a passage removed since its vector was made is skipped."""
    out, kept = [], []
    for pid, score in found:
        r = corpus.execute("SELECT doc, page, text FROM passages WHERE id = ?", (pid,)).fetchone()
        if r is None:
            continue
        doc, page, text = r[0], r[1], r[2]
        words = search._words(text)
        twin = next((h for h, w in kept if (h["doc"], h["page"]) == (doc, page) or search._same(w, words)), None)
        if twin is not None:
            if (twin["doc"], twin["page"]) != (doc, page):
                twin["copies"].append(search.cite(doc, page))
            continue
        if len(out) == n:
            continue
        hit = {"doc": doc, "page": page, "snippet": text[:300] + (" …" if len(text) > 300 else ""),
               "cite": search.cite(doc, page), "copies": [], "score": round(score, 3)}
        kept.append((hit, words))
        out.append(hit)
    return out


def meaning_beside(q: str, offset: int = 0) -> dict:
    """The case search's second list: by meaning, on its first page only; a failure said, never the words' answer lost."""
    if offset:
        return {"hits": []}
    try:
        return nearest(q, 10)
    except Exception as e:  # noqa: BLE001
        return {"hits": [], "unavailable": f"{type(e).__name__}"}
