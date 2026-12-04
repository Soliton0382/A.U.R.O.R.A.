# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C881 (N176 M7): a plugin's program outside the signed code (the GitHub MCP server in sys/runtime, the services'
account's to write) is pinned by the signed manifest's «program_sha256» and checked at every start: a swapped file is
refused. A temporary program only."""
import hashlib
import json
from pathlib import Path

import pytest

from aurora import plg_contract, plg_deps, plg_host, plg_sandbox


def _program(tmp_path: Path, body: bytes = b"#!/bin/sh\necho genuine\n") -> Path:
    f = tmp_path / "runtime" / "prog"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(body)
    f.chmod(0o755)
    return f


def _manifest(f: Path, sha: str) -> dict:
    return {"name": "zz", "command": [str(f), "stdio"], "sandbox": {"network": False},
            "program_sha256": {plg_deps.platform_key(): sha}}


@pytest.fixture
def params(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(plg_deps, "verify", lambda *a, **k: None)
    monkeypatch.setattr(plg_sandbox, "bwrap", lambda: "/usr/bin/bwrap")
    return lambda m: plg_host.PluginHost(cfg)._params(plg_host.Plugin("zz", tmp_path, m))


def test_the_pinned_program_starts_and_a_swapped_one_is_refused(params, tmp_path):
    f = _program(tmp_path)
    m = _manifest(f, hashlib.sha256(f.read_bytes()).hexdigest())
    assert params(m).command                                         # as pinned: started
    f.write_bytes(b"#!/bin/sh\necho swapped\n")                       # the services' account swaps it
    with pytest.raises(RuntimeError, match="not the program its signed manifest pins"):
        params(m)
    f.unlink()
    with pytest.raises(RuntimeError, match="missing"):
        params(m)


def test_a_swap_that_keeps_size_and_time_is_still_seen(tmp_path):
    import os
    f = _program(tmp_path, b"AAAA")
    m = _manifest(f, hashlib.sha256(b"AAAA").hexdigest())
    plg_deps.program(m, str(f))
    st = os.stat(f)
    f.write_bytes(b"BBBB")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns))                  # the same size and time: its ctime moved
    with pytest.raises(RuntimeError):
        plg_deps.program(m, str(f))


def test_no_pin_for_this_machine_is_said_once_and_runs(tmp_path):
    f = _program(tmp_path)
    said = []
    m = {"name": "zz", "program_sha256": {"plan9-pdp11": "0" * 64}}
    plg_deps.program(m, str(f), log=said.append)
    plg_deps.program(m, str(f), log=said.append)
    assert len(said) == 1 and "no SHA-256 pinned" in said[0]
    plg_deps.program({"name": "zz"}, str(tmp_path / "absent"))      # nothing pinned: nothing checked


def test_the_github_plugin_pins_its_program_and_keeps_its_contract():
    folder = Path(plg_contract.__file__).resolve().parents[2] / "plugins" / "github"
    m = json.loads((folder / "plugin.json").read_text(encoding="utf-8"))
    assert len(m["program_sha256"]["linux-x86_64"]) == 64
    assert plg_contract.check(m, "github") == []
