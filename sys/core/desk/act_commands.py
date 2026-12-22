# SPDX-License-Identifier: Apache-2.0 AND MIT
# Copyright 2026 A.U.R.O.R.A. Project
# Contains code adapted from a third-party project under the MIT License — see THIRD_PARTY_NOTICES.md.
"""The command lines a planner may write to act on a desktop window (N178 step 3), parsed and bounded.

One command per line:
  press #N              press (activate) element N of the table          type #N "text"   type text into element N
  focus #N              move the focus to element N                      key ctrl+s       a key or a combination
  scroll up|down [N]    scroll the focused area (N steps, default 3)     wait MS          wait up to 10 s
  say "text"            tell the person something                         done "text"      the task is finished
Anything else is refused (`Rejected`), never guessed. Pixels are not a verb here: the table's numbers are the targets.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

VERBS = ("press", "focus", "type", "key", "scroll", "wait", "say", "done")
ELEMENT_VERBS = ("press", "focus", "type")
ALIASES = {"click": "press", "premi": "press", "clicca": "press", "scrivi": "type", "tasto": "key", "hotkey": "key",
           "attendi": "wait", "fatto": "done", "di'": "say", "dici": "say"}
MAX_TYPE_CHARS = 2000
MAX_SAY_CHARS = 400
MAX_WAIT_MS = 10_000
MAX_SCROLL = 20
MAX_ELEMENT = 100_000
KEYS = {"ctrl", "alt", "shift", "meta", "super", "enter", "return", "tab", "esc", "escape", "space", "backspace",
        "delete", "del", "home", "end", "pageup", "pagedown", "up", "down", "left", "right", "insert"} | \
       {f"f{i}" for i in range(1, 13)}
_ELEMENT = re.compile(r"^#(\d{1,6})\s*(.*)$", re.S)


@dataclass
class Command:
    verb: str
    element: int | None = None
    text: str = ""
    keys: tuple[str, ...] = ()
    amount: int = 0
    line: str = field(default="", repr=False)


@dataclass
class Rejected:
    line: str
    why: str


def _num(s: str) -> bool:
    """ASCII digits only: «²» or «٣» pass str.isdigit() but not int() (review: a plan must never crash the parser)."""
    return s.isascii() and s.isdecimal()


def _string(rest: str, cap: int) -> str | None:
    rest = rest.strip()
    if not (len(rest) >= 2 and rest[0] == rest[-1] == '"'):
        return None
    try:
        s = json.loads(rest)
    except ValueError:
        return None
    return s if isinstance(s, str) and len(s) <= cap else None


def parse_line(line: str) -> Command | Rejected | None:
    """One planner line → a Command, a Rejected with the reason, or None for a blank or comment line."""
    s = line.strip()
    if not s or s.startswith("//"):
        return None
    head, _, rest = s.partition(" ")
    verb = ALIASES.get(head.lower(), head.lower())
    if verb not in VERBS:
        return Rejected(s, f"unknown command «{head}»")
    if verb in ELEMENT_VERBS:
        m = _ELEMENT.match(rest.strip())
        if not m or not (1 <= int(m.group(1)) <= MAX_ELEMENT):
            return Rejected(s, "needs an element number (#N) from the table")
        n, tail = int(m.group(1)), m.group(2).strip()
        if verb == "type":
            text = _string(tail, MAX_TYPE_CHARS)
            if text is None:
                return Rejected(s, f'type needs "text" in quotes (at most {MAX_TYPE_CHARS} characters)')
            return Command("type", element=n, text=text, line=s)
        if tail:
            return Rejected(s, f"{verb} takes only the element number")
        return Command(verb, element=n, line=s)
    if verb == "key":
        keys = tuple(k for k in rest.strip().lower().split("+") if k)
        if not keys or any(k not in KEYS and not (len(k) == 1 and k.isprintable()) for k in keys):
            return Rejected(s, "key needs a key or a combination such as ctrl+s")
        return Command("key", keys=keys, line=s)
    if verb == "scroll":
        parts = rest.split()
        if not parts or parts[0] not in ("up", "down", "su", "giu", "giù") or len(parts) > 2:
            return Rejected(s, "scroll up|down [steps]")
        amount = int(parts[1]) if len(parts) == 2 and _num(parts[1]) else 3
        if len(parts) == 2 and not _num(parts[1]) or not 1 <= amount <= MAX_SCROLL:
            return Rejected(s, f"scroll steps from 1 to {MAX_SCROLL}")
        return Command("scroll", text="up" if parts[0] in ("up", "su") else "down", amount=amount, line=s)
    if verb == "wait":
        r = rest.strip()
        if not _num(r) or not 0 < int(r) <= MAX_WAIT_MS:
            return Rejected(s, f"wait takes milliseconds up to {MAX_WAIT_MS}")
        return Command("wait", amount=int(r), line=s)
    text = _string(rest, MAX_SAY_CHARS)                  # say / done
    if text is None:
        return Rejected(s, f'{verb} needs "text" in quotes')
    return Command(verb, text=text, line=s)


def parse(plan: str) -> list[Command | Rejected]:
    return [c for c in (parse_line(x) for x in plan.splitlines()) if c is not None]
