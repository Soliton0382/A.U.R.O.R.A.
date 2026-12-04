# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 phase 2 (PRED_N179_D 2c39bd66, P1–P2): a command-line program's own options, from its `--help` or its man
page, as actions of the same memory (source «help» or «man»): «elenca i file ordinati per dimensione» is `ls -S`.

Text in, a card out; nothing here runs a program (the caller gives the text: `prog --help`, `man -P cat prog`). The
layouts read: GNU's («  -a, --all   description»), the description on the lines below the option (uutils, man pages,
rsync's «--delete  …» at the margin, curl's « -L, --location  …»). An option with no description is left out.
"""
from __future__ import annotations

import re

SOURCES = ("help", "man")
_OPT = re.compile(r"^(?P<ind>\s{0,9})(?P<opts>--?[A-Za-z0-9?](?:[^\s,]*)(?:,?\s(?:--?[A-Za-z0-9][^\s,]*|<[^>]+>|[A-Z][A-Z_]*))*)"
                  r"(?:\s{2,}|\t+)?(?P<rest>.*)$")
MAX_OPTIONS = 400


def _clean(s: str) -> str:
    s = re.sub(r".\x08", "", s)                          # man's overstrike (bold, underline)
    return " ".join(s.split())


def parse(text: str) -> list[dict]:
    """[{opts, does}] in the text's order: an option line, its description on the same line (after two spaces) and on
    the more indented lines that follow it."""
    out, cur = [], None
    for raw in (text or "").splitlines():
        line = re.sub(r".\x08", "", raw.rstrip())
        if not line.strip():
            if cur is not None and cur["does"]:
                out.append(cur)
                cur = None
            continue
        m = _OPT.match(line)
        if m and (cur is None or len(m.group("ind")) <= cur["ind"] + 6 or not cur["does"]):
            if cur is not None and cur["does"]:
                out.append(cur)
            rest = m.group("rest").strip()
            cur = {"ind": len(m.group("ind")), "opts": _clean(m.group("opts")), "does": rest}
            continue
        if cur is not None and len(line) - len(line.lstrip()) > cur["ind"]:
            cur["does"] = (cur["does"] + " " + line.strip()).strip()
        elif cur is not None:
            if cur["does"]:
                out.append(cur)
            cur = None
    if cur is not None and cur["does"]:
        out.append(cur)
    seen, uniq = set(), []
    for o in out:
        does = _clean(o["does"])
        if len(does) < 4 or o["opts"] in seen:
            continue
        seen.add(o["opts"])
        uniq.append({"opts": o["opts"][:80], "does": does[:400]})
    return uniq[:MAX_OPTIONS]


def _first(does: str) -> str:
    s = re.split(r"(?<=[.;])\s", does, maxsplit=1)[0]
    return s.rstrip(".;")[:160]


def card(program: str, text: str, source: str = "help", lang: str = "") -> dict:
    """The options as a card of kno_actions (one section, one task per option: what it does, and the command)."""
    if source not in SOURCES:
        raise ValueError(f"source: one of {SOURCES}")
    opts = parse(text)
    tasks = [{"task": _first(o["does"]), "how": [f"{program} {o['opts']}"] + ([o["does"]] if len(o["does"]) >
                                                                                 len(_first(o["does"])) + 3 else [])}
             for o in opts]
    return {"program": program, "source": source, "lang": lang, "options": len(opts),
            "sections": [{"section": f"{program} {'--help' if source == 'help' else '(man)'}", "tasks": tasks}]}
