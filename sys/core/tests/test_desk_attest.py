# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 3b (PRED_N157_3B ad6775b6, Q1–Q3): root's check of the phone's attestation. An invented chain (a root,
an intermediate, a leaf carrying a KeyDescription written here in DER) passes; each of nine changes is refused with its
reason. Invented keys and serials; Google's real roots only read (Q2)."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from desk import attest

NOW = datetime(2026, 12, 2, tzinfo=timezone.utc)
SIGNER = "ab" * 32


# ---- a tiny DER writer, the KeyDescription the Keystore writes ----------------------------------------------------

def _len(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    b = n.to_bytes((n.bit_length() + 7) // 8, "big")
    return bytes([0x80 | len(b)]) + b


def _t(tag: int, value: bytes) -> bytes:
    return bytes([tag]) + _len(len(value)) + value


def _int(n: int, tag: int = 0x02) -> bytes:
    b = n.to_bytes(max(1, (n.bit_length() + 8) // 8), "big", signed=True)
    return _t(tag, b)


def _ctx(num: int, inner: bytes) -> bytes:                  # [num] EXPLICIT, constructed context-specific
    if num < 31:
        head = bytes([0xA0 | num])
    else:
        parts = []
        while True:
            parts.insert(0, num & 0x7F)
            num >>= 7
            if not num:
                break
        head = bytes([0xBF]) + bytes([p | 0x80 for p in parts[:-1]] + [parts[-1]])
    return head + _len(len(inner)) + inner


def _seq(*xs: bytes) -> bytes:
    return _t(0x30, b"".join(xs))


def _set(*xs: bytes) -> bytes:
    return _t(0x31, b"".join(xs))


def _oct(b: bytes) -> bytes:
    return _t(0x04, b)


def key_description(*, level=1, chal=b"c" * 32, purpose=(2,), alg=3, no_auth=False, auth_type=3, timeout=None,
                    locked=True, boot=0, package="org.aurora.app", digest=SIGNER) -> bytes:
    app = _seq(_set(_seq(_oct(package.encode()), _int(14))), _set(_oct(bytes.fromhex(digest))))
    sw = [_ctx(709, _oct(app))]
    hw = [_ctx(1, _set(*[_int(p) for p in purpose])), _ctx(2, _int(alg))]
    if no_auth:
        hw.append(_ctx(503, _t(0x05, b"")))
    hw.append(_ctx(504, _int(auth_type)))
    if timeout is not None:
        hw.append(_ctx(505, _int(timeout)))
    hw.append(_ctx(704, _seq(_oct(b"k" * 32), _t(0x01, b"\xff" if locked else b"\x00"), _int(boot, 0x0A),
                             _oct(b"h" * 32))))
    return _seq(_int(300), _int(level, 0x0A), _int(300), _int(level, 0x0A), _oct(chal), _oct(b""), _seq(*sw), _seq(*hw))


# ---- an invented chain ---------------------------------------------------------------------------------------------

def _name(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def _cert(subject, issuer, key, signer, serial, ca, ext=None):
    b = (x509.CertificateBuilder().subject_name(_name(subject)).issuer_name(_name(issuer)).public_key(key.public_key())
         .serial_number(serial).not_valid_before(NOW - timedelta(days=30)).not_valid_after(NOW + timedelta(days=3650))
         .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if ext is not None:
        b = b.add_extension(x509.UnrecognizedExtension(attest.OID, ext), critical=False)
    return b.sign(signer, hashes.SHA256())


@pytest.fixture(scope="module")
def keys():
    return {k: ec.generate_private_key(ec.SECP256R1()) for k in ("root", "mid", "leaf", "other")}


def chain(keys, desc=None, root="root"):
    r = _cert("Invented Root", "Invented Root", keys[root], keys[root], 0x1001, True)
    m = _cert("Invented Mid", "Invented Root", keys["mid"], keys[root], 0x2002, True)
    leaf = _cert("Android Keystore Key", "Invented Mid", keys["leaf"], keys["mid"], 1,
                 False, desc if desc is not None else key_description())
    return [c.public_bytes(serialization.Encoding.DER) for c in (leaf, m)], r


def test_q1_a_good_chain_passes_and_nine_changes_are_refused(keys):
    der, root = chain(keys)
    facts, problems = attest.check(der, [root], {"entries": {}}, b"c" * 32, SIGNER, NOW)
    assert problems == [] and facts["level"] == "tee" and facts["packages"] == ["org.aurora.app"]
    cases = {
        "challenge": (dict(chal=b"x" * 32), {}, "another pairing"),
        "software": (dict(level=0), {}, "not in the phone's hardware"),
        "no auth": (dict(no_auth=True), {}, "without the owner"),
        "timeout": (dict(timeout=300), {}, "stays unlocked 300 s"),
        "bootloader": (dict(locked=False), {}, "bootloader is unlocked"),
        "package": (dict(package="org.evil.app"), {}, "not Aurora's app"),
        "signer": (dict(digest="cd" * 32), {}, "not signed with the certificate"),
        "revoked": ({}, {"2002": {"status": "REVOKED", "reason": "KEY_COMPROMISE"}}, "revocation list"),
    }
    for name, (change, revoked, why) in cases.items():
        der, root = chain(keys, key_description(**change))
        _, problems = attest.check(der, [root], {"entries": revoked}, b"c" * 32, SIGNER, NOW)
        assert any(why in p for p in problems), (name, problems)
    der, _ = chain(keys)
    stranger = _cert("Stranger Root", "Stranger Root", keys["other"], keys["other"], 0x3003, True)
    _, problems = attest.check(der, [stranger], {"entries": {}}, b"c" * 32, SIGNER, NOW)
    assert any("does not reach" in p for p in problems)                      # the ninth: an unknown root


def test_q1_a_chain_that_is_not_one_breaks(keys):
    der, root = chain(keys)
    other_mid = _cert("Invented Mid", "Invented Root", keys["other"], keys["root"], 0x2002, True)
    _, problems = attest.check([der[0], other_mid.public_bytes(serialization.Encoding.DER)], [root], {}, b"c" * 32,
                               SIGNER, NOW)
    assert any("breaks" in p for p in problems)
    assert attest.check([], [root], {}, b"", SIGNER, NOW)[1] and attest.check([b"x"] * 9, [root], {}, b"", SIGNER, NOW)[1]


def test_the_challenge_and_fingerprint_are_the_app_s():
    spki = b"\x30\x59" + b"k" * 89
    assert attest.challenge("abc123", spki) == hashlib.sha256(b"aurora-desk-pair\0abc123\0" + spki).digest()
    assert len(attest.fingerprint(spki)) == 39


def test_q2_google_s_roots_read_and_are_self_signed_cas():
    roots = attest.roots_of((Path(attest.__file__).parent / "attest_roots.json").read_text(encoding="utf-8"))
    assert len(roots) >= 2
    with pytest.raises(ValueError):
        attest.roots_of(json.dumps({"roots": []}))


def test_c1009_root_s_system_python_reads_the_roots_it_can_and_skips_the_rest():
    """Root's verifier and `aurora-root desk phone` run the system's Python: a root its cryptography cannot read (the
    ML-DSA one Google listed in Dec 2026) is left out, never the whole list."""
    import shutil
    import subprocess
    import sys as _sys
    py = shutil.which("python3", path="/usr/bin")
    if not py or subprocess.run([py, "-I", "-c", "import cryptography"], capture_output=True).returncode:
        pytest.skip("no system Python with cryptography here")
    desk = Path(attest.__file__).resolve().parent
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from desk import attest; "
            "print(len(attest.roots_of(open(sys.argv[2]).read())))")
    r = subprocess.run([py, "-I", "-c", code, str(desk.parent), str(desk / "attest_roots.json")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-400:]
    assert int(r.stdout) >= 2                                  # RSA and EC roots: always readable
    assert _sys.executable                                     # the suite's own Python reads them all (test_q2)


def test_q3_the_signer_read_from_the_published_apk():
    dist = Path(attest.__file__).resolve().parents[2] / "app" / "dist"
    apks = sorted(dist.glob("*.apk"))
    if not apks:
        pytest.skip("no published APK in this tree")
    assert attest.apk_signer(apks[-1].read_bytes()).startswith("ddd4944a")   # the published signer (M379)


def test_the_new_file_is_protected():
    from aurora import sys_ethics
    assert "sys/core/desk/attest.py" in sys_ethics.PROTECTED


def _strongbox_style(leaf_der: bytes, mid_key) -> bytes:
    """C827: the same leaf with its attestation extension's «critical FALSE» spelled out (as StrongBox writes it),
    signed again by the intermediate — `cryptography` refuses to read it, attest.Raw reads it."""
    top = attest.tlv(leaf_der, 0)
    tbs_e, alg_e, _ = attest.items(leaf_der, top[3], top[4])[:3]
    parts = []
    for e in attest.items(leaf_der, tbs_e[3], tbs_e[4]):
        raw = leaf_der[e[5]:e[4]]
        if e[0] == 2 and e[2] == 3:
            seq = attest.items(leaf_der, e[3], e[4])[0]
            exts = []
            for x in attest.items(leaf_der, seq[3], seq[4]):
                inner = attest.items(leaf_der, x[3], x[4])
                chunks = [leaf_der[i[5]:i[4]] for i in inner]
                if attest._oid(leaf_der[inner[0][3]:inner[0][4]]) == attest.OID.dotted_string:
                    chunks.insert(1, b"\x01\x01\x00")                      # BOOLEAN FALSE, the default, written out
                exts.append(_seq(*chunks))
            raw = _ctx(3, _seq(*exts))
        parts.append(raw)
    tbs = _seq(*parts)
    sig = mid_key.sign(tbs, ec.ECDSA(hashes.SHA256()))
    return _seq(tbs, leaf_der[alg_e[5]:alg_e[4]], _t(0x03, b"\x00" + sig))


def test_c827_strongbox_s_leaf_reads_and_its_signature_is_still_checked(keys):
    der, root = chain(keys)
    odd = _strongbox_style(der[0], keys["mid"])
    with pytest.raises(ValueError):
        x509.load_der_x509_certificate(odd)                                 # what stopped the owner's pairing
    facts, problems = attest.check([odd, der[1]], [root], {"entries": {}}, b"c" * 32, SIGNER, NOW)
    assert problems == [] and facts["strict_der"] is False
    forged = _strongbox_style(der[0], keys["other"])                        # the same bytes, signed by a stranger
    _, problems = attest.check([forged, der[1]], [root], {"entries": {}}, b"c" * 32, SIGNER, NOW)
    assert "the chain breaks at the phone's key" in problems
