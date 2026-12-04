# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C901 (N176, C849's intermediate step): a plugin imports root's signed copy of the core (/usr/local/lib/aurora) when
this machine has one, with INSTALL_ROOT naming the installation; the tree only where there is none, said in Health.
A temporary «root's copy» stands for the real one (its owner checked as root's: the test makes the check see uid 0)."""
import os
from pathlib import Path

from aurora import plg_host, plg_sandbox, sys_health


def _lib(tmp_path, monkeypatch) -> Path:
    lib = tmp_path / "lib" / "sys" / "core"
    (lib / "aurora").mkdir(parents=True)
    (lib / "aurora" / "sys_config.py").write_text("# root's copy\n")
    os.chmod(lib, 0o755)
    os.chmod(lib / "aurora", 0o755)
    real = os.lstat

    class St:
        def __init__(self, st):
            self._st = st

        def __getattr__(self, k):
            return 0 if k == "st_uid" else getattr(self._st, k)
    monkeypatch.setattr(plg_sandbox.os, "lstat", lambda p: St(real(p)) if str(p).startswith(str(lib)) else real(p))
    monkeypatch.setattr(plg_sandbox, "LIB_CORE", lib)
    monkeypatch.delenv("PLG_TREE_CORE_FOR_TESTS", raising=False)
    return lib


def _env(cfg) -> dict:
    p = plg_host.Plugin(name="t", folder=cfg.root / "sys" / "plugins" / "t",
                        manifest={"name": "t", "command": ["{python}", "x.py"], "sandbox": {"network": False}})
    p.folder.mkdir(parents=True, exist_ok=True)
    cfg.values["AURORA_PLUGIN_SANDBOX"] = False
    return plg_host.PluginHost(cfg)._params(p).env


def test_root_s_copy_when_there_is_one(cfg, tmp_path, monkeypatch):
    lib = _lib(tmp_path, monkeypatch)
    env = _env(cfg)
    assert env["PYTHONPATH"] == str(lib) and env["INSTALL_ROOT"] == str(cfg.root)


def test_the_tree_when_there_is_none(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(plg_sandbox, "LIB_CORE", tmp_path / "missing", raising=False)
    monkeypatch.delenv("PLG_TREE_CORE_FOR_TESTS", raising=False)
    env = _env(cfg)
    assert env["PYTHONPATH"] == str(Path(plg_host.__file__).resolve().parents[1]) and "INSTALL_ROOT" not in env


def test_health_says_which(cfg, tmp_path, monkeypatch):
    launcher = tmp_path / "aurora-root"
    launcher.write_text("#!/bin/sh\n")
    monkeypatch.setattr(plg_sandbox, "LIB_CORE", tmp_path / "missing", raising=False)
    monkeypatch.delenv("PLG_TREE_CORE_FOR_TESTS", raising=False)
    assert sys_health.plugins_core_line(cfg, launcher)[0] == "warn"
    _lib(tmp_path, monkeypatch)
    assert sys_health.plugins_core_line(cfg, launcher)[0] == "ok"
    assert sys_health.plugins_core_line(cfg, tmp_path / "no-launcher") is None
