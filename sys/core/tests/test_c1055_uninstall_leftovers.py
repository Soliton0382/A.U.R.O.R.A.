# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1055: the clean install on the test machine (22 Dec) found these faults of uninstall.sh: root's launcher
/usr/local/sbin/aurora-root left after its copy was deleted (the next install.sh stopped on it), the documents'
unsealing run after the .venv was gone («Failed to find executable»), `caddy untrust` asking an admin API that
the stopped services no longer had (it failed and said ✓, Caddy's root stayed trusted), and — seen on the second
run — the polkit rule and Aurora's sealed key left because the owner cannot look into root's folders."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
UNINSTALL = (REPO / "uninstall.sh").read_text(encoding="utf-8")
sys.path.insert(0, str(REPO / "sys" / "core" / "script"))


def test_the_launcher_it_removes_is_the_one_sys_root_writes():
    import sys_root
    exec_line = [ln for ln in sys_root.SHIM_TEXT.splitlines() if ln.startswith("exec ")][0]
    assert f"grep -qxF '{exec_line}' /usr/local/sbin/aurora-root" in UNINSTALL


def _loop(tmp_path: Path, choice: str) -> list[str]:
    start = UNINSTALL.index("for d in .venv sys/runtime; do")
    end = start + re.search(r"^done$", UNINSTALL[start:], re.M).end()
    for d in (".venv", "sys/runtime"):
        (tmp_path / d).mkdir(parents=True)
    script = f'ROOT="{tmp_path}"; CHOICE={choice}; run() {{ echo "$@"; }}; ok() {{ :; }}\ncd "$ROOT"\n{UNINSTALL[start:end]}'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout.splitlines()


def test_the_venv_stays_for_the_unsealing_when_everything_goes(tmp_path):
    assert not any(".venv" in ln for ln in _loop(tmp_path, "2"))          # it goes with the folder, after usr/
    assert any(ln.endswith("/.venv") for ln in _loop(tmp_path / "keep", "1"))
    assert UNINSTALL.index("sys_unseal_export.py") < UNINSTALL.index('run sudo rm -rf "$ROOT"; ok')


def test_root_s_folders_are_looked_into_with_sudo():
    # the polkit rule and the sealed key stayed: the owner cannot see into rules.d nor credstore.encrypted
    assert "if sudo test -f /etc/polkit-1/rules.d/50-aurora.rules" in UNINSTALL
    assert 'sudo test -e "$CRED"' in UNINSTALL and '[ -e "$CRED" ]' not in UNINSTALL


def test_caddy_s_root_is_untrusted_by_its_file_never_through_the_admin_api():
    code = "\n".join(ln for ln in UNINSTALL.splitlines() if not ln.lstrip().startswith("#"))
    calls = re.findall(r"run sudo caddy untrust[^\n;]*|run caddy untrust[^\n;]*", code)
    assert calls and all("--cert" in c for c in calls)
    assert "SVC_HOME/.local/share/caddy/pki/authorities/local/root.crt" in UNINSTALL
