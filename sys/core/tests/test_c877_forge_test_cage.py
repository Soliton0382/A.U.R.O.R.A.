# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C877 (N176 M2): the forge's build test never starts code not yet approved outside the cage (C811 guarded only
plugins(); the test called _session directly). C878 (M3): it runs under the update's rules (stage_manifest): no host,
no network, no folder to write — it had the projects folder writable and the proxy."""
from pathlib import Path

from aurora import agt_forge, agt_forge_update, plg_sandbox

FORGED = {"name": "zz", "version": "1", "kind": "tool", "description": {"it": "x", "en": "x"},
          "command": ["{python}", "server.py"], "requires": ["AURORA_ZZ_TOKEN"], "env": ["AURORA_ZZ_TOKEN"],
          "effects": {"*": "read"}, "forged": {"request": "abc123", "at": "x", "need": "x"}, "hosts": ["api.example.org"],
          "sandbox": {"network": "proxy", "write": ["AURORA_PROJECTS_DIR"]}, "tests": [{"tool": "count", "args": {}}]}


class Cfg(dict):
    def path(self, key):
        return Path("/nonexistent/aurora-test-logs")


class Host:
    def __init__(self, cage: bool):
        self.cfg = Cfg({"AURORA_PLUGIN_SANDBOX": cage})
        self.started = []

    def _session(self, p, work):
        self.started.append(p)
        return "session"

    def _run(self, x):
        raise RuntimeError("not started in the test")


def test_the_cage_off_starts_nothing():
    h = Host(cage=False)
    errs = agt_forge.test(h, FORGED, Path("/nowhere"))
    assert h.started == [] and errs and "cage is off" in errs[0]


def test_the_build_test_runs_under_the_updates_rules():
    h = Host(cage=True)
    agt_forge.test(h, FORGED, Path("/nowhere"))
    m = h.started[0].manifest
    assert m == agt_forge_update.stage_manifest(FORGED)
    assert m["hosts"] == [] and m["env"] == [] and m["requires"] == []
    assert m["sandbox"]["network"] is False and "write" not in m["sandbox"]


def test_its_cage_binds_no_projects_folder_and_has_no_network(cfg, tmp_path):
    env = tmp_path / "filtered.env"
    env.write_text("X=1\n")
    plugin = tmp_path / "plugin"
    plugin.mkdir()
    args = plg_sandbox.wrap(["true"], plugin, agt_forge_update.stage_manifest(FORGED), env, cfg)
    projects = str(cfg.path("AURORA_PROJECTS_DIR"))
    binds = [args[i + 1] for i, a in enumerate(args) if a == "--bind"]
    assert projects not in binds and "--unshare-net" in args and "HTTP_PROXY" not in args
