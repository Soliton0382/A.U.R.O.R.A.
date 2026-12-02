# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part B, giro 8 (PRED_N179_B8 2deb94e7): the second reading of a manual — the tasks the first one missed.

M395: with a strong judge what is left is the cards (7 of 50 tasks were in no card). Each section «of use» is read
again with the tasks already taken from it in view; the model writes only the ones the section explains and that are
missing; the same anchoring as the first reading (a step not written in the section = the task dropped). Requests «as a
person would type them» are then written for the new ones only (kno_action_words.card_asks skips the ones that have
them).
"""
from __future__ import annotations

import re
import time

from . import kno_manual_anchor, kno_manual_extract, sys_log

MORE = """You read one section of the manual of the program «{program}». These tasks were already taken from it:
{have}
Write ONLY the tasks this section explains that are NOT in that list (a person's aim and how the section says to do
it), and the key combinations it gives that are not there. Nothing the section does not say; an empty list when
nothing is missing. Copy menu paths (with «›»), keys and buttons exactly as the section writes them.
Answer with one JSON object and nothing else:
{{"tasks": [{{"task": "...", "how": ["..."]}}], "shortcuts": [{{"keys": "...", "does": "..."}}]}}

Section «{title}» ({path}):
{text}"""


def _n(s: str) -> str:
    return " ".join(re.sub(r"[^\w+]", " ", s.lower()).split())


def section_more(model, program: str, sec, have: dict) -> tuple[list, list, list]:
    """New tasks and shortcuts of one section (anchored, not already had), and what was dropped."""
    tasks, keys, dropped = [], [], []
    known_t = {_n(t["task"]) for t in have.get("tasks", [])}
    known_k = {(_n(s["keys"]), _n(s["does"])) for s in have.get("shortcuts", [])}
    listed = "\n".join(f"- {t['task']}" for t in have.get("tasks", [])) or "- (none)"
    for part in kno_manual_extract._parts(sec.text):
        out = model.complete("", MORE.format(program=program, have=listed[:4000], title=sec.title,
                                             path=" › ".join(sec.path), text=part), kno_manual_extract.MAX_TOKENS)
        answer = kno_manual_extract._json(out if isinstance(out, str) else getattr(out, "answer", ""))
        if answer is None:
            dropped.append("the answer was not JSON")
            continue
        kept, bad = kno_manual_anchor.anchor({"tasks": answer.get("tasks"), "shortcuts": answer.get("shortcuts")}, part)
        dropped += bad
        for t in kept["tasks"]:
            if _n(t["task"]) not in known_t:
                known_t.add(_n(t["task"]))
                tasks.append(t)
        for s in kept["shortcuts"]:
            if (_n(s["keys"]), _n(s["does"])) not in known_k:
                known_k.add((_n(s["keys"]), _n(s["does"])))
                keys.append(s)
    return tasks, keys, dropped


def card_more(model, card: dict, sections: list, workers: int = 1) -> dict:
    """Every section «of use» read again; the new lines added to the card, in the manual's order."""
    from concurrent.futures import ThreadPoolExecutor
    log = sys_log.get_logger("manuals")
    t0 = time.monotonic()
    by_sid = {s.get("sid"): s for s in card.get("sections", [])}
    use = [s for s in sections if s.use and s.text.strip()]

    def one(s):
        try:
            return s, section_more(model, card["program"], s, by_sid.get(s.sid, {}))
        except Exception as e:                          # noqa: BLE001 — one section failing never loses the others
            log.warning("more %s, %s: %s", card["program"], s.title, e)
            return s, ([], [], [f"failed: {type(e).__name__}"])
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 8))) as pool:
        done = list(pool.map(one, use))
    added = added_k = 0
    order = {s.sid: i for i, s in enumerate(sections)}
    for s, (tasks, keys, _) in done:
        if not tasks and not keys:
            continue
        sec = by_sid.get(s.sid)
        if sec is None:
            sec = {"section": " › ".join(s.path), "sid": s.sid, "tasks": [], "shortcuts": [], "commands": [],
                   "cautions": [], "dropped": []}
            by_sid[s.sid] = sec
            card.setdefault("sections", []).append(sec)
        sec["tasks"] += [dict(t, second=True) for t in tasks]
        sec["shortcuts"] += [dict(k, second=True) for k in keys]
        added, added_k = added + len(tasks), added_k + len(keys)
    card["sections"].sort(key=lambda x: order.get(x.get("sid"), 1 << 30))
    card["tasks"] = sum(len(x.get("tasks", [])) for x in card["sections"])
    card["more"] = {"tasks": added, "shortcuts": added_k, "asked": len(use),
                    "dropped": sum(len(d[2]) for _, d in done), "seconds": round(time.monotonic() - t0, 1)}
    return card["more"]
