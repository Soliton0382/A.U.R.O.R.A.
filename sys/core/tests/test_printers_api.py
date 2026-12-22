# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 phase A through the API (api_printers.py, its own process, the fake printer on 127.0.0.1): a user's printers
and spools are theirs alone, a print starts only after the user's approval, pause/resume/stop at once, a printer the
server cannot reach is saved and marked, and the access code is never in an answer, a log or a plain file."""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WINDOWS = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}


def test_printers_through_the_api(cfg):
    r = subprocess.run([sys.executable, str(HERE / "api_printers.py"), str(cfg.root)], capture_output=True, text=True,
                       timeout=240, env={**WINDOWS, "PATH": "/usr/bin:/bin", "AURORA_ENV_FILE": str(cfg.env_file)})
    assert r.returncode == 0, r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["add"] == 200 and out["reach"] and out["serial_filled"] and out["code_state"] == "set"
    assert out["public_refused"] == 422
    assert out["status"] == "idle" and out["files"] == ["benchy.gcode"]
    assert out["start"] == 200 and out["sent_before_approval"] == 0
    assert out["guest_approve"] == 404                        # boss's approval is not in guest's list
    assert out["approve"] == 200 and out["sent_after_approval"] == 1 and out["after_start"] == "printing"
    # C1026: started while another run held the lock, still recorded as a run with its events
    assert out["approve_queued"] is False
    assert out["approval_run"] == ["approval", True, ["approval.execute", "approval.done"]], out["approval_run"]
    assert out["queued"] == [True, "approved", True] and out["queued_after"] == [True, False], out
    assert out["spool"] == 200
    assert out["guest"] == {k: 404 for k in out["guest"]}, out["guest"]
    assert out["guest_lists"] == [[], []] and out["guest_all"] == 403
    assert out["all"] == {"users": ["boss"], "spools": {"boss": 1, "guest": 0}}
    assert out["pause"] == 200 and out["paused"] == "paused" and out["resume"] == 200
    assert out["stop"] == 200 and out["stopped"] == "idle"
    assert out["sync"] == [200, [True, 2, 1]] and out["sync_guest"] == 404     # the unit read (owner, 20 Dec)
    assert out["usage"] == [200, "list"] and out["using"] == []               # idle: no job's filaments
    assert out["guest_unapproved"] == 422 and out["guest_cannot_approve"] == 403        # C898
    assert out["approved"] == {"addresses": ["127.0.0.1"]}
    assert out["unreach"] == {"saved": 200, "ok": False, "relay": "desktop", "code": "default"}
    assert out["unreach_status"] == 503 and out["unreach_sent"] == 0 and out["unreach_s"] <= 4.0
    assert out["code_in_bodies"] == 0 and out["code_in_logs"] == 0 and out["code_in_files"] == []
    print(json.dumps({k: out[k] for k in ("save_s", "unreach_s")}))
