# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A signed plugin's own connection to a user's address, made to the address checked (C816; owner, 3 Dec: «a third way,
no proxy»).

Home Assistant, Mastodon, WebDAV and the mail servers are reached by their plugins directly (IMAP and SMTP are not HTTP:
the plugins' proxy cannot carry them). A user's address was checked once, when saved, and every call resolved its name
again: a name that answered a public address at the check and this machine or the LAN a moment later (DNS rebinding)
made Aurora reach them for that user. Now, at every call: the name resolved once, each address checked, and the
connection made to that very address — HTTP with the name kept in Host and in TLS (the certificate checked against the
name), IMAP and SMTP with a socket to the address and the name as TLS's server_hostname. A second answer is never asked.

Who may reach what (the host gives it, AURORA_PLUGIN_NET, per setting — a manifest cannot set it):
  - «own»: the admin's own settings, as before (his choice, the house and this machine included);
  - «house»: a user whose address is the admin's same host and port — the house, never this machine (as the camera's
    call, M382);
  - «public»: any other user — the internet only.
"""
from __future__ import annotations

import imaplib
import ipaddress
import json
import os
import smtplib
import socket
from urllib.parse import urlparse

ENV = "AURORA_PLUGIN_NET"
ADDRESS_KEYS = ("AURORA_HA_URL", "AURORA_MASTODON_URL", "AURORA_WEBDAV_URL", "AURORA_EMAIL_IMAP_HOST",
                "AURORA_EMAIL_SMTP_HOST")
POLICIES = ("own", "house", "public")
resolve = socket.getaddrinfo                             # the tests give a fake one (no network)
connect = socket.create_connection


class Refused(ValueError):
    """The address is not one this user may reach."""


class Unresolved(Refused):
    """The name does not resolve now (a server asleep, out of the network): nothing reached, nothing refused."""


def host_port(value: str) -> tuple[str, int | None]:
    u = urlparse(value.strip() if "://" in value else f"//{value.strip()}")
    try:
        return (u.hostname or "").lower(), u.port
    except ValueError:
        return "", None


def rules(cfg, manifest: dict, user: str) -> str:
    """The host's side: for each address setting the plugin receives, what it may reach for `user` ("" the admin)."""
    keys = [k for k in manifest.get("env") or [] if k in ADDRESS_KEYS]
    if not user:
        return json.dumps({k: "own" for k in keys})
    try:
        from . import sys_user_config
        from .sys_users import Users
        base = cfg.base or cfg
        admin = sys_user_config.for_user(base, Users(base).admin_name())
    except Exception:                                    # noqa: BLE001 — no admin's view: the internet only
        admin = None
    out = {}
    for k in keys:
        mine, theirs = host_port(str(cfg.values.get(k, "") or "")), host_port(str(admin[k] or "") if admin else "")
        out[k] = "house" if mine[0] and mine == theirs else "public"
    return json.dumps(out)


def policy(key: str) -> str:
    """The plugin's side: what `key`'s address may reach now; «public» when the host said nothing (closed)."""
    try:
        p = json.loads(os.environ.get(ENV, "") or "{}").get(key, "public")
    except (ValueError, AttributeError):
        p = "public"
    return p if p in POLICIES else "public"


def checked_ip(host: str, port: int, rule: str) -> str:
    """`host` resolved once, every address held to `rule`; the address to connect to (Refused otherwise)."""
    if not host:
        raise Refused("no address")
    try:
        addrs = [ai[4][0] for ai in resolve(host, port, type=socket.SOCK_STREAM)]
    except (socket.gaierror, UnicodeError):
        raise Unresolved(f"cannot resolve {host}") from None
    if not addrs:
        raise Unresolved(f"cannot resolve {host}")
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if rule == "own":
            continue
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
            raise Refused(f"{host}: this machine or a reserved address, refused")
        if not ip.is_global and rule != "house":
            raise Refused(f"{host}: a local network address, refused (only the admin's own address reaches the house)")
    v4 = [a for a in addrs if ":" not in a]
    return (v4 or addrs)[0]


# ---- HTTP -----------------------------------------------------------------------------------------------------------

def request(method: str, url: str, key: str, rule: str | None = None, **kw):
    """One httpx request to `url`, connected to the address checked now; no redirect followed (as the plugins did)."""
    import httpx
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise Refused("only http(s) addresses")
    port = u.port or (443 if u.scheme == "https" else 80)
    ip = checked_ip(u.hostname, port, rule or policy(key))
    netloc = (f"[{ip}]" if ":" in ip else ip) + (f":{u.port}" if u.port else "")
    headers = {**(kw.pop("headers", None) or {}), "Host": u.hostname + (f":{u.port}" if u.port else "")}
    ext = {"sni_hostname": u.hostname} if u.scheme == "https" else {}   # TLS: the name, and its certificate
    with httpx.Client(timeout=kw.pop("timeout", 30), follow_redirects=False) as c:
        return c.request(method, u._replace(netloc=netloc).geturl(), headers=headers, extensions=ext, **kw)


def mcp_client(host: str, ip: str, timeout: float = 30, read: float = 300):
    """C895 (N176 L6): the MCP SDK's HTTP client (httpx2) for a remote MCP server, every connection made to `ip` — the
    address checked once (plg_mcp.checked_address) — while the URL keeps the name: Host and TLS (SNI, the certificate)
    are the name's. A connection asked for any other host (a redirect elsewhere) is refused, never resolved."""
    import httpcore2
    import httpx2
    name = host.lower().strip(".[]")

    class Pinned(httpcore2.AsyncNetworkBackend):
        def __init__(self) -> None:
            self.inner = httpcore2.AnyIOBackend()

        async def connect_tcp(self, host, port, timeout=None, local_address=None, socket_options=None):
            if str(host).lower().strip(".[]") != name:
                raise httpcore2.ConnectError(f"{host}: not the MCP server's own host, refused (C895)")
            return await self.inner.connect_tcp(ip, port, timeout, local_address, socket_options)

        async def connect_unix_socket(self, path, timeout=None, socket_options=None):
            raise httpcore2.ConnectError("no unix socket for a remote MCP server")

        async def sleep(self, seconds):
            await self.inner.sleep(seconds)

    transport = httpx2.AsyncHTTPTransport(trust_env=False)
    transport._pool._network_backend = Pinned()           # the pool's own dialer, the rest of httpx2 as it is
    return httpx2.AsyncClient(transport=transport, trust_env=False, follow_redirects=False,
                              timeout=httpx2.Timeout(timeout, read=read))


# ---- IMAP and SMTP --------------------------------------------------------------------------------------------------

class IMAP4_SSL(imaplib.IMAP4_SSL):
    """IMAP over TLS to the address checked, the name as TLS's server_hostname."""

    def __init__(self, host: str, port: int, key: str, ssl_context, rule: str | None = None, timeout: float = 30):
        self._ip = checked_ip(host, port, rule or policy(key))
        super().__init__(host, port, ssl_context=ssl_context, timeout=timeout)

    def _create_socket(self, timeout):
        sock = connect((self._ip, self.port), timeout)
        return self.ssl_context.wrap_socket(sock, server_hostname=self.host)


class SMTP(smtplib.SMTP):
    """SMTP (STARTTLS) to the address checked; starttls checks the certificate against the name given to connect."""

    def __init__(self, host: str, port: int, key: str, rule: str | None = None, timeout: float = 30):
        self._ip = checked_ip(host, port, rule or policy(key))
        super().__init__(host, port, timeout=timeout)

    def _get_socket(self, host, port, timeout):
        return connect((self._ip, port), timeout, self.source_address)


class SMTP_SSL(smtplib.SMTP_SSL):
    """SMTP over TLS (465) to the address checked, the name as TLS's server_hostname."""

    def __init__(self, host: str, port: int, key: str, context, rule: str | None = None, timeout: float = 30):
        self._ip = checked_ip(host, port, rule or policy(key))
        super().__init__(host, port, context=context, timeout=timeout)

    def _get_socket(self, host, port, timeout):
        sock = connect((self._ip, port), timeout, self.source_address)
        return self.context.wrap_socket(sock, server_hostname=self._host)
