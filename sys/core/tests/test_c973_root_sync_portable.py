# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C973: the addresses root's firewall helper never blocks, read on any system — psutil first, else Linux's `ip`, else
`ifconfig`/`route` (a Mac: no `ip`, FileNotFoundError at every install of v0.3.92); a program missing is said, never
a crash. Invented outputs; nothing run as root, nothing written."""
import builtins
import importlib.util
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

_spec = importlib.util.spec_from_file_location("sys_root_sync_c973",
                                               Path(__file__).resolve().parents[1] / "script" / "sys_root_sync.py")
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)

IFCONFIG = """lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST> mtu 16384
\tinet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,SMART,RUNNING,SIMPLEX,MULTICAST> mtu 1500
\tinet6 fe80::1%en0 prefixlen 64 scopeid 0x4
\tinet 192.0.2.10 netmask 0xffffff00 broadcast 192.0.2.255
"""
ROUTE = "   route to: default\ndestination: default\n       mask: default\n    gateway: 192.0.2.1\n  interface: en0\n"


def _mac(monkeypatch, missing=("ip",)):
    def run(cmd, **k):
        if cmd[0] in missing:
            raise FileNotFoundError(2, "No such file or directory", cmd[0])
        out = {"ifconfig": IFCONFIG, "route": ROUTE}[cmd[0]]
        return SimpleNamespace(returncode=0, stdout=out)
    monkeypatch.setattr(S.subprocess, "run", run)
    real = builtins.__import__
    monkeypatch.setattr(builtins, "__import__", lambda n, *a, **k: (_ for _ in ()).throw(ImportError(n))
                        if n == "psutil" else real(n, *a, **k))


def test_a_mac_without_ip_and_psutil_reads_ifconfig_and_route(monkeypatch):
    _mac(monkeypatch)
    assert S.own_addresses() == {"127.0.0.1", "192.0.2.10"} and S.gateways() == {"192.0.2.1"}


def test_nothing_to_read_is_said_never_a_crash(monkeypatch, capsys):
    _mac(monkeypatch, missing=("ip", "ifconfig", "route"))
    assert S.own_addresses() == set() and S.gateways() == set()
    out = capsys.readouterr().out
    assert "addresses not read" in out and "gateway not read" in out


def test_never_list_keeps_ipv4_and_drops_loopback(monkeypatch):
    _mac(monkeypatch)
    nets = S.never_list()
    assert "192.0.2.10/32" in nets and "192.0.2.1/32" in nets and not any(n.startswith("127.") for n in nets)


def test_psutil_when_there(monkeypatch):
    pytest.importorskip("psutil")
    monkeypatch.setattr(S.subprocess, "run", lambda *a, **k: pytest.fail("psutil answers: no program run"))
    assert "127.0.0.1" in S.own_addresses()
    assert isinstance(subprocess, type(S.subprocess))
