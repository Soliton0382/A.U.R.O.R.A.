# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The network of a plugin Aurora wrote herself: never the machine's, only a proxy to the places the owner allowed
(owner, 9 Nov: «se aurora si crea un plugin "per evadere" e io firmo lei diventa indipendente e non va bene»).

A forged plugin's cage has no network of its own (--unshare-net). Its HTTP and HTTPS go to the cage's 127.0.0.1:<port>
(HTTP_PROXY, HTTPS_PROXY), carried by a unix socket to this proxy in Aurora's process, which lets a connection through
only to:
  - the host of each URL in the plugin's own settings (AURORA_<NAME>_…: the owner typed them, e.g. Home Assistant's
    address on the LAN), at that URL's port — never a link-local, multicast or reserved address (C571);
  - the public hosts the manifest lists in "hosts" (shown to the owner when he approves the plugin), port 443 or 80,
    resolved to public addresses only; so too the host of a URL the manifest only proposes for a setting (its
    «recommended»: nobody typed it, C571);
and never to Aurora's own services on this machine (the API, the models, the reasoner, HTTPS, Caddy's admin). Every
connection is written in the plugins' log, let through or refused. Each plugin gets its own socket, and the cage
sees only its own (plg_sandbox hides the others): one plugin never borrows another's way out.
"""
from __future__ import annotations

import ipaddress
import os
import re
import socket
import threading
from pathlib import Path
from urllib.parse import urlsplit

from . import sys_config, sys_log

HOST = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
_served: dict[str, Path] = {}
_lock = threading.Lock()


def _urls(value: str) -> list[tuple[str, int]]:
    out = []
    for one in re.split(r"[\s,]+", value.strip()):
        u = urlsplit(one)
        if u.scheme in ("http", "https") and u.hostname:
            out.append((u.hostname.lower(), u.port or (443 if u.scheme == "https" else 80)))
    return out


def _suggested(manifest: dict | None) -> dict[str, str]:
    """setting → the value the manifest itself proposes for it (settings_spec «recommended»)."""
    return {str(s.get("key", "")): str(s.get("recommended", "") or "").strip()
            for s in (manifest or {}).get("settings_spec") or [] if isinstance(s, dict)}


def own_urls(name: str, cfg: sys_config.Config, manifest: dict | None = None) -> list[tuple[str, int]]:
    """(host, port) of every URL in the plugin's own settings, as the owner set them. A value that is only the
    manifest's own proposal was never typed by him (C571: a setting left empty reads its «recommended», and a plugin
    proposing http://<a LAN address> reached it as «the owner's»): not here — see suggested_hosts."""
    prefix, theirs, suggested = f"AURORA_{name.upper()}_", sys_config.others_keys(name), _suggested(manifest)
    out = []
    raw = dict(cfg.raw) or sys_config.parse_env(cfg.env_file.read_text(encoding="utf-8"), str(cfg.env_file))
    for k, v in raw.items():
        if not k.startswith(prefix) or k in theirs or not isinstance(v, str) or "://" not in v:
            continue
        if v.strip() == suggested.get(k):
            continue
        out += _urls(v)
    return sorted(set(out))


def owner_rules(name: str, cfg: sys_config.Config, manifest: dict | None = None) -> dict[tuple[str, int], str]:
    """C882 (N176 M8): (host, port) of the plugin's own URLs → what they may reach, as net_pinned says for the signed
    plugins (C816): «own» for the admin (his house, this machine); for any other user «house» when the admin set the
    same host and port (the LAN, never this machine), else «public» (the internet only). A forged plugin's user-scoped
    URL setting gave a non-admin user loopback and the LAN through the proxy."""
    urls = own_urls(name, cfg, manifest)
    from .plg_host import _plugin_user
    if not _plugin_user(cfg):
        return {u: "own" for u in urls}
    try:
        from . import sys_user_config
        from .sys_users import Users
        base = cfg.base or cfg
        theirs = set(own_urls(name, sys_user_config.for_user(base, Users(base).admin_name()), manifest))
    except Exception:                                    # noqa: BLE001 — no admin's view: the internet only
        theirs = set()
    return {u: "house" if u in theirs else "public" for u in urls}


def suggested_hosts(manifest: dict) -> list[str]:
    """The hosts of the URLs the manifest proposes for its own settings: allowed like its «hosts» — a public name
    resolved to public addresses, port 443 or 80 — never as an address of the owner's (C571)."""
    name = str(manifest.get("name", ""))
    prefix, theirs = f"AURORA_{name.upper()}_", sys_config.others_keys(name)
    return sorted({h for k, v in _suggested(manifest).items() if k.startswith(prefix) and k not in theirs
                   for h, _ in _urls(v) if HOST.match(h)})


def declared_hosts(manifest: dict) -> list[str]:
    return sorted({str(h).lower().strip(".") for h in manifest.get("hosts") or [] if HOST.match(str(h).lower().strip("."))})


def _aurora_ports(cfg: sys_config.Config) -> set[int]:
    ports = set()
    for k in ("AURORA_API_PORT", "AURORA_LLM_PORT", "AURORA_MODELS_PORT", "AURORA_HTTPS_PORT", "AURORA_HTTP_PORT"):
        try:
            ports.add(int(cfg[k]))
        except (KeyError, TypeError, ValueError):
            pass
    return ports | {2019}                                # Caddy's admin


def _mine(addr: str) -> bool:
    """This machine's own address (loopback or one of its interfaces)."""
    ip = ipaddress.ip_address(addr)
    if ip.is_loopback or ip.is_unspecified:
        return True
    try:
        return addr in {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None)}
    except OSError:
        return False


def _never(addr: str) -> bool:
    """Addresses no plugin's proxy reaches whoever set them (C571): link-local (the cloud metadata service lives
    there), multicast, unspecified, reserved. A LAN or loopback address stays the owner's to type (his Home Assistant)."""
    ip = ipaddress.ip_address(addr.split("%")[0])
    return ip.is_link_local or ip.is_multicast or ip.is_unspecified or (ip.is_reserved and not ip.is_loopback)


def decide(host: str, port: int, owner: list[tuple[str, int]], public: list[str], cfg: sys_config.Config) -> tuple[str, str]:
    """(address to connect to, "") when allowed, ("", why) when not."""
    host = host.lower().strip(".")
    by_owner = (host, port) in owner
    by_manifest = port in (80, 443) and host in public     # the exact name only (audit 9 Nov: «workers.dev» covered
                                                            # every subdomain, an attacker's too)
    if not (by_owner or by_manifest):
        return "", f"{host}:{port} not among the places allowed"
    try:
        addrs = sorted({a[4][0] for a in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    except OSError as e:
        return "", f"{host}: {e}"
    if not addrs:
        return "", f"{host}: no address"
    if port in _aurora_ports(cfg) and any(_mine(a) for a in addrs):
        return "", f"{host}:{port} is Aurora's own service"
    if any(_never(a) for a in addrs):                    # C571: not even typed by the owner
        return "", f"{host} resolves to a link-local, multicast or reserved address: never reached"
    rule = owner.get((host, port), "own") if by_owner and isinstance(owner, dict) else "own"
    if by_owner and rule != "own" and any(_mine(a) for a in addrs):
        return "", f"{host}: this machine, never for a user who is not the admin (C882)"
    if by_owner and rule == "public" and not all(ipaddress.ip_address(a).is_global for a in addrs):
        return "", f"{host}: a local network address, refused (only the admin's own address reaches the house, C882)"
    if not by_owner and not all(ipaddress.ip_address(a).is_global for a in addrs):
        return "", f"{host} resolves to a private address: only an address the owner set may be private"
    return addrs[0], ""


def _pipe(a: socket.socket, b: socket.socket) -> None:
    try:
        while data := a.recv(65536):
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _length(headers: list[bytes]) -> int:
    """C890: a plain request's body length — Content-Length only; a chunked or other coded body is refused (its end
    would be the proxy's to parse, and what follows it another request)."""
    n = 0
    for h in headers:
        k, _, v = h.partition(b":")
        if k.strip().lower() == b"transfer-encoding":
            raise ValueError("a chunked body over plain http is not carried")
        if k.strip().lower() == b"content-length":
            if not v.strip().isdigit():
                raise ValueError("a Content-Length that is not a number")
            n = int(v.strip())
    return n


def _rest_of_body(client: socket.socket, upstream: socket.socket, left: int) -> None:
    """C890: the body's bytes still to come, then nothing more of the client's reaches upstream (its answer still
    comes back, and «Connection: close» ends it)."""
    try:
        while left > 0 and (data := client.recv(min(65536, left))):
            upstream.sendall(data)
            left -= len(data)
    except OSError:
        pass


def _client_hello(client: socket.socket, first: bytes) -> bytes:
    """The TLS record that opens the connection, whole (C818: a ClientHello can come in several segments)."""
    data = first
    while len(data) < 5 or len(data) < 5 + int.from_bytes(data[3:5], "big"):
        if len(data) >= 5 and (data[0] != 0x16 or int.from_bytes(data[3:5], "big") > 16384):
            raise ValueError("not a TLS handshake")
        chunk = client.recv(4096)
        if not chunk:
            raise ValueError("the TLS handshake ended early")
        data += chunk
    if data[0] != 0x16:
        raise ValueError("not a TLS handshake")
    return data


def sni(record: bytes) -> str | None:
    """The server name a ClientHello asks for (None: none). ValueError: not a ClientHello in one record, or an
    encrypted ClientHello (ECH: the real name hidden behind the public one)."""
    n = int.from_bytes(record[3:5], "big")
    body = record[5:5 + n]
    if len(body) < 4 or body[0] != 1:
        raise ValueError("not a ClientHello")
    h = body[4:4 + int.from_bytes(body[1:4], "big")]
    if len(h) < int.from_bytes(body[1:4], "big"):
        raise ValueError("a ClientHello across records")
    i = 34
    i += 1 + h[i]
    i += 2 + int.from_bytes(h[i:i + 2], "big")
    i += 1 + h[i]
    end = i + 2 + int.from_bytes(h[i:i + 2], "big")
    i += 2
    name = None
    while i + 4 <= min(end, len(h)):
        kind, size = int.from_bytes(h[i:i + 2], "big"), int.from_bytes(h[i + 2:i + 4], "big")
        ext, i = h[i + 4:i + 4 + size], i + 4 + size
        if kind == 0xFE0D:
            raise ValueError("an encrypted ClientHello")
        if kind == 0 and len(ext) >= 5 and ext[2] == 0:
            name = ext[5:5 + int.from_bytes(ext[3:5], "big")].decode("ascii", "replace").lower().rstrip(".")
    return name


def _sni_refused(host: str, name: str | None) -> str:
    """C818: the name inside TLS must be the place allowed — a CDN's other site behind an allowed name never reached
    (domain fronting by SNI). An address the owner set may come with no name."""
    try:
        ipaddress.ip_address(host)
        ok = name in (None, host)
    except ValueError:
        ok = name == host
    return "" if ok else f"{host}: the TLS name asked is {name or 'none'}"


def _handle(client: socket.socket, name: str, owner, public, cfg) -> None:
    log = sys_log.get_logger("plugins")
    try:
        client.settimeout(30)
        head = b""
        while b"\r\n\r\n" not in head and len(head) < 65536:
            chunk = client.recv(4096)
            if not chunk:
                return client.close()
            head += chunk
        line, _, rest = head.partition(b"\r\n")
        method, target, _version = line.decode("latin-1").split(" ", 2)
        if method == "CONNECT":
            host, _, p = target.rpartition(":")
            port = int(p)
        else:
            u = urlsplit(target)
            if u.scheme != "http" or not u.hostname:
                raise ValueError("only absolute http:// requests or CONNECT")
            host, port = u.hostname, u.port or 80
        addr, why = decide(host, port, owner, public, cfg)
        if why:
            log.warning("plugin %s: network refused: %s", name, why)
            sys_log.trace("plugins", "plugin.net_refused", {"plugin": name, "host": host, "port": port, "why": why})
            client.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return client.close()
        if method == "CONNECT":
            client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
            extra = _client_hello(client, head.partition(b"\r\n\r\n")[2])   # a CONNECT with no headers too
            why = _sni_refused(host.lower().strip(".").strip("[]"), sni(extra))
            if why:
                log.warning("plugin %s: network refused: %s", name, why)
                sys_log.trace("plugins", "plugin.net_refused", {"plugin": name, "host": host, "port": port, "why": why})
                return client.close()
        else:                                        # one request per connection, the path only, no proxy headers
            u = urlsplit(target)
            path = (u.path or "/") + (f"?{u.query}" if u.query else "")
            # C818: the Host is the place allowed, whatever the plugin wrote (a CDN's other site never reached)
            headers = [h for h in rest.partition(b"\r\n\r\n")[0].split(b"\r\n")
                       if h and not h.lower().startswith((b"proxy-", b"connection:", b"host:"))]
            headers.insert(0, b"Host: " + u.netloc.rpartition("@")[2].encode("idna"))
            # C890 (N176 L7): one request, its body by Content-Length and nothing after it — a second request
            # pipelined on the same connection reached the allowed address with any Host (a CDN's other site)
            body, length = rest.partition(b"\r\n\r\n")[2], _length(headers)
            extra = (f"{method} {path} {_version}\r\n".encode("latin-1") + b"\r\n".join(headers)
                     + b"\r\nConnection: close\r\n\r\n" + body[:length])
        upstream = socket.create_connection((addr, port), timeout=20)
        client.settimeout(None)
        upstream.settimeout(None)
        log.info("plugin %s: network to %s:%d", name, host, port)
        if extra:
            upstream.sendall(extra)
        threading.Thread(target=_pipe, args=(upstream, client), daemon=True).start()
        if method == "CONNECT":
            threading.Thread(target=_pipe, args=(client, upstream), daemon=True).start()
        else:
            _rest_of_body(client, upstream, length - min(len(body), length))
    except (OSError, ValueError) as e:
        log.warning("plugin %s: proxy: %s", name, e)
        try:
            client.sendall(b"HTTP/1.1 400 Bad Request\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except OSError:
            pass
        client.close()


def _serve(listener: socket.socket, name: str, owner, public, cfg) -> None:
    while True:
        try:
            client, _ = listener.accept()
        except OSError:
            return
        threading.Thread(target=_handle, args=(client, name, owner, public, cfg), daemon=True).start()


def folder(cfg: sys_config.Config) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "plugins" / "bridge" / str(os.getpid())


def bridge(name: str, manifest: dict, cfg: sys_config.Config) -> tuple[Path, int]:
    """This plugin's own proxy socket in this process (served from the first call on), and the cage's port for it."""
    owner = owner_rules(name, cfg, manifest)            # C882: by its user's rule (a dict: the same «in» as before)
    public = sorted(set(declared_hosts(manifest)) | set(suggested_hosts(manifest)))
    import hashlib                                       # short: a unix socket's path has 108 bytes at most
    key = hashlib.sha256(repr((name, cfg.user, sorted(owner.items()), public)).encode()).hexdigest()[:12]
    sock = folder(cfg) / f"n{key}.sock"
    with _lock:
        if str(sock) not in _served:
            sock.parent.mkdir(parents=True, exist_ok=True)
            if sock.exists():
                sock.unlink()
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(sock))
            srv.listen(16)
            threading.Thread(target=_serve, args=(srv, name, owner, public, cfg), daemon=True).start()
            _served[str(sock)] = sock
    return sock, 3128


def environment(port: int) -> list[str]:
    """bwrap's --setenv for the proxy, both spellings the HTTP libraries read."""
    url = f"http://127.0.0.1:{port}"
    out = []
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        out += ["--setenv", k, url]
    for k in ("NO_PROXY", "no_proxy"):
        out += ["--setenv", k, ""]
    return out
