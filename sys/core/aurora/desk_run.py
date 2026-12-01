# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖥️ N157 stage 4a: the chat asks a learned procedure to be done (`desk_run`), the owner approves it on the phone, the
runner does it (for now on the virtual desktop in a window), and Aurora says the result in the chat.

Asking is not doing: root's verifier checks the procedure and the values, the phone shows what will happen and the
owner's fingerprint answers; Aurora only carries. What the procedure read comes back as data, quoted, never as an
instruction (review 4.7). For now the owner's only (N177 will route each user's own desktops).
"""
from __future__ import annotations

import re
import time

from . import desk_post, sys_config, sys_context, sys_line

NAME = "desk_run"
WAIT_APPROVAL_S, WAIT_RUN_S, EVERY_S = 180, 600, 2.0
TOOL = {"name": NAME, "description": (
    "Do one of the procedures Aurora learned (see desktop_skills for their ids and values) on the owner's desktop — "
    "for now the virtual desktop shown in a window of his screen. The owner must approve it on his phone with the "
    "fingerprint: say so, and that the result will come in the chat. Use it when he wants it done by the program on his "
    "computer (to see it, or because only the program can); for a plain answer the direct tools are better."),
    "input_schema": {"type": "object", "required": ["id", "values"], "properties": {
        "id": {"type": "string", "description": "the procedure's id, e.g. gen:linux/kcalc/calcola"},
        "values": {"type": "object", "description": "its values by name, e.g. {\"espressione\": \"6*7\"}"}}}}


def _owner(cfg: sys_config.Config) -> bool:
    from .sys_users import Users
    admin = Users(cfg.base or cfg).admin_name()
    return admin is None or sys_context.user() in (None, admin)


def offered(cfg: sys_config.Config, goal: str) -> list[dict]:
    from . import desk_catalog
    if sys_context.anonymous_now() or not _owner(cfg) or not desk_catalog.WANTS.search(goal or ""):
        return []
    return [TOOL]


ON_DESK = re.compile(r"\b(?:calcolatrice|kcalc|kate|dolphin|konsole)\b|\b(?:sul|nel|col) (?:pc|computer|desktop)\b|"
                     r"aurora desktop|desktop virtuale|con (?:il|lo|la|l') ?(?:programma|app)\b", re.I)


def asked(cfg: sys_config.Config, question: str) -> bool:
    """C829: the message asks a program of the desktop to do it («con la calcolatrice»): the tools' agent, never the
    short computation path, which would answer with a Python program of its own."""
    return bool(ON_DESK.search(question or "")) and bool(offered(cfg, question))


def quoted(read: str) -> str:
    """What the screen showed, as data: printable, short, in quotes."""
    s = "".join(c for c in str(read) if c.isprintable())[:120]
    return "«" + s.replace("«", "‹").replace("»", "›") + "»"


def _say(text: str) -> None:
    from .api.core import note
    note("desk", "desk.done", {"text": text})


def watch(number: int, title: str, ask=desk_post.ask, say=_say, clock=time.monotonic, sleep=time.sleep) -> str:
    """Wait for the runner's end (or the lack of approval) and say it in the chat once."""
    start, last = clock(), {}
    while True:
        try:
            last = ask({"op": "status", "number": number})
        except OSError:
            last = {}
        st = last.get("state")
        if st in ("done", "stopped"):
            break
        waited = clock() - start
        if last.get("status") != "ok" and waited > WAIT_APPROVAL_S:
            say(f"{title}: nessuna approvazione dal telefono entro {WAIT_APPROVAL_S // 60} minuti, non l'ho fatto.")
            return "unapproved"
        if waited > WAIT_APPROVAL_S + WAIT_RUN_S:
            say(f"{title}: l'esecuzione non ha finito in tempo, l'ho lasciata.")
            return "timeout"
        sleep(EVERY_S)
    if st == "done":
        got = f": ho letto {quoted(last['read'])}" if last.get("read") else ""
        say(f"{title}: fatto{got}.")
    else:
        say(f"{title}: mi sono fermata — {quoted(last.get('why') or 'senza motivo detto')}.")
    return st


def agent_call(agent, a: dict) -> str:
    if sys_context.anonymous_now() or not _owner(agent.cfg):
        return f"ERROR: {NAME} is the owner's only for now"
    pid, values = a.get("id"), a.get("values")
    if not isinstance(pid, str) or not isinstance(values, dict):
        return "ERROR: id (text) and values (object)"
    try:
        out = desk_post.ask({"op": "request", "id": pid, "values": {k: str(v) for k, v in values.items()}})
    except OSError as e:
        return f"ERROR: the desktop verifier does not answer ({str(e)[:80]})"
    title = pid.split("/", 1)[-1]
    if out.get("status") == "approve":
        sys_line.post(desk_post.approve_event(out), agent.cfg)
        sys_context.start(watch, out["number"], title, name=f"desk-run-{out['number']}")
        return (f"Asked the owner's approval on his phone (request {out['number']}, it expires in 2 minutes). Tell "
                "him: approve it on the phone with the fingerprint; you will say the result here when it is done.")
    if out.get("status") == "trusted":
        if not out.get("delivered"):
            return "ERROR: trusted, but the runner on the PC is not connected (Aurora Desktop's runner)"
        sys_context.start(watch, out["number"], title, name=f"desk-run-{out['number']}")
        return "A trusted procedure: started without asking; you will say the result here when it is done."
    return f"REFUSED by the desktop verifier: {out.get('why', out.get('status'))}"
