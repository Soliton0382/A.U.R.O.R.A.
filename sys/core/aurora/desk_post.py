# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 3b: Aurora as the postman between root's desktop verifier and the owner's phone (api/desk.py).

Aurora carries, and cannot change: what the verifier signs (R, its signature σ) the phone checks with the key it
pinned; what the phone signs (ρ) the verifier checks with the key root trusted after the attestation. Here:
  - `ask`: one JSON line to the verifier's socket (/run/aurora-desk/verifier.sock; the kernel tells it who asks);
  - `offer`: after `sudo aurora-root desk pair`, the verifier's public payload brought once to the owner's phone;
  - `save_phone`: the phone's attestation chain left for `sudo aurora-root desk phone` (status/desk/phone.json);
  - `approve_event`: R and σ as the line's «desk_approve» event;
  - `watch`: the weekly check (catching up after a night off: it runs when a week has passed, whenever asked) of
    Google's attestation roots (a changed and valid list written into desk/attest_roots.json, counted only after the
    owner's signature) and of the revocation list against the paired phone's chain.
"""
from __future__ import annotations

import base64
import json
import os
import socket
import time
from pathlib import Path

SOCK = Path("/run/aurora-desk/verifier.sock")
ROOTS_URL = "https://android.googleapis.com/attestation/root"
STATUS_URL = "https://android.googleapis.com/attestation/status"
WEEK_S = 7 * 86400
MAX_CHAIN, MAX_CERT_B64 = 8, 12000


def folder(status_dir: Path) -> Path:
    d = Path(status_dir) / "desk"
    d.mkdir(parents=True, exist_ok=True)
    return d


def ask(msg: dict, sock: Path = SOCK, timeout: float = 8) -> dict:
    """The verifier's one-line answer; OSError when it does not answer."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(str(sock))
        s.sendall(json.dumps(msg, ensure_ascii=False).encode() + b"\n")
        buf = b""
        while b"\n" not in buf and len(buf) < 1 << 20:
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    finally:
        s.close()
    try:
        out = json.loads(buf.split(b"\n", 1)[0])
    except ValueError:
        raise OSError("the verifier's answer does not read") from None
    if not isinstance(out, dict):
        raise OSError("the verifier's answer is not an object")
    return out


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o640)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def offer(status_dir: Path, hello: dict, post) -> bool:
    """The verifier's public payload as a «desk_pair» event, once per installation; True when posted."""
    if hello.get("status") != "ok" or not hello.get("install") or hello.get("paired"):
        return False
    f = folder(status_dir) / "offered.json"
    try:
        if json.loads(f.read_text(encoding="utf-8")).get("install") == hello["install"]:
            return False
    except (OSError, ValueError):
        pass
    payload = json.dumps({"v": 1, "install": hello["install"], "pub": hello["pub"]}, separators=(",", ":"))
    post({"kind": "desk_pair", "payload": payload, "title": "Aurora", "body": "desk pair"})
    _write(f, json.dumps({"install": hello["install"], "at": round(time.time())}).encode())
    return True


def confirm(status_dir: Path, hello: dict, post) -> bool:
    """Once root trusted the phone's key (`desk phone`), a «desk_paired» event, once per installation: the phone stops
    waiting on its pairing screen (owner, 2 Dec). Only news — the trust itself is root's, Aurora cannot make it."""
    if hello.get("status") != "ok" or not hello.get("install") or not hello.get("paired"):
        return False
    f = folder(status_dir) / "confirmed.json"
    try:
        if json.loads(f.read_text(encoding="utf-8")).get("install") == hello["install"]:
            return False
    except (OSError, ValueError):
        pass
    post({"kind": "desk_paired", "install": hello["install"], "title": "Aurora", "body": "desk paired"})
    _write(f, json.dumps({"install": hello["install"], "at": round(time.time())}).encode())
    return True


def save_phone(status_dir: Path, install: str, chain: list) -> Path:
    """The phone's chain, checked for shape only (root checks the rest); ValueError when it is not one."""
    if not isinstance(install, str) or not 1 <= len(install) <= 64 or not install.isalnum():
        raise ValueError("install: an id")
    if not isinstance(chain, list) or not 1 <= len(chain) <= MAX_CHAIN:
        raise ValueError(f"chain: 1 to {MAX_CHAIN} certificates")
    for c in chain:
        if not isinstance(c, str) or not 0 < len(c) <= MAX_CERT_B64:
            raise ValueError("chain: base64 certificates")
        base64.b64decode(c, validate=True)
    f = folder(status_dir) / "phone.json"
    _write(f, json.dumps({"install": install, "chain": chain, "at": round(time.time())}).encode())
    return f


def approve_event(out: dict) -> dict:
    """R and σ for the phone (base64 of R's very bytes: the phone checks σ on them)."""
    return {"kind": "desk_approve", "r": base64.b64encode(out["r"].encode("utf-8")).decode(), "sig": out["sig"],
            "number": out["number"], "title": "Aurora", "body": "desk approve"}


# ---- the weekly check ------------------------------------------------------------------------------------------------

def due(status_dir: Path, now: float | None = None) -> bool:
    f = folder(status_dir) / "attest_watch.json"
    return not f.exists() or (now or time.time()) - f.stat().st_mtime > WEEK_S


def _get_json(url: str, limit: int = 8 * 1024 * 1024):
    import httpx
    with httpx.Client(timeout=30, follow_redirects=False) as c:
        r = c.get(url)
        r.raise_for_status()
        if len(r.content) > limit:
            raise ValueError("too large")
        return r.json()


def watch(status_dir: Path, roots_file: Path, tell, get=_get_json) -> dict:
    """One check: {"roots": "same"|"written"|"invalid"|"unreachable", "revoked": [serials]}."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from desk import attest
    out: dict = {"roots": "unreachable", "revoked": []}
    try:
        fresh = get(ROOTS_URL)
        if not isinstance(fresh, list) or not all(isinstance(p, str) for p in fresh):
            raise ValueError("not a list of PEM")
        attest.roots_of(json.dumps({"roots": fresh}))          # each a self-signed CA, or ValueError
        mine = json.loads(roots_file.read_text(encoding="utf-8"))
        norm = lambda xs: sorted(p.strip() for p in xs)        # noqa: E731
        if norm(fresh) == norm(mine["roots"]):
            out["roots"] = "same"
        else:
            mine.update(roots=fresh, checked=time.strftime("%Y-%m-%d"))
            _write(roots_file, (json.dumps(mine, indent=1) + "\n").encode())
            os.chmod(roots_file, 0o664)
            out["roots"] = "written"
            from .sys_lang import say                  # the reader's language (C955)
            tell("desk.roots_changed", {"text": say("Google ha cambiato le radici dell'attestazione Android: le ho "
                                                    "scritte in desk/attest_roots.json, valgono dopo la tua firma "
                                                    "(sudo aurora-root sign).", "Google changed the Android "
                                                    "attestation's roots: I wrote them in desk/attest_roots.json, they "
                                                    "count after your signature (sudo aurora-root sign).")})
    except (OSError, ValueError, KeyError, TypeError) as e:
        out["roots"] = "invalid" if isinstance(e, (ValueError, KeyError, TypeError)) else "unreachable"
    try:
        status = get(STATUS_URL)
        phone = json.loads((folder(status_dir) / "phone.json").read_text(encoding="utf-8"))
        from cryptography import x509
        entries = status.get("entries", {})
        for c in phone["chain"]:
            serial = format(x509.load_der_x509_certificate(base64.b64decode(c)).serial_number, "x")
            if serial in entries:
                out["revoked"].append(serial)
        if out["revoked"]:
            from .sys_lang import say                  # the reader's language (C955)
            tell("desk.phone_revoked", {"text": say("Google ha revocato un certificato della chiave del tuo telefono: "
                                                    "le approvazioni del desktop non sono più affidabili. Rifai "
                                                    "l'appaiamento (sudo aurora-root desk pair).", "Google revoked a "
                                                    "certificate of your phone's key: the desktop's approvals are no "
                                                    "longer reliable. Pair again (sudo aurora-root desk pair).")})
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    _write(folder(status_dir) / "attest_watch.json", json.dumps({**out, "at": round(time.time())}).encode())
    return out
