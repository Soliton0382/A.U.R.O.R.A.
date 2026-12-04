# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Ideas to improve Aurora (owner, 2026-10-06: "a section with ticks and a notes field, so a request for an improvement
is written in a form we can take into consideration").

Each idea: the areas it touches (ticks), its kind (new feature, improvement, simpler, faster, a fix), a priority, a
title and the owner's words; then a state the owner and the developer move along (new → considered → planned → done,
or no, with a note why). Kept per user in their state folder (ideas.json): the owner's words never go to the repository,
and the file is sealed with the user's key (N64; a file of before is read as it is and sealed at the next change).
as_markdown() is the request as a developer reads it.
"""
from __future__ import annotations

import json
import time
import uuid

from . import sys_config, sys_seal

AREAS = ("chat", "knowledge", "agents", "security", "health", "voice", "interface", "phone", "plugins", "speed", "other")
KINDS = ("feature", "improve", "simpler", "faster", "fix")
PRIORITIES = ("low", "normal", "high")
STATES = ("new", "considered", "planned", "done", "no")


def _file(cfg: sys_config.Config):
    from . import sys_users_layout
    d = sys_users_layout.place(cfg, "state", cfg.user)
    d.mkdir(parents=True, exist_ok=True)
    return d / "ideas.json"


def listing(cfg: sys_config.Config) -> list[dict]:
    f = _file(cfg)
    if not f.exists():
        return []
    blob = sys_seal.read_any(cfg, f, cfg.user)          # a sealed file that does not open raises: never saved over
    try:
        return json.loads(blob)
    except ValueError:
        return []


def _save(cfg: sys_config.Config, items: list[dict]) -> None:
    sys_seal.write(cfg, _file(cfg), json.dumps(items, ensure_ascii=False, indent=1).encode("utf-8"), cfg.user, "state")


def add(cfg: sys_config.Config, spec: dict) -> dict:
    areas = [a for a in spec.get("areas") or [] if a in AREAS]
    title, text = str(spec.get("title") or "").strip()[:160], str(spec.get("text") or "").strip()[:6000]
    if not (title or text):
        raise ValueError("an idea needs a title or a few words")
    idea = {"id": uuid.uuid4().hex[:8], "at": time.time(), "areas": areas or ["other"],
            "kind": spec.get("kind") if spec.get("kind") in KINDS else "improve",
            "priority": spec.get("priority") if spec.get("priority") in PRIORITIES else "normal",
            "title": title or text[:80], "text": text, "state": "new", "note": ""}
    items = listing(cfg)
    items.insert(0, idea)
    _save(cfg, items)
    return idea


def update(cfg: sys_config.Config, iid: str, changes: dict) -> dict:
    items = listing(cfg)
    it = next((x for x in items if x["id"] == iid), None)
    if it is None:
        raise KeyError(iid)
    if "state" in changes:
        if changes["state"] not in STATES:
            raise ValueError(f"state: one of {STATES}")
        it["state"] = changes["state"]
    if "note" in changes:
        it["note"] = str(changes["note"])[:2000]
    it["changed"] = time.time()
    _save(cfg, items)
    return it


def as_markdown(it: dict) -> str:
    when = time.strftime("%d/%m/%Y", time.localtime(it["at"]))
    from .sys_lang import say                           # the labels in the reader's language (C955)
    kind, prio, areas, state, note = (say("tipo", "kind"), say("priorità", "priority"), say("aree", "areas"),
                                      say("stato", "state"), say("Nota", "Note"))
    return (f"### 💡 {it['title']}\n- {kind}: {it['kind']} · {prio}: {it['priority']} · {areas}: {', '.join(it['areas'])} · "
            f"{when} · {state}: {it['state']}\n\n{it['text']}" + (f"\n\n{note}: {it['note']}" if it.get("note") else ""))
