# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧭 The vectors of the passages that have none (evidentia/vectors): on the processor, a few hundred at a time, each
file written whole; run after every folder read in (evd_read_in) and from the page (Archivi → 🧭 Vettori). A stop
(SIGTERM, from the page) ends after the file being written; the next run goes on from there.

    EVD_ENV_FILE=/etc/aurora/evidentia.env python sys/evidentia/script/evd_vectors.py [--limit N] [--threads 8]"""
from __future__ import annotations

import argparse
import json
import os
import signal
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evidentia import config, vectors  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--threads", type=int, default=vectors.THREADS)
    a = ap.parse_args()
    cfg = config.load()
    data, model = cfg.path("EVD_DATA_DIR"), cfg["EVD_EMBED_MODEL"]
    where = vectors.folder(data, model)
    stopped = []
    signal.signal(signal.SIGTERM, lambda *_: stopped.append(1))
    try:
        os.nice(10)                                       # Aurora's own work first
    except OSError:
        pass
    corpus = sqlite3.connect(f"file:{data / 'corpus.db'}?mode=ro", uri=True)
    where.mkdir(parents=True, exist_ok=True)
    if not len(vectors.pending(corpus, where)):
        print("🧭 every passage has its vector", flush=True)
        return 0
    enc = vectors.encoder(cfg.path("EVD_MODELS_DIR"), model, a.threads)
    out = vectors.make(corpus, where, enc, a.limit, say=lambda m: print(m, flush=True), stop=lambda: bool(stopped))
    print(json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
