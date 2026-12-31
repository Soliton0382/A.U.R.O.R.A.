# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The age bands' hard limits on actions (ROADMAP N197 F3a, docs/AGE_PROFILES.md, decision 7): what kind of action a
tool is, and what a minor's level for that kind allows — 0 not allowed (not offered, refused if called), 1 the parent
(the admin) decides it in 🛎️, 2 by themselves. Read in two places only: the user's plugin host (plg_access, the door
every plugin call of a non-admin passes, agent or not) and the agent's own built-ins (agt_loop, agt_loop_call).

A limit in code, not in a prompt: a tool a minor may not use is not in their catalog and is refused at the door."""
from __future__ import annotations

import contextvars

from . import sys_age

# The admin decided this held action of a minor's (the family approvals' route): the door lets it through once
PARENT_OK: contextvars.ContextVar[bool] = contextvars.ContextVar("aurora_parent_ok", default=False)

HOME_PLUGINS = ("homeassistant", "local_eldes")       # the house's devices and its alarm
PROJECT_PLUGINS = ("projects",)
NEVER = "never"                                        # no level opens it to a minor (the forge, her code, the desktop)
READ = "read"                                          # every band: reading, searching, explaining, computing


# F3b: the pages and features of 👥 Accessi a minor reaches only at level 2 (a page cannot wait for the parent)
FEATURES = {"social": "messages", "home": "home", "consoles": "home", "projects": "projects", "routines": "projects",
            "anonchat": NEVER, "evidentia": NEVER}


def feature_refused(cfg, user: str | None, feature: str) -> bool:
    """A feature's door (sys_users_groups.may_use) closed by a minor's band: True when its kind is not theirs (2)."""
    kind = FEATURES.get(feature)
    return kind is not None and bool(user) and level(cfg, user, kind) < 2


def safesearch(cfg, user: str | None) -> str:
    """F3b: the web's safe search for this user — "strict" / "moderate" for a minor's band (POLICY), "" for an adult
    (the engines' own default, as before)."""
    who = sys_age.of(getattr(cfg, "base", None) or cfg, user)
    return sys_age.POLICY[who["band"]]["web_safesearch"] if who["minor"] else ""


KIDS_STYLE = ("children's picture-book illustration, soft friendly colours, simple shapes, gentle light, "
              "nothing scary, no text")


def pictures_local(cfg, user: str | None) -> bool:
    """F3b: a minor's pictures stay on this machine — kids and pre-teen always (POLICY «local»), a teen without the
    parent's cloud yes."""
    who = sys_age.of(getattr(cfg, "base", None) or cfg, user)
    if not who["minor"]:
        return False
    return who["band"] in ("kids", "preteen") or level_in(who, "cloud") == 0


def picture_prompt(cfg, user: str | None, prompt: str) -> str:
    """F3b: a kid's picture in the kids' style (POLICY «local_kids_styles»); anyone else's as written."""
    who = sys_age.of(getattr(cfg, "base", None) or cfg, user)
    return f"{prompt.rstrip(' .')}, {KIDS_STYLE}" if who["band"] == "kids" else prompt


def song_instrumental(cfg, user: str | None) -> bool:
    """F3b: a kid's or a pre-teen's song is sung without words until the lyrics' check exists (F4's answer check: POLICY
    «instrumental_or_checked» / «checked», the check not built yet — so instrumental, never unchecked words)."""
    return sys_age.of(getattr(cfg, "base", None) or cfg, user)["band"] in ("kids", "preteen")


def _builtins() -> dict[str, str]:
    from . import agt_antivirus, agt_health, agt_printer, desk_catalog, desk_plan, desk_run, kno_compute
    return {"finish": READ, "more_tools": READ, "search_vault": READ, "people_cards": READ, kno_compute.NAME: READ,
            "create_artifact": "own_items", "create_picture": READ,      # F3b: painted here, the band's style
            "home_scene": "home", "home_automation": "home", "phone_action": "messages",
            "propose_change": NEVER, "request_capability": NEVER,
            desk_catalog.NAME: NEVER, desk_run.NAME: NEVER, desk_plan.OPEN: NEVER, desk_plan.PLAN: NEVER,
            # 🖨️ the printers are «home» for a minor's band, as their page (prt_actions._driver)
            **{n: "home" for n in agt_printer.NAMES}, **{n: NEVER for n in agt_antivirus.NAMES}, agt_health.NAME: READ}


def kind_of(plugin: str, manifest: dict | None, tool: str, effect: str) -> str:
    """A plugin's tool → READ, NEVER or one of sys_age.KINDS. What leaves the machine counts as a message (it speaks
    for the person outside); the house's plugins are «home» even when they only read (a kid's band has no home)."""
    m = manifest or {}
    if m.get("social") or tool in (m.get("publishes") or {}):
        return "messages"
    if plugin in HOME_PLUGINS or tool in (m.get("home_commands") or []):
        return "home"
    if m.get("forged") and effect != READ:
        return NEVER
    if effect == READ:
        return READ
    if plugin in PROJECT_PLUGINS or effect == "code_change":
        return "projects"
    if effect == "write_local":
        return "own_items"
    return "messages"                                  # external, or an effect not known: it leaves the machine


def builtin_kind(name: str) -> str:
    """An agent built-in → its kind; one not listed is a project's tool (runs, proofs, long runs, discovery)."""
    return _builtins().get(name, "projects")


def level(cfg, user: str | None, kind: str) -> int:
    """0, 1 or 2 for this user and kind: an adult (and the admin, and work with no user) 2; NEVER 0 for a minor."""
    return level_in(sys_age.of(getattr(cfg, "base", None) or cfg, user), kind)


def level_in(who: dict, kind: str) -> int:
    """The same from a user's sys_age.of() already read (one read of users.db for a whole catalog)."""
    if not who["minor"]:
        return 2
    if kind == READ:
        return 2
    if kind == NEVER:
        return 0
    return int(who["levels"].get(kind, 0))


def refusal(kind: str, lvl: int) -> str:
    """The text a refused call returns ('' when it may go on now)."""
    if lvl >= 2 or (lvl == 1 and PARENT_OK.get()):
        return ""
    if lvl == 1:
        return (f"REFUSED: a {kind} action of a minor's profile is decided by their parent — it waits in the parent's "
                "approvals")
    return (f"REFUSED: this profile's age band does not allow {kind} actions (the parent can change it in 👥 Users)"
            if kind != NEVER else "REFUSED: not available for a minor's profile")


def decide_refusal(cfg, host, item: dict, user: str | None) -> str:
    """Approving a held tool call: a minor never approves one their level leaves to the parent (decision 7) — '' when
    it may go on (an adult, level 2, or the parent's own decision through the family approvals)."""
    if item.get("kind") != "tool_call" or PARENT_OK.get():
        return ""
    a = item.get("action") or {}
    p = host.get(a.get("plugin", ""))
    kind = kind_of(a.get("plugin", ""), getattr(p, "manifest", None) if p else None, a.get("tool", ""),
                   p.effect(a.get("tool", "")) if p else "")
    lvl = level(cfg, user, kind)
    if lvl >= 2 and not a.get("parent"):
        return ""
    return ("your parent decides this one: it waits in their approvals" if lvl >= 1 else refusal(kind, 0))
