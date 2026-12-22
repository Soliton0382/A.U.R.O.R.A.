# SPDX-License-Identifier: Apache-2.0 AND MIT
# Copyright 2026 A.U.R.O.R.A. Project
# Contains code adapted from a third-party project under the MIT License — see THIRD_PARTY_NOTICES.md.
# Changes: AT-SPI role names (Linux), Aurora's own numbering of the elements read on this desktop, a stale check before acting; no async store, no wire protocol.
"""The numbered element table of one application window (N178 step 2).

Aurora reads the target app's accessibility tree into a numbered table (n, role, name, value, enabled, box in screen
pixels). The planner gets it next to what it sees and acts on an element by number (`press #12`, `type #7 "ciao"`)
instead of guessing pixels. Before acting the element is read again and the action refuses when its role, name or
box changed since the table (`stale`).

Privacy: only the target app's tree is read (the reader takes one app); elements whose centre is outside the window's
frame are dropped, so nothing the person cannot see reaches a model through the table. Text is reduced to one
printable line: format characters are dropped («Se​nd» reads as «Send» for the safety filter).
"""
from __future__ import annotations

import json
import time
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Iterator

MAX_ELEMENTS = 150        # what a prompt may carry
MAX_INPUT = 300           # a list longer than this is refused outright
MAX_TEXT = 200
PROMPT_VALUE_CHARS = 60
TEXT_KEYS = ("name", "description", "value", "ancestor", "dialog")
LAYERS = ("menu", "popover", "dialog")
# AT-SPI role names (libatspi spelling, desk/app/atspi_roles.py) that can be acted on
ACTIONABLE = {"push button", "button", "toggle button", "check box", "radio button", "menu item", "check menu item",
              "radio menu item", "link", "page tab", "entry", "text", "password text", "combo box", "spin button",
              "slider", "table cell", "list item", "tree item", "push button menu", "button menu"}


def _printable(text: str) -> Iterator[str]:
    for ch in text:
        if ch.isprintable():
            yield ch
        elif unicodedata.category(ch) != "Cf":
            yield " "


def clean_text(v: Any) -> str | None:
    """One line of printable text, capped; None when empty or not a string."""
    if not isinstance(v, str):
        return None
    if not v.isprintable():
        v = "".join(_printable(v))
    return " ".join(v.split())[:MAX_TEXT] or None


def _int(v: Any) -> int | None:
    return v if type(v) is int and -(2 ** 31) <= v < 2 ** 31 else None


def quote(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def element_name(el: dict) -> str:
    return el.get("name") or el.get("ancestor") or ""


@dataclass
class ElementTable:
    app: str                      # the application the table was read from (its name)
    pid: int
    frame: tuple[int, int, int, int]   # the window: x, y, width, height in screen pixels
    elements: dict[int, dict]
    truncated: bool = False
    t: float = field(default_factory=time.monotonic)

    def get(self, n: int) -> dict | None:
        return self.elements.get(n)

    def __len__(self) -> int:
        return len(self.elements)

    def lines(self, limit: int = MAX_ELEMENTS) -> list[str]:
        """Compact prompt lines: `#2 push button "Salva" @734,144` (the centre, in window pixels)."""
        fx, fy = self.frame[0], self.frame[1]
        out = []
        for n, el in list(self.elements.items())[:limit]:
            cx, cy = el["x"] + el["w"] // 2 - fx, el["y"] + el["h"] // 2 - fy
            line = f"#{n} {el['role']}"
            name = element_name(el)
            if name:
                line += " " + quote(name[:PROMPT_VALUE_CHARS])
            value = el.get("value")
            if value and value != name:
                line += " = " + quote(value[:PROMPT_VALUE_CHARS])
            if el.get("enabled") is False:
                line += " (disabled)"
            if el.get("layer"):
                line += f" (in open {el['layer']})"
            out.append(f"{line} @{cx},{cy}")
        return out


def build(app: str, pid: int, frame: tuple[int, int, int, int], raw: list[dict]) -> ElementTable:
    """The table from the reader's raw elements (role, name, value, enabled, x, y, w, h, layer…).

    Keeps the elements whose centre lies inside the window, numbers them from 1 with open layers first, then
    actionable and enabled ones, then the rest in tree order; caps at MAX_ELEMENTS. ValueError when malformed."""
    fr = tuple(_int(v) for v in frame)
    if len(fr) != 4 or None in fr or fr[2] <= 0 or fr[3] <= 0:
        raise ValueError("invalid window frame")
    if not isinstance(raw, list) or len(raw) > MAX_INPUT:
        raise ValueError("invalid or oversized element list")
    fx, fy, fw, fh = fr
    kept = []
    for i, e in enumerate(raw):
        if not isinstance(e, dict):
            raise ValueError("invalid element")
        role = clean_text(e.get("role"))
        box = [_int(e.get(k)) for k in ("x", "y", "w", "h")]
        if role is None or None in box:
            raise ValueError("invalid element")
        x, y, w, h = box
        if w <= 0 or h <= 0 or not (fx <= x + w // 2 < fx + fw and fy <= y + h // 2 < fy + fh):
            continue                                   # not on the window: the model does not get it
        el: dict[str, Any] = {"role": role[:64], "x": x, "y": y, "w": w, "h": h}
        for k in TEXT_KEYS:
            v = clean_text(e.get(k))
            if v:
                el[k] = v
        if "value" in el and sensitive(el):
            del el["value"]                            # a password, card, code or identity field: never its content
        if e.get("enabled") is False:
            el["enabled"] = False
        if e.get("layer") in LAYERS:
            el["layer"] = e["layer"]
        rank = (0 if el.get("layer") else 1, 0 if role in ACTIONABLE and el.get("enabled", True) else 1, i)
        kept.append((rank, el))
    kept.sort(key=lambda t: t[0])
    out = {n: el for n, (_, el) in enumerate(kept[:MAX_ELEMENTS], start=1)}
    return ElementTable(clean_text(app) or "?", int(pid), fr, out, truncated=len(kept) > MAX_ELEMENTS)


SENSITIVE_ROLES = ("password text",)


def sensitive(el: dict) -> bool:
    """A field whose content never enters a table: a password role, or a name like a credential, card, code or
    identity field (the stems of desk/act_risk)."""
    from .act_risk import _SENSITIVE, ascii_name, compact, norm
    if el.get("role") in SENSITIVE_ROLES:
        return True
    names = " ".join(el.get(k, "") for k in ("name", "description", "ancestor", "dialog")).strip()
    if not names or not ascii_name(names):          # review 3, M3: no name, or letters outside plain Latin: no value
        return True
    return bool(_SENSITIVE.search(norm(names)) or _SENSITIVE.search(compact(names)))


IDENTITY = ("role", "name", "description", "ancestor", "layer", "dialog")


def identity(el: dict) -> tuple:
    """What makes an element the same one: role, name, description, ancestor, layer and whether it is enabled."""
    return tuple(clean_text(el.get(k)) or "" for k in IDENTITY) + (el.get("enabled", True) is not False,)


def find(old: dict, raw: list[dict], tolerance: int = 4) -> dict | None:
    """The element of a fresh read with the same identity as `old` and a box within `tolerance` px; None if there is
    none or more than one (an ambiguous match never acts)."""
    want = identity(old)
    hits = [e for e in raw if isinstance(e, dict) and identity(e) == want
            and all(_int(e.get(k)) is not None and abs(e[k] - old[k]) <= tolerance for k in ("x", "y", "w", "h"))]
    return hits[0] if len(hits) == 1 else None


def stale(old: dict, now: dict | None, tolerance: int = 4) -> str:
    """Why the element read again before acting is not the one in the table ("" when it is the same): every part of
    its identity is compared, then its box."""
    if now is None:
        return "the element is gone"
    if clean_text(now.get("role")) != old["role"]:
        return "its role changed"
    if (clean_text(now.get("name")) or "") != (old.get("name") or ""):
        return "its name changed"
    for k in ("description", "ancestor", "layer", "dialog"):
        if (clean_text(now.get(k)) or "") != (old.get(k) or ""):
            return f"its {k} changed"
    if (now.get("enabled", True) is not False) != (old.get("enabled", True) is not False):
        return "it was enabled or disabled"
    for k in ("x", "y", "w", "h"):
        if _int(now.get(k)) is None or abs(now[k] - old[k]) > tolerance:
            return "it moved or changed size"
    return ""


def digest(exe: str, pid: int, table: ElementTable) -> str:
    """The sha256 root binds into plan_r and plan_record (desk/verifier_plan) and the runner checks against its own copy:
    the executable, the process, the window and every numbered element, in canonical JSON."""
    import hashlib
    body = {"exe": exe, "pid": pid, "frame": list(table.frame),
            "elements": {str(n): el for n, el in table.elements.items()}}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
