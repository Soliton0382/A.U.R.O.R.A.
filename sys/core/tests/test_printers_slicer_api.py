# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 C through the API (api_slicer.py, its own process): the slicer's line for every user, the weekly check and
its trial for the admin only, the switch approved by the admin only and then a command card for root — the version
the services print with unchanged by Aurora."""
import json
import os
import subprocess
import sys

from conftest import write_env
from test_printers_slice import HERE

WINDOWS = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}


def test_the_slicer_through_the_api(tmp_path):
    env = write_env(tmp_path, AURORA_SLICER_CMD=f"{sys.executable} {HERE / 'fake_slicer.py'} --record {tmp_path / 'c.jsonl'}")
    r = subprocess.run([sys.executable, str(HERE / "api_slicer.py"), str(tmp_path)], capture_output=True, text=True,
                       timeout=240, env={**WINDOWS, "PATH": "/usr/bin:/bin", "AURORA_ENV_FILE": str(env)})
    assert r.returncode == 0, r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["guest_view"] == ["account", "active", "install", "ok", "why"]
    assert out["boss_before"] == "2.5.3" and out["guest_check"] == 403 and out["check"] == {"started": True}
    assert out["verdict"] == "agree", out["why"]
    assert out["guest_approve"] == 404 and out["approve"] == 200          # the card is in the admin's own store
    assert out["card"] == "sudo aurora-root install slicer --version 2.6.0"
    assert out["if_due"] == {"started": False, "why": "checked less than a week ago"}
    assert out["switched"] == "2.5.3"                                      # Aurora never switches by herself
    assert out["installs"] and all("--user" in c for c in out["installs"])
