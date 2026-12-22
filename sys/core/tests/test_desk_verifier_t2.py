# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 2 (server side): root's socket, `desk pair`, the audit's points on the verifier, the runner's safe open.
Against docs/local/PRED_N157_T2.md (8e3e1c5a, frozen before). Invented values and folders; a socketpair for the kernel's
word on who asks."""
import hashlib
import json
import os
import shutil
import socket
import threading
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from desk import library_check, safe_open, verifier as V, verifier_service as S

LIB = Path(__file__).resolve().parents[1] / "desk" / "library"
ME = os.getuid()


def _signed(lib: Path) -> dict:
    return {"sys/core/desk/library/" + str(p.relative_to(lib)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in lib.rglob("*.json")}


@pytest.fixture
def world(tmp_path):
    lib = tmp_path / "library"
    shutil.copytree(LIB, lib)
    home = tmp_path / "home"
    docs = home / "Documenti"
    docs.mkdir(parents=True)
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    now = [1_800_000_000.0]

    def make(uid=ME, **kw):
        return V.Verifier(library=lib, signed=_signed(lib), key=key, aurora_uid=uid, home=home, allowed=[docs],
                          log_path=tmp_path / "root" / "verifier.log", app_key=phone.public_key(),
                          clock=lambda: now[0], **kw)
    return make, key, phone, now, lib, home, docs, tmp_path


def _send(a, payload: bytes) -> None:
    try:
        a.sendall(payload)
    except OSError:                                      # the verifier stopped reading past MAX_LINE: expected
        pass


def _ask(v, payload: bytes) -> dict:
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    sender = threading.Thread(target=_send, args=(a, payload), daemon=True)   # C824: the Mac's socket buffer holds
    sender.start()                                                              # ~8 KB, a 64 KB sendall before reading hung
    S.handle(v, b)
    sender.join(5)
    out = a.recv(1 << 20)
    a.close()
    return json.loads(out)


# ---- S1, S2: the socket ------------------------------------------------------------------------------------------

def test_s1_the_kernel_says_who_asks_and_another_uid_is_refused(world):
    make, *_ = world
    line = json.dumps({"op": "request", "id": "gen:linux/kcalc/calcola", "values": {"espressione": "2+3"}}).encode() + b"\n"
    v = make(uid=ME + 12345)                             # aurora's uid is not mine
    out = _ask(v, line)
    assert out["status"] == "refused" and "Aurora" in out["why"]
    assert f'"uid": {ME}' in v.log_path.read_text()
    ok = _ask(make(uid=ME), line)
    assert ok["status"] == "approve" and json.loads(ok["r"])["values"] == {"espressione": "2+3"} and bytes.fromhex(ok["sig"])


def test_c824_no_kernel_word_on_who_asks_nobody_is_served(world, monkeypatch):
    make, *_ = world
    monkeypatch.delattr(socket, "SO_PEERCRED", raising=False)
    monkeypatch.setattr(S.sys, "platform", "sunos5")
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    a.sendall(json.dumps({"op": "request", "id": "gen:linux/kcalc/calcola", "values": {"espressione": "1"}}).encode() + b"\n")
    S.handle(make(), b)                                  # closed without an answer: fail closed
    try:
        assert a.recv(4096) == b""
    except ConnectionResetError:                         # closed with the line unread: also no answer
        pass
    a.close()


def test_s1_a_uid_written_in_the_message_counts_for_nothing(world):
    make, *_ = world
    v = make(uid=ME + 1)
    line = json.dumps({"op": "request", "uid": ME + 1, "id": "gen:linux/kcalc/calcola", "values": {"espressione": "1"}})
    assert _ask(v, line.encode() + b"\n")["status"] == "refused"


@pytest.mark.parametrize("payload", [b"{not json\n", b"[1, 2]\n", b'{"op": "delete"}\n', b'{"op": "request"}\n',
                                     b'{"op": "request", "id": 3, "values": {}}\n', b'{"op": "answer", "number": "1", "rho": "00"}\n',
                                     b'{"op": "answer", "number": true, "rho": "00"}\n', b'{"op": "answer", "number": 1, "rho": "zz"}\n',
                                     b"x" * (S.MAX_LINE + 10)])
def test_s2_malformed_is_answered_and_the_next_is_served(world, payload):
    make, *_ = world
    v = make()
    assert _ask(v, payload)["status"] == "error"
    good = json.dumps({"op": "request", "id": "gen:linux/kcalc/calcola", "values": {"espressione": "2"}}).encode() + b"\n"
    assert _ask(v, good)["status"] == "approve"


def test_s2_a_whole_round_through_the_socket_runs_once(world):
    make, key, phone, now, *_ = world
    v = make()
    ask = _ask(v, json.dumps({"op": "request", "id": "gen:linux/kcalc/calcola", "values": {"espressione": "7*6"}}).encode() + b"\n")
    r = ask["r"].encode()
    assert V.summary_ok(key.public_key(), r, bytes.fromhex(ask["sig"]), now[0], set())
    rho = phone.sign(r, ec.ECDSA(hashes.SHA256())).hex()
    line = json.dumps({"op": "answer", "number": ask["number"], "rho": rho}).encode() + b"\n"
    run = _ask(v, line)
    assert run["status"] == "not_delivered" and "procedure" not in run and len(run["sha256"]) == 64   # bytes go to the runner only (none attached: N157 4a)
    assert _ask(v, line)["status"] == "refused"


def test_s2_an_internal_error_never_stops_the_verifier(world, monkeypatch):
    make, *_ = world
    v = make()
    monkeypatch.setattr(v, "request", lambda *a: 1 / 0)
    out = _ask(v, json.dumps({"op": "request", "id": "x", "values": {}}).encode() + b"\n")
    assert out == {"status": "error", "why": "internal"}


# ---- S3: the audit's points ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("text", ["/etc/passwd", "~/x", "./x", "../x", "a b", "a b", "a\u0085b", "́a",
                                  "ciao ́mondo"])
def test_s3ab_text_values_refused(world, text):
    make, *_, docs, _ = world
    out = make().request(ME, "gen:linux/kate/scrivi-e-salva", {"testo": text, "percorso": str(docs / "n.txt")})
    assert out["status"] == "refused", text


def test_s3ab_ordinary_text_still_passes(world):
    make, *_, docs, _ = world
    for text in ("Caffè alle 10, poi riunione.", "1/2 litro di latte", "perché sì"):
        assert make().request(ME, "gen:linux/kate/scrivi-e-salva", {"testo": text, "percorso": str(docs / "n.txt")})["status"] == "approve"


def _proc(lib: Path, mutate) -> Path:
    f = lib / "linux" / "kcalc" / "calcola.json"
    d = json.loads(f.read_text())
    mutate(d)
    f.write_text(json.dumps(d))
    return f


def test_s3c_typed_key_by_key_needs_chars_each_with_a_key(world):
    *_, lib, home, docs, _ = world
    f = _proc(lib, lambda d: d["params"]["espressione"].pop("chars"))
    assert any("chars" in e for e in library_check.check(f, lib))
    f = _proc(lib, lambda d: d["params"]["espressione"].__setitem__("chars", "0123456789%"))
    assert any("keys_map" in e for e in library_check.check(f, lib))


@pytest.mark.parametrize("keys", ["Delete", "Shift+Delete", ["Ctrl+A", "Del"], "shift + canc"])
def test_s3d_delete_keys_make_a_step_irreversible(world, keys):
    *_, lib, home, docs, _ = world
    f = _proc(lib, lambda d: d["steps"].insert(3, {"n": 4, "do": "key", "keys": keys, "class": "scrive in locale"}))
    d = json.loads(f.read_text())
    for i, st in enumerate(d["steps"], 1):
        st["n"] = i
    f.write_text(json.dumps(d))
    assert any("irreversibile" in e for e in library_check.check(f, lib))
    assert library_check.computed_class({"do": "key", "keys": "Ctrl+S"}, False) == "scrive in locale"


def test_s3e_the_check_is_on_the_bytes_hashed_not_a_second_read(world, monkeypatch):
    make, *_, lib, home, docs, _ = world
    v = make()
    real = library_check.check
    seen = {}

    def spy(path, root=None, ns="gen", data=None):
        seen["data"] = data
        Path(path).write_text("{}")                     # the file swapped right after the read
        return real(path, root, ns, data=data)
    monkeypatch.setattr(library_check, "check", spy)
    out = v.request(ME, "gen:linux/kcalc/calcola", {"espressione": "2+3"})
    assert seen["data"] is not None and out["status"] == "approve"


def test_s3f_the_daily_cap_survives_a_restart(world):
    make, key, phone, now, lib, home, docs, tmp = world
    owner = Ed25519PrivateKey.generate()
    digest = hashlib.sha256((lib / "linux" / "kcalc" / "calcola.json").read_bytes()).hexdigest()
    entries = [{"id": "gen:linux/kcalc/calcola", "sha256": digest, "per_day": 2}]
    body = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    trust = {"entries": entries, "signature": owner.sign(body).hex()}
    pub = owner.public_key().public_bytes_raw().hex()
    counts = tmp / "state" / "counts.json"
    a = make(trust=trust, owner_public_hex=pub, counts_path=counts)
    assert a.request(ME, "gen:linux/kcalc/calcola", {"espressione": "1"})["status"] == "trusted"
    b = make(trust=trust, owner_public_hex=pub, counts_path=counts)          # the verifier restarted
    assert b.request(ME, "gen:linux/kcalc/calcola", {"espressione": "1"})["status"] == "trusted"
    c = make(trust=trust, owner_public_hex=pub, counts_path=counts)
    assert c.request(ME, "gen:linux/kcalc/calcola", {"espressione": "1"})["status"] == "approve"
    assert oct(counts.stat().st_mode)[-3:] == "600"
    counts.write_text("broken")                          # unreadable: never a day given back
    d = make(trust=trust, owner_public_hex=pub, counts_path=counts)
    assert d.counts_broken and d.request(ME, "gen:linux/kcalc/calcola", {"espressione": "1"})["status"] == "approve"


# ---- S4: the runner's open ----------------------------------------------------------------------------------------

def test_s4_safe_open(tmp_path):
    allowed = tmp_path / "Documenti"
    (allowed / "sub").mkdir(parents=True)
    outside = tmp_path / "fuori"
    outside.mkdir()
    fd = safe_open.open_for_writing(allowed, allowed / "sub" / "nuovo.txt", True)
    os.write(fd, b"x")
    os.close(fd)
    with pytest.raises(safe_open.Unsafe):            # must_not_exist: made in between = refused (O_EXCL)
        safe_open.open_for_writing(allowed, allowed / "sub" / "nuovo.txt", True)
    (allowed / "giro").symlink_to(outside)
    (allowed / "sub" / "fine.txt").symlink_to(outside / "x.txt")
    os.link(allowed / "sub" / "nuovo.txt", outside / "doppio.txt")
    for p, must in ((allowed / "giro" / "a.txt", True), (allowed / "sub" / "fine.txt", False),
                    (outside / "b.txt", True), (allowed / "sub" / ".." / ".." / "fuori" / "c.txt", True),
                    (allowed / "sub" / "nuovo.txt", False)):         # the last: two links to it
        with pytest.raises(safe_open.Unsafe):
            safe_open.open_for_writing(allowed, p, must)
    linked = tmp_path / "giro_doc"
    linked.symlink_to(allowed)
    with pytest.raises(safe_open.Unsafe):                # the allowed folder itself a link
        safe_open.open_for_writing(linked, linked / "z.txt", True)
    assert not (outside / "x.txt").exists() and not (outside / "a.txt").exists()


# ---- S5: the real procedures ---------------------------------------------------------------------------------------

def test_s5_the_real_library_is_still_valid():
    assert library_check.check_tree(LIB) == {} or all(not e for e in library_check.check_tree(LIB).values())


# ---- S6: pair -------------------------------------------------------------------------------------------------------

def _root_desk():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))
    import sys_root_desk
    return sys_root_desk


def _write(path: Path, data: bytes, mode: int, owner=None) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.chmod(path, mode)


def test_s6_pair_a_key_of_root_only_the_public_half_out(tmp_path, monkeypatch):
    import pwd
    R = _root_desk()
    me = pwd.getpwuid(ME)
    real = pwd.getpwnam
    monkeypatch.setattr(pwd, "getpwnam", lambda n: me if n == "aurora" else real(n))
    etc = tmp_path / R.DESK_ETC
    first = R.pair(_write, prefix=tmp_path, owner=me.pw_name)
    key_pem = (etc / "verifier_key.pem").read_bytes()
    assert oct((etc / "verifier_key.pem").stat().st_mode)[-3:] == "600" and oct(etc.stat().st_mode)[-3:] == "700"
    p = json.loads(first["payload"])
    assert set(p) == {"v", "install", "pub"} and b"PRIVATE" not in first["payload"].encode()
    priv = serialization.load_pem_private_key(key_pem, password=None)
    der = priv.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    import base64
    assert base64.b64decode(p["pub"]) == der and first["fingerprint"] == R.fingerprint(der)
    raw = priv.private_numbers().private_value.to_bytes(32, "big")
    assert raw.hex() not in first["payload"] and base64.b64encode(raw).decode() not in first["payload"]
    (etc / "app_key.pem").write_text("the phone of before")
    second = R.pair(_write, prefix=tmp_path, owner=me.pw_name)
    assert second["revoked"] and not (etc / "app_key.pem").exists()
    assert (etc / "verifier_key.pem").read_bytes() != key_pem and json.loads(second["payload"])["pub"] != p["pub"]
    conf = json.loads((etc / "verifier.json").read_text())
    assert conf["aurora_uid"] == ME and conf["home"] == me.pw_dir


def test_s6_allow_only_the_owner_s_plain_folders(tmp_path):
    R = _root_desk()
    home = tmp_path / "home"
    (home / "Documenti").mkdir(parents=True)
    (home / "Progetti").mkdir()
    (home / ".segreto").mkdir()
    assert R._allowed(home, [str(home / "Progetti")]) == sorted([str(home / "Documenti"), str(home / "Progetti")])
    for bad in (str(home / ".segreto"), "/etc", str(tmp_path), "relativo", str(home / "manca")):
        with pytest.raises(ValueError):
            R._allowed(home, [bad])


def test_s6_the_service_builds_from_what_pair_wrote(tmp_path, monkeypatch):
    import pwd
    R = _root_desk()
    # C971: an invented home — run as the services' account its own home (sys/status/home) is hidden by the cage
    mine, home = pwd.getpwuid(ME), tmp_path / "home"
    home.mkdir()
    me = pwd.struct_passwd((mine.pw_name, mine.pw_passwd, mine.pw_uid, mine.pw_gid, mine.pw_gecos, str(home), mine.pw_shell))
    real = pwd.getpwnam
    monkeypatch.setattr(pwd, "getpwnam", lambda n: me if n in ("aurora", me.pw_name) else real(n))
    R.pair(_write, prefix=tmp_path, owner=me.pw_name)
    monkeypatch.setattr(S, "signed_code", lambda lib=None: {})                 # no signature here: all refused
    v = S.build(etc=tmp_path / R.DESK_ETC, lib=Path(__file__).resolve().parents[3], state=tmp_path / "state",
                logs=tmp_path / "logs")
    assert v.app_key is None and v.uid == ME
    assert v.request(ME, "gen:linux/kcalc/calcola", {"espressione": "1"})["status"] == "refused"


def test_s6_the_units_hold_the_socket_for_aurora_and_cage_the_service():
    R = _root_desk()
    assert "SocketGroup=aurora" in R.VERIFIER_SOCKET and "SocketMode=0660" in R.VERIFIER_SOCKET
    for line in ("PrivateNetwork=yes", "ProtectSystem=strict", "ProtectHome=read-only", "NoNewPrivileges=yes",
                 "CapabilityBoundingSet=CAP_DAC_READ_SEARCH", "RestrictAddressFamilies=AF_UNIX",
                 "/usr/local/lib/aurora/sys/core/desk/verifier_service.py"):
        assert line in R.VERIFIER_SERVICE, line


# ---- the review of 1 Dec (an independent reviewer on this stage's code) -------------------------------------------

@pytest.mark.parametrize("pid", ["gen:/etc/passwd", "gen:/tmp/x", "gen:linux//kcalc/calcola", "gen:Linux/kcalc/calcola",
                                 "gen:linux/kcalc/calcola.json", "gen:linux/kcalc/calcola\x00", "gen:linux"])
def test_r1_ids_never_leave_the_library(world, pid):
    make, *_ = world
    out = make().request(ME, pid, {})
    assert out["status"] == "refused" and out["why"] == "not a procedure of the general library"


def test_r1_a_huge_file_is_never_read(world):
    make, *_, lib, home, docs, _ = world
    big = lib / "linux" / "kcalc" / "grande.json"
    with open(big, "wb") as f:                           # sparse: one byte past the limit
        f.seek(V.MAX_PROCEDURE)
        f.write(b" ")
    assert "too large" in make().request(ME, "gen:linux/kcalc/grande", {})["why"]


def test_r2_a_slow_client_is_cut_at_the_whole_deadline(world, monkeypatch):
    import time
    make, *_ = world
    v = make()
    monkeypatch.setattr(S, "TIMEOUT_S", 0.3)
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    a.sendall(b'{"op": "req')                          # never a new line
    t0 = time.monotonic()
    S.handle(v, b)
    assert time.monotonic() - t0 < 1.5
    a.close()


def test_r2_another_uid_is_refused_before_reading(world):
    make, *_ = world
    v = make(uid=ME + 7)
    a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
    S.handle(v, b)                                       # nothing sent at all: answered at once
    assert json.loads(a.recv(4096))["status"] == "refused"
    a.close()


def test_r3_the_root_log_is_rate_capped(world):
    make, *_ = world
    v = make()
    for _ in range(V.LOG_PER_MINUTE * 3):
        v.request(ME, "gen:linux/nope/niente", {})
    assert len(v.log_path.read_text().splitlines()) == V.LOG_PER_MINUTE


def test_r4_pair_makes_the_socket_listen(tmp_path, monkeypatch):
    import pwd
    R = _root_desk()
    me = pwd.getpwuid(ME)
    real = pwd.getpwnam
    monkeypatch.setattr(pwd, "getpwnam", lambda n: me if n == "aurora" else real(n))
    calls = []
    R.pair(_write, prefix=tmp_path, owner=me.pw_name, run=lambda cmd, **k: calls.append(cmd))
    assert calls == []                                   # a test folder: no systemctl at all
    src = Path(R.__file__).read_text()
    i = src.index("def pair(")
    body = src[i:src.index("\ndef ", i + 10)]
    assert '"enable", "--now", "aurora-desk-verifier.socket"' in body


def test_r5_the_service_is_bounded():
    R = _root_desk()
    caps = R.VERIFIER_SERVICE.split("CapabilityBoundingSet=")[1].split("\n")[0].split()
    assert caps == ["CAP_DAC_READ_SEARCH", "CAP_SYS_PTRACE"]          # C1018: the owner's app seen, nothing more
    for line in ("MemoryMax=", "TasksMax=", "ProtectProc=invisible", "StartLimitBurst="):
        assert line in R.VERIFIER_SERVICE


def test_r6_root_says_nothing_of_paths_outside_the_folders(world):
    make, *_, home, docs, tmp = world
    (tmp / "altrove").mkdir()
    (tmp / "altrove" / "link").symlink_to(tmp)
    out = make().request(ME, "gen:linux/kate/scrivi-e-salva", {"testo": "x", "percorso": str(tmp / "altrove" / "link" / "a.txt")})
    assert out["why"] == "percorso: outside the folders allowed"


def test_r7_a_fifo_never_holds_the_runner_and_old_content_goes(tmp_path):
    allowed = tmp_path / "Documenti"
    allowed.mkdir()
    os.mkfifo(allowed / "tubo")
    with pytest.raises(safe_open.Unsafe):
        safe_open.open_for_writing(allowed, allowed / "tubo", False)
    (allowed / "vecchio.txt").write_text("molto lungo")
    fd = safe_open.open_for_writing(allowed, allowed / "vecchio.txt", False)
    os.write(fd, b"ok")
    os.close(fd)
    assert (allowed / "vecchio.txt").read_text() == "ok"


def test_r8_unreadable_counts_turn_trust_off_for_the_day(world):
    make, key, phone, now, lib, home, docs, tmp = world
    owner = Ed25519PrivateKey.generate()
    digest = hashlib.sha256((lib / "linux" / "kcalc" / "calcola.json").read_bytes()).hexdigest()
    entries = [{"id": "gen:linux/kcalc/calcola", "sha256": digest, "per_day": 5}]
    trust = {"entries": entries, "signature": owner.sign(json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()).hex()}
    counts = tmp / "state" / "counts.json"
    counts.parent.mkdir()
    for broken in ("broken", "[1]", '{"a|b": "x"}'):
        counts.write_text(broken)
        v = make(trust=trust, owner_public_hex=owner.public_key().public_bytes_raw().hex(), counts_path=counts)
        assert v.request(ME, "gen:linux/kcalc/calcola", {"espressione": "1"})["status"] == "approve", broken


@pytest.mark.parametrize("text", ["a/../../.config/autostart/x", "note/..", "x/../y"])
def test_r10_a_text_never_climbs_a_path(world, text):
    make, *_, docs, _ = world
    out = make().request(ME, "gen:linux/kate/scrivi-e-salva", {"testo": text, "percorso": str(docs / "n.txt")})
    assert out["status"] == "refused"


def test_the_new_files_are_protected():
    from aurora import sys_ethics
    for f in ("verifier_service.py", "safe_open.py", "library_check.py", "verifier.py"):
        assert f"sys/core/desk/{f}" in sys_ethics.PROTECTED
