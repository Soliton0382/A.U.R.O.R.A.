# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C890 (N176 L7): the forged plugins' proxy carries one plain-HTTP request per connection — its body by Content-Length
and nothing after it. A second request pipelined on the same connection reached the allowed address with any Host;
a chunked body is refused. Only 127.0.0.1 servers of the test."""
import socket
import threading
import time

from aurora import plg_netproxy


def _upstream():
    """A server on 127.0.0.1 that keeps every byte it receives (until the proxy's side stops sending)."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    got = bytearray()

    def run():
        conn, _ = srv.accept()
        conn.settimeout(2)
        try:
            while data := conn.recv(65536):
                got.extend(data)
        except OSError:
            pass
        try:
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except OSError:
            pass
        conn.close()
    threading.Thread(target=run, daemon=True).start()
    return srv.getsockname()[1], got


def _through(monkeypatch, cfg, data: bytes) -> tuple[bytes, bytes]:
    port, got = _upstream()
    monkeypatch.setattr(plg_netproxy, "decide", lambda host, p, owner, public, c: ("127.0.0.1", ""))
    a, b = socket.socketpair()
    t = threading.Thread(target=plg_netproxy._handle, args=(b, "t", {}, [], cfg), daemon=True)
    t.start()
    a.sendall(data.replace(b"allowed.example", b"allowed.example:%d" % port))   # the test's server, never port 80
    a.settimeout(3)
    answer = b""
    try:
        while chunk := a.recv(4096):
            answer += chunk
    except OSError:
        pass
    time.sleep(0.2)
    return bytes(got), answer


def test_a_pipelined_second_request_never_reaches_upstream(monkeypatch, cfg):
    first = b"GET http://allowed.example/a HTTP/1.1\r\nHost: x\r\n\r\n"
    second = b"GET /b HTTP/1.1\r\nHost: other-site.example\r\n\r\n"
    got, _ = _through(monkeypatch, cfg, first + second)
    assert got.count(b"HTTP/1.1\r\n") == 1 and b"other-site" not in got


def test_a_body_by_content_length_arrives_whole(monkeypatch, cfg):
    body = b"x" * 5000
    req = b"POST http://allowed.example/a HTTP/1.1\r\nContent-Length: 5000\r\n\r\n" + body + b"GET /b HTTP/1.1\r\n\r\n"
    got, _ = _through(monkeypatch, cfg, req)
    assert got.endswith(body) and b"GET /b" not in got


def test_a_chunked_body_is_refused(monkeypatch, cfg):
    req = (b"POST http://allowed.example/a HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n"
           b"5\r\nhello\r\n0\r\n\r\nGET /b HTTP/1.1\r\nHost: other-site.example\r\n\r\n")
    got, answer = _through(monkeypatch, cfg, req)
    assert got == b"" and answer.startswith(b"HTTP/1.1 400")
