# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 §13 D1/D3 through the API (api_library.py, its own process; the stand-in slicer and the fake printer on
127.0.0.1): a model put in the user's folder with its licence, told once («Preparo e stampo?»), also one dropped by
hand; sliced and sent: an approval card with the licence, nothing started; another user reaches nothing."""
import json
import os
import subprocess
import sys

from conftest import write_env
from test_printers_slice import HERE, presets_tree

WINDOWS = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}


def test_the_models_folder_through_the_api(tmp_path):
    rec = tmp_path / "calls.jsonl"
    env = write_env(tmp_path, AURORA_SLICER_CMD=f"{sys.executable} {HERE / 'fake_slicer.py'} --record {rec}",
                    AURORA_SLICER_PROFILES=presets_tree(tmp_path).name)
    r = subprocess.run([sys.executable, str(HERE / "api_library.py"), str(tmp_path)], capture_output=True, text=True,
                       timeout=240, env={**WINDOWS, "PATH": "/usr/bin:/bin", "AURORA_ENV_FILE": str(env)})
    assert r.returncode == 0, r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["put"] == 200 and out["told_put"] == ["gancio.stl"] and out["told_user"] == ["boss"]
    assert out["list"] == [["gancio.stl", "cc-by"]] and out["folder"]
    assert out["guest_list"] == [] and out["guest_licence"] == 404 and out["guest_job"] == 404
    assert out["guest_scan"] == 403 and out["bad_name"] == 422
    assert out["scan"] == {"told": 1} and out["scan_again"] == {"told": 0}
    assert out["job"] == 200 and out["guest_send"] == 404 and out["send"] == 200
    assert out["started"] == 0 and out["card"] == {"status": "pending", "licence": True}
    assert out["paint"] == [200, [0]] and out["colours_png"] == [200, "image/png", True]          # C1036
    assert out["colours_bad"] == 422 and out["guest_colours"] == 404


def test_the_proposal_is_a_notification_that_opens_the_printers_page():
    from aurora import sys_push
    kind, view, titles = sys_push.TEXTS["printer.model"]
    assert kind in sys_push.KINDS and view == "printers" and set(titles) == {"it", "en"}
