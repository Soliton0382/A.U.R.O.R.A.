# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C895 (N176 L6): a remote MCP server is reached at the address checked once — the SDK's client dials that address
while the URL keeps the name (Host, TLS). It resolved the name again (DNS rebinding). A test server on 127.0.0.1 only."""
import asyncio
import contextlib
import http.server
import threading
from pathlib import Path

import pytest

from aurora import net_pinned, plg_host, plg_mcp


def _server():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Host"))
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, seen


def test_the_client_dials_the_checked_address_and_keeps_the_name():
    srv, seen = _server()
    port = srv.server_address[1]

    async def go():
        async with net_pinned.mcp_client("mcp.example", "127.0.0.1") as c:
            return (await c.get(f"http://mcp.example:{port}/mcp")).text
    try:
        assert asyncio.run(go()) == "ok" and seen == [f"mcp.example:{port}"]
    finally:
        srv.shutdown()


def test_another_host_is_never_dialled():
    import httpx2

    async def go():
        async with net_pinned.mcp_client("mcp.example", "127.0.0.1") as c:
            await c.get("http://elsewhere.example:9/")
    with pytest.raises(httpx2.ConnectError):
        asyncio.run(go())


def test_the_session_is_built_on_the_pinned_client(cfg, monkeypatch):
    got = {}

    @contextlib.asynccontextmanager
    async def fake(url, http_client=None, **kw):
        got["client"] = http_client
        raise RuntimeError("stop here")
        yield
    import mcp.client.streamable_http as sh
    monkeypatch.setattr(sh, "streamable_http_client", fake)
    monkeypatch.setattr(plg_mcp, "checked_address", lambda url, lan, c, resolve=True: ("127.0.0.1", ""), raising=False)
    monkeypatch.setattr(plg_mcp, "address_problem", lambda url, lan, c, resolve=True: "")
    p = plg_host.Plugin(name="local_x", folder=Path("/nonexistent"),
                        manifest={"name": "local_x", "kind": "mcp", "url": "https://mcp.example/mcp"})
    with pytest.raises(RuntimeError, match="stop here"):
        asyncio.run(plg_host.PluginHost(cfg)._remote_session(p, lambda s: None))
    assert got["client"] is not None
