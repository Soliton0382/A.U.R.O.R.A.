# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Fetching an address someone typed, without opening the machine to them (C426, 28 Oct: a plain user's settings or an
icon's link made the server reach 127.0.0.1 — the local model, the models service, Caddy's admin — and the LAN).

The name resolved once and every address checked; the connection goes to that address (a DNS answer that changes in
between cannot point elsewhere: rebinding), the name kept in Host and in TLS; every redirect checked again; the body
read up to a ceiling. Who may reach what:
  - this machine itself (loopback, link-local, unspecified): never — its services trust 127.0.0.1;
  - the LAN (private addresses): only when allowed (`lan=True`, the admin's own settings: a NAS, a home Nextcloud);
  - the internet: always.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

MAX_BYTES = 5 * 1024 * 1024
REDIRECTS = 5


class Refused(ValueError):
    """The address is not one this caller may reach."""


def check(url: str, lan: bool = False) -> str:
    """The address the connection must go to; Refused when the URL is not http(s) or reaches what it may not."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise Refused("only http(s) addresses")
    try:
        addrs = [ai[4][0] for ai in socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80))]
    except socket.gaierror:
        raise Refused(f"cannot resolve {u.hostname}") from None
    for a in addrs:
        ip = ipaddress.ip_address(a.split("%")[0])
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
            raise Refused(f"{u.hostname}: this machine or a reserved address, refused")
        if not ip.is_global and not lan:
            raise Refused(f"{u.hostname}: a local network address, refused")
    v4 = [a for a in addrs if ":" not in a]
    return (v4 or addrs)[0]


# C735: what proves who asks never follows a redirect to another site (a token would reach a host nobody chose)
CREDENTIAL_HEADERS = {"authorization", "proxy-authorization", "cookie", "x-api-key", "x-apikey", "api-key", "apikey",
                      "auth-key", "key", "x-auth-token", "private-token"}


def _same_origin(a: str, b: str) -> bool:
    ua, ub = urlparse(a), urlparse(b)
    port = lambda u: u.port or (443 if u.scheme == "https" else 80)
    return (ua.scheme, (ua.hostname or "").lower(), port(ua)) == (ub.scheme, (ub.hostname or "").lower(), port(ub))


def request(method: str, url: str, lan: bool = False, max_bytes: int = MAX_BYTES, timeout: float = 30,
            https_only: bool = False, deadline: float | None = None, **kw) -> httpx.Response:
    """One request to `url` checked (and each redirect, for GET), the body read up to `max_bytes` (Refused beyond).
    https_only: every hop https (C1162: a redirect may not downgrade); deadline: seconds for the whole answer (C1162:
    `timeout` is per read, a server dripping bytes would hold the thread for ever)."""
    import time
    end = time.monotonic() + deadline if deadline else None
    for _ in range(REDIRECTS + 1):
        if https_only and urlparse(url).scheme != "https":
            raise Refused("only https:// (a redirect asked for plain http)")
        addr = check(url, lan)
        u = urlparse(url)
        host = f"[{addr}]" if ":" in addr else addr
        target = u._replace(netloc=host + (f":{u.port}" if u.port else "")).geturl()
        headers = {**kw.pop("headers", {}), "Host": u.hostname + (f":{u.port}" if u.port else "")}
        ext = {"sni_hostname": u.hostname} if u.scheme == "https" else {}
        with httpx.Client(timeout=timeout, follow_redirects=False) as c:
            with c.stream(method, target, headers=headers, extensions=ext, **kw) as r:
                if r.is_redirect and method == "GET" and r.headers.get("location"):
                    new = urljoin(url, r.headers["location"])
                    kw["headers"] = {k: v for k, v in headers.items() if k != "Host"
                                     and (_same_origin(url, new) or k.lower() not in CREDENTIAL_HEADERS)}
                    url = new
                    continue
                body = bytearray()                      # C1162: bytes += chunk copied the whole body each time
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        raise Refused(f"the answer is larger than {max_bytes // 1024 // 1024} MB")
                    if end is not None and time.monotonic() > end:
                        raise Refused(f"the answer took more than {deadline:g} s")
                keep = {k: v for k, v in r.headers.items() if k.lower() not in ("content-encoding", "content-length")}
                return httpx.Response(r.status_code, headers=keep, content=bytes(body), request=r.request)
    raise Refused("too many redirects")


def open_stream(url: str, lan: bool = False, timeout: float = 20, headers: dict | None = None):
    """(client, response) of a GET left open to read as it comes (a radio's endless stream), every redirect checked;
    the caller closes both."""
    for _ in range(REDIRECTS + 1):
        addr = check(url, lan)
        u = urlparse(url)
        host = f"[{addr}]" if ":" in addr else addr
        target = u._replace(netloc=host + (f":{u.port}" if u.port else "")).geturl()
        h = {**(headers or {}), "Host": u.hostname + (f":{u.port}" if u.port else "")}
        ext = {"sni_hostname": u.hostname} if u.scheme == "https" else {}
        c = httpx.Client(timeout=httpx.Timeout(timeout, read=60), follow_redirects=False)
        r = c.send(c.build_request("GET", target, headers=h, extensions=ext), stream=True)
        if r.is_redirect and r.headers.get("location"):
            url = urljoin(url, r.headers["location"])
            r.close()
            c.close()
            continue
        return c, r
    raise Refused("too many redirects")
