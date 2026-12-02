# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part B, giro 5 (PRED_N179_B5 1b806daf): first the manual, then the action.

The owner (3 Dec): «una volta che aurora capisce che deve usare il PC … conviene mettere un router specifico … che
indirizzi le richieste verso il manuale più opportuno». One text per program (its launcher's role and description, a
sample of the requests written for its tasks, its sections' titles); the reranker orders all of them (a few dozen),
the first ones installed are kept, the KDE fundamentals always (they hold for every KDE program); then the actions are
searched among those programs only. Aurora's main router is not involved: this is the desktop's own.
Measured in M394: it picks the right program for 41 of 50 fresh requests (the flat search has it among its first 3 for
47), so the chat's tool stays flat; kept only behind the API's `route` flag, for the next attempt.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import kno_actions, sys_config

PICK = 2                                 # programs kept by the router, besides ALWAYS
ALWAYS = ("fundamentals",)
MAX_TEXT = 1500
ASKS_CHARS = 900


def _file(cfg) -> Path:
    return kno_actions.folder(cfg) / "programs.json"


def program_text(program: str, card: dict, role=kno_actions.role, about=None) -> str:
    about = about or (lambda p: kno_actions.role(p, fields=("Comment[it]",)))
    asks, titles = [], []
    for sec in card.get("sections", []):
        t = sec.get("section", "").split(" › ")[-1]
        if t and t not in titles:
            titles.append(t)
        for x in sec.get("tasks", []) + sec.get("shortcuts", []):
            if x.get("asks"):
                asks.append(x["asks"][0])
    said = "; ".join(asks)[:ASKS_CHARS]
    head = " — ".join(x for x in (program, role(program), about(program)) if x)
    return f"{head}. Si chiede: {said}. Sezioni: {'; '.join(titles)}"[:MAX_TEXT]


def write(cards: list[tuple[str, dict]], cfg: sys_config.Config | None = None) -> int:
    docs = [{"program": c["program"], "os": os_, "text": program_text(c["program"], c)} for os_, c in cards
            if c.get("sections")]
    f = _file(cfg)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(docs, ensure_ascii=False), encoding="utf-8")
    tmp.replace(f)
    return len(docs)


def route(query: str, reranker, cfg: sys_config.Config | None = None, installed=None,
          pick: int = PICK) -> list[str] | None:
    """The programs whose manuals to search (the first `pick` installed, and ALWAYS); None = no program texts yet."""
    try:
        docs = json.loads(_file(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    docs = [d for d in docs if installed is None or installed(d["program"])]
    if not docs or not query.strip():
        return None
    scores = reranker.score([(query, d["text"]) for d in docs])
    ranked = [d["program"] for d, _ in sorted(zip(docs, scores), key=lambda x: -float(x[1]))]
    return ranked[:pick] + [p for p in ALWAYS if p not in ranked[:pick] and p in ranked]


def search(query: str, embedder, reranker, cfg: sys_config.Config | None = None, installed=None,
           k: int = kno_actions.SHOWN) -> tuple[list[dict], list[str] | None]:
    """The actions of the routed programs (the procedures always); flat when there is nothing to route by."""
    picked = route(query, reranker, cfg, installed)
    hits = kno_actions.search(query, embedder, reranker, cfg, installed=installed, k=k,
                              programs=set(picked) if picked else None)
    return hits, picked
