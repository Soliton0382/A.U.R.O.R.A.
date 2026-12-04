# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C884 (N176 L2): the polkit rule lets the services' account only START root's oneshots (a restore, the NAS mount,
Evidentia's NAS and backup) — never stop, restart or reload one half done. C885 (L11): aurora-reset.service has the
common hardening block. The rule is run in node with a fake polkit when node is there."""
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _mod():
    spec = importlib.util.spec_from_file_location("sis", ROOT / "sys/core/script/sys_install_services.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _rule(mod) -> str:
    units = ["aurora-api.service", "aurora-restore.service", "aurora-mount.service", "aurora-evidentia-nas.service",
             "evidentia-backup.service", "aurora-reset.service"]
    return mod.POLKIT.substitute(user="aurora", managers='"aurora", "owner"', power="",
                                 units=", ".join(f'"{u}"' for u in units),
                                 start_only=", ".join(f'"{u}"' for u in mod.START_ONLY))


JS = """
const rules = [];
const polkit = {Result: {YES: "yes"}, addRule: f => rules.push(f)};
eval(require("fs").readFileSync(0, "utf8"));
const out = {};
for (const [unit, verb] of %s) {
  const action = {id: "org.freedesktop.systemd1.manage-units", lookup: k => ({unit, verb})[k]};
  out[unit + " " + verb] = rules.map(r => r(action, {user: "aurora"})).find(x => x) || "no";
}
console.log(JSON.stringify(out));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="node runs the rule")
def test_roots_oneshots_are_started_never_stopped():
    mod = _mod()
    asks = [[u, v] for u in ("aurora-restore.service", "aurora-mount.service", "aurora-evidentia-nas.service",
                             "evidentia-backup.service", "aurora-api.service", "aurora-reset.service")
            for v in ("start", "stop", "restart", "reload")]
    r = subprocess.run(["node", "-e", JS % json.dumps(asks)], input=_rule(mod), capture_output=True, text=True, timeout=30)
    got = json.loads(r.stdout)
    for u in mod.START_ONLY:
        assert got[f"{u} start"] == "yes" and got[f"{u} stop"] == got[f"{u} restart"] == got[f"{u} reload"] == "no", u
    assert all(got[f"aurora-api.service {v}"] == "yes" for v in ("start", "stop", "restart", "reload"))


def test_the_list_is_the_four_of_the_audit():
    assert set(_mod().START_ONLY) == {"aurora-restore.service", "aurora-mount.service", "aurora-evidentia-nas.service",
                                      "evidentia-backup.service"}


def test_the_reset_unit_carries_the_hardening_block():
    mod = _mod()
    import pwd
    me = pwd.getpwuid(__import__("os").getuid()).pw_name
    block = mod.hardening(ROOT, me, False)
    unit = mod.RESET_UNIT.substitute(user=me, root=ROOT, exec="/bin/true", hardening=block)
    for line in ("NoNewPrivileges=yes", "ProtectSystem=strict", "UMask=0007", "ProtectHome=read-only",
                 "CapabilityBoundingSet=", "RestrictSUIDSGID=yes"):
        assert line in unit
    src = (ROOT / "sys/core/script/sys_install_services.py").read_text()
    assert 'hardening=hardening(root, sys_config.service_user(cfg), False) if cfg["AURORA_SERVICE_HARDENING"]' in src
