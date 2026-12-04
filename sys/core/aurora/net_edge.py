# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The HTTPS edge's own way into the API (C896, N176 L14): a unix socket in the state folder, the only place whose
X-Forwarded-For the API believes.

Caddy (aurora-https) reached the API on its loopback port and named the real client in X-Forwarded-For — and so could
any local process (a plugin with the host's network, another user's program): its own lockout counter for every
address it made up, and through the failures' firewall a block of any LAN address. Now the API also listens on
<AURORA_STATUS_DIR>/https/api.sock (0660, the services' group; hidden in every plugin's cage with the rest of
status/https), Caddy proxies there first and to the port only when the socket does not answer (an API that is not
yet the new one: then every remote client counts as a local process, never the other way round). A request that came
over the port is judged by its own peer, whatever header it carries. Where unix sockets are not (Windows): the port,
as before, and no header is believed.
"""
from __future__ import annotations

import os
import socket
import stat
import sys
from pathlib import Path


def path(cfg) -> Path | None:
    """The edge's socket, or None where there is none (no AF_UNIX, Windows)."""
    if sys.platform == "win32" or not hasattr(socket, "AF_UNIX"):
        return None
    return cfg.path("AURORA_STATUS_DIR") / "https" / "api.sock"


def bind(cfg) -> socket.socket | None:
    """The listening socket for uvicorn, beside its TCP one; None (said by the caller) when it cannot be made. A stale
    socket of an earlier run is replaced; anything else at the name (a link, a file) is left and refused."""
    p = path(cfg)
    if p is None:
        return None
    p.parent.mkdir(parents=True, exist_ok=True)
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        st = None
    if st is not None:
        if not stat.S_ISSOCK(st.st_mode):
            raise OSError(f"{p} exists and is not a socket: not replaced")
        os.unlink(p)
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(str(p))
    os.chmod(p, 0o660)                                   # the services' group (Caddy is the account), nobody else
    s.listen(2048)
    s.setblocking(False)
    return s


def upstreams(cfg, quote) -> dict:
    """The Caddyfile's upstreams: the edge's socket first, the API's port as the fallback while the API is not yet one
    that listens there (passive health: a socket that does not answer is left 10 s, the port tried at once)."""
    tcp, sock = f"{cfg['AURORA_API_HOST']}:{cfg['AURORA_API_PORT']}", path(cfg)
    if sock is None:
        return {"api": tcp, "lb": ""}
    return {"api": f"{quote(f'unix/{sock}')} {tcp}",
            "lb": "\n\t\tlb_policy first\n\t\tlb_try_duration 5s\n\t\tfail_duration 10s"}


def via(request) -> bool:
    """The request came through the edge's socket (a unix socket has no port: ASGI's server is (path, None))."""
    server = request.scope.get("server") if hasattr(request, "scope") else None
    return bool(server) and len(server) == 2 and server[1] is None
