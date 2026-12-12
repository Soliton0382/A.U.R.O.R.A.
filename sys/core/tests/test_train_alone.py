# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The night's training answers alone (audit, 10 Nov): its shadows («train») serve the other users, so the owner's
recent turns never shape the question nor become its sources."""
from types import SimpleNamespace

from aurora import kno_shadow, kno_train


def test_the_training_asks_without_the_owners_turns(cfg, monkeypatch):
    doc = SimpleNamespace(title="Decoherence", text="x" * 500, domain="physics")
    monkeypatch.setattr(kno_train, "documents", lambda reader, n, rng: [doc])
    monkeypatch.setattr(kno_shadow, "find", lambda *a, **k: None)
    monkeypatch.setattr(kno_shadow, "add", lambda *a, **k: None)
    seen = {}

    def run(q, **kw):
        seen.update(kw)
        return SimpleNamespace(abstained=True, mode="knowledge", sources=[], text="", suggestions=[])
    llm = SimpleNamespace(complete=lambda *a: SimpleNamespace(answer="What is quantum decoherence?"))
    pipeline = SimpleNamespace(reader=None, llm=llm, run=run, search=SimpleNamespace(embedder=None, reranker=None))
    cfg.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
    kno_train.train(pipeline, cfg, lambda *a: None, 1, seed=1)
    assert seen.get("alone") is True and seen.get("remember") is False


class _Layout:
    def domains(self, section):
        return ["physics"]

    def section_of(self, dom):
        return "knowledge"

    def shards(self, section, dom):
        return ["a", "b"]

    def shard_key(self, shard):
        return shard


class _Reader:
    """Shard «a» ends right after the drawn start; shard «b» has 100 000 rows and no document start."""
    layout = _Layout()

    def __init__(self):
        self.read = 0

    def _con(self, shard):
        return SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchone=lambda: [1]))

    def iter_domain(self, dom, after=None):
        for r in range(1, 100_001):
            self.read += 1
            yield "b", r, SimpleNamespace(chunk_index=3, title="", text="", domain=dom)


def test_a_draw_stops_at_the_shard_end_not_after_the_whole_domain():
    """C-train (8 Dec): rowids restart at 1 in the next shard, so `row - start > 400` never fired and one draw read
    and unsealed the whole domain for hours, holding the run lock (every chat queued behind it)."""
    import random
    reader = _Reader()
    assert kno_train.documents(reader, 1, random.Random(1)) == []
    assert reader.read <= 20 * 401                     # n*20 draws of at most 401 rows (before: 2 million)


def test_the_training_gives_way_between_documents(cfg, monkeypatch):
    docs = [SimpleNamespace(title="T", text="x" * 500, domain="physics")] * 3
    monkeypatch.setattr(kno_train, "documents", lambda reader, n, rng: docs)
    llm = SimpleNamespace(complete=lambda *a: SimpleNamespace(answer="NONE"))
    pipeline = SimpleNamespace(reader=None, llm=llm, run=None, search=SimpleNamespace(embedder=None, reranker=None))
    cfg.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
    ways = []
    kno_train.train(pipeline, cfg, lambda *a: None, 3, seed=1, between=lambda: ways.append(1))
    assert len(ways) == 3
