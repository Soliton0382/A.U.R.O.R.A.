# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Clients of aurora-models with the same interface as the local encoder and re-ranker,
so that sol_index and sol_search work unchanged against the service."""
from __future__ import annotations

from typing import Sequence

import httpx
import numpy as np

from . import sys_config

DOC_PART = 32


class _Client:
    """aurora-models is asked at the first use, not when the client is made: a page that only reads (the chat's
    history, the calendar) does not need the models, and with aurora-models restarting it showed nothing (C208)."""
    def __init__(self, cfg: sys_config.Config | None = None):
        self.cfg = cfg or sys_config.get()
        self.url = f"http://{self.cfg['AURORA_MODELS_HOST']}:{self.cfg['AURORA_MODELS_PORT']}"
        self._info: dict | None = None

    @property
    def info(self) -> dict:
        if self._info is None:
            info = httpx.get(self.url + "/health", timeout=10).json()
            if info.get("status") != "ok":
                raise RuntimeError(f"aurora-models is not ready: {info}")
            self._info = info
        return self._info


def ready(cfg: sys_config.Config | None = None, timeout: float = 5) -> bool:
    """aurora-models answers «ok» now (C1062: a job started while the installer or a restart had it down failed with
    «Connection refused» and an ERROR in a clean log; such a job waits for the next round instead)."""
    c = cfg or sys_config.get()
    try:
        r = httpx.get(f"http://{c['AURORA_MODELS_HOST']}:{c['AURORA_MODELS_PORT']}/health", timeout=timeout)
        return r.json().get("status") == "ok"
    except (httpx.HTTPError, ValueError, AttributeError):
        return False


class RemoteEmbedder(_Client):
    @property
    def name(self) -> str:
        return self.info["encoder"]

    @property
    def dim(self) -> int:
        return self.info["dim"]

    def _embed(self, texts: Sequence[str], kind: str) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float16)
        r = httpx.post(self.url + "/embed", json={"texts": list(texts), "kind": kind}, timeout=600)
        r.raise_for_status()
        return np.asarray(r.json()["vectors"], dtype=np.float16)

    def encode_documents(self, texts: Sequence[str]) -> np.ndarray:
        # in parts: on a small CPU one request of the index's 256 passages ran past the 600 s timeout (a real Windows,
        # 2 cores, 9 Oct) and the whole import was lost; 32 at M151's 1.6 passages/s on 4 cores is 20 s, at a third
        # of that speed about a minute — and each part is a turn in aurora-models' queue (C219)
        if len(texts) <= DOC_PART:
            return self._embed(texts, "documents")
        return np.concatenate([self._embed(texts[i:i + DOC_PART], "documents") for i in range(0, len(texts), DOC_PART)])

    def encode_queries(self, texts: Sequence[str]) -> np.ndarray:
        return self._embed(texts, "queries")


class RemoteReranker(_Client):
    def score(self, pairs: Sequence[tuple[str, str]]) -> np.ndarray:
        if not pairs:
            return np.zeros(0, dtype=np.float32)
        r = httpx.post(self.url + "/rerank", json={"pairs": [list(p) for p in pairs]}, timeout=600)
        r.raise_for_status()
        return np.asarray(r.json()["scores"], dtype=np.float32)
