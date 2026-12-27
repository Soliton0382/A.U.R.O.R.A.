# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🦠 The antivirus' own icon on its page (owner, 28 Dec: «la favicon dell'av, che si aggiorna automaticamente ogni
volta che i vendor aggiornano la loro favicon»).

The vendor's home page is read for the icon it declares (<link rel="icon">, then /favicon.ico): when the vendor
changes it, the address or the bytes change and the page shows the new one. Looked at again every REFRESH; a failure
keeps the old icon and tries again after RETRY. Only the drivers' fixed home pages are asked (no address from outside
chooses where Aurora goes), only bitmap images are kept (PNG, ICO, GIF, JPEG, WebP, told by their first bytes: an SVG
could carry a script), at most MOST bytes. Nothing about the machine is sent: a plain GET, a generic browser name.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from urllib.parse import urljoin, urlparse

HOME = {"sophos": "https://www.sophos.com/", "clamav": "https://www.clamav.net/"}
REFRESH = 7 * 86400
RETRY = 86400
MOST = 256 * 1024
PAGE_MOST = 2 * 1024 * 1024
UA = "Mozilla/5.0 (X11; Linux x86_64)"
LINK = re.compile(r"<link\b[^>]*>", re.I)
MAGIC = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\x00\x00\x01\x00", "image/x-icon"), (b"GIF8", "image/gif"),
         (b"\xff\xd8\xff", "image/jpeg"))


def kind(data: bytes) -> str | None:
    for head, ctype in MAGIC:
        if data.startswith(head):
            return ctype
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def _dir(cfg):
    d = (cfg.base or cfg).path("AURORA_STATUS_DIR") / "avscan_icon"
    d.mkdir(parents=True, exist_ok=True)
    return d


def meta(cfg, driver: str) -> dict:
    if driver not in HOME:
        return {}
    try:
        return json.loads((_dir(cfg) / f"{driver}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def icon(cfg, driver: str) -> tuple[bytes, str] | None:
    m = meta(cfg, driver)
    if not m.get("sha"):
        return None
    try:
        data = (_dir(cfg) / f"{driver}.img").read_bytes()
    except OSError:
        return None
    ctype = kind(data)
    return (data, ctype) if ctype else None


def candidates(page: str, base: str) -> list[str]:
    """The icons the page declares, in its order, then /favicon.ico; https only."""
    out = []
    for tag in LINK.findall(page):
        rel = re.search(r'rel\s*=\s*["\']([^"\']*)["\']', tag, re.I)
        href = re.search(r'href\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        if rel and href and "icon" in rel[1].lower().split() and "mask-icon" not in rel[1].lower():
            u = urljoin(base, href[1].strip())
            if urlparse(u).scheme == "https" and not u.lower().split("?")[0].endswith(".svg"):
                out.append(u)
    out.append(urljoin(base, "/favicon.ico"))
    return list(dict.fromkeys(out))


def _get(url: str, most: int) -> bytes:
    """C1165: through net_public — every hop https and a public address (a redirect to the LAN or to plain http
    refused before it is followed), the body capped, 30 s in all."""
    from . import net_public
    try:
        r = net_public.request("GET", url, max_bytes=most, timeout=15, https_only=True, deadline=30,
                               headers={"User-Agent": UA})
    except net_public.Refused as e:
        raise OSError(f"{url}: {e}") from None
    if r.status_code != 200:
        raise OSError(f"{url}: {r.status_code}")
    return r.content


def refresh(cfg, driver: str, force: bool = False) -> dict:
    """The vendor's icon fetched again when it is due; {} for a product without a home page here."""
    if driver not in HOME:
        return {}
    m, now = meta(cfg, driver), time.time()
    due = m.get("checked", 0) + REFRESH if m.get("sha") else m.get("tried", 0) + RETRY
    if not force and now < due:
        return m
    import httpx
    m["tried"] = now
    try:
        page = _get(HOME[driver], PAGE_MOST).decode("utf-8", "replace")
        for url in candidates(page, HOME[driver]):
            try:
                data = _get(url, MOST)
            except (OSError, httpx.HTTPError):
                continue
            if kind(data):
                sha = hashlib.sha256(data).hexdigest()[:16]
                d = _dir(cfg)
                if sha != m.get("sha"):
                    tmp = d / f"{driver}.img.tmp"
                    tmp.write_bytes(data)
                    os.replace(tmp, d / f"{driver}.img")
                    m["changed"] = now
                m.update(sha=sha, src=url, checked=now, error="")
                break
        else:
            m["error"] = "no bitmap icon declared"
    except (OSError, httpx.HTTPError) as e:
        m["error"] = f"{type(e).__name__}: {e}"[:200]
    tmp = _dir(cfg) / f"{driver}.json.tmp"
    tmp.write_text(json.dumps(m), encoding="utf-8")
    os.replace(tmp, _dir(cfg) / f"{driver}.json")
    return m
