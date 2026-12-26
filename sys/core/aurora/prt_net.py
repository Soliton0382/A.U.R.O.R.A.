# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The policy «user's printer» (N180): a printer is reached only at the private LAN address its user saved.

net_pinned (C816) pins a signed plugin's call to the address checked once per call, with the policies «own»,
«house», «public». A printer needs a fourth, narrower one, kept here so the signed module stays as it is: exactly the
private address (RFC 1918, or an IPv6 unique-local fc00::/7) the user saved, nothing else — never this machine
(loopback), never link-local, never a public address. A name given at save time is resolved once (net_pinned.resolve,
the same resolver the tests fake) and every address it answers must be private; the first IPv4 is saved. At every
call the saved address is checked again and, when a name was saved with it, the name is resolved again and must still
answer that very address (a name that now points elsewhere is refused, not followed). The connection is then made to
the saved address — no name is ever handed to a socket.
"""
from __future__ import annotations

import ipaddress
import socket

from . import net_pinned

PRIVATE = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")]
LOOPBACK_FOR_TESTS = False          # only the tests' fake printer on 127.0.0.1 (monkeypatched there, never set here)


class Refused(ValueError):
    """Not an address this user's printer may have."""


def _ip(text: str):
    try:
        return ipaddress.ip_address(text.split("%")[0].strip("[]"))
    except ValueError:
        return None


_OWN: tuple[float, frozenset] = (0.0, frozenset())


def own_addresses() -> frozenset:
    """C1091 (audit 26 Dec): this machine's own addresses on the network (kept a minute) — a «printer» there was the
    API, the models or any service of Aurora's listening on the LAN side, reached past the loopback refusal."""
    global _OWN
    import time
    if time.monotonic() - _OWN[0] < 60:
        return _OWN[1]
    found = set()
    try:
        import psutil
        for addrs in psutil.net_if_addrs().values():
            for a in addrs:
                if a.family in (socket.AF_INET, socket.AF_INET6):
                    try:
                        found.add(ipaddress.ip_address(a.address.split("%")[0]))
                    except ValueError:
                        pass
    except Exception:  # noqa: BLE001 — no psutil: the name's own addresses at least
        try:
            found |= {ipaddress.ip_address(ai[4][0].split("%")[0])
                      for ai in socket.getaddrinfo(socket.gethostname(), None)}
        except (OSError, ValueError):
            pass
    _OWN = (time.monotonic(), frozenset(found))
    return _OWN[1]


def private(ip) -> bool:
    if ip is None:
        return False
    if LOOPBACK_FOR_TESTS and ip.is_loopback:
        return True
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip in own_addresses():                           # C1091: this machine, by its LAN address
        return False
    return not (ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_unspecified) and any(
        ip in n for n in PRIVATE if n.version == ip.version)


def _resolve(host: str) -> list[str]:
    try:
        return [ai[4][0] for ai in net_pinned.resolve(host, None, type=socket.SOCK_STREAM)]
    except (socket.gaierror, UnicodeError, OSError):
        raise Refused(f"{host}: the name does not resolve") from None


def check_saved(text: str) -> tuple[str, str]:
    """What the user typed → (address, name): an IP literal kept as it is, a name resolved once. Refused otherwise."""
    text = (text or "").strip()
    if not text or len(text) > 253 or any(c in text for c in "/@?# \t"):
        raise Refused("an address on your network, like 192.168.1.50")
    ip = _ip(text)
    if ip is not None:
        if not private(ip):
            raise Refused(f"{text}: not a private LAN address (10.x, 172.16–31.x, 192.168.x, fc00::/7)")
        return str(ip), ""
    text = text.lower().rstrip(".")
    if not all(part and len(part) < 64 for part in text.split(".")):
        raise Refused(f"{text}: not a host name")
    addrs = _resolve(text)
    bad = [a for a in addrs if not private(_ip(a))]
    if not addrs or bad:
        raise Refused(f"{text}: answers {', '.join(bad) or 'nothing'}, not a private LAN address")
    v4 = [a for a in addrs if ":" not in a]
    return str(_ip((v4 or addrs)[0])), text


def pinned(rec: dict) -> str:
    """The address to connect to now for a saved printer `rec` ({"address", "host"}); Refused otherwise."""
    ip = _ip(str(rec.get("address") or ""))
    if not private(ip):
        raise Refused("the saved address is not a private LAN address")
    host = str(rec.get("host") or "")
    if host:
        now = {str(_ip(a)) for a in _resolve(host)}
        if str(ip) not in now:
            raise Refused(f"{host} now answers another address than the one saved: save the printer again")
    return str(ip)
