# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C818 (audit 1 Dec): the plugins' proxy sends the Host and lets the TLS name through only for the place allowed —
another site of the same CDN behind an allowed name is never reached (domain fronting by Host or by SNI)."""
import socket
import ssl
import threading
import time

import pytest

from aurora import plg_netproxy as N


def hello(name: str | None) -> bytes:
    ctx = ssl.create_default_context()
    ctx.check_hostname = name is not None
    if name is None:
        ctx.verify_mode = ssl.CERT_NONE
    inc, out = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = ctx.wrap_bio(inc, out, server_hostname=name)
    with pytest.raises(ssl.SSLWantReadError):
        tls.do_handshake()
    return out.read()


@pytest.mark.parametrize("name", ["api.example.org", "a.b.example.net"])
def test_the_name_in_a_real_client_hello_is_read(name):
    assert N.sni(hello(name)) == name


def test_no_name_is_none():
    assert N.sni(hello(None)) is None


def test_a_name_must_be_the_place_and_an_address_may_have_none():
    assert N._sni_refused("api.example.org", "api.example.org") == ""
    assert N._sni_refused("api.example.org", "other.example.org") and N._sni_refused("api.example.org", None)
    assert N._sni_refused("192.168.1.20", None) == "" and N._sni_refused("192.168.1.20", "other.example.org")


class Upstream:
    """A made-up server on this machine: what reached it from the proxy's own connection only — another test's thread
    left alive may knock on a local port too (seen in the full run: an MCP message), never counted."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(20)                       # generous: the full battery runs under load
        self.got, self.peer, self.dialled = b"", None, threading.Event()
        self.t = threading.Thread(target=self._take, daemon=True)
        self.t.start()

    def _take(self):
        while True:
            try:
                c, peer = self.sock.accept()
            except OSError:
                return
            if not self.dialled.wait(10) or peer != self.peer:
                c.close()                              # not the proxy's
                continue
            c.settimeout(10)
            try:
                while True:
                    b = c.recv(65536)
                    if not b:
                        break
                    self.got += b
            except OSError:
                pass
            c.close()
            return


def run(cfg, monkeypatch, sent: list[bytes]):
    up = Upstream()
    monkeypatch.setattr(N, "decide", lambda host, port, owner, public, cfg: ("127.0.0.1", ""))
    real = socket.create_connection

    def dial(a, timeout=20):                           # the proxy's way to the upstream, noted
        s = real(("127.0.0.1", up.sock.getsockname()[1]), timeout)
        up.peer = s.getsockname()
        up.dialled.set()
        return s
    monkeypatch.setattr(N.socket, "create_connection", dial)
    a, b = socket.socketpair()
    t = threading.Thread(target=N._handle, args=(b, "p", [], [], cfg), daemon=True)
    t.start()
    for chunk in sent:                                 # apart: the proxy reads a ClientHello in pieces
        a.sendall(chunk)
        time.sleep(0.05)
    a.settimeout(20)
    back = b""
    try:
        back = a.recv(4096)
    except OSError:
        pass
    t.join(20)                                         # the proxy done with the request before the phone goes
    a.close()
    if up.dialled.is_set():
        up.t.join(20)
    up.sock.close()
    return back, (up.got if up.dialled.is_set() else None)


def test_plain_http_carries_the_allowed_host_only(cfg, monkeypatch):
    _, got = run(cfg, monkeypatch, [b"GET http://api.example.org/x HTTP/1.1\r\nHost: other.example.org\r\n"
                               b"host: third.example.org\r\nAccept: */*\r\n\r\n"])
    head = got.split(b"\r\n\r\n")[0].lower()
    assert b"host: api.example.org" in head and b"other" not in head and b"third" not in head


def test_connect_with_another_name_never_reaches_the_upstream(cfg, monkeypatch):
    traced = []
    monkeypatch.setattr(N.sys_log, "trace", lambda area, kind, data: traced.append(data["why"]))
    back, got = run(cfg, monkeypatch, [b"CONNECT api.example.org:443 HTTP/1.1\r\n\r\n", hello("other.example.org")])
    assert back.startswith(b"HTTP/1.1 200") and got is None                 # never dialled
    assert traced == ["api.example.org: the TLS name asked is other.example.org"]


def test_a_connect_sent_with_its_hello_at_once_keeps_it(cfg, monkeypatch):
    h = hello("api.example.org")
    _, got = run(cfg, monkeypatch, [b"CONNECT api.example.org:443 HTTP/1.1\r\n\r\n" + h])
    assert got == h


def test_connect_with_its_own_name_in_pieces_goes_through_whole(cfg, monkeypatch):
    h = hello("api.example.org")
    _, got = run(cfg, monkeypatch, [b"CONNECT api.example.org:443 HTTP/1.1\r\n\r\n", h[:3], h[3:40], h[40:]])
    assert got == h
