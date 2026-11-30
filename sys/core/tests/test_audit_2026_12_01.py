# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The security audit of 1 Dec: C810–C814 (the plugins' cage and host, the forge's cloud). Invented names."""
import importlib.util
import json
from pathlib import Path

import pytest

from aurora import plg_sandbox, plg_trash

SRC = Path(__file__).resolve().parents[1] / "aurora"


def test_c810_a_plugin_never_runs_a_compiled_file_of_the_tree():
    src = (SRC / "plg_host.py").read_text()
    env = src[src.index("def _params"):src.index("fixed = dict(env)")]
    assert '"PYTHONDONTWRITEBYTECODE": "1"' in env and '"PYTHONPYCACHEPREFIX": "/nonexistent/aurora-pycache"' in env


def test_c811_a_forged_plugin_gets_no_devices_and_never_starts_without_its_cage():
    forged = {"name": "x", "forged": {"request": "r"}, "sandbox": {"devices": True}}
    assert plg_sandbox._devices(forged) is False
    assert plg_sandbox._devices({"name": "y", "sandbox": {"devices": True}}) is True       # the owner's, signed
    src = (SRC / "plg_host.py").read_text()
    assert 'plg_sandbox.forged(p.manifest) and not self.cfg["AURORA_PLUGIN_SANDBOX"]' in src


def test_c812_a_bin_s_name_never_moves_a_folder_outside_the_plugins(cfg):
    item = "notes-20261201-120000"
    d = plg_trash._trash(cfg) / item
    d.mkdir(parents=True)
    for bad in ("../../core/x", "/tmp/x", "Notes", ""):
        (d / ".deleted.json").write_text(json.dumps({"name": bad}))
        with pytest.raises(plg_trash.TrashError):
            plg_trash.restore(cfg, item)
        assert d.is_dir()


def test_c813_facebook_s_redirect_only_from_facebook_and_no_name_patterns(monkeypatch):
    monkeypatch.setenv("AURORA_FACEBOOK_PAGE_ID", "123")
    monkeypatch.setenv("AURORA_FACEBOOK_PAGE_TOKEN", "invented")
    spec = importlib.util.spec_from_file_location(
        "fb_audit", Path(__file__).resolve().parents[2] / "plugins" / "facebook" / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod._unwrap("https://evilfacebook.com/l.php?u=https%3A%2F%2Fx.example") == \
        "https://evilfacebook.com/l.php?u=https%3A%2F%2Fx.example"
    assert mod._unwrap("https://l.facebook.com/l.php?u=https%3A%2F%2Fx.example") == "https://x.example"
    src = (Path(spec.origin)).read_text()
    assert src.count('any(c in name for c in "*?[")') == 2


def test_c814_the_cloud_writer_sees_the_plugins_descriptions_masked():
    src = (SRC / "agt_forge.py").read_text()
    build = src[src.index("def build("):src.index("for attempt in range(1, 4)", src.index("def build("))]
    assert "tools = masker(tools)" in build and build.index("tools = masker(tools)") < build.index("SYS_LOOK")
