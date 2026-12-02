# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part A (PRED_N179_A 9162f37c, G1 G2): what a model says about a manual's section, kept only where the section
says it in so many words.

The model reads one section and answers how the program is used: tasks with their steps, shortcuts, commands,
cautions. Whatever is checkable — a key combination, a menu path, a command — must appear literally in that section
(case, spaces and the menu arrow aside), or the line is dropped and counted: Evidentia's rule, always the source. A
task with one step that does not hold is dropped whole (a missing step makes a wrong procedure). Prose with nothing
checkable in it stays, with its section.
"""
from __future__ import annotations

import re

MODS = r"(?:Ctrl|Control|Alt|AltGr|Shift|Maiusc|Meta|Super|Cmd|Fn)"
SHORTCUT = re.compile(rf"\b{MODS}(?:\s*\+\s*[\w\-/.,;'=\[\]]+)+", re.I)
MENU = re.compile(r"[^\n›>]{1,60}(?:\s*(?:›|->|=>|>)\s*[^\n›>]{1,60})+")
CODE = re.compile(r"`([^`\n]{1,200})`")
ARROWS = re.compile(r"\s*(?:›|->|=>|>)\s*")


def norm(s: str) -> str:
    """Lower case, one space, «+» and the menu arrow without spaces around them, «…» and «...» the same."""
    s = s.replace("…", "...").replace(" ", " ")
    s = ARROWS.sub("›", s)
    s = re.sub(r"\s*\+\s*", "+", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return re.sub(r"\bcontrol\b", "ctrl", s)


def checkable(text: str) -> list[str]:
    """The pieces of a line that the section must contain: shortcuts, menu paths, commands in backticks."""
    out = [m.group(0) for m in SHORTCUT.finditer(text)]
    out += [m.group(1) for m in CODE.finditer(text)]
    for m in MENU.finditer(CODE.sub(" ", text)):
        parts = [p.strip(" .,;:«»\"'") for p in ARROWS.split(m.group(0))]
        parts = [p.split(":")[-1].strip() for p in parts if p]
        if len(parts) >= 2 and all(0 < len(p) <= 60 for p in parts):
            out.append(" › ".join(parts))
    return out


def holds(text: str, section: str) -> bool:
    sec = norm(section)
    return all(norm(piece) in sec for piece in checkable(text))


def anchor(answer: dict, section: str) -> tuple[dict, list[str]]:
    """The answer with only the lines the section bears out; and the dropped ones, said."""
    kept: dict = {"tasks": [], "shortcuts": [], "commands": [], "cautions": []}
    dropped: list[str] = []
    if not isinstance(answer, dict):
        return kept, ["the answer is not an object"]
    sec = norm(section)
    for t in answer.get("tasks") or []:
        if not isinstance(t, dict) or not isinstance(t.get("task"), str):
            continue
        how = [h for h in (t.get("how") or []) if isinstance(h, str) and h.strip()]
        bad = [h for h in how if not holds(h, section)]
        if bad or not how:
            dropped.append(f"task {t['task'][:80]!r}: " + (f"{bad[0][:80]!r} not in the section" if bad else "no steps"))
            continue
        kept["tasks"].append({"task": t["task"].strip(), "how": [h.strip() for h in how]})
    for s in answer.get("shortcuts") or []:
        keys = s.get("keys") if isinstance(s, dict) else None
        if isinstance(keys, str) and keys.strip() and norm(keys) in sec and isinstance(s.get("does"), str):
            kept["shortcuts"].append({"keys": keys.strip(), "does": s["does"].strip()})
        else:
            dropped.append(f"shortcut {str(keys)[:40]!r} not in the section")
    for c in answer.get("commands") or []:
        cmd = c.get("cmd") if isinstance(c, dict) else None
        if isinstance(cmd, str) and cmd.strip() and norm(cmd) in sec and isinstance(c.get("does"), str):
            kept["commands"].append({"cmd": cmd.strip(), "does": c["does"].strip()})
        else:
            dropped.append(f"command {str(cmd)[:40]!r} not in the section")
    for c in answer.get("cautions") or []:
        if isinstance(c, dict) and isinstance(c.get("what"), str) and holds(c["what"], section):
            kept["cautions"].append({"what": c["what"].strip(), "why": str(c.get("why") or "").strip()})
        elif isinstance(c, dict):
            dropped.append(f"caution {str(c.get('what'))[:60]!r} not in the section")
    return kept, dropped
