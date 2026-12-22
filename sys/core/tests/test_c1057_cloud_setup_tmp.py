# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1057: every run of sys_cloud_setup.py (the installer asks it twice or more) left a throw-away root in the temporary
folder whose .env held the cloud key in clear — 20 of them on the Windows test machine, where %TEMP% is never emptied.
The root now goes when the process ends."""
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script"


def test_the_throw_away_root_and_its_key_are_gone_at_exit(tmp_path):
    env = dict(os.environ, TMPDIR=str(tmp_path), TEMP=str(tmp_path), TMP=str(tmp_path), PYTHONPATH=str(SCRIPT))
    code = ("import sys_cloud_setup as m; c = m._cfg('anthropic', 'sk-test-c1057'); "
            "print((c.root / '.env').read_text().count('sk-test-c1057'))")
    r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "1"                       # the key was in the root while the process ran
    assert not list(tmp_path.glob("aurora-cloud-setup-*"))   # and nothing of it is left
