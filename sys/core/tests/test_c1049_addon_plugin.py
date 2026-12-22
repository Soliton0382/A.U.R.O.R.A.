# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1049: Evidentia's plugin runs the add-on from root's copy (/usr/local/lib/aurora/…, Linux only); on Windows the
path became C:\\usr\\local\\lib\\… and the plugin failed at every start. Where the add-on is not installed its plugin
is said, never started; installed, it loads as before."""
import sys
from pathlib import Path

from aurora import sys_addons


def test_not_installed_is_said_with_the_way_to_install(tmp_path, monkeypatch):
    monkeypatch.setattr(sys_addons, "ETC", tmp_path)
    assert sys_addons.plugin_missing("evidentia") == "the evidentia add-on is not installed: sudo aurora-root install evidentia"
    assert sys_addons.plugin_missing("notes") == ""                       # not an add-on: as before
    monkeypatch.setattr(sys, "platform", "darwin")
    assert "not available on this system" in sys_addons.plugin_missing("evidentia")


def test_installed_it_loads(tmp_path, monkeypatch):
    monkeypatch.setattr(sys_addons, "ETC", tmp_path)
    monkeypatch.setattr(sys_addons, "installed", lambda: ["evidentia"])
    assert sys_addons.plugin_missing("evidentia") == ""


def test_the_host_never_starts_it_when_missing(cfg, tmp_path, monkeypatch):
    from aurora import plg_host
    plugins = tmp_path / "plugins"
    (plugins / "evidentia").mkdir(parents=True)
    real = Path(__file__).resolve().parents[2] / "plugins" / "evidentia" / "plugin.json"
    (plugins / "evidentia" / "plugin.json").write_text(real.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(sys_addons, "ETC", tmp_path / "etc")
    host = plg_host.PluginHost(cfg)
    host.dir = plugins
    monkeypatch.setattr(host, "_tools", lambda *a: (_ for _ in ()).throw(AssertionError("started")))
    p = next(p for p in host.plugins(with_tools=True) if p.name == "evidentia")
    assert "not installed" in p.error and not p.available
