# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Run Aurora's test suite with her own environment, on the live code or on a sandbox copy."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path


# what the live code's tests read of the installation (the same a sandbox copies: the self plugin's ROOT_FILES)
# C967: sys/evidentia and sys/deploy too — copied into a sandbox since C965, hidden by the cage, their tests failed there
LIVE_READ = ("sys/core", "sys/plugins", "sys/app", "sys/evidentia", "sys/deploy", "pyproject.toml", "install.sh",
             "uninstall.sh", ".env.example", "CHANGELOG.md", "README.md", "README.en.md", ".github")
LIVE_HIDDEN = ("sys/app/keys", "sys/app/tools", "sys/app/build", "sys/app/out")


def live_cage(base: Path, command: str, scratch: Path) -> list[str]:
    """The cage for the LIVE code's tests after a change (C562: they ran as the service itself — a test file of the
    change was code with the service's reach, before the owner had read a line of it when self-change is «by
    herself»). The projects' cage (prj_run) around an empty folder: the installation hidden whole, then its code put
    back read only — never .env, the keys, the state, the vault, the users' folders; no network. `scratch`: the
    empty folder the tests may write in."""
    from . import prj_run
    run = prj_run.cage(None, scratch, command)
    binds = []
    for rel in LIVE_READ:
        if (base / rel).exists():
            binds += ["--ro-bind", str(base / rel), str(base / rel)]
    for rel in LIVE_HIDDEN:
        if (base / rel).is_dir():
            binds += ["--tmpfs", str(base / rel)]
    i = run.index("--clearenv")
    return run[:i] + binds + run[i:]


def run_suite(base: Path, select: str = "", timeout: int = 1800, caged: bool = False, live: bool = False) -> dict:
    """pytest on <base>/sys/core/tests without the GPU tests. {"ok", "passed", "failed", "summary", "output"}.
    `caged`: a sandbox's code, written by the agent and not reviewed yet — run in the projects' cage (prj_run: no
    network, no home, no .env, no host sockets, the sandbox read only and a scratch folder to write in). C420, 28 Oct: those tests ran inside
    aurora-api itself, before any approval — a test file written by a prompt-injected agent was code run as the API."""
    core = base / "sys" / "core"
    expr = "not gpu" + (f" and ({select})" if select else "")
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-rfE", "-k", expr, str(core / "tests")]
    t0 = time.time()
    if caged:
        import shlex
        line = f"PYTHONPATH={shlex.quote(f'{core}:{core / 'tests'}')} " + shlex.join(cmd)
        # the code read only in its cage, an empty folder to write in: the live code after a change (C562) and a
        # sandbox alike (C590: the sandbox was writable whole — a conftest.py left at its root by an earlier test
        # run rewrote the approved file during apply()'s own run, after the fingerprint check)
        import shutil
        import tempfile
        scratch = Path(tempfile.mkdtemp(prefix="aurora-live-tests-" if live else "aurora-box-tests-"))
        try:
            r = subprocess.run(live_cage(base, line, scratch), stdin=subprocess.DEVNULL,   # C966: never the caller's pipe
                               capture_output=True, text=True, timeout=timeout)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    else:
        env = dict(os.environ, PYTHONPATH=f"{core}:{core / 'tests'}", PYTHONDONTWRITEBYTECODE="1")
        for k in ("AURORA_ENV_FILE", "AURORA_PLUGIN", "AURORA_IN_SANDBOX"):   # tests build their own .env, and are not
            env.pop(k, None)                          # a plugin: run from the self plugin's cage they failed 5 (C144)
        r = subprocess.run(cmd, cwd=base, env=env, capture_output=True, text=True, timeout=timeout)
    out = r.stdout + r.stderr
    lines = out.strip().splitlines()
    # C1022: pytest's own count line, not the last line — the cage's C702 note came after it and the run read «0 passed»
    count = re.compile(r"\d+ (passed|failed|errors?|deselected)\b")
    last = next((x for x in reversed(lines) if count.search(x)), lines[-1] if lines else "")
    num = lambda word: int(m.group(1)) if (m := re.search(rf"(\d+) {word}", last)) else 0
    return {"ok": r.returncode == 0, "passed": num("passed"), "failed": num("failed") + num("error"),
            "summary": last, "seconds": round(time.time() - t0, 1), "output": out[-6000:]}
