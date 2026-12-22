# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 3b (PRED_N157_3B ad6775b6, Q4–Q5): Aurora as the postman. Q4: a whole round through a real unix socket
to the verifier's own handler — hello, the pairing offered once, R carried as «desk_approve», ρ (signed by an invented
phone key) accepted once and refused the second time. Q5: the weekly check writes a changed, valid roots list and
says so; an invalid one writes nothing; a revoked phone certificate is said. Invented keys, folders and lists."""
import base64
import hashlib
import json
import os
import shutil
import socket
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from aurora import desk_post
from desk import verifier as V, verifier_service as S

LIB = Path(__file__).resolve().parents[1] / "desk" / "library"
ME = os.getuid()


@pytest.fixture
def served(tmp_path):
    lib = tmp_path / "library"
    shutil.copytree(LIB, lib)
    (tmp_path / "home" / "Documenti").mkdir(parents=True)
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    signed = {"sys/core/desk/library/" + str(p.relative_to(lib)): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in lib.rglob("*.json")}
    v = V.Verifier(library=lib, signed=signed, key=key, aurora_uid=ME, home=tmp_path / "home",
                   allowed=[tmp_path / "home" / "Documenti"], log_path=tmp_path / "root" / "verifier.log",
                   app_key=None)
    v.install = "abc123def4567890"
    path = tmp_path / "v.sock"
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(str(path))
    srv.listen(4)
    stop = []

    def loop():
        while not stop:
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            S.handle(v, conn)
    threading.Thread(target=loop, daemon=True).start()
    yield v, key, phone, path, tmp_path
    stop.append(1)
    srv.close()


def test_q4_a_whole_round_through_the_postman(served):
    v, key, phone, path, tmp = served
    hello = desk_post.ask({"op": "hello"}, sock=path)
    assert hello["status"] == "ok" and hello["install"] == v.install and hello["paired"] is False
    posted = []
    assert desk_post.offer(tmp / "status", hello, posted.append) is True
    assert desk_post.offer(tmp / "status", hello, posted.append) is False          # once per installation
    pay = json.loads(posted[0]["payload"])
    assert posted[0]["kind"] == "desk_pair" and pay["install"] == v.install
    assert serialization.load_der_public_key(base64.b64decode(pay["pub"])).public_numbers() == key.public_key().public_numbers()
    v.app_key = phone.public_key()                                                  # root trusted it (desk phone)
    out = desk_post.ask({"op": "request", "id": "gen:linux/kcalc/calcola", "values": {"espressione": "6*7"}}, sock=path)
    assert out["status"] == "approve"
    ev = desk_post.approve_event(out)
    r = base64.b64decode(ev["r"])                                                   # what the phone gets
    assert V.summary_ok(key.public_key(), r, bytes.fromhex(ev["sig"]), json.loads(r)["expires"] - 60, set())
    rho = phone.sign(r, ec.ECDSA(hashes.SHA256())).hex()
    first = desk_post.ask({"op": "answer", "number": ev["number"], "rho": rho}, sock=path)
    again = desk_post.ask({"op": "answer", "number": ev["number"], "rho": rho}, sock=path)
    assert first["status"] == "not_delivered" and again["status"] == "refused"   # N157 4a: no runner attached here


def test_q4_the_phone_s_chain_is_checked_for_shape_only(tmp_path):
    ok = base64.b64encode(b"\x30\x03\x02\x01\x01").decode()
    f = desk_post.save_phone(tmp_path, "abc123", [ok])
    assert json.loads(f.read_text())["chain"] == [ok]
    for install, chain in (("../x", [ok]), ("abc", []), ("abc", [ok] * 9), ("abc", ["not base64!"]), ("abc", [7])):
        with pytest.raises(ValueError):
            desk_post.save_phone(tmp_path, install, chain)


def _root_pem(serial=7):
    k = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Invented Root {serial}")])
    now = datetime.now(timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(serial)
         .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=99))
         .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True).sign(k, hashes.SHA256()))
    return c, c.public_bytes(serialization.Encoding.PEM).decode()


def test_q5_the_weekly_check_writes_a_changed_valid_list_and_nothing_else(tmp_path):
    _, a = _root_pem(1)
    _, b = _root_pem(2)
    roots = tmp_path / "attest_roots.json"
    roots.write_text(json.dumps({"roots": [a]}))
    told = []
    out = desk_post.watch(tmp_path, roots, lambda e, p: told.append(e),
                          get=lambda u: [a, b] if u == desk_post.ROOTS_URL else {"entries": {}})
    assert out["roots"] == "written" and json.loads(roots.read_text())["roots"] == [a, b] and told == ["desk.roots_changed"]
    before = roots.read_text()
    for bad in (["not a certificate"], "a text", [a, 3]):
        told.clear()
        out = desk_post.watch(tmp_path, roots, lambda e, p: told.append(e),
                              get=lambda u, bad=bad: bad if u == desk_post.ROOTS_URL else {"entries": {}})
        assert out["roots"] == "invalid" and roots.read_text() == before and told == []
    assert not desk_post.due(tmp_path)                                              # checked: next in a week


def test_q5_a_revoked_phone_certificate_is_said(tmp_path):
    cert, a = _root_pem(0x2a)
    roots = tmp_path / "attest_roots.json"
    roots.write_text(json.dumps({"roots": [a]}))
    desk_post.save_phone(tmp_path, "abc123", [base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()])
    told = []
    out = desk_post.watch(tmp_path, roots, lambda e, p: told.append(e),
                          get=lambda u: [a] if u == desk_post.ROOTS_URL else {"entries": {"2a": {"status": "REVOKED"}}})
    assert out["roots"] == "same" and out["revoked"] == ["2a"] and told == ["desk.phone_revoked"]


def test_the_routes_are_the_admin_s_and_the_texts_always_in_the_chat():
    src = (Path(__file__).resolve().parents[1] / "aurora" / "api" / "desk.py").read_text(encoding="utf-8")
    assert src.count("@router.post(") == 5 and src.count("dependencies=[Depends(admin_only)]") == 8   # + GET status (4a), GET now (bar); N178 plan open/table/request
    from aurora import sys_push
    assert {"desk.roots_changed", "desk.phone_revoked"} <= sys_push.ALWAYS_CHAT
    assert all(e in sys_push.TEXTS for e in ("desk.roots_changed", "desk.phone_revoked"))


def test_once_root_trusts_the_phone_it_is_told_once(tmp_path):
    posted = []
    hello = {"status": "ok", "install": "abc123", "pub": "x", "paired": False}
    assert desk_post.confirm(tmp_path, hello, posted.append) is False            # not yet: `desk phone` not done
    hello["paired"] = True
    assert desk_post.confirm(tmp_path, hello, posted.append) is True
    assert desk_post.confirm(tmp_path, hello, posted.append) is False            # once per installation
    assert posted == [{"kind": "desk_paired", "install": "abc123", "title": "Aurora", "body": "desk paired"}]
    src = (Path(__file__).resolve().parents[1] / "aurora" / "api" / "desk.py").read_text(encoding="utf-8")
    assert "desk_post.confirm(_status(), hello" in src


def test_the_app_updates_its_pairing_screen_when_told():
    app = Path(__file__).resolve().parents[2] / "app" / "android" / "java" / "org" / "aurora" / "app"
    line = (app / "LineService.java").read_text(encoding="utf-8")
    i = line.index('"desk_paired".equals(kind)')
    assert "DeskKeys.INSTALL" in line[i:i + 400] and "DeskKeys.CONFIRMED" in line[i:i + 500]   # only this phone's
    pair = (app / "DeskPairActivity.java").read_text(encoding="utf-8")
    assert "registerOnSharedPreferenceChangeListener(news)" in pair and "unregisterOnSharedPreferenceChangeListener(news)" in pair
