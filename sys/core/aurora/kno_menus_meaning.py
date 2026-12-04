# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part D (PRED_N179_D 2c39bd66, C860): the merge of a program's own items (menus, context menus, toolbars,
settings) with the manuals' actions by meaning, not by words only.

Measured on 60 pairs from the bench's data, labelled by hand before any score was computed (30 the same action, 30
not): the reranker already used by the actions' search separates them best (the encoder's cosine 52/60 at its best
threshold, the reranker 53/60, the reranker with the keys' conflict 54/60).
- a merge found by words (kno_menus' rules) is kept unless the item's keys and the task's keys are both given and
  differ (KPat's «Nuova partita…» Ctrl+Shift+N is not the manual's Ctrl+N), or the reranker finds them unlike both
  ways (below KEEP);
- an item no rule joined is joined to the closest manual action of its program (the encoder's first CANDIDATES,
  then the reranker) when the reranker scores them at least JOIN: «Chiudi gli orfani» is the manual's «Chiudi
  orfani».
Measured after (M431) on two fresh samples of part C's menu bar: wrong merges 3/40 and 3/40 (before: 3/40), a manual's
action worded otherwise among 30 new items 5 and 6 (before: about 4), and on giro 8 one right answer lost
(KWalletManager's «Chiudi tutti i portafogli» joined to «chiudere tutti i file aperti»): C860 is not fixed by it, the
API's rebuild does not use it (kno_actions.rebuild's `reranker` stays None there).
"""
from __future__ import annotations

import numpy as np

KEEP = 0.5          # max of both directions; the labelled merges: right ones ≥ 0.667, the Alt+1 one 0.447
MARGIN = 0.3        # an item joined by words to several tasks keeps those within MARGIN of its best (not measured
                    # on the labelled pairs, which have one task each: measured on the third sample, M431)
JOIN = 0.95         # the labelled new items: the same ≥ 0.963, the closest different one 0.799; on the second
                    # sample a join at ≥ 0.95 was still wrong (Gwenview's «Anteprima di stampa» → «vedere le anteprime
                    # dei file»): not lowered
CANDIDATES = 5


def item_text(path: list, keys: str = "", tip: str = "") -> str:
    leaf = str(path[-1]).replace("&", "").rstrip(".… ")
    return f"{leaf} — {' › '.join(path)}" + (f" ({keys})" if keys else "") + (f" — {tip}" if tip else "")


def action_text(g: dict) -> str:
    return (g["title"] + ". " + " ; ".join(g["how"]))[:400]


def conflict(item_keys: set, task_keys: set) -> bool:
    return bool(item_keys and task_keys and not item_keys & task_keys)


class Meaning:
    """The scores, from the search's own models: `embedder.encode_documents`, `reranker.score([(a, b)])`."""

    def __init__(self, embedder, reranker):
        self.embedder, self.reranker = embedder, reranker

    def alike(self, pairs: list[tuple[str, str]]) -> list[float]:
        if not pairs:
            return []
        a = self.reranker.score(pairs)
        b = self.reranker.score([(y, x) for x, y in pairs])
        return [max(float(x), float(y)) for x, y in zip(a, b)]

    def nearest(self, items: list[tuple[str, set]], groups: list[dict], fams: list[set]) -> list[tuple[int, float]]:
        """For each (item text, its programs' families): the closest group of those families and the reranker's score
        of the pair; (-1, 0.0) when no group of its families exists."""
        if not items or not groups:
            return [(-1, 0.0)] * len(items)
        gv = np.asarray(self.embedder.encode_documents([action_text(g) for g in groups]), dtype=np.float32)
        iv = np.asarray(self.embedder.encode_documents([t for t, _ in items]), dtype=np.float32)
        gv /= np.linalg.norm(gv, axis=1, keepdims=True) + 1e-9
        iv /= np.linalg.norm(iv, axis=1, keepdims=True) + 1e-9
        cands = []
        for k, (text, fam) in enumerate(items):
            ok = np.array([bool(f & fam) for f in fams])
            if not ok.any():
                cands.append([])
                continue
            sims = np.where(ok, gv @ iv[k], -9.0)
            cands.append([int(j) for j in np.argsort(-sims)[:CANDIDATES] if ok[j]])
        pairs = [(items[k][0], action_text(groups[j])) for k, js in enumerate(cands) for j in js]
        scores = iter(self.reranker.score(pairs) if pairs else [])
        out = []
        for js in cands:
            best = max(((float(next(scores)), j) for j in js), default=(0.0, -1))
            out.append((best[1], best[0]))
        return out
