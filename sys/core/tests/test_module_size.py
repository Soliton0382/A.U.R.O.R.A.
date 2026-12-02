# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""No monoliths (the owner's rule: a module per area, under 500 lines, so a change and a fault stay easy to find).

A ratchet: a new file stays within LIMIT; the files that were over it when the rule got its test may not grow, and
each one that is split leaves this list (its ceiling is then LIMIT like everyone's)."""
from pathlib import Path

LIMIT = 500
CORE = Path(__file__).resolve().parents[1]
ROOTS = (CORE, CORE.parent / "evidentia")
SKIP = {"tests", "node_modules", "vendor", "build", "__pycache__", ".venv"}
OVER = {                                    # the ceiling each may not pass, until it is split
    "core/aurora/mdl_router.py": 859,
    "core/aurora/agt_loop.py": 736,
    "core/script/sys_root.py": 709,
    "core/script/svc_harvester.py": 639,
    "evidentia/evidentia/api.py": 624,
    "core/script/sys_install_services.py": 611,
    "core/aurora/api/agents.py": 605,
    "core/aurora/api/users.py": 587,
    "core/aurora/agt_forge.py": 578,
    "core/aurora/api/core.py": 572,
    "core/aurora/prj_longrun.py": 562,
    "core/aurora/sys_backup.py": 556,
    "core/aurora/local/net_vpn.py": 546,
    "core/script/sys_restore.py": 542,
    "core/aurora/sys_config.py": 531,
    "core/webui/js/modules/chat.js": 529,
    "core/script/sys_root_desk.py": 528,
    "core/aurora/prj_discover.py": 519,
    "core/aurora/api/routines.py": 517,
    "core/aurora/net_certs.py": 509,
    "core/webui/js/modules/dj_player.js": 504,
    "core/desk/app/recorder.py": 502,
}


def _sources():
    for root in ROOTS:
        if not root.is_dir():
            continue
        for f in root.rglob("*"):
            if f.suffix in (".py", ".js") and f.is_file() and not SKIP & set(f.relative_to(root).parts):
                yield f.relative_to(CORE.parent).as_posix(), f


def test_no_module_grows_past_its_ceiling():
    bad = []
    for rel, f in _sources():
        n = sum(1 for _ in f.open(encoding="utf-8", errors="replace"))
        cap = OVER.get(rel, LIMIT)
        if n > cap:
            bad.append(f"{rel}: {n} lines (at most {cap}: split it)")
    assert not bad, "\n".join(bad)


def test_a_split_file_leaves_the_list():
    lines = {rel: sum(1 for _ in f.open(encoding="utf-8", errors="replace")) for rel, f in _sources()}
    stale = [rel for rel in OVER if rel in lines and lines[rel] <= LIMIT]
    assert not stale, f"under {LIMIT} now, take them out of OVER: {stale}"
