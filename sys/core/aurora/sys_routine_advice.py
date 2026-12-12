# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's advice on the agents and routines, each with its «Applica» (owner, 2026-10-08: «i suggerimenti di Aurora mi
passano quasi in sordina! Magari i suggerimenti delle routine nella scheda routine con relativo tasto applica… la
stessa cosa anche per gli agenti»).

Two sources, one list per user (<the user's state>/routine_advice.json):
 code    checks that need no model, made again at every look: two routines doing the same thing at the same time
         (pause one), three or more starting in the same minute (spread them), a routine whose last run failed (run
         it again now), a routine of a plugin that is not ready (pause it)
 aurora  the local model reads the routines with their last results and the plugins ready, and proposes changes,
         pauses and new agents (a goal, the plugins, a time) — at most once a day by itself, or when asked
Every proposal is checked by sys_routines.validate before it is shown: what is shown can be applied. Applying is the
owner's click (the same as switching on a plugin's suggestion); a new agent proposed by Aurora is created with
"by": "aurora". A dismissed proposal is never proposed again.

C727 (20 Nov: an applied proposal set the morning science post to every 2 hours — up to 19 posts a day proposed): a
routine that publishes on a social page runs at most once a day. Aurora never proposes, and the page never shows or
applies, a change or a new agent that makes one run more often; and the code checks propose to bring one that does
back to once a day. What «publishes» means is in publishes() below; the owner's own edits are not limited here.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from . import sys_config, sys_routine_fit, sys_routines
from .sys_lang import say as _t   # each sentence in the reader's language (C526)

FILE = "routine_advice.json"
DAY_S = 86400
STOP = {"di", "del", "della", "dei", "il", "la", "le", "e", "a", "da", "in", "per", "ogni", "un", "una", "the", "of"}


def _load(cfg: sys_config.Config) -> dict:
    return sys_routines._load(cfg, FILE, {"items": [], "reviewed": 0})


def _save(cfg: sys_config.Config, data: dict) -> None:
    sys_routines._save(cfg, FILE, data)


def _key(a: dict) -> str:
    raw = json.dumps([a["action"], a.get("routine"), a.get("change")], sort_keys=True, ensure_ascii=False)
    return hashlib.blake2b(raw.encode(), digest_size=6).hexdigest()


def _first(sch: dict) -> str:
    if sch.get("every") in ("day", "week"):
        return sch.get("at", "")
    return (sch.get("times") or [""])[0] if sch.get("every") == "custom" else ""


def _days(sch: dict) -> str:
    if sch.get("every") == "week":
        return f"w{sch.get('weekday')}"
    if sch.get("every") == "custom":
        return str(sch.get("group") or sorted(sch.get("days") or []))
    return "all"


def _words(r: dict) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ù]{4,}", f"{r.get('title', '')}".lower()) if w not in STOP}


def _plugins(r: dict) -> set[str]:
    return set(r.get("plugins") or ([r["plugin"]] if r.get("plugin") else []))


def _tools(r: dict) -> set[str]:
    """The tools a goal names: «plugin.tool», or a word that starts with the plugin's name (backup_status) — not any
    word with an underscore (a device's entity_id is not a tool)."""
    goal, out = str(r.get("goal") or "").lower(), set()
    for p in _plugins(r):
        out |= set(re.findall(rf"\b{re.escape(p)}\.([a-z_]+)", goal))
        out |= {w for w in re.findall(r"[a-z]+_[a-z_]+", goal) if w.startswith(p + "_")}
    return out


def same_job(a: dict, b: dict) -> bool:
    """Two routines doing one job (C576, measured 10 Nov on 42 routines and the 6 copies Aurora had proposed: the
    goal's words alone never separated them — copies 0.12–0.47, distinct jobs up to 0.5): the same plugins (or one's
    a part of the other's) at the same time of the same days with a word of the title in common; or an agent whose
    goal names the very tool another's names (backup_status twice, weekly and nightly). Without plugins on either
    side: two words of the title, as before. An agent beside a tool routine of its plugin is not a copy by that alone
    (a week's agenda with suggestions and the day's agenda: different jobs)."""
    if a.get("kind") == b.get("kind") == "tool":
        return (a.get("plugin"), a.get("tool")) == (b.get("plugin"), b.get("tool"))
    if a.get("kind") == b.get("kind") == "agent" and _plugins(a) and _plugins(a) == _plugins(b) and \
            _tools(a) & _tools(b):                         # two agents of the same plugins calling the same tool
        return True
    when = _when(a["schedule"]) and _when(a["schedule"]) == _when(b["schedule"]) \
        and _days(a["schedule"]) == _days(b["schedule"])
    pa, pb = _plugins(a), _plugins(b)
    if not pa or not pb:
        return bool(when) and len(_words(a) & _words(b)) >= 2
    return bool(when) and (pa <= pb or pb <= pa) and len(_words(a) & _words(b)) >= 1


def _when(sch: dict) -> str:
    """The time two routines are compared at: the first start, or the period of one «every n hours» (C765: those had no
    time here, so an agent every 4 hours was never a copy of a paused one every 4 hours)."""
    return _first(sch) or (f"every {sch.get('hours')}h" if sch.get("every") == "hours" else "")


def _minutes(at: str) -> int:
    h, m = map(int, at.split(":"))
    return h * 60 + m


HEDGE = re.compile(r"\b(probabil|presumibil|forse|probably|likely|perhaps|maybe)", re.I)
CLOCK = re.compile(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)\b")
# C839: a result waiting for the owner's approval, and a proposal reading that wait as a fault
WAITED = re.compile(r"aspetta la tua approvazione|waits for your approval|\bWAITING:", re.I)
ABOUT_WAIT = re.compile(r"\bWAITING\b|in attesa|approvazion|approval|si è fermat|stopped", re.I)


def late_for(r: dict, change: dict) -> bool:
    """C765: a change that moves a routine past a time its own last result names, between the old start and the new
    one (28 Nov: the night's shooting plan moved two hours later, past the start of dark and of the first target its
    result named: the plan would come when the night has begun). What a result is about is read only from its clock times."""
    old, new = _first(r.get("schedule") or {}), _first(change.get("schedule") or {})
    if not old or not new or _minutes(new) <= _minutes(old):
        return False
    named = {int(h) * 60 + int(m) for h, m in CLOCK.findall(str(r.get("last_text") or ""))}
    return any(_minutes(old) < t <= _minutes(new) for t in named)


def unsound(a: dict, by_id: dict) -> bool:
    """Aurora's proposal from a guess («è probabile che…», C765), late for its routine's own result (C765), or
    «fixing» a result that only waits for the owner's approval (C839)."""
    r = by_id.get(a.get("routine"))
    wait = r and WAITED.search(f"{r.get('last_text') or ''} {r.get('last_notified') or ''}") and ABOUT_WAIT.search(str(a.get("why", "")))
    return bool(HEDGE.search(str(a.get("why", ""))) or a.get("action") == "change" and r and (late_for(r, a.get("change") or {}) or wait))


def _later(at: str, minutes: int) -> str:
    h, m = map(int, at.split(":"))
    t = min(h * 60 + m + minutes, 23 * 60 + 59)
    return f"{t // 60:02d}:{t % 60:02d}"


def _shifted(sch: dict, minutes: int) -> dict:
    if sch["every"] in ("day", "week"):
        return {**sch, "at": _later(sch["at"], minutes)}
    return {**sch, "times": [_later(x, minutes) for x in sch["times"]]}


# ---- C727: a routine that publishes, at most once a day -----------------------------------------------------------
PLUGINS = Path(__file__).resolve().parents[2] / "plugins"     # the plugins shipped, when no configuration is given
PUBLISH = re.compile(r"\b(pubblic|publish)", re.I)
ONCE_AT = "09:00"          # the time given to a routine «every n hours» brought back to once a day


def publishing_tools(folder: Path | None = None) -> dict[str, set[str]]:
    """{plugin: the tools that put something on its public page}: the plugins whose manifest has a «social» section,
    and of each the tools that section names (post, photo, video) plus those of «publishes» whose name says publish or
    post. A reply to a comment (reply_comment) is not a post; a message sent to a person (telegram, e-mail) is not
    published on a page."""
    out: dict[str, set[str]] = {}
    for f in (folder or PLUGINS).glob("*/plugin.json"):
        try:
            m = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        social = m.get("social") if isinstance(m, dict) else None
        if not isinstance(social, dict):
            continue
        tools = {str(v["tool"]) for v in social.values() if isinstance(v, dict) and v.get("tool")}
        tools |= {t for t in (m.get("publishes") or {}) if "publish" in t or "post" in t}
        out[f.parent.name] = tools
    return out


def publishing(cfg: sys_config.Config | None) -> dict[str, set[str]]:
    return publishing_tools(cfg.path("AURORA_PLUGINS_DIR") if cfg is not None else None)


def publishes(r: dict, pub: dict[str, set[str]]) -> bool:
    """Whether a routine publishes on a social page. A tool routine: its tool is one of publishing_tools. An agent:
    among the plugins it may use (all of them when «plugins» is empty: an agent without a list has every plugin), a
    social one whose publishing tool its goal names (publish_post, «facebook publish_post»), or whose name its goal
    says with a verb of publishing («pubblica sulla pagina Facebook»). A story routine is not counted: its videos
    have their own daily number (AURORA_SOCIAL_POSTS_PER_DAY, kno_story_auto), and the social set runs two a day."""
    if r.get("kind") == "tool":
        return str(r.get("tool")) in pub.get(str(r.get("plugin")), set())
    if r.get("kind") != "agent":
        return False
    goal = str(r.get("goal") or "").lower()
    for p in (set(r.get("plugins") or []) or set(pub)) & set(pub):
        if any(re.search(rf"\b{re.escape(t)}\b", goal) for t in pub[p]):
            return True
        if re.search(rf"\b{re.escape(p)}\b", goal) and PUBLISH.search(goal):
            return True
    return False


def per_day(sch: dict) -> float:
    """How many times a day a schedule runs (a week's: 1/7)."""
    every = (sch or {}).get("every")
    if every == "hours":
        return 24 / max(1, int(sch.get("hours") or 1))
    if every == "custom":
        return float(len(set(sch.get("times") or [])))
    return 1.0 if every == "day" else 1 / 7 if every == "week" else 0.0


def too_often(r: dict, pub: dict[str, set[str]]) -> bool:
    """A routine that publishes and runs more than once a day (C727)."""
    return publishes(r, pub) and per_day(r.get("schedule") or {}) > 1


def once_a_day(sch: dict) -> dict:
    """The schedule run once a day: a custom one keeps its first time and its days; «every n hours» runs at ONCE_AT."""
    if sch.get("every") == "custom" and sch.get("times"):
        return {**sch, "times": [sorted(sch["times"])[0]]}
    return {"every": "custom", "times": [ONCE_AT], "group": "all"}


def _makes_too_often(a: dict, by_id: dict, pub: dict[str, set[str]]) -> bool:
    """A proposal that would leave a publishing routine running more than once a day (C727)."""
    if a.get("action") == "new":
        return too_often({"kind": "agent", **(a.get("change") or {})}, pub)
    if a.get("action") == "change" and (r := by_id.get(a.get("routine"))) is not None:
        return too_often({**r, **(a.get("change") or {})}, pub)
    return False


def checks(routines: list[dict], ready: set[str], pub: dict[str, set[str]] | None = None) -> list[dict]:
    """The advice that needs no model."""
    out = []
    pub = publishing_tools() if pub is None else pub
    on = [r for r in routines if r.get("enabled", True)]
    for r in on:                                              # C727: a routine that publishes, once a day
        if too_often(r, pub):
            n = per_day(r["schedule"])
            out.append({"action": "change", "routine": r["id"],
                        "title": _t(f"Riporta «{r['title']}» a una volta al giorno", f"Bring «{r['title']}» back to once a day"),
                        "why": _t(f"Pubblica sui social e gira {n:g} volte al giorno: un post alla volta, una volta al giorno.",
                                  f"It publishes on the social pages and runs {n:g} times a day: one post, once a day."),
                        "change": {"schedule": once_a_day(r["schedule"])}})
    for r in on:                                              # a plugin switched off or not configured
        if r.get("plugin") and r.get("kind") == "tool" and r["plugin"] not in ready:
            out.append({"action": "pause", "routine": r["id"], "title": _t(f"Metti in pausa «{r['title']}»", f"Pause «{r['title']}»"),
                        "why": _t(f"Il plugin {r['plugin']} non è pronto: la routine fallirebbe a ogni giro.", f"The plugin {r['plugin']} is not ready: the routine would fail at every round.")})
    for i, a in enumerate(on):                                # the same job twice
        for b in on[i + 1:]:
            same_tool = a.get("kind") == b.get("kind") == "tool" and (a.get("plugin"), a.get("tool")) == (b.get("plugin"), b.get("tool"))
            if same_job(a, b):
                drop = b if same_tool or b.get("kind") == "tool" else a        # keep the agent: it says more
                keep = a if drop is b else b
                out.append({"action": "pause", "routine": drop["id"], "title": _t(f"Metti in pausa «{drop['title']}»", f"Pause «{drop['title']}»"),
                            "why": _t(f"Fa lo stesso lavoro di «{keep['title']}», alla stessa ora: un doppione.", f"It does the same job as «{keep['title']}», at the same hour: a duplicate.")})
    slots: dict[tuple, list[dict]] = {}                       # three or more in the same minute
    for r in on:
        if (first := _first(r["schedule"])):
            slots.setdefault((first, _days(r["schedule"])), []).append(r)
    for (at, _), rs in slots.items():
        if len(rs) >= 3:
            for n, r in enumerate(rs[1:], 1):
                out.append({"action": "change", "routine": r["id"], "title": _t(f"Sposta «{r['title']}» di {30 * n} minuti", f"Move «{r['title']}» by {30 * n} minutes"),
                            "why": _t(f"{len(rs)} routine partono alle {at}: si mettono in coda e l'ultima finisce tardi.", f"{len(rs)} routines start at {at}: they queue up and the last ends late."),
                            "change": {"schedule": _shifted(r["schedule"], 30 * n)}})
    for r in on:                                              # the last run failed
        if r.get("last_ok") is False:
            out.append({"action": "run", "routine": r["id"], "title": _t(f"Riprova «{r['title']}»", f"Retry «{r['title']}»"),
                        "why": _t("L'ultimo giro è fallito: ", "The last run failed: ") + (r.get("last_text") or "")[:220]})
    return out


SYS_REVIEW = (
    "You review the owner's periodic agents and routines (Aurora's own work schedule). Read them with their last result "
    "and the plugins that are ready, and propose at most {n} concrete improvements: a goal that contradicts what really "
    "happens, a result that keeps reporting a problem the routine could avoid, a routine that is useless or too frequent, "
    "a time that collides, and NEW agents the owner is missing given the plugins ready and how the owner works. Never propose "
    "something already done by another routine or by the system (listed), nothing about a routine the owner paused (they "
    "paused it on purpose), never to pause or move one set_by_the_owner_recently (their fresh choice), never a change "
    "to a tool routine's tool; in a new agent's goal name only tools listed. A NEW agent must do what no listed routine "
    "does: if one already has that goal, propose a change to it, or nothing. What the owner asked for in so many words "
    "in a goal («invia sempre», «ogni mattina») is their wish, not a fault. A result that waits for the owner's approval "
    "(«⏳ … aspetta la tua approvazione») is the design: never a problem to fix. A routine that publishes on a social page "
    "(a post, a photo, a video) runs at most once a day: never make one more frequent, never a new one more than once "
    "a day. Choose each tool by what it does (listed beside it), never by its name; a tool marked (writes) changes "
    "something: name it only in a goal that asks for that change; an agent that tells nobody (notify never) must write "
    "something; a time in a goal is its schedule's. Judge only by the last result as shown: never from a guess about what it does not show (no «probably»). A "
    "routine that prepares something (a plan, a forecast) runs before the times its result names: never move it past them. "
    "Reply ONLY with a JSON list of "
    "objects: {{\"action\": \"change\"|\"pause\"|\"new\", \"routine\": the id (change, pause) or null (new), \"title\": a short "
    "Italian title, \"why\": one or two Italian sentences, \"change\": for change only the fields to change among goal, "
    "schedule, notify, title; for new {{\"goal\", \"title\", \"plugins\": [names], \"schedule\", \"notify\", \"icon\"}}}}. "
    "schedule is {{\"every\": \"custom\", \"times\": [\"HH:MM\"], \"group\": \"all\"|\"weekdays\"|\"workdays\"}} or "
    "{{\"every\": \"hours\", \"hours\": n}}. notify: always | if_any | if_new | never. An empty list when all is fine.")


def _summary(routines: list[dict]) -> str:
    rows = []
    for r in routines:
        rows.append(json.dumps({"id": r["id"], "title": r.get("title"), "kind": r.get("kind"), "enabled": r.get("enabled", True),
                                "schedule": r.get("schedule"), "notify": r.get("notify"),
                                "goal": (r.get("goal") or f"{r.get('plugin')}.{r.get('tool')}")[:400],
                                "last_ok": r.get("last_ok"), "last_result": (r.get("last_text") or "")[:500],
                                "set_by_the_owner_recently": time.time() - max(float(r.get("created") or 0),
                                                                                   float(r.get("changed") or 0)) < 3 * DAY_S},
                               ensure_ascii=False))
    return "\n".join(rows)


def _seen(r: dict) -> str:
    """The result a proposal was read from: a proposal stands while the routine still gives that result."""
    return hashlib.blake2b(str(r.get("last_text") or "").encode(), digest_size=6).hexdigest()


def _goal_words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ù_.]{4,}", str(text or "").lower()) if w not in STOP}


def _copy_of(spec: dict, routines: dict) -> dict | None:
    """The routine a proposed new agent repeats (C395: Aurora proposed two agents whose goal was word for word a
    routine's already there, and wrote so in her own «why»): the same plugins and most of the goal's words — or the
    same job by same_job (C576), paused routines included: a better copy of a paused one is a change of it, not new."""
    words, plugins = _goal_words(spec.get("goal")), set(spec.get("plugins") or [])
    me = {"kind": "agent", "title": spec.get("title", ""), "goal": spec.get("goal", ""), "plugins": sorted(plugins),
          "schedule": spec.get("schedule") or {}}
    for r in routines.values():
        try:
            if same_job(me, r):
                return r
        except (KeyError, TypeError, AttributeError):
            pass
        theirs = _goal_words(r.get("goal") or f"{r.get('plugin')}.{r.get('tool')}")
        same_plugins = set(r.get("plugins") or ([r["plugin"]] if r.get("plugin") else [])) == plugins
        if words and theirs and len(words & theirs) / len(words | theirs) >= (0.4 if same_plugins else 0.7):
            return r
    return None


def _checked(a: dict, by_id: dict, every: dict | None = None, pub: dict[str, set[str]] | None = None,
             idx: dict | None = None) -> dict | None:
    """The proposal made applicable, or None (an unknown routine, a spec validate refuses, a kind not allowed, a
    publishing routine made to run more than once a day: C727)."""
    act, rid = a.get("action"), a.get("routine")
    pub = publishing_tools() if pub is None else pub
    if act not in ("change", "pause", "new") or not str(a.get("title", "")).strip():
        return None
    if HEDGE.search(str(a.get("why", ""))):               # C765: from a guess, not from a result
        return None
    out = {"action": act, "routine": rid, "title": str(a["title"])[:120], "why": str(a.get("why", ""))[:400]}
    try:
        if act in ("change", "pause"):
            r = by_id.get(rid)
            if r is None:
                return None
            out["seen"] = _seen(r)
            if act == "change":
                change = {k: v for k, v in (a.get("change") or {}).items()
                          if k in ("schedule", "notify", "title") or k == "goal" and r.get("kind") == "agent"}
                if not change:
                    return None
                sys_routines.validate({**r, **change})
                if too_often({**r, **change}, pub) or late_for(r, change):
                    return None
                if idx and r.get("kind") == "agent" and sys_routine_fit.unfit({**r, **change}, idx):   # C781
                    return None
                out["change"] = change
        else:
            spec = {k: v for k, v in (a.get("change") or {}).items()
                    if k in ("goal", "title", "plugins", "schedule", "notify", "icon")}
            if (spec := sys_routine_fit.with_plugins(spec, idx)) is None or \
                    _copy_of(spec, every if every is not None else by_id) or too_often({"kind": "agent", **spec}, pub):  # C995
                return None
            if idx and sys_routine_fit.unfit(spec, idx):   # C781: a goal its tools cannot do
                return None
            out["change"] = {"kind": "agent", "event": "routine.done", **sys_routines.validate({"kind": "agent", **spec})}
    except (ValueError, TypeError):
        return None
    return out


def review(llm, routines: list[dict], plugins: list[dict], system: list[str] = (), n: int = 6,
           pub: dict[str, set[str]] | None = None) -> list[dict]:
    """Aurora's proposals, each one checked. plugins: [{"name", "description", "tools"}]; system: what the machine does
    by itself outside the routines (the backup timer, the night's dreams and study…)."""
    idx = sys_routine_fit.index(plugins)                    # C781: each tool with what it does and whether it writes
    ready = sys_routine_fit.prompt_lines(plugins, idx)
    on = [r for r in routines if r.get("enabled", True)]
    paused = ", ".join(f"«{r.get('title')}»" for r in routines if not r.get("enabled", True)) or "none"
    raw = llm.complete(SYS_REVIEW.format(n=n), f"ROUTINES:\n{_summary(on)}\n\nPAUSED BY THE OWNER (leave them): {paused}\n\n"
                       f"DONE BY THE SYSTEM ALREADY:\n" + "\n".join(f"- {x}" for x in system) + f"\n\nPLUGINS READY:\n{ready}",
                       2500, think=False)
    raw = str(getattr(raw, "answer", raw))
    m = re.search(r"\[.*\]", raw, re.S)
    try:
        items = json.loads(m.group(0)) if m else []
    except ValueError:
        items = []
    by_id = {r["id"]: r for r in on}
    every = {r["id"]: r for r in routines}                  # a new one is checked against the paused ones too (C576)
    out, seen = [], set()
    pub = publishing_tools() if pub is None else pub
    for c in (_checked(a, by_id, every, pub, idx) for a in items if isinstance(a, dict)):
        if c and (c["action"] == "new" or c["routine"] not in seen):     # one proposal a routine: two may contradict
            out.append(c)
            seen.add(c["routine"])
    return out[:n]


def current(cfg: sys_config.Config, ready: set[str]) -> dict:
    """{"items": the open advice (code's made now, Aurora's kept), "reviewed": when Aurora last looked}."""
    data = _load(cfg)
    closed = {a["key"] for a in data["items"] if a.get("status") in ("applied", "dismissed")}
    code, pub = [], publishing(cfg)
    for a in checks(sys_routines.all_routines(cfg), ready, pub):
        a = {**a, "by": "code", "key": _key(a)}
        if a["key"] not in closed:
            code.append({**a, "id": a["key"], "status": "open"})
    kept = [a for a in data["items"] if a.get("by") == "aurora" and a.get("status") == "open"]
    live = {r["id"] for r in sys_routines.all_routines(cfg)}
    now = {r["id"]: r for r in sys_routines.all_routines(cfg)}
    # a change read from a result the routine has since replaced is not shown (C395: proposals of days before, one
    # from a failure fixed since); the next review proposes it again if the new result still calls for it
    kept = [a for a in kept if a["action"] == "new" or a.get("routine") in live and (
            _seen(now[a["routine"]]) == a["seen"] if a.get("seen")
            else float(now[a["routine"]].get("last_run") or 0) <= a.get("at", 0))]
    # C727: a proposal kept from before — never shown, so never applied — when it makes a publishing routine frequent
    kept = [a for a in kept if not _makes_too_often(a, now, pub)]
    # C765: kept from before the checks of 28 Nov — a guess, a move late for the result, a copy of a routine (paused too)
    kept = [a for a in kept if not unsound(a, now)
            and not (a["action"] == "new" and _copy_of(a.get("change") or {}, now))]
    return {"items": code + kept, "reviewed": data.get("reviewed", 0)}


def due(cfg: sys_config.Config, now: float | None = None) -> bool:
    return (now or time.time()) - _load(cfg).get("reviewed", 0) >= DAY_S


def remember(cfg: sys_config.Config, fresh: list[dict], reviewed: bool = True) -> int:
    """Aurora's new proposals kept (not those already open, applied or dismissed); how many are new. reviewed=False:
    proposals from elsewhere (a new device, hom_devices) that leave the daily review's clock alone."""
    data = _load(cfg)
    known = {a["key"] for a in data["items"]}
    added = 0
    for a in fresh:
        k = _key(a)
        for x in data["items"]:                       # proposed again from a fresh result: shown again
            if x["key"] == k and x.get("status") == "open":
                x["at"], x["seen"] = time.time(), a.get("seen", x.get("seen"))
        if k not in known:
            data["items"].append({**a, "by": "aurora", "key": k, "id": k, "status": "open", "at": time.time()})
            added += 1
    if reviewed:
        data["reviewed"] = time.time()
    data["items"] = data["items"][-200:]
    _save(cfg, data)
    return added


def _close(cfg: sys_config.Config, a: dict, status: str) -> None:
    data = _load(cfg)
    for x in data["items"]:
        if x["key"] == a["key"]:
            x["status"], x["closed"] = status, time.time()
            break
    else:
        data["items"].append({**a, "status": status, "closed": time.time()})
    _save(cfg, data)


def find(cfg: sys_config.Config, aid: str, ready: set[str]) -> dict:
    a = next((x for x in current(cfg, ready)["items"] if x["id"] == aid), None)
    if a is None:
        raise KeyError(aid)
    return a


def apply(cfg: sys_config.Config, aid: str, ready: set[str]) -> dict:
    """The owner's click: the change made. {"advice", "routine"} — and "run" when the routine must run now."""
    a = find(cfg, aid, ready)
    out = {"advice": a["id"]}
    if a["action"] == "pause":
        out["routine"] = sys_routines.update(cfg, a["routine"], {"enabled": False})
    elif a["action"] == "change":
        out["routine"] = sys_routines.update(cfg, a["routine"], a["change"])
    elif a["action"] == "new":
        twin = _copy_of(a["change"], {r["id"]: r for r in sys_routines.all_routines(cfg)})
        if twin is not None:                               # applied since it was proposed (C576): never twice
            _close(cfg, a, "dismissed")
            raise ValueError(_t(f"c'è già «{twin.get('title')}», che fa lo stesso lavoro", f"«{twin.get('title')}» is there already, doing the same job"))
        out["routine"] = sys_routines.create(cfg, {**a["change"], "by": "aurora"})
    elif a["action"] == "run":
        out["run"] = a["routine"]
    if a["action"] != "run":                                 # a run again leaves the check to the next result
        _close(cfg, a, "applied")
    return out


def dismiss(cfg: sys_config.Config, aid: str, ready: set[str]) -> None:
    _close(cfg, find(cfg, aid, ready), "dismissed")
