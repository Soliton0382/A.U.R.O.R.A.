# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖥️ What Aurora knows how to do on a desktop, readable from the chat (N157 phase A; the owner, 26 Nov: «se le chiedo
una cosa che dovrebbe passare da azioni sul PC, lo capisca»).

The chat's agent gets `desktop_skills`: the procedures of the general library (sys/core/desk/library, signed with the
code), each with its program, values and steps in plain words. READ ONLY: phase A acts on nothing — doing a procedure
on the owner's desktop is phase C (a root verifier, a code, a brake), not built yet, and the tool says so. The
owner's personal drafts (~/.local/state/aurora-desk, his alone, 0700) are not visible to aurora-api by design; the ones
the owner approved for themselves (root's folder /var/lib/aurora-desk-public/users/<uid>, readable, written by root
alone: aurora-root desk approve) are, with their per: ids — the general ones come with the code (owner, 2 Dec)."""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import sys_config, sys_context

NAME = "desktop_skills"
LIBRARY = Path(__file__).resolve().parents[1] / "desk" / "library"
APPROVED = Path("/var/lib/aurora-desk-public/users")


def _owner_approved() -> Path:
    """The owner's approved ones (the repository's owner, for now: N177 brings each user's own)."""
    return APPROVED / str(Path(__file__).resolve().parents[3].stat().st_uid)
WANTS = re.compile(r"desktop|scrivania|\bpc\b|computer|programm|applicazion|\bapp\b|finestr|apri\b|salva|kate|kcalc|"
                   r"calcolatrice|blocco note|notepad|libreoffice|writer|dolphin|terminale|konsole|remmina|clicca|"
                   r"procedur|insegnat|impara|sai (?:usare|fare)|cosa sai", re.I)
LIMIT_NOTE = ("To do one, use desk_run (the owner approves on his phone; for now it runs on the virtual desktop shown "
              "in a window of his screen, N157 stage 4a).")

TOOL = {"name": NAME, "description": (
    "What Aurora knows how to do on a computer's desktop (programs she learned from demonstrations: Kate, KCalc, "
    "Notepad…): without `id`, the list; with `id`, one procedure's values and steps in plain words; with `query`, "
    "a search by meaning of what she can do and of how it is done according to the programs' manuals on this "
    "computer (N179: «procedure» = she can do it, «from the manual» = she knows how, not learned). Read only. "
    + LIMIT_NOTE),
    "input_schema": {"type": "object", "properties": {
        "id": {"type": "string", "description": "a procedure's id from the list, to see its steps"},
        "query": {"type": "string", "description": "what the person wants to do on the computer, in their words"}}}}


def procedures(root: Path = LIBRARY, personal: Path | None = None) -> list[dict]:
    out = []
    mine = personal if personal is not None else (_owner_approved() if root == LIBRARY else None)
    files = sorted(root.rglob("*.json")) if root.is_dir() else []
    files += sorted(mine.rglob("*.json")) if mine is not None and mine.is_dir() else []
    for f in files:
        try:
            p = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out.append(p)
    return out


def _describe(step: dict) -> str:
    from desk.app import explain                     # plain words, the same as Aurora Desktop's own preview
    return explain.describe(step)


def listing(root: Path = LIBRARY) -> str:
    ps = procedures(root)
    if not ps:
        return "No procedure learned yet.\n" + LIMIT_NOTE
    rows = [f"- {p['id']}: {(p.get('title') or {}).get('it', '')} — {p.get('os')}, {(p.get('program') or {}).get('name')}"
            f" (values: {', '.join(p.get('params', {})) or 'none'})" for p in ps]
    return f"{len(ps)} procedures:\n" + "\n".join(rows) + "\n" + LIMIT_NOTE


def detail(pid: str, root: Path = LIBRARY) -> str:
    p = next((x for x in procedures(root) if x.get("id") == pid), None)
    if p is None:
        return f"ERROR: no procedure «{pid}»; the list has: " + ", ".join(x.get("id", "?") for x in procedures(root))
    prog = p.get("program") or {}
    vals = "; ".join(f"{k} ({v.get('kind')}{', max ' + str(v['max']) if v.get('max') else ''})"
                     for k, v in p.get("params", {}).items()) or "none"
    steps = "\n".join(f"{s['n']}. {_describe(s)} [{s.get('class', '')}]" for s in p.get("steps", []))
    return (f"{p['id']}: {(p.get('title') or {}).get('it', '')}\nprogram: {prog.get('name')} ({p.get('os')}), "
            f"versions {prog.get('versions')}\nvalues: {vals}\nsteps:\n{steps}\n{LIMIT_NOTE}")


def offered(cfg: sys_config.Config, goal: str) -> list[dict]:
    """When the request speaks of the desktop, its programs or what she learned; never in the anonymous chat."""
    if sys_context.anonymous_now() or not WANTS.search(goal or ""):
        return []
    return [TOOL]


def agent_call(agent, a: dict) -> str:
    if sys_context.anonymous_now():
        return f"ERROR: {NAME} is not available in the anonymous chat"
    pid, query = str(a.get("id") or "").strip(), str(a.get("query") or "").strip()
    if query and not pid:
        model = getattr(agent, "_model", None)
        return search(query[:300], getattr(agent, "cfg", None), model() if model else None)
    return detail(pid) if pid else listing()


def search(query: str, cfg: sys_config.Config | None = None, model=None) -> str:
    """N179: the actions' memory asked by meaning (kno_actions), programs not on this computer left out; the agent's
    own model judges which of the closest really do what was asked (B3; no model: the closest, said not checked)."""
    from . import kno_action_words, kno_actions
    from .mdl_remote import RemoteEmbedder, RemoteReranker
    cfg = cfg or sys_config.get()
    try:
        hits = kno_actions.search(query, RemoteEmbedder(cfg), RemoteReranker(cfg), cfg,       # flat: the router of
                                  installed=kno_actions.installed_here, k=kno_actions.SHOWN)  # B5 lost (M394)
    except Exception as e:                              # noqa: BLE001 — the models' service down: said, not hidden
        return f"ERROR: the actions' memory could not be searched now ({type(e).__name__}); use the list instead"
    return kno_actions.answer(hits, kno_action_words.judge(model, query, hits) if model is not None else None)
