# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""⏳ The long runs' tool (ROADMAP N145): its answers for a model, the conductor's and the agent's calls, the agent's form;
imported by prj_longrun only (at its end), never first.
prj_longrun re-exports these names; the runs themselves are there."""
from __future__ import annotations

import json
import time

from . import sys_config
from .prj_longrun import GONE, LOG, NAME, _live, limits, runs, start, status, stop, sweep

# ---- what the model is told, and the switch (moved here from prj_longrun: the size rule) ------------------
TOOL = {"name": NAME, "description": "Long experiments in the project (hours): «start» a command in the cage in the "
        "background with its limits declared first (wall_s, mem_mb, disk_mb; cpu_s, gpu optional) and the code files "
        "it runs, «status» (its state, its progress line and the log's end, without waiting), «stop», «list». The run "
        "may write one progress line to $LONGRUN_CHECKPOINT/PROGRESS and its checkpoints there; after an interruption "
        "Aurora starts it again with LONGRUN_RESUMED=1, unless its code changed. Its outputs are hashed when it ends.",
        "inputSchema": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["start", "status", "stop", "list"]},
            "run": {"type": "string", "description": "the run's id (status, stop)"},
            "command": {"type": "string"}, "title": {"type": "string"},
            "wall_s": {"type": "integer", "description": "wall-clock seconds, all attempts together"},
            "cpu_s": {"type": "integer", "description": "CPU seconds of the whole run, every process it ever started "
                      "counted, even those the system reaps by itself (C654); each process is also stopped at it"},
            "mem_mb": {"type": "integer", "description": "memory of the run's processes (each one and their sum); "
                       "its /tmp, a RAM disk of the same size, is in it only when the run has a cgroup of its own"},
            "disk_mb": {"type": "integer", "description": "how much the project may grow"},
            "gpu": {"type": "boolean"},
            "outputs": {"type": "array", "items": {"type": "string"}, "description": "patterns of the files to hash"},
            "code_files": {"type": "array", "items": {"type": "string"}, "description": "the code the command runs, "
                           "frozen with it and hashed again before a resume (required with frozen predictions on; at most "
                           "64 files, 64 MB); a module it imports and you do not name is not checked"}},
            "required": ["action"]}}


RULE = ("Long runs (Aurora's rule): an experiment longer than a command's limit is started with long_run (limits "
        "declared first, its code files named) and followed with its status; never wait for it in a loop, and report "
        "its outcome only from long_run's status once it has ended.")


def enabled(cfg: sys_config.Config) -> bool:
    return bool(cfg["AURORA_LONGRUN_ENABLED"])


def rule(cfg: sys_config.Config) -> str:
    return RULE if enabled(cfg) else ""


def off_said(cfg) -> str:
    """Off, or on in the settings and waiting for the restart (C723)."""
    return sys_config.off_said(cfg, "AURORA_LONGRUN_ENABLED", "long runs are off (AURORA_LONGRUN_ENABLED)")


def text(st: dict) -> str:
    lim = st.get("limits") or {}
    out = [f"long run {st['id']} «{st.get('title', '')}»: {str(st.get('status', '')).upper()}"
           + (f" — {st['why']}" if st.get("why") else ""),
           f"attempts {st.get('attempts')}, used {st.get('used_s')} of {lim.get('wall_s')} s; exit {st.get('exit')}"]
    if st.get("progress"):
        out.append(f"progress: {st['progress']}")
    if st.get("finished"):
        out.append(f"outputs: {st.get('outputs_count', 0)} files hashed, manifest SHA-256 {st.get('manifest_sha256')}; "
                   f"report {st.get('report')}" + (f"; frozen entry {st['frozen']} {st.get('integrity')}"
                                                    if st.get("frozen") else ""))
    if st.get("log_tail"):
        out.append("log's end:\n" + st["log_tail"][-1500:])
    if st.get("status") not in GONE:
        out.append("Still going: ask its status later; do not wait for it in a loop.")
    return "\n".join(out)


def act(cfg: sys_config.Config, project: str, a: dict, readonly: bool = False) -> str:
    """The tool's answer (the conductor's and the agent's); a read-only run (the referee) may only look."""
    action = str(a.get("action") or "").strip()
    if not enabled(cfg):                              # C667: off means off — «status» and «list» too (through
        return "REFUSED: " + off_said(cfg)    # sweep they resumed runs)
    if action in ("start", "stop") and readonly:
        return f"REFUSED: {NAME} {action} is not allowed in a read-only run"
    try:
        if action == "start":
            st = start(cfg, project, str(a.get("command") or ""), limits(cfg, a), str(a.get("title") or ""),
                       a.get("outputs") or [], a.get("code_files") or [])
            return text(st) + "\nStarted: follow it with action «status»."
        if action in ("status", "stop"):
            rid = str(a.get("run") or "").strip()
            if action == "stop":
                stop(cfg, project, rid)
            sweep(cfg, project)
            return text(status(cfg, project, rid))
        if action == "list":
            sweep(cfg, project)
            rows = runs(cfg, project)
            return "\n".join(f"{r['id']} {r['status']} «{r.get('title', '')}» {r.get('used_s')} s"
                             for r in rows) or "(no long runs)"
        return "ERROR: action is one of start, status, stop, list"
    except ValueError as e:
        return f"REFUSED: {e}"
    except RuntimeError as e:
        return f"ERROR: {e}"


def offered(cfg: sys_config.Config, goal: str) -> list[dict]:
    """The tool in the agent's form («project» added), in a project's phase when long runs are on."""
    if not enabled(cfg) or not any(w in (goal or "") for w in (NAME, "freeze_predictions")):
        return []
    s = json.loads(json.dumps(TOOL["inputSchema"]))
    s["properties"] = {"project": {"type": "string", "description": "the project's name"}, **s["properties"]}
    s["required"] = ["project", *s["required"]]
    return [{"name": NAME, "description": TOOL["description"], "input_schema": s}]


def agent_call(agent, a: dict) -> str:
    project = str(a.get("project") or a.get("name") or "")
    if not project:
        return f"ERROR: {NAME} needs «project» (the project's name) and «action»."
    out = act(agent.cfg, project, a)
    if isinstance(getattr(agent, "projects", None), set):
        agent.projects.add(project)
    return out


def watch(every_s: int = 60) -> None:
    """At start and then each minute, for each user: sweep() (svc_api starts it)."""
    from . import sys_context
    from .api.core import _admin
    from .api.users import _users
    first = True
    while True:
        if not first:
            time.sleep(every_s)
        first = False
        try:
            names = [u["name"] for u in _users().list()] if _admin() else [None]
        except Exception:  # noqa: BLE001 — the watcher never dies
            continue
        for name in names:
            try:
                with sys_context.acting_as(name):
                    c = sys_config.get()
                    if enabled(c):
                        sweep(c)
            except Exception as e:  # noqa: BLE001 — one user's problem never stops the others'
                LOG.warning("long runs: %s", type(e).__name__)


def any_alive() -> int:
    """How many runs this process is supervising now (sys_fresh: the morning restart waits for them, C631)."""
    return sum(1 for t in list(_live.values()) if t.is_alive())
