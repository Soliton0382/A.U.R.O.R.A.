# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 3b: root checks the phone's approval key before trusting it (`sudo aurora-root desk phone`).

The phone made the key in Android's Keystore with an attestation: a certificate chain from the key up to one of
Google's attestation roots, whose leaf carries the Keystore's own description of the key (the extension
1.3.6.1.4.1.11129.2.1.17, KeyDescription). Trusted only when every point holds:
  - the chain goes, certificate by certificate, up to a root of sys/core/desk/attest_roots.json (the owner's signed list);
  - no certificate of it is in Google's revocation list (fetched fresh by the caller);
  - the key lives in the phone's hardware (TEE or StrongBox), it is an EC signing key, and every use needs the owner
    (no «no auth required», no time window);
  - the bootloader is locked and the boot verified (a phone whose system can be replaced is not a witness);
  - the challenge is this installation's and this verifier's key (no other pairing's key replayed);
  - the key belongs to org.aurora.app signed with the certificate root read from the APK it built.
A plain DER reader, no dependency beyond `cryptography` (root's copy runs the system Python).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

OID = x509.ObjectIdentifier("1.3.6.1.4.1.11129.2.1.17")
LEVELS = {0: "software", 1: "tee", 2: "strongbox"}
SIGN, EC = 2, 3
PACKAGE = "org.aurora.app"
MAX_CHAIN = 8


class Bad(ValueError):
    """Not a DER this reader accepts."""


def tlv(b: bytes, i: int) -> tuple[int, bool, int, int, int, int]:
    """(class, constructed, tag number, value start, value end, header start) of the element at i."""
    at = i
    if i + 2 > len(b):
        raise Bad("short")
    first = b[i]
    cls, cons, tag = first >> 6, bool(first & 0x20), first & 0x1F
    i += 1
    if tag == 0x1F:                                      # high tag numbers: base 128 (KeyMint's tags go past 700)
        tag = 0
        while True:
            if i >= len(b):
                raise Bad("tag")
            c = b[i]
            i += 1
            tag = (tag << 7) | (c & 0x7F)
            if not c & 0x80:
                break
            if tag > 1 << 24:
                raise Bad("tag too large")
    if i >= len(b):
        raise Bad("length")
    n = b[i]
    i += 1
    if n & 0x80:
        k = n & 0x7F
        if k == 0 or k > 4 or i + k > len(b):
            raise Bad("length")
        n = int.from_bytes(b[i:i + k], "big")
        i += k
    if i + n > len(b):
        raise Bad("value past the end")
    return cls, cons, tag, i, i + n, at


def items(b: bytes, start: int, end: int) -> list[tuple[int, bool, int, int, int]]:
    out, i = [], start
    while i < end:
        e = tlv(b, i)
        if e[4] > end:
            raise Bad("child past its parent")
        out.append(e)
        i = e[4]
    return out


def _int(b: bytes, e) -> int:
    return int.from_bytes(b[e[3]:e[4]], "big", signed=True)


def _explicit(b: bytes, lst) -> dict[int, tuple]:
    """An AuthorizationList: {tag number: the element inside its [n] EXPLICIT}."""
    out = {}
    for e in items(b, lst[3], lst[4]):
        if e[0] != 2:                                    # context-specific only
            raise Bad("authorization list")
        inner = items(b, e[3], e[4])
        if len(inner) != 1:
            raise Bad("explicit")
        out[e[2]] = inner[0]
    return out


def description(ext: bytes) -> dict:
    """The KeyDescription's points this check needs."""
    top = tlv(ext, 0)
    f = items(ext, top[3], top[4])
    if len(f) < 8:
        raise Bad("KeyDescription")
    sw, hw = _explicit(ext, f[6]), _explicit(ext, f[7])
    d = {"version": _int(ext, f[0]), "level": _int(ext, f[1]), "keymint_level": _int(ext, f[3]),
         "challenge": ext[f[4][3]:f[4][4]]}
    d["purpose"] = sorted(_int(ext, x) for x in items(ext, hw[1][3], hw[1][4])) if 1 in hw else []
    d["algorithm"] = _int(ext, hw[2]) if 2 in hw else None
    d["no_auth"] = 503 in hw or 503 in sw
    d["auth_type"] = _int(ext, hw[504]) if 504 in hw else 0
    d["timeout"] = max([_int(ext, l[505]) for l in (hw, sw) if 505 in l], default=0)
    if 704 in hw:
        rot = items(ext, hw[704][3], hw[704][4])
        d["locked"] = ext[rot[1][3]:rot[1][4]] != b"\x00"
        d["boot"] = _int(ext, rot[2])
    else:
        d["locked"], d["boot"] = False, None
    d["packages"], d["digests"] = [], []
    if 709 in sw:
        app = ext[sw[709][3]:sw[709][4]]                 # an OCTET STRING holding the DER of the application id
        a = tlv(app, 0)
        parts = items(app, a[3], a[4])
        for p in items(app, parts[0][3], parts[0][4]):
            name = items(app, p[3], p[4])[0]
            d["packages"].append(app[name[3]:name[4]].decode("utf-8", "replace"))
        d["digests"] = [app[x[3]:x[4]].hex() for x in items(app, parts[1][3], parts[1][4])]
    return d


def challenge(install: str, verifier_spki: bytes) -> bytes:
    """The same as the app's DeskCrypto.challenge."""
    return hashlib.sha256(b"aurora-desk-pair\0" + install.encode() + b"\0" + verifier_spki).digest()


def spki(cert: x509.Certificate) -> bytes:
    return cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def roots_of(text: str) -> list[x509.Certificate]:
    """The roots of attest_roots.json; ValueError when one is not a self-signed CA certificate. C1009: a root whose
    key this cryptography cannot read (Google's ML-DSA «PQC Key Attestation CA1», listed from 16 Dec 2026; root's
    system Python has cryptography 46) is left out, not the whole list: it anchors nothing here, the others still do."""
    out = []
    for pem in json.loads(text)["roots"]:
        c = x509.load_pem_x509_certificate(pem.encode())
        try:
            c.public_key()
        except ValueError:                          # «Unknown key type»: a newer algorithm than this library's
            continue
        bc = c.extensions.get_extension_for_class(x509.BasicConstraints).value
        if not bc.ca or c.issuer != c.subject:
            raise ValueError("a root that is not a self-signed CA")
        c.verify_directly_issued_by(c)
        out.append(c)
    if not out:
        raise ValueError("no root")
    return out


def _oid(b: bytes) -> str:
    first, rest, n, out = b[0], b[1:], 0, []
    out += [str(min(first // 40, 2)), str(first - 40 * min(first // 40, 2))]
    for c in rest:
        n = (n << 7) | (c & 0x7F)
        if not c & 0x80:
            out.append(str(n))
            n = 0
    return ".".join(out)


class Raw:
    """A certificate read by this module's DER reader, for the leaf StrongBox writes with an extension's «critical
    FALSE» spelled out (DER says a default is left out; `cryptography` refuses it — the owner's phone, 2 Dec, C827).
    Only what the check needs; its signature verified on the very bytes signed."""

    def __init__(self, der: bytes):
        top = tlv(der, 0)
        if top[4] != len(der):
            raise Bad("bytes after the certificate")
        tbs_e, alg_e, sig_e = items(der, top[3], top[4])[:3]
        self.tbs = der[tbs_e[5]:tbs_e[4]]
        self.sig_oid = _oid(der[items(der, alg_e[3], alg_e[4])[0][3]:items(der, alg_e[3], alg_e[4])[0][4]])
        bits = der[sig_e[3]:sig_e[4]]
        if not bits or bits[0] != 0:
            raise Bad("signature bits")
        self.signature = bits[1:]
        f = items(der, tbs_e[3], tbs_e[4])
        k = 1 if f[0][0] == 2 and f[0][2] == 0 else 0  # [0] version present
        self.serial_number = int.from_bytes(der[f[k][3]:f[k][4]], "big", signed=True)
        spki_e = f[k + 5]
        self.spki = der[spki_e[5]:spki_e[4]]
        self.extensions: dict[str, bytes] = {}
        for e in f[k + 6:]:
            if e[0] == 2 and e[2] == 3:
                seq = items(der, e[3], e[4])[0]
                for ext in items(der, seq[3], seq[4]):
                    parts = items(der, ext[3], ext[4])
                    self.extensions[_oid(der[parts[0][3]:parts[0][4]])] = der[parts[-1][3]:parts[-1][4]]

    def public_key(self):
        return serialization.load_der_public_key(self.spki)


SIG_HASH = {"1.2.840.10045.4.3.2": "SHA256", "1.2.840.10045.4.3.3": "SHA384", "1.2.840.10045.4.3.4": "SHA512",
            "1.2.840.113549.1.1.11": "SHA256", "1.2.840.113549.1.1.12": "SHA384", "1.2.840.113549.1.1.13": "SHA512"}


def _raw_issued_by(leaf: "Raw", issuer: x509.Certificate) -> None:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    name = SIG_HASH.get(leaf.sig_oid)
    if name is None:
        raise Bad(f"signature algorithm {leaf.sig_oid}")
    h = getattr(hashes, name)()
    key = issuer.public_key()
    if isinstance(key, ec.EllipticCurvePublicKey) and leaf.sig_oid.startswith("1.2.840.10045"):
        key.verify(leaf.signature, leaf.tbs, ec.ECDSA(h))
    elif isinstance(key, rsa.RSAPublicKey) and leaf.sig_oid.startswith("1.2.840.113549"):
        key.verify(leaf.signature, leaf.tbs, padding.PKCS1v15(), h)
    else:
        raise Bad("key and signature algorithm do not match")


def check(chain_der: list[bytes], roots: list[x509.Certificate], status: dict, want_challenge: bytes,
          signer_digest: str, now: datetime | None = None) -> tuple[dict, list[str]]:
    """(what the key is, the problems): trusted only when the problems are none."""
    now = now or datetime.now(timezone.utc)
    problems: list[str] = []
    if not 1 <= len(chain_der) <= MAX_CHAIN:
        return {}, ["the chain has no certificate or too many"]
    try:
        chain = [x509.load_der_x509_certificate(c) for c in chain_der[1:]]
    except ValueError:
        return {}, ["a certificate of the chain does not read"]
    try:
        leaf_x: x509.Certificate | None = x509.load_der_x509_certificate(chain_der[0])
        leaf = Raw(chain_der[0])
    except ValueError:                                   # C827: StrongBox's leaf, «critical FALSE» spelled out
        leaf_x = None
        try:
            leaf = Raw(chain_der[0])
        except (Bad, IndexError, ValueError):
            return {}, ["the phone's key certificate does not read"]
    if chain:
        try:
            _raw_issued_by(leaf, chain[0])
        except Exception:                               # noqa: BLE001 — InvalidSignature, Bad: one answer
            problems.append("the chain breaks at the phone's key")
    for lower, upper in zip(chain, chain[1:]):
        try:
            lower.verify_directly_issued_by(upper)
        except (ValueError, TypeError, Exception):      # noqa: BLE001 — InvalidSignature and friends: one answer
            problems.append(f"the chain breaks at {lower.subject.rfc4514_string()[:80]}")
            break
    if not chain:
        return {"spki": leaf.spki}, problems + ["the chain has only the phone's key"]
    top = chain[-1]
    anchored = any(spki(top) == spki(r) for r in roots)
    if not anchored:
        for r in roots:
            try:
                top.verify_directly_issued_by(r)
                anchored = True
                break
            except Exception:                           # noqa: BLE001
                pass
    if not anchored:
        problems.append("the chain does not reach one of Google's attestation roots")
    for c in chain:                                      # the leaf's dates are the key's, not a CA's
        if not c.not_valid_before_utc <= now <= c.not_valid_after_utc:
            problems.append(f"{c.subject.rfc4514_string()[:80]} is out of its dates")
    entries = (status or {}).get("entries", {})
    for c in [leaf, *chain]:
        if format(c.serial_number, "x") in entries:
            problems.append(f"certificate {format(c.serial_number, 'x')} is in Google's revocation list "
                            f"({entries[format(c.serial_number, 'x')].get('reason', '?')})")
    facts = {"spki": leaf.spki, "strict_der": leaf_x is not None}
    try:
        pub = leaf.public_key()
    except ValueError:
        pub = None
    if not isinstance(pub, ec.EllipticCurvePublicKey) or pub.curve.name != "secp256r1":
        problems.append("the phone's key is not P-256")
    try:
        d = description(leaf.extensions[OID.dotted_string])
    except (KeyError, Bad, IndexError, UnicodeError):
        return facts, problems + ["the key's attestation does not read"]
    facts.update(level=LEVELS.get(d["level"], "?"), packages=d["packages"])
    if d["level"] not in (1, 2) or d["keymint_level"] not in (1, 2):
        problems.append(f"the key is not in the phone's hardware ({LEVELS.get(d['level'], d['level'])})")
    if d["challenge"] != want_challenge:
        problems.append("the challenge is not this installation's and this verifier's: another pairing's key")
    if SIGN not in d["purpose"] or d["algorithm"] != EC:
        problems.append("not an EC signing key")
    if d["no_auth"] or not d["auth_type"]:
        problems.append("the key can be used without the owner's fingerprint or PIN")
    if d["timeout"] > 0:
        problems.append(f"the key stays unlocked {d['timeout']} s after one use: it must ask every time")
    if not d["locked"] or d["boot"] != 0:
        problems.append("the phone's bootloader is unlocked or its boot not verified")
    if d["packages"] != [PACKAGE]:
        problems.append(f"the key is not Aurora's app's ({', '.join(d['packages'])[:80] or 'no app'})")
    if signer_digest.lower() not in d["digests"]:
        problems.append("the app is not signed with the certificate of the APK built by `sudo aurora-root app build`")
    return facts, problems


def fingerprint(der: bytes) -> str:
    """As sys_root_desk.fingerprint and the app's DeskCrypto.fingerprint."""
    h = hashlib.sha256(der).hexdigest()[:32].upper()
    return " ".join(h[i:i + 4] for i in range(0, 32, 4))


# ---- the APK's signing certificate, read by root from the APK it built (no tool of the owner's run as root) -------

V2, V3 = 0x7109871A, 0xF05368C0


def _lv(b: bytes, i: int) -> tuple[bytes, int]:
    n = int.from_bytes(b[i:i + 4], "little")
    if n < 0 or i + 4 + n > len(b):
        raise Bad("APK block")
    return b[i + 4:i + 4 + n], i + 4 + n


def apk_signer(apk: bytes) -> str:
    """The SHA-256 of the first signer's certificate in the APK Signature Scheme v3 (or v2) block."""
    eocd = apk.rfind(b"PK\x05\x06")
    if eocd < 0:
        raise Bad("not a zip")
    cd = int.from_bytes(apk[eocd + 16:eocd + 20], "little")
    if apk[cd - 16:cd] != b"APK Sig Block 42":
        raise Bad("no APK signing block")
    size = int.from_bytes(apk[cd - 24:cd - 16], "little")
    start = cd - size - 8
    i, end, blocks = start + 8, cd - 24, {}
    while i < end:
        n = int.from_bytes(apk[i:i + 8], "little")
        bid = int.from_bytes(apk[i + 8:i + 12], "little")
        blocks[bid] = apk[i + 12:i + 8 + n]
        i += 8 + n
    block = blocks.get(V3) or blocks.get(V2)
    if block is None:
        raise Bad("no v2 or v3 signature")
    signers, _ = _lv(block, 0)
    signer, _ = _lv(signers, 0)
    signed, _ = _lv(signer, 0)
    _digests, j = _lv(signed, 0)
    certs, _ = _lv(signed, j)
    cert, _ = _lv(certs, 0)
    return hashlib.sha256(cert).hexdigest()
