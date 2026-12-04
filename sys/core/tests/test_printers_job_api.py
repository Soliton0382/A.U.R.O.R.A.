# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 phase B through the API (api_printjob.py, its own process; the stand-in slicer and the fake printer on
127.0.0.1): a project's model sliced into a job, the zip for a USB stick, the upload and a print started only after
the user's own approval, with the unit's slot map from where the spools are loaded; another user reaches nothing."""
import json
import os
import subprocess
import sys
from pathlib import Path

from conftest import write_env
from test_printers_slice import HERE, presets_tree

WINDOWS = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}


def test_a_print_job_through_the_api(tmp_path):
    rec = tmp_path / "calls.jsonl"
    env = write_env(tmp_path, AURORA_SLICER_CMD=f"{sys.executable} {HERE / 'fake_slicer.py'} --record {rec}",
                    AURORA_SLICER_PROFILES=presets_tree(tmp_path).name)
    r = subprocess.run([sys.executable, str(HERE / "api_printjob.py"), str(tmp_path)], capture_output=True, text=True,
                       timeout=240, env={**WINDOWS, "PATH": "/usr/bin:/bin", "AURORA_ENV_FILE": str(env)})
    assert r.returncode == 0, r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["options"] == {"parts": [10, 20], "slicer": True, "nozzles": ["0.4"], "printers": [True], "spools": 2,
                              "roles": ["estetica", "rigida", "strutturale", "tenuta", "urti"]}
    assert out["guest_options"] == 404 and out["guest_spool"] in (404, 422)
    assert out["make"] == 200 and out["filaments"] == [0, 1]
    assert out["usb"][0] == 200 and "LEGGIMI.txt" in out["usb"][1] and len(out["usb"][1]) == 2
    assert out["guest_usb"] == 404 and out["guest_send"] == 404
    assert out["send"] == 200 and out["on_printer"] and out["before"] == 0
    assert out["card"] == {"parts": ["Base", "Leva"], "grams": True}
    assert out["guest_approve"] == 404 and out["approve"] == 200 and out["after"] == 1
    assert out["slot_map"] == [{"t": 0, "canvas_id": 0, "tray_id": 0}, {"t": 1, "canvas_id": 0, "tray_id": 2}]
