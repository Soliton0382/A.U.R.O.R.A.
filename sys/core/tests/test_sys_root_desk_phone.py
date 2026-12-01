# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 3b: `sudo aurora-root desk phone` and the signer `app build` records. An invented chain (as in
test_desk_attest) left by «Aurora»; the owner's yes or no; the revocation list unreachable; a signer that changes."""
import base64
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "script"))
import sys_root_desk as RD  # noqa: E402

spec = importlib.util.spec_from_file_location("attest_fixtures", HERE / "test_desk_attest.py")
F = importlib.util.module_from_spec(spec)
spec.loader.exec_module(F)


def _writer(seen):
    def write(path, data, mode, owner):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        seen[path.name] = (data, mode)
    return write


@pytest.fixture
def world(tmp_path):
    from desk import attest
    etc = tmp_path / "etc" / "aurora" / "desk"
    etc.mkdir(parents=True)
    vkey = ec.generate_private_key(ec.SECP256R1())
    (etc / "verifier_key.pem").write_bytes(vkey.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                               serialization.NoEncryption()))
    (etc / "verifier.json").write_text(json.dumps({"install_id": "abc123"}))
    (etc / "app_signer.sha256").write_text(F.SIGNER + "\n")
    vspki = vkey.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    keys = {k: ec.generate_private_key(ec.SECP256R1()) for k in ("root", "mid", "leaf", "other")}
    der, root = F.chain(keys, F.key_description(chal=attest.challenge("abc123", vspki)))
    repo = tmp_path / "repo"
    (repo / "sys" / "status" / "desk").mkdir(parents=True)
    (repo / "sys" / "status" / "desk" / "phone.json").write_text(json.dumps(
        {"install": "abc123", "chain": [base64.b64encode(c).decode() for c in der]}))
    roots = tmp_path / "roots.json"
    roots.write_text(json.dumps({"roots": [root.public_bytes(serialization.Encoding.PEM).decode()]}))
    return tmp_path, repo, roots


def _phone(world, answer="s", fetch=lambda: {"entries": {}}):
    tmp, repo, roots = world
    seen = {}
    rc = RD.phone(_writer(seen), repo, prefix=tmp, fetch=fetch, ask=lambda q: answer, run=lambda *a, **k: None,
                  roots_file=roots)
    return rc, seen


def test_an_attested_phone_key_is_kept_only_with_the_owner_s_yes(world):
    rc, seen = _phone(world)
    assert rc == 0 and seen["app_key.pem"][1] == 0o600
    assert b"BEGIN PUBLIC KEY" in seen["app_key.pem"][0]
    rc, seen = _phone(world, answer="n")
    assert rc == 1 and "app_key.pem" not in seen


def test_without_google_s_revocation_list_nothing_is_trusted(world):
    def down():
        raise OSError("unreachable")
    rc, seen = _phone(world, fetch=down)
    assert rc == 1 and not seen


def test_another_pairing_s_phone_is_refused(world):
    tmp, repo, roots = world
    f = repo / "sys" / "status" / "desk" / "phone.json"
    f.write_text(json.dumps({**json.loads(f.read_text()), "install": "zzz999"}))
    assert _phone(world)[0] == 1


def test_a_link_left_by_aurora_is_never_followed(world, tmp_path):
    tmp, repo, roots = world
    f = repo / "sys" / "status" / "desk" / "phone.json"
    (tmp_path / "elsewhere.json").write_text(f.read_text())
    f.unlink()
    f.symlink_to(tmp_path / "elsewhere.json")
    assert _phone(world)[0] == 1


def test_the_signer_is_recorded_and_a_new_one_needs_the_owner(tmp_path):
    seen = {}
    line = "APK signer SHA-256: " + "ab" * 32 + "\n"
    assert RD.record_signer(_writer(seen), ["== built\n", line], prefix=tmp_path) == "ab" * 32
    assert seen["app_signer.sha256"][1] == 0o644
    (tmp_path / RD.DESK_ETC / "app_signer.sha256").write_text("ab" * 32 + "\n")
    other = "APK signer SHA-256: " + "cd" * 32 + "\n"
    seen.clear()
    assert RD.record_signer(_writer(seen), [other], prefix=tmp_path) == "" and not seen
    assert RD.record_signer(_writer(seen), [other], new=True, prefix=tmp_path) == "cd" * 32
    assert RD.record_signer(_writer({}), ["nothing\n"], prefix=tmp_path) == ""


def test_root_dispatches_desk_phone_and_records_the_signer_after_a_build():
    src = (HERE.parent / "script" / "sys_root.py").read_text(encoding="utf-8")
    assert 'sys_root_desk.main("phone", _write, yes, [str(REPO)])' in src
    assert "sys_root_desk.record_signer(_write, seen" in src and '"sys/core/desk/attest_roots.json"' in src
    build = (HERE.parents[1] / "app" / "build.py").read_text(encoding="utf-8")
    assert '"verify", "--print-certs", signed' in build and 'print(f"APK signer SHA-256: {m.group(1)}"' in build
