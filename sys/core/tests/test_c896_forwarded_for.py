# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C896 (N176 L14): X-Forwarded-For is believed only through the HTTPS edge's own unix socket (net_edge) — a local
process on the loopback port that names another address is that local process (counted as one, never firewalled). The
Caddyfile proxies to the socket first, the port as fallback; the API binds the socket. Temporary sockets only."""
import socket
from pathlib import Path

import pytest
from starlette.requests import Request

from aurora import net_https


@pytest.fixture
def core(cfg, monkeypatch):
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)   # api.core reads the config at import: the test's
    from aurora.api import core
    return core


def _req(client, server, fwd=None) -> Request:
    headers = [(b"x-forwarded-for", fwd.encode())] if fwd else []
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers, "client": client,
                    "server": server, "query_string": b""})


def test_loopback_with_a_forwarded_header_is_the_local_process(core):
    r = _req(("127.0.0.1", 50000), ("127.0.0.1", 9700), fwd="192.168.1.77")
    assert core._client(r) == "127.0.0.1" and core._local(r)


def test_the_edge_socket_s_header_is_believed(core):
    r = _req(None, ("/x/sys/status/https/api.sock", None), fwd="203.0.113.9, 10.0.0.1")
    assert core._client(r) == "203.0.113.9" and not core._local(r)


def test_the_caddyfile_goes_to_the_socket_first(cfg):
    text = net_https.render(cfg)
    sock = cfg.path("AURORA_STATUS_DIR") / "https" / "api.sock"
    assert f'reverse_proxy "unix/{sock}" {cfg["AURORA_API_HOST"]}:{cfg["AURORA_API_PORT"]}' in text
    assert "lb_policy first" in text and "fail_duration" in text


def test_the_api_binds_the_edge_socket(cfg):
    from aurora import net_edge
    s = net_edge.bind(cfg)
    try:
        p = Path(cfg.path("AURORA_STATUS_DIR") / "https" / "api.sock")
        assert p.is_socket() and (p.stat().st_mode & 0o777) == 0o660
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.connect(str(p))
        c.close()
        s.close()
        s = net_edge.bind(cfg)                            # a stale socket of an earlier run is replaced
    finally:
        s.close()
    src = (Path(__file__).resolve().parents[1] / "script" / "svc_api.py").read_text()
    assert "net_edge.bind(cfg)" in src and "run(sockets=" in src
