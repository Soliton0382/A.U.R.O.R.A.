# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📦 A project's size against two thresholds, yellow and red (C915; owner, 16 Dec: «controllando la dimensione del
progetto si notifica che sta eccedendo il limite di 100gb ad esempio e si chiede se consentire oppure no... le soglie
classiche warning red con possibilità di alzare le soglie per singolo progetto»).

AURORA_PROJECT_SIZE_WARN_GB and AURORA_PROJECT_SIZE_RED_GB (Settings, category «projects»; 0 = that threshold off) are
every project's; a project may have its own beside its policy (state/projects/<name>/size.json, the project's page).
Every ten minutes (watch) each project is measured like du (prj_run_disk.disk_bytes, no link followed): past yellow, a
notification; past red, the owner is asked (approval «project_size»). Allowed: that project's red becomes its size and
a half. Until then no new command (prj_run.run) nor long run (prj_longrun.start) starts in it (refuse); what runs
already is not stopped (a long run has its own disk ceiling, AURORA_LONGRUN_MAX_DISK_MB). Back under red, the question
is forgotten: a new crossing asks again."""
from __future__ import annotations

import json
import logging
import math
import re
import time
from pathlib import Path

from . import prj_run_disk, sys_config
from . import sys_users_layout as L

GB = 1024 ** 3
NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")      # prj_run.NAME, prj_policy.NAME
EVERY_S = 600
LOG = logging.getLogger("aurora.projects")
EMPTY = {"warn_gb": None, "red_gb": None, "bytes": None, "level": "ok", "checked": None, "asked": None}


def _file(cfg: sys_config.Config, project: str) -> Path:
    if not NAME.fullmatch(project or ""):
        raise ValueError("project names: lowercase letters, digits, . _ - (max 64)")
    return L.place(cfg, "state", cfg.user) / "projects" / project / "size.json"


def load(cfg: sys_config.Config, project: str) -> dict:
    f = _file(cfg, project)
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return dict(EMPTY)
    return {**EMPTY, **{k: d.get(k) for k in EMPTY if k in d}}


def _save(cfg: sys_config.Config, project: str, d: dict) -> None:
    f = _file(cfg, project)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(d), encoding="utf-8")
    tmp.replace(f)


def limits(cfg: sys_config.Config, project: str, d: dict | None = None) -> tuple[float, float]:
    """(yellow, red) in GB: the project's own where set, every project's otherwise; 0 = off."""
    d = d or load(cfg, project)
    warn = d["warn_gb"] if d["warn_gb"] is not None else float(cfg["AURORA_PROJECT_SIZE_WARN_GB"])
    red = d["red_gb"] if d["red_gb"] is not None else float(cfg["AURORA_PROJECT_SIZE_RED_GB"])
    return float(warn), float(red)


def level(size: int | None, warn: float, red: float) -> str:
    if size is None:
        return "ok"
    if red > 0 and size >= red * GB:
        return "red"
    return "warn" if warn > 0 and size >= warn * GB else "ok"


def _gb(x: float | None) -> float | None:
    if x in (None, ""):
        return None
    v = float(x)
    if not math.isfinite(v) or v < 0 or v > 1_000_000:
        raise ValueError("a threshold in GB, 0 to 1000000 (0 = off), or empty for every project's")
    return v


def set_limits(cfg: sys_config.Config, project: str, warn_gb, red_gb) -> dict:
    """The project's own thresholds (None: every project's). ValueError for a bad value or yellow above red."""
    d = load(cfg, project)
    d["warn_gb"], d["red_gb"] = _gb(warn_gb), _gb(red_gb)
    warn, red = limits(cfg, project, d)
    if warn > 0 and red > 0 and warn > red:
        raise ValueError("the yellow threshold must not be above the red one")
    d["level"] = level(d["bytes"], warn, red)
    if d["level"] != "red":
        d["asked"] = None
    _save(cfg, project, d)
    return view(cfg, project, d)


def view(cfg: sys_config.Config, project: str, d: dict | None = None) -> dict:
    d = d or load(cfg, project)
    warn, red = limits(cfg, project, d)
    return {"warn_gb": d["warn_gb"], "red_gb": d["red_gb"], "warn_used": warn, "red_used": red,
            "gb": None if d["bytes"] is None else round(d["bytes"] / GB, 2), "level": d["level"],
            "checked": d["checked"], "asked": d["asked"]}


def refuse(cfg: sys_config.Config, project: str) -> None:
    """RuntimeError while the project is past its red threshold, as last measured (the watcher's)."""
    d = load(cfg, project)
    warn, red = limits(cfg, project, d)
    if level(d["bytes"], warn, red) == "red":
        raise RuntimeError(f"the project takes {d['bytes'] / GB:.1f} GB, past its red threshold ({red:g} GB): the "
                           "owner was asked (Approvals) whether to let it grow; nothing new runs in it until then, or "
                           "until it is smaller, or its threshold is raised on its page (C915)")


def allow(cfg: sys_config.Config, project: str) -> dict:
    """The owner allowed it: the project's red becomes its size and a half (at least one GB more)."""
    d = load(cfg, project)
    size = (d["bytes"] or 0) / GB
    d["red_gb"] = float(math.ceil(max(size * 1.5, size + 1)))
    if d["warn_gb"] is not None and d["warn_gb"] > d["red_gb"]:
        d["warn_gb"] = d["red_gb"]
    d["level"], d["asked"] = level(d["bytes"], *limits(cfg, project, d)), None
    _save(cfg, project, d)
    LOG.info("audit: project %s may grow to %g GB (C915)", project, d["red_gb"])
    return view(cfg, project, d)


def check(cfg: sys_config.Config, project: str, tell, ask) -> dict:
    """Measure one project; tell(project, gb, warn) once when it passes yellow; ask(project, gb, red) -> approval id,
    once when it passes red."""
    d = load(cfg, project)
    try:
        d["bytes"] = prj_run_disk.disk_bytes(cfg.path("AURORA_PROJECTS_DIR") / project)
    except prj_run_disk.Unmeasurable as e:
        LOG.warning("project %s: size not measured: %s", project, e)
        return view(cfg, project, d)
    warn, red = limits(cfg, project, d)
    before, d["level"], d["checked"] = d["level"], level(d["bytes"], warn, red), time.time()
    gb = round(d["bytes"] / GB, 1)
    if d["level"] == "red" and not d["asked"]:
        d["asked"] = ask(project, gb, red)
    elif d["level"] == "warn" and before == "ok":
        tell(project, gb, warn)
    if d["level"] != "red":
        d["asked"] = None
    _save(cfg, project, d)
    return view(cfg, project, d)


def sweep(cfg: sys_config.Config, tell, ask) -> None:
    root = cfg.path("AURORA_PROJECTS_DIR")
    if not root.is_dir():
        return
    for p in sorted(root.iterdir()):
        if p.is_dir() and not p.is_symlink() and not p.name.startswith("."):
            try:
                check(cfg, p.name, tell, ask)
            except (OSError, ValueError) as e:            # one project's problem never stops the others'
                LOG.warning("project %s: size: %s", p.name, type(e).__name__)


def _notify(cfg: sys_config.Config):
    """tell and ask for the watcher: a notification, an approval request (the API's)."""
    from .api.core import note
    from .sys_approvals import Approvals
    from .sys_lang import say

    def tell(project: str, gb: float, warn: float) -> None:
        note("projects", "project.size_warn", {"project": project, "text": say(
            f"Il progetto «{project}» occupa {gb:g} GB: ha passato la soglia gialla ({warn:g} GB).",
            f"The project «{project}» takes {gb:g} GB: past its yellow threshold ({warn:g} GB).", cfg)})

    def ask(project: str, gb: float, red: float) -> str:
        item = Approvals(cfg).request(
            "project_size", "write_local",
            say(f"Il progetto «{project}» ha superato {red:g} GB: lo lascio crescere?",
                f"The project «{project}» passed {red:g} GB: may it grow?", cfg),
            say(f"Occupa {gb:g} GB, oltre la soglia rossa di {red:g} GB. Finché non decidi, nel progetto non parte "
                "nessun comando né esperimento nuovo (quelli in corso continuano). Approvando, la sua soglia rossa "
                f"diventa {math.ceil(max(gb * 1.5, gb + 1)):g} GB; rifiutando resta ferma: liberalo o alza la soglia "
                "dalla sua pagina.",
                f"It takes {gb:g} GB, past the red threshold of {red:g} GB. Until you decide, no new command nor "
                "experiment starts in it (those going on continue). Approved, its red threshold becomes "
                f"{math.ceil(max(gb * 1.5, gb + 1)):g} GB; rejected, it stays: free it or raise the threshold on its "
                "page.", cfg),
            {"project": project, "GB": gb, "red": red}, {"project": project})
        note("projects", "approval.pending", {"id": item["id"], "kind": "project_size", "title": item["title"]})
        return item["id"]
    return tell, ask


def watch(every_s: int = EVERY_S, first_s: int = 120) -> None:
    """Two minutes after start, then every ten, for each user: sweep() (svc_api starts it)."""
    from . import sys_context
    from .api.core import _admin
    from .api.users import _users
    wait = first_s
    while True:
        time.sleep(wait)
        wait = every_s
        try:
            names = [u["name"] for u in _users().list()] if _admin() else [None]
        except Exception:  # noqa: BLE001 — the watcher never dies
            continue
        for name in names:
            try:
                with sys_context.acting_as(name):
                    c = sys_config.get()
                    sweep(c, *_notify(c))
            except Exception as e:  # noqa: BLE001 — one user's problem never stops the others'
                LOG.warning("project sizes: %s", type(e).__name__)
