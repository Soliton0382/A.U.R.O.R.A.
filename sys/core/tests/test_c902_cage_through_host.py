# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C902 (N176 phase 2's «not measured»): the cage as plg_host starts it — the launcher, bubblewrap, the plugin's own
environment — never reaches a socket of one of the account's groups (C875's rule, tested before on plg_sandbox.wrap
alone). A temporary socket in /var/tmp only (test_c875's fixture), never Evidentia's."""
import subprocess

import pytest

from aurora import plg_host
from tests.test_c875_group_sockets import PROBE, _cage_works, served  # noqa: F401 — the fixture


@pytest.mark.skipif(not _cage_works(), reason="a working bubblewrap")
def test_a_plugin_started_by_the_host_cannot_reach_a_group_socket(cfg, served):  # noqa: F811
    base, svc, open_ = served
    folder = cfg.root / "sys" / "plugins" / "other"
    folder.mkdir(parents=True)
    for target in (svc / "s.sock", open_ / "x.sock"):
        p = plg_host.Plugin(name="other", folder=folder, manifest={
            "name": "other", "version": "1", "kind": "mcp", "requires": [], "sandbox": {"network": False},
            "command": ["/usr/bin/python3", "-c", PROBE, str(target)]})
        cfg.values["AURORA_PLUGIN_SANDBOX"] = True
        params = plg_host.PluginHost(cfg)._params(p)
        assert "bwrap" in " ".join(params.args)
        out = subprocess.run([params.command, *params.args], env=params.env, cwd=params.cwd, capture_output=True,
                             text=True, timeout=30)
        assert out.stdout.strip() not in ("", "ok"), (out.stdout, out.stderr[-300:])
