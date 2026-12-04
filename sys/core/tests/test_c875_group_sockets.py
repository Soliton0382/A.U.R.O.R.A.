# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C875 (N176 H2): a socket in a folder of one of the account's groups (Evidentia's, /var/lib/evidentia-api) was
reachable from every cage, because / is bound read-only and a read-only bind does not stop connect(). Now hidden,
except for Evidentia's own signed plugin. Only a temporary socket here: never the real Evidentia one."""
import os
import shutil
import socket
import subprocess
import tempfile
import threading
from pathlib import Path

import pytest

from aurora import plg_sandbox

PROBE = ("import socket, sys\n"
         "c = socket.socket(socket.AF_UNIX)\n"
         "try:\n"
         "    c.connect(sys.argv[1]); print('ok')\n"
         "except OSError as e:\n"
         "    print(type(e).__name__)\n")


def _cage_works() -> bool:
    return bool(shutil.which("bwrap")) and subprocess.run(["bwrap", "--ro-bind", "/", "/", "true"],
                                                          capture_output=True).returncode == 0


def _a_group() -> int | None:
    """A supplementary group of whoever runs the tests (the service's account has evidentia-api)."""
    g = sorted(set(os.getgroups()) - {os.getgid()})
    return g[0] if g else None


@pytest.fixture
def served(monkeypatch):
    """A data place outside /tmp and the homes (the cage hides those anyway): <base>/svc of a supplementary group,
    a socket inside it answering; and <base>/open/x.sock, a socket of that group in a folder that is not."""
    gid = _a_group()
    if gid is None:
        pytest.skip("no supplementary group to test with")
    base = Path(tempfile.mkdtemp(prefix="c875-", dir="/var/tmp"))
    svc, open_ = base / "svc", base / "open"
    svc.mkdir()
    open_.mkdir()
    os.chown(svc, -1, gid)
    os.chmod(svc, 0o2750)
    servers = []
    for path in (svc / "s.sock", open_ / "x.sock"):
        s = socket.socket(socket.AF_UNIX)
        s.bind(str(path))
        s.listen(8)
        os.chown(path, -1, gid)
        os.chmod(path, 0o660)
        servers.append(s)

        def accept(s=s):
            while True:
                try:
                    c, _ = s.accept()
                except OSError:
                    return
                c.close()
        threading.Thread(target=accept, daemon=True).start()
    monkeypatch.setattr(plg_sandbox, "GROUP_ROOTS", (base,), raising=False)
    monkeypatch.setattr(plg_sandbox, "GROUP_PLACES", (), raising=False)
    monkeypatch.setattr(plg_sandbox, "OWN_PLACES", {"evidentia": (svc,)}, raising=False)
    yield base, svc, open_
    for s in servers:
        s.close()
    shutil.rmtree(base, ignore_errors=True)


def _run(cfg, tmp_path, manifest, folder, target):
    env = tmp_path / "filtered.env"
    env.write_text("X=1\n")
    folder.mkdir(parents=True, exist_ok=True)
    cmd = plg_sandbox.wrap(["/usr/bin/python3", "-c", PROBE, str(target)], folder, manifest, env, cfg)
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()


def _manifest(name, **extra):
    return {"name": name, "version": "1", "kind": "mcp", "command": ["x"], "requires": [],
            "sandbox": {"network": False, **extra}}


@pytest.mark.skipif(not _cage_works(), reason="a working bubblewrap")
def test_a_caged_plugin_cannot_reach_a_socket_of_the_accounts_groups(cfg, tmp_path, served):
    base, svc, open_ = served
    # outside the cage both answer (the test is sound)
    for p in (svc / "s.sock", open_ / "x.sock"):
        c = socket.socket(socket.AF_UNIX)
        c.connect(str(p))
        c.close()
    folder = cfg.root / "sys" / "plugins" / "other"
    assert _run(cfg, tmp_path, _manifest("other"), folder, svc / "s.sock") != "ok"
    assert _run(cfg, tmp_path, _manifest("other"), folder, open_ / "x.sock") != "ok"
    # a forged plugin, even named like Evidentia's, never
    forged = {**_manifest("evidentia", read=[str(svc)]), "forged": {"request": "x"}}
    assert _run(cfg, tmp_path, forged, cfg.root / "sys" / "plugins" / "evidentia", svc / "s.sock") != "ok"
    # another signed plugin that names the place in its «sandbox.read» does not get it back
    assert _run(cfg, tmp_path, _manifest("other", read=[str(svc)]), folder, svc / "s.sock") != "ok"


@pytest.mark.skipif(not _cage_works(), reason="a working bubblewrap")
def test_evidentias_own_signed_plugin_still_reaches_its_socket(cfg, tmp_path, served):
    base, svc, _ = served
    own = _manifest("evidentia", read=[str(svc)])
    assert _run(cfg, tmp_path, own, cfg.root / "sys" / "plugins" / "evidentia", svc / "s.sock") == "ok"
    # the same manifest from a folder that is not the signed plugins' one: hidden
    assert _run(cfg, tmp_path, own, cfg.root / "elsewhere" / "evidentia", svc / "s.sock") != "ok"


def test_the_evidentia_folder_is_always_on_the_list():
    assert Path("/var/lib/evidentia-api") in plg_sandbox.GROUP_PLACES
    assert plg_sandbox.OWN_PLACES == {"evidentia": (Path("/var/lib/evidentia-api"),)}
