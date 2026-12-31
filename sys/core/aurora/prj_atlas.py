# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🗺️ The atlas: one project (`atlante`) that indexes the results of the related projects (ROADMAP N203; owner, 1 Jan:
«crea anche progetto atlante per tenere traccia dei risultati di ogni progetto correlato»).

A project made with «track it in the atlas» gets a row in the atlas's `tracciati.md`: its name, profile, what it is,
the day it was made, its last result, where it lives. Aurora writes only that file, and only between its two markers
(what the owner writes around them stays); every other page of the atlas is the owner's and is never touched. A
«riservato» project gets a neutral row (no description, no result). The last result is written by Aurora: a plan
step done with its reviewer's verdict, a phase's severe review (note_result). Nothing here leaves the machine."""
from __future__ import annotations

import re
import time

from . import prj_safeio, sys_config, sys_lang

ATLAS = "atlante"
FILE = "tracciati.md"
BEGIN, END = "<!-- aurora-atlas:begin -->", "<!-- aurora-atlas:end -->"
CELL = 300


def _root(cfg: sys_config.Config):
    return cfg.path("AURORA_PROJECTS_DIR") / ATLAS


def exists(cfg: sys_config.Config) -> bool:
    r = _root(cfg)
    return r.is_dir() and not r.is_symlink()


def _cell(v) -> str:
    s = " ".join(str(v or "").split()).replace("|", "\\|")
    return (s[:CELL - 1] + "…") if len(s) > CELL else (s or "—")


def _head() -> list[str]:
    return [sys_lang.say("| Progetto | Profilo | Cosa è | Creato | Ultimo esito | Dove |",
                         "| Project | Profile | What it is | Made | Last result | Where |"),
            "|---|---|---|---|---|---|"]


def _skeleton() -> str:
    return "\n".join([sys_lang.say("# Progetti tracciati dall'atlante", "# Projects tracked by the atlas"), "",
                      sys_lang.say("Scritto da Aurora (N203): una riga per ogni progetto creato con «traccia "
                                   "nell'atlante». Aurora scrive solo fra i due segni qui sotto; il resto dell'atlante "
                                   "non lo tocca.",
                                   "Written by Aurora (N203): one row per project made with «track it in the atlas». "
                                   "Aurora writes only between the two marks below; the rest of the atlas is never "
                                   "touched."), "", BEGIN, *_head(), END, ""])


def _rows(text: str) -> tuple[str, list[str], str]:
    """(before, the rows, after) of the file; a file without the markers gets them at its end."""
    if BEGIN in text and END in text.split(BEGIN, 1)[1]:
        before, rest = text.split(BEGIN, 1)
        body, after = rest.split(END, 1)
    else:
        before, body, after = text.rstrip("\n") + "\n\n", "", "\n"
    rows = [ln for ln in body.splitlines() if ln.startswith("| ") and not ln.startswith("|---")][1:] \
        if body.strip() else []
    return before, rows, after


def _name_of(row: str) -> str:
    m = re.match(r"\|\s*([a-z0-9][a-z0-9._-]{0,63})\s*\|", row)
    return m.group(1) if m else ""


def _write(cfg: sys_config.Config, before: str, rows: list[str], after: str) -> None:
    text = before + "\n".join([BEGIN, *_head(), *rows, END]) + after
    prj_safeio.write_text(_root(cfg), FILE, text)


def _read(cfg: sys_config.Config) -> str:
    try:
        return prj_safeio.read_text(_root(cfg), FILE)
    except ValueError:                                   # not there yet
        return _skeleton()


def track(cfg: sys_config.Config, project: str, description: str = "", profile: str = "", reserved: bool = False,
          today: str | None = None) -> dict:
    """The project's row added, or updated when it is there (its result kept). {"tracked", "file", "new"} or
    {"tracked": False, "why"}."""
    from . import prj_policy
    if not prj_policy.NAME.fullmatch(project or "") or project == ATLAS:
        return {"tracked": False, "why": "the atlas does not track itself" if project == ATLAS else "a project's name"}
    if not exists(cfg):
        return {"tracked": False, "why": f"no atlas project ({ATLAS})"}
    day = today or time.strftime("%Y-%m-%d")
    before, rows, after = _rows(_read(cfg))
    what = sys_lang.say("🔒 riservato", "🔒 reserved") if reserved else description
    old = next((r for r in rows if _name_of(r) == project), "")
    cells = [c.strip() for c in re.split(r"(?<!\\)\|", old)[1:-1]] if old else []
    result = cells[4] if len(cells) == 6 and not reserved else "—"
    made = cells[3] if len(cells) == 6 else day
    row = f"| {project} | {_cell(profile)} | {_cell(what)} | {made} | {result} | `{project}/` |"
    rows = [row if _name_of(r) == project else r for r in rows] if old else rows + [row]
    _write(cfg, before, rows, after)
    return {"tracked": True, "file": f"{ATLAS}/{FILE}", "new": not old}


def note_result(cfg: sys_config.Config, project: str, text: str, today: str | None = None) -> bool:
    """A project's last result in its row (a tracked, not «riservato» project only); never raises: the atlas is an
    index, its failure never stops the work."""
    from . import prj_method, prj_policy
    try:
        if not prj_method.load(cfg, project)["atlas"] or prj_policy.load(cfg, project)["riservato"] or not exists(cfg):
            return False
        before, rows, after = _rows(_read(cfg))
        day = today or time.strftime("%Y-%m-%d")
        out, hit = [], False
        for r in rows:
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", r)[1:-1]]
            if _name_of(r) == project and len(cells) == 6:
                cells[4], hit = _cell(f"{day}: {text}"), True
                r = "| " + " | ".join(cells) + " |"
            out.append(r)
        if hit:
            _write(cfg, before, out, after)
        return hit
    except (OSError, ValueError) as e:
        from . import sys_log
        sys_log.get_logger("projects").warning("atlas: the result of %s not noted: %s", project, e)
        return False
