# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Whether a proposed agent can do what its goal says (C781; owner, 28 Nov: «oltre a verificare se esistono già deve
controllare se servono lo scopo, così se non ha routine può proporre cose sensate»).

Of eight agents Aurora proposed and the owner confirmed (23–28 Nov), four could not do their job: a cloud-costs check
that named expense_budget — which sets a budget — among the things to read; a deep-sky «register» kept with a tool
that only searches the catalogue, writing nothing and telling nobody (notify never); a PDF list read from the wrong
folder; a plan whose goal said 17:00 and ran at 16:00. sys_routines.validate checked only the form.

unfit(spec, index) -> the reason, or None. Read from the goal and the tools' own manifests, no model:
  1. a tool the goal names that none of its plugins has;
  2. a tool that writes (effect not «read») named in a goal that asks to write nothing — read, check, compare;
  3. a goal that asks to keep something (update, save, record, create a note…) while every tool it names only reads;
  4. notify «never» and nothing written: the run leaves nothing anyone sees;
  5. «ogni giorno alle 17:00» in the goal and another time in the schedule.
index(plugins) gives the model, too, each tool with what it does and whether it writes: the proposals are made from
what the tools do, not from their names (review's prompt).
"""
from __future__ import annotations

import re

# 3. what a goal asks to keep: the imperative and the infinitive, never the participle («i PDF creati»)
KEEP = re.compile(r"\b(aggiorna|aggiornare|salva|salvare|registra|registrare|annota|annotare|scrivi|scrivere|crea|"
                  r"creare|update|save|record|write|create)\b", re.I)
# 2. a goal that asks a writing tool to act: keeping, and publishing, sending, setting, answering, changing, deleting
ACT = re.compile(KEEP.pattern[:-3] + r"|pubblica|pubblicare|posta|invia|inviare|manda|mandare|imposta|impostare|"
                 r"modifica|modificare|cancella|cancellare|sposta|spostare|rispondi|rispondere|publish|post|send|set|"
                 r"change|delete|move|reply)\b", re.I)
NOTHING = re.compile(r"\b(?:rispondi|reply|answer)\s+(?:solo\s+|only\s+)?(?:con\s+|with\s+)?[«\"']?(?:niente|nothing)", re.I)
AT = re.compile(r"\b(?:ogni|every|each)\b[^.;]{0,30}?\b(?:alle|at)\s+([01]?\d|2[0-3])[:.]([0-5]\d)\b", re.I)


def index(plugins: list) -> dict[str, dict[str, dict]]:
    """{plugin: {tool: {"does", "writes"}}} from [{"name", "tools": [names or {"name", "description", "effect"}]}]."""
    out: dict[str, dict[str, dict]] = {}
    for p in plugins:
        tools = {}
        for t in p.get("tools") or []:
            t = t if isinstance(t, dict) else {"name": str(t)}
            tools[str(t["name"])] = {"does": " ".join(str(t.get("description") or "").split())[:110],
                                     "writes": t.get("effect", "read") != "read" if "effect" in t else None}
        out[str(p["name"])] = tools
    return out


def resolve(names: list, idx: dict) -> list[str] | None:
    """C995: the plugins an agent may use, a tool's name turned into its plugin's (the model wrote «backup_status»
    for «backup»: the agent ran with no tool and asked the forge for one it had). None: a name that is neither a
    plugin nor exactly one plugin's tool."""
    owners: dict[str, list[str]] = {}
    for p in idx:
        for t in idx[p]:
            owners.setdefault(t, []).append(p)
    out: list[str] = []
    for n in names or []:
        n = str(n)
        p = n if n in idx else (owners[n][0] if len(owners.get(n, [])) == 1 else None)
        if p is None:
            return None
        if p not in out:
            out.append(p)
    return out


def with_plugins(spec: dict, idx: dict | None) -> dict | None:
    """C995: the spec with real plugin names (resolve), None when one is unknown; untouched without an index."""
    if not idx or not spec.get("plugins"):
        return spec
    fixed = resolve(spec["plugins"], idx)
    return {**spec, "plugins": fixed} if fixed else None


def named(goal: str, plugins: list[str], idx: dict) -> tuple[set[tuple[str, str]], set[str]]:
    """The tools a goal names, as (plugin, tool), and the names that look like a tool none of its plugins has: «plugin
    tool», «plugin.tool», or a word with an underscore that is some known tool's name."""
    g = str(goal or "")
    known = {t: p for p in idx for t in idx[p]}
    found, missing = set(), set()
    for w in set(re.findall(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b", g)):
        mine = [p for p in plugins if w in idx.get(p, {})]
        if mine:
            found.add((mine[0], w))
        elif w in known or any(w.startswith(p + "_") for p in plugins):
            missing.add(w)
    for p in plugins:                                     # «sky sky_catalog», «linkcheck check_link», «backup.status»
        for t in re.findall(rf"\b{re.escape(p)}[ .]([a-z][a-z0-9_]+)\b", g):
            if t in idx.get(p, {}):
                found.add((p, t))
    return found, missing


def unfit(spec: dict, idx: dict) -> str | None:
    """Why an agent's goal cannot be done with its tools, or None. Unknown plugins are validate's business."""
    goal = str(spec.get("goal") or "")
    plugins = [p for p in (spec.get("plugins") or []) if p in idx]
    if not goal or not plugins:
        return None
    tools, missing = named(goal, plugins, idx)
    if missing:
        return f"names tools its plugins do not have: {', '.join(sorted(missing))}"
    said = NOTHING.sub(" ", goal)
    writing = {t for p, t in tools if idx[p][t]["writes"]}
    unknown = any(idx[p][t]["writes"] is None for p, t in tools)
    if writing and not ACT.search(said):
        return f"names {', '.join(sorted(writing))}, which writes, in a goal that asks to write nothing"
    if not unknown and tools and not writing and KEEP.search(said):
        return f"asks to keep something («{KEEP.search(said).group(0)}») with tools that only read"
    if spec.get("notify") == "never" and not unknown and (
            not writing if tools else not any(v["writes"] for p in plugins for v in idx[p].values())):
        return "tells nobody (notify never) and writes nothing: the run would leave nothing"
    sch = spec.get("schedule") or {}
    starts = set(sch.get("times") or []) | ({sch["at"]} if sch.get("at") else set())
    said_at = {f"{int(h):02d}:{m}" for h, m in AT.findall(goal)}
    if starts and said_at and not said_at & starts:
        return f"its goal says {', '.join(sorted(said_at))}, its schedule {', '.join(sorted(starts))}"
    return None


def prompt_lines(plugins: list[dict], idx: dict, width: int = 160) -> str:
    """The plugins ready for the review's prompt: each tool with what it does, «(writes)» when it does."""
    rows = []
    for p in plugins:
        tools = idx.get(p["name"], {})
        rows.append(f"- {p['name']}: {str(p.get('description', ''))[:width]}")
        for t, v in list(tools.items())[:20]:
            rows.append(f"    {t}{' (writes)' if v['writes'] else ''}: {v['does']}" if v["does"] else f"    {t}")
    return "\n".join(rows)
