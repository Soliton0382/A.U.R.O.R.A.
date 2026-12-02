# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C818 (audit 1 Dec): a caged plugin's seal key comes as one of its secrets — the launcher's file, read once and
emptied (C672) — never in an environment the kernel keeps for any program of the cage to read."""
import os

import pytest

from aurora import plg_sandbox, sys_config, sys_seal


@pytest.fixture
def host_params(cfg, tmp_path, monkeypatch):
    from aurora import plg_deps, plg_host
    monkeypatch.setattr(plg_deps, "verify", lambda *a, **k: None)
    monkeypatch.setattr(plg_sandbox, "bwrap", lambda: "/usr/bin/bwrap")

    def params(command):
        m = {"name": "zz", "command": command, "seal_keys": ["calendar"], "sandbox": {"network": False}}
        return plg_host.PluginHost(cfg)._params(plg_host.Plugin("zz", tmp_path, m)).env
    return params


def test_the_key_is_a_secret_of_the_plugin_never_its_environment(cfg, host_params):
    env = host_params(["{python}", "server.py"])
    assert not [k for k in env if k.startswith("AURORA_SEAL_KEY_")]
    assert env[sys_config.PLUGIN_SECRET + "SEAL_KEY_CALENDAR"] == sys_seal._key(cfg, cfg.user, "calendar").hex()


def test_a_program_not_of_aurora_s_python_gets_no_key(host_params):
    env = host_params(["{root}/prog", "stdio"])
    assert not [k for k in env if "SEAL_KEY" in k]


def test_inside_the_plugin_the_key_from_the_file_opens_what_the_host_sealed(cfg, tmp_path, monkeypatch):
    blob = sys_seal.seal(cfg, b"an invented appointment", "calendar.db", cfg.user, "calendar")
    key = sys_seal._key(cfg, cfg.user, "calendar")
    secrets = tmp_path / "secrets"
    secrets.write_text(f'SEAL_KEY_CALENDAR="{key.hex()}"\n')
    monkeypatch.setenv("AURORA_PLUGIN", "zz")
    monkeypatch.setenv(sys_config.PLUGIN_SECRETS_FILE, str(secrets))
    monkeypatch.setattr(sys_seal, "key_file", lambda *a: tmp_path / "no-key-files-in-the-cage")
    sys_config._plugin_secrets = None
    try:
        assert sys_seal.unseal(cfg, blob, "calendar.db", cfg.user, "calendar") == b"an invented appointment"
        assert secrets.read_text() == "" and not (tmp_path / "no-key-files-in-the-cage").exists()
    finally:
        sys_config._plugin_secrets = None
        os.environ.pop(sys_config.PLUGIN_SECRETS_FILE, None)
