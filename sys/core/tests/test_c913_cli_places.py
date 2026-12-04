# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C913 (PRED_C913 04c6e5f9, M452): a command-line program's options beside the desktop programs' actions — a pool of
their own, 2 of the 8 places when the request names no program, 4 when it is phrased for a terminal, none when it
names a desktop program. An invented store: 12 desktop actions that outscore 3 options."""
from types import SimpleNamespace

import numpy as np

from aurora import kno_actions as K


def _store(monkeypatch):
    rows = [SimpleNamespace(text=f"dolphin — copia {i}", extra={"program": "dolphin", "source": ["manuale"]})
            for i in range(12)]
    rows += [SimpleNamespace(text=f"cp: option {o}", extra={"program": "cp", "source": ["help"]})
             for o in ("-r", "-a", "-v")]
    vec = np.array([[1.0, 0.0]] * 12 + [[0.2, 1.0]] * 3, dtype=np.float32)
    monkeypatch.setattr(K, "load", lambda cfg=None: (rows, vec))
    emb = SimpleNamespace(encode_queries=lambda qs: [[1.0, 0.0]])
    rer = SimpleNamespace(score=lambda pairs: [0.9 if t.startswith("dolphin") else 0.1 for _, t in pairs])
    return emb, rer


def _cli(hits):
    return sum(h["program"] == "cp" for h in hits)


def test_two_places_when_no_program_is_named(monkeypatch):
    emb, rer = _store(monkeypatch)
    hits = K.search("copia una cartella con tutto", emb, rer, k=8)
    assert len(hits) == 8 and _cli(hits) == 2 and [h["score"] for h in hits] == sorted([h["score"] for h in hits])[::-1]


def test_four_places_for_a_terminal_request_and_none_when_a_desktop_program_is_named(monkeypatch):
    emb, rer = _store(monkeypatch)
    assert _cli(K.search("da terminale copia una cartella", emb, rer, k=8)) == 3      # all three there are
    assert _cli(K.search("copia la cartella con cp -r e poi | ls", emb, rer, k=8)) == 3
    assert _cli(K.search("in dolphin copia una cartella", emb, rer, k=8)) == 0
    assert K._cli_places("lancia uno script bash", []) == K.CLI_TERMINAL


def test_the_router_s_filter_leaves_the_command_line_pool(monkeypatch):
    emb, rer = _store(monkeypatch)
    hits = K.search("copia una cartella con tutto", emb, rer, k=8, programs={"dolphin"})
    assert _cli(hits) == 2
