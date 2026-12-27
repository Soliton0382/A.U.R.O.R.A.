# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1046: install.sh asked `aurora-root verify` of a launcher left by another installation (its root.conf pointing to
another folder) or older than `verify`, and stopped with «Il codice non è come firmato» — the wrong reason, no way on.
Now each case is said with the folder it is about and the step that brings aurora-root here; the check itself is
never skipped. The block is run as written, only its three system paths pointed at a scratch folder."""
import re
import subprocess
from pathlib import Path

import pytest

INSTALL = Path(__file__).resolve().parents[3] / "install.sh"


def _block() -> str:
    s = INSTALL.read_text(encoding="utf-8")
    a = s.index("if [ -x /usr/local/sbin/aurora-root ]; then\n  AR_REPO=")
    b = s.index("\nfi\n", s.index("if ! AR_SAID=", a)) + 4
    return s[a:b]


def _run(tmp_path, conf: str | None, lib: bool, verify: str, code: int):
    shim = tmp_path / "aurora-root"
    shim.write_text(f"#!/bin/sh\necho '{verify}'\nexit {code}\n")
    shim.chmod(0o755)
    if conf is not None:
        (tmp_path / "root.conf").write_text(conf + "\n")
    if lib:
        (tmp_path / "lib/sys/core/script").mkdir(parents=True, exist_ok=True)
        (tmp_path / "lib/sys/core/script/sys_root.py").write_text("")
    block = (_block().replace("/usr/local/sbin/aurora-root", str(shim))
             .replace("/etc/aurora/root.conf", str(tmp_path / "root.conf"))
             .replace("/usr/local/lib/aurora", str(tmp_path / "lib")))
    here = tmp_path / "here"
    here.mkdir(exist_ok=True)
    # C1116's hold of the services is its own test (test_c1116_install_hold): never the real units from a test
    script = f'set -euo pipefail\nROOT={here}\nIT=0\nt() {{ echo "$2"; }}\nhold_services() {{ :; }}\n{block}\necho PASSED\n'
    r = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout, here


def test_the_block_is_still_the_first_thing_the_installer_does():
    s = INSTALL.read_text(encoding="utf-8")
    assert s.index("AR_SAID=$(/usr/local/sbin/aurora-root verify") < s.index('step "1. ')
    assert len(re.findall(r"aurora-root verify 2>&1", s)) == 1


def test_signed_here_goes_on(tmp_path):
    here = tmp_path / "here"
    code, out, _ = _run(tmp_path, str(here), True, "✅ codice come firmato", 0)
    assert code == 0 and "PASSED" in out


def test_not_as_signed_here_stops_and_shows_the_list(tmp_path):
    code, out, here = _run(tmp_path, str(tmp_path / "here"), True, "~ sys/core/aurora/x.py", 1)
    assert code == 1 and "x.py" in out and f"The code of {here} is not as signed" in out


@pytest.mark.parametrize("conf,lib", [("/opt/other-aurora", True), (None, False), ("{here}", False)])
def test_another_installation_or_a_missing_root_copy_is_said_with_the_way_on(tmp_path, conf, lib):
    conf = conf.replace("{here}", str(tmp_path / "here")) if conf else conf
    code, out, here = _run(tmp_path, conf, lib, "✅", 0)
    assert code == 1 and "PASSED" not in out and "belongs to another installation" in out and str(here) in out
    assert "aurora-root.old && ./install.sh" in out


def test_an_aurora_root_older_than_verify_is_told_to_update(tmp_path):
    code, out, _ = _run(tmp_path, str(tmp_path / "here"), True,
                        "✗ con sudo: la chiave del proprietario è di root (sudo aurora-root …)", 1)
    assert code == 1 and "older than this installer" in out and "sudo aurora-root sign" in out
