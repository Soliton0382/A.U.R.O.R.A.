# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part B, giro 3 (PRED_N179_B3 d36c2e56): the words people use, and a judge of what fits.

- asks: for each task and shortcut of a card, a model writes a few requests as a person would type them («fai il seno
  di un angolo» for KCalc's «Sin»). They go only into the text the action is FOUND by; the steps stay the ones
  anchored to their section. A card comes from a public manual, so the admin may use a cloud model (the owner, 2 Dec).
- judge: the agent's own model reads the request and the closest actions and says which of them really do what is
  asked; none = «not known». Strict since B4 (PRED_N179_B4 37fa37f2): «none» decided first, at most 2 kept, each
  with what the request and the action act on, kept only when the same. It replaces a threshold on the reranker's score, which does not separate the two (C836).
"""
from __future__ import annotations

import json
import re

from . import sys_log

ASKS = """These are things the program «{program}» ({role}) does, from its manual's section «{section}».
For EACH numbered item write {n} short requests a person could type to a computer assistant to get exactly that done:
everyday words and synonyms, in Italian, as varied as you can, without inventing what the item does not do.
Answer with one JSON object and nothing else: {{"asks": [["...", "..."], ...]}} — one list per item, in order.

{items}"""
JUDGE = """A person asked a computer assistant: «{query}»
These actions were found in the programs' manuals of this computer:
{items}
Be strict. First decide whether NONE of them does what the person asked: that is the usual case when the request needs
a program that is not in the list. Then keep at most 2, and only an action that does the very thing asked to the very
thing asked: a file is not an open document, a photo is not a page, making something is not showing it, a similar name
is not the same game, a setting is not the action. For each one kept, say what the request acts on and what the action
acts on, and whether they are the same.
Answer with one JSON object and nothing else:
{{"none": true or false, "fit": [{{"n": number, "asked": "...", "does": "...", "same": true or false}}]}}"""
PER_ITEM = 3
KEEP = 2                                # B4: the strict judge keeps at most this many
TEXT = 500                              # B6: each action as the judge reads it (was 300: its requests cut)
MAX_ASK = 120


def _json(text) -> dict | None:
    text = text if isinstance(text, str) else getattr(text, "answer", "")
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        d = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def section_asks(model, program: str, role: str, sec: dict) -> int:
    """The requests for one section of a card, written into its tasks and shortcuts («asks»); how many items got them.
    A wrong answer (not JSON, a list of another length) leaves the section as it was."""
    items = [(t, f"{t['task']}: " + " ; ".join(t["how"])) for t in sec.get("tasks", []) if not t.get("asks")]
    items += [(s, f"{s['does']} ({s['keys']})") for s in sec.get("shortcuts", []) if not s.get("asks")]  # B8: new only
    if not items:
        return 0
    out = model.complete("", ASKS.format(program=program, role=role or "?", section=sec.get("section", ""),
                                         n=PER_ITEM, items="\n".join(f"{i}. {d}" for i, (_, d) in enumerate(items, 1))),
                         200 + 120 * len(items))
    asks = (_json(out) or {}).get("asks")
    if not isinstance(asks, list) or len(asks) != len(items):
        return 0
    for (it, _), a in zip(items, asks):
        it["asks"] = [str(x).strip()[:MAX_ASK] for x in (a if isinstance(a, list) else []) if str(x).strip()][:PER_ITEM]
    return len(items)


def card_asks(model, card: dict, role: str, workers: int = 1) -> dict:
    """Every section of a card; one failing never loses the others. Says how many sections and items got requests."""
    from concurrent.futures import ThreadPoolExecutor
    log = sys_log.get_logger("manuals")

    def one(sec):
        try:
            return section_asks(model, card["program"], role, sec)
        except Exception as e:                          # noqa: BLE001 — said in the log, the section left as it was
            log.warning("asks %s, %s: %s", card["program"], sec.get("section"), e)
            return 0
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 8))) as pool:
        done = list(pool.map(one, card.get("sections", [])))
    card["asks"] = {"sections": sum(1 for d in done if d), "items": sum(done)}
    return card["asks"]


def judge(model, query: str, hits: list[dict]) -> list[int] | None:
    """The indices of the hits that do what was asked ([] = none); None when the model gave no usable answer."""
    if not hits:
        return []
    items = "\n".join(f"{i}. {h['text'][:TEXT]}"                 # B6: its program, role, task, steps and requests
                      for i, h in enumerate(hits, 1))
    try:
        out = model.complete("", JUDGE.format(query=query[:300], items=items), 300)
    except Exception as e:                              # noqa: BLE001 — no judge: the caller says «not checked»
        sys_log.get_logger("manuals").warning("judge: %s", e)
        return None
    d = _json(out)
    if d is None or not isinstance(d.get("fit", []), list):
        return None
    if d.get("none") is True:
        return []
    kept = []                                           # B4: only what acts on the same thing, at most KEEP, in order
    for f in d.get("fit", []):
        n = f.get("n") if isinstance(f, dict) else None
        if isinstance(n, (int, float)) and 1 <= int(n) <= len(hits) and f.get("same") is True and int(n) - 1 not in kept:
            kept.append(int(n) - 1)
    return kept[:KEEP]
