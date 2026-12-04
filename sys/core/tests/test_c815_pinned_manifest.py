# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C815 (audit of 1 Dec; owner, 3 Dec: «do it»): a forged plugin's plugin.json was trusted as found at every start —
widened hosts or effects after the owner's approval, or a signed plugin turned «forged», were loaded. Now the approved
manifest's digest is kept sealed at install and compared at every load; the contract is checked at load too.
Invented plugins; nothing leaves the test's installation."""
import hashlib
import json
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from aurora import agt_forge, plg_host, plg_pin, sys_ethics

CODE = '"""Plugin: invented, for the test."""\nfrom mcp.server.mcpserver import MCPServer\nserver = MCPServer("x")\n'


def _manifest(name: str, **more) -> dict:
    return {"name": name, "version": "1", "kind": "tool", "description": {"it": "x", "en": "x"},
            "command": ["{python}", "server.py"], "requires": [], "effects": {"*": "read"},
            "sandbox": {"network": False}, "forged": {"request": "r1", "at": 1, "need": "a test"}, **more}


@pytest.fixture
def host(cfg, monkeypatch):
    cfg.values["AURORA_PLUGIN_SANDBOX"] = True
    monkeypatch.setattr(sys_ethics, "unsigned_plugins", lambda root, *a: set())
    monkeypatch.setattr(plg_host, "_REFUSED", set())
    monkeypatch.setattr(plg_pin, "ADOPTED", {})
    h, said = plg_host.PluginHost(cfg), []
    h.log = SimpleNamespace(warning=lambda msg, *a: said.append(msg % a), info=lambda *a: None)
    h.said = said
    return h


def _stage(cfg, name: str, **more) -> Path:
    st = agt_forge._dir(cfg) / "stage" / name
    st.mkdir(parents=True)
    (st / "server.py").write_text(CODE)
    (st / "plugin.json").write_text(json.dumps(_manifest(name, **more)))
    return st


def _errors(host) -> dict:
    return {p.name: p.error for p in host.plugins(with_tools=False)}


def test_p1_an_installed_forged_plugin_is_pinned_sealed_and_loads(cfg, host):
    st = _stage(cfg, "weather_x")
    dest = plg_pin.install(cfg, str(st), expect=agt_forge.digest(st))
    raw = plg_pin.store(cfg).read_text()
    want = hashlib.sha256((dest / "plugin.json").read_bytes()).hexdigest()
    assert want not in raw and "aurseal1:" in raw                         # sealed, not the digest in clear
    assert json.loads(raw)["weather_x"]["how"] == "approved"
    assert plg_pin.store(cfg).stat().st_mode & 0o777 == 0o640             # the backup (the services' group) reads it
    assert _errors(host) == {"weather_x": ""}


def test_p2_a_manifest_widened_after_approval_is_not_loaded(cfg, host):
    dest = plg_pin.install(cfg, str(_stage(cfg, "weather_x")), how="auto")
    m = json.loads((dest / "plugin.json").read_text())
    m["sandbox"]["network"] = True                                        # the cage widened behind the owner's back
    m["effects"] = {"*": "read", "send": "read"}
    (dest / "plugin.json").write_text(json.dumps(m))
    for _ in range(3):
        err = _errors(host)["weather_x"]
        assert "changed after the owner approved it" in err
    assert host.said == [f"audit: plugin weather_x not loaded: {err}"]    # one audit line, not one per scan


def test_p3_a_forged_plugin_never_installed_is_refused_no_trust_on_first_use(cfg, host, monkeypatch):
    d = cfg.path("AURORA_PLUGINS_DIR") / "planted"
    d.mkdir(parents=True)
    (d / "plugin.json").write_text(json.dumps(_manifest("planted")))
    assert "not approved" in _errors(host)["planted"]
    assert "not approved" in _errors(host)["planted"]                    # still: the first sight pins nothing
    assert not plg_pin.store(cfg).exists()
    monkeypatch.setattr(plg_pin, "ADOPTED", {"planted": plg_pin.digest(d)})   # the owner's signed table of 4 Dec
    assert _errors(host)["planted"] == ""


def test_p4_a_pin_copied_to_another_name_does_not_open(cfg, host):
    plg_pin.install(cfg, str(_stage(cfg, "alpha")))
    d = cfg.path("AURORA_PLUGINS_DIR") / "beta"
    d.mkdir(parents=True)
    (d / "plugin.json").write_bytes((cfg.path("AURORA_PLUGINS_DIR") / "alpha" / "plugin.json").read_bytes()
                                    .replace(b'"alpha"', b'"beta"'))
    data = json.loads(plg_pin.store(cfg).read_text())
    data["beta"] = data["alpha"]
    plg_pin.store(cfg).write_text(json.dumps(data))
    err = _errors(host)
    assert err["alpha"] == "" and "does not open" in err["beta"]


def test_p5_a_manifest_that_breaks_the_contract_is_not_loaded(cfg, host):
    d = cfg.path("AURORA_PLUGINS_DIR") / "signed_x"
    d.mkdir(parents=True)
    m = {k: v for k, v in _manifest("signed_x").items() if k != "forged"}
    (d / "plugin.json").write_text(json.dumps({**m, "shell": True}))       # a field outside the contract
    err = _errors(host)["signed_x"]
    assert err.startswith("breaks the plugin contract") and "shell" in err
    (d / "plugin.json").write_text(json.dumps(m))
    assert _errors(host)["signed_x"] == ""                                # a signed plugin needs no pin


def test_p6_a_signed_plugin_turned_forged_is_refused(cfg, host):
    d = cfg.path("AURORA_PLUGINS_DIR") / "mailer"
    d.mkdir(parents=True)
    m = {k: v for k, v in _manifest("mailer").items() if k != "forged"}
    (d / "plugin.json").write_text(json.dumps(m))
    assert _errors(host)["mailer"] == ""
    (d / "plugin.json").write_text(json.dumps({**m, "forged": {"request": "r", "at": 1, "need": "x"}}))
    assert "not approved" in _errors(host)["mailer"]                     # left the signature, did not enter the forge


def test_the_adopted_digests_are_the_repository_s_forged_plugins():
    plugins = Path(__file__).resolve().parents[2] / "plugins"
    seen = 0
    for name, want in plg_pin.ADOPTED.items():
        f = plugins / name / "plugin.json"
        try:
            got = hashlib.sha256(f.read_bytes()).hexdigest()
        except OSError:                                                 # not here, or not readable by this account
            continue
        assert json.loads(f.read_bytes()).get("forged"), name
        assert got == want, f"{name}: its manifest changed — the owner's table (plg_pin.ADOPTED) must follow"
        seen += 1
    assert seen in (0, len(plg_pin.ADOPTED))


def test_p13_the_pin_check_of_eight_forged_plugins_costs_little(cfg, host):
    for i in range(8):
        plg_pin.install(cfg, str(_stage(cfg, f"tool_{i}")))
    _errors(host)
    t = time.perf_counter()
    for _ in range(20):
        assert set(_errors(host).values()) == {""}
    per_scan = (time.perf_counter() - t) / 20
    folders = [cfg.path("AURORA_PLUGINS_DIR") / f"tool_{i}" for i in range(8)]
    t = time.perf_counter()
    for _ in range(20):
        plg_pin._seen.clear()                                           # every pin opened again (a store changed)
        assert all(plg_pin.problem(cfg, f.name, f) is None for f in folders)
    cold = (time.perf_counter() - t) / 20
    print(f"\nM408 a scan of 8 forged plugins, pins checked: {per_scan * 1000:.2f} ms; "
          f"the 8 pins opened again: {cold * 1000:.2f} ms")
    assert per_scan < 0.05 and cold < 0.05


def test_the_pin_and_the_pinned_connection_are_the_owner_s_to_change():
    assert {"sys/core/aurora/plg_pin.py", "sys/core/aurora/net_pinned.py"} <= set(sys_ethics.PROTECTED)
