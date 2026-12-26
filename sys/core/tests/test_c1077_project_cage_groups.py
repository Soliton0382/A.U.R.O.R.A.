# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1077 (audit 26 Dec): C875 hid the account's group sockets (Evidentia's) from the plugins' cage only; the project
cage (the chat's «compute», the terminal, long runs) and the git cage still reached them. Now hidden there too.
Only a temporary socket here: never the real Evidentia one."""
import subprocess

import pytest

from test_c875_group_sockets import PROBE, _cage_works, served  # noqa: F401 — the fixture, reused


@pytest.mark.skipif(not _cage_works(), reason="a working bubblewrap")
def test_c1077_a_project_command_cannot_reach_a_socket_of_the_accounts_groups(cfg, served):  # noqa: F811
    from aurora import prj_run
    _, svc, open_ = served
    proj = cfg.path("AURORA_PROJECTS_DIR") / "demo"
    proj.mkdir(parents=True)
    (proj / "probe.py").write_text(PROBE)
    out = []
    for target in (svc / "s.sock", open_ / "x.sock"):
        cmd = prj_run.cage(cfg, proj, f"python3 probe.py {target}")
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if r.returncode and "bwrap" in r.stderr:
            pytest.skip(f"cage not available here: {r.stderr[-120:]}")
        out.append(r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-200:])
    assert out[0] != "ok" and out[1] != "ok", out


def test_c1077_the_git_cage_hides_them_too(cfg, served, tmp_path):  # noqa: F811
    from aurora import prj_browse
    _, svc, open_ = served
    proj = tmp_path / "p"
    proj.mkdir()
    args = prj_browse._git_cage(proj, cfg) or []
    if not args:
        pytest.skip("no cage here")
    joined = " ".join(args)
    assert f"--tmpfs {svc}" in joined and f"/dev/null {open_ / 'x.sock'}" in joined
