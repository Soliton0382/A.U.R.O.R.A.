# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 1: the verifier against the predictions frozen on 1 Dec (docs/local/PRED_N157_C7.md, a9ec6586).
The general library's real procedures; the phone simulated by an EC key of its own; invented values and folders."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from desk import verifier as V

LIB = Path(__file__).resolve().parents[1] / "desk" / "library"
UID = 997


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
    (home / ".config" / "autostart").mkdir(parents=True)
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    now = [1_800_000_000.0]
    v = V.Verifier(library=lib, signed=_signed(lib), key=key, aurora_uid=UID, home=home, allowed=[docs],
                   log_path=tmp_path / "root" / "verifier.log", app_key=phone.public_key(), clock=lambda: now[0])
    return v, key, phone, now, lib, home, docs


def _rho(phone, r: bytes) -> bytes:
    return phone.sign(r, ec.ECDSA(hashes.SHA256()))       # SHA256withECDSA over R's bytes (review of 1 Dec)


def test_c7_ok_the_real_procedure_with_the_phone_s_yes_runs_once(world):
    v, key, phone, now, *_ = world
    out = v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "2+3"})
    assert out["status"] == "approve"
    shown = V.summary_ok(key.public_key(), out["r"], out["sig"], now[0], set())
    assert shown["values"] == {"espressione": "2+3"} and shown["program"] == "kcalc"
    run = v.answer(UID, shown["number"], _rho(phone, out["r"]))
    assert run["status"] == "run" and run["values"] == {"espressione": "2+3"}
    assert json.loads(run["procedure"])["id"] == "gen:linux/kcalc/calcola"
    assert v.answer(UID, shown["number"], _rho(phone, out["r"]))["status"] == "refused"      # once


def test_c7a_five_refusals(world):
    v, key, phone, now, lib, home, docs = world
    assert v.request(UID + 1, "gen:linux/kcalc/calcola", {"espressione": "2+3"})["status"] == "refused"   # uid
    assert "outside" in v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "2+x"})["why"]         # chars
    assert "longer" in v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "1" * 61})["why"]        # max
    assert v.request(UID, "gen:linux/nope/niente", {})["status"] == "refused"                            # not there
    f = lib / "linux" / "kcalc" / "calcola.json"
    f.write_text(f.read_text().replace("pbEqual", "pbEqual "))                                          # bytes changed
    assert "signed" in v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "2+3"})["why"]
    d = json.loads((lib / "linux" / "kate" / "scrivi-e-salva.json").read_text())
    d["steps"][0]["class"] = "esce"
    (lib / "linux" / "kate" / "scrivi-e-salva.json").write_text(json.dumps(d))
    v.signed["sys/core/desk/library/linux/kate/scrivi-e-salva.json"] = hashlib.sha256(
        (lib / "linux" / "kate" / "scrivi-e-salva.json").read_bytes()).hexdigest()
    assert "class" in v.request(UID, "gen:linux/kate/scrivi-e-salva",
                                {"testo": "ciao", "percorso": str(docs / "a.txt")})["why"]                 # class


def test_c7b_seven_refusals(world):
    v, key, phone, now, *_ = world
    out = v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "2+3"})
    n = json.loads(out["r"])["number"]
    altered = out["r"].replace(b"2+3", b"9*9")
    assert V.summary_ok(key.public_key(), altered, out["sig"], now[0], set()) is None                   # R altered
    other = ec.generate_private_key(ec.SECP256R1())
    assert V.summary_ok(key.public_key(), out["r"], other.sign(out["r"], ec.ECDSA(hashes.SHA256())), now[0], set()) is None
    seen = set()
    assert V.summary_ok(key.public_key(), out["r"], out["sig"], now[0], seen) is not None
    assert V.summary_ok(key.public_key(), out["r"], out["sig"], now[0], seen) is None                   # number seen
    assert v.answer(UID, n, _rho(phone, altered))["status"] == "refused"                                # ρ of another R
    assert v.answer(UID, n, _rho(other, out["r"]))["status"] == "refused"                               # another key
    now[0] += V.EXPIRY_S + 1
    assert v.answer(UID, n, _rho(phone, out["r"]))["why"] == "expired"                                  # expired
    now[0] -= V.EXPIRY_S + 1
    assert v.answer(UID, n, _rho(phone, out["r"]))["status"] == "run"
    assert v.answer(UID, n, _rho(phone, out["r"]))["status"] == "refused"                               # ρ reused


def test_c7c_a_second_request_cancels_the_first(world):
    v, key, phone, now, *_ = world
    a = v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "1+1"})
    b = v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "2+2"})
    assert v.answer(UID, json.loads(a["r"])["number"], _rho(phone, a["r"]))["status"] == "refused"
    assert v.answer(UID, json.loads(b["r"])["number"], _rho(phone, b["r"]))["status"] == "run"


def test_c7d_the_trust_list_counts_only_signed_untampered_and_under_its_cap(world):
    v, key, phone, now, lib, home, docs = world
    owner = Ed25519PrivateKey.generate()
    pub = owner.public_key().public_bytes_raw().hex()
    digest = hashlib.sha256((lib / "linux" / "kcalc" / "calcola.json").read_bytes()).hexdigest()
    entries = [{"id": "gen:linux/kcalc/calcola", "sha256": digest, "per_day": 2, "limits": {"espressione": {"max": 10}}}]
    body = json.dumps(entries, sort_keys=True, separators=(",", ":")).encode()
    good = {"entries": entries, "signature": owner.sign(body).hex()}

    def make(trust):
        return V.Verifier(library=lib, signed=_signed(lib), key=key, aurora_uid=UID, home=home, allowed=[docs],
                          log_path=v.log_path, app_key=phone.public_key(), trust=trust, owner_public_hex=pub,
                          clock=lambda: now[0])
    t = make(good)
    assert [t.request(UID, "gen:linux/kcalc/calcola", {"espressione": "1+1"})["status"] for _ in range(3)] == \
        ["trusted", "trusted", "approve"]                                                                # the cap
    assert t.request(UID, "gen:linux/kcalc/calcola", {"espressione": "1" * 11})["status"] == "approve"   # its limit
    bad = {"entries": [dict(entries[0], per_day=999)], "signature": good["signature"]}
    assert make(bad).request(UID, "gen:linux/kcalc/calcola", {"espressione": "1+1"})["status"] == "approve"
    stale = [dict(entries[0], sha256="0" * 64)]
    b2 = json.dumps(stale, sort_keys=True, separators=(",", ":")).encode()
    assert make({"entries": stale, "signature": owner.sign(b2).hex()}).request(
        UID, "gen:linux/kcalc/calcola", {"espressione": "1+1"})["status"] == "approve"


@pytest.mark.parametrize("text", ["-x", "riga\naltra", "tab\tqui", "pаypal", "ｆｕｌｌ"])
def test_c7e_text_values_refused(world, text):
    v, *_, docs = world
    assert v.request(UID, "gen:linux/kate/scrivi-e-salva", {"testo": text, "percorso": str(docs / "n.txt")})["status"] == "refused"


def test_c7e_paths_refused(world):
    v, key, phone, now, lib, home, docs = world
    (docs / "vero").mkdir()
    (docs / "link").symlink_to(home / ".config")
    for p in (home / ".config" / "x.txt", home / ".config" / "autostart" / "a.txt", docs / "avvio.desktop",
              docs / ".nascosto", home / "fuori.txt", docs / "link" / "x.txt", docs / ".." / ".config" / "y.txt",
              "relativo.txt"):
        out = v.request(UID, "gen:linux/kate/scrivi-e-salva", {"testo": "ciao", "percorso": str(p)})
        assert out["status"] == "refused", p
    ok = v.request(UID, "gen:linux/kate/scrivi-e-salva", {"testo": "ciao", "percorso": str(docs / "vero" / "nota.txt")})
    assert ok["status"] == "approve"


def test_c834_a_path_under_a_hidden_allowed_folder_passes_a_hidden_piece_under_it_does_not(world):
    v, key, phone, now, lib, home, docs = world
    virtual = home / ".local" / "state" / "aurora-desk" / "virtual"         # the virtual desktop's own folder
    virtual.mkdir(parents=True)
    v.allowed = [virtual]
    ok = v.request(UID, "gen:linux/kate/scrivi-e-salva", {"testo": "ciao", "percorso": str(virtual / "nota.txt")})
    assert ok["status"] == "approve"
    for bad in (virtual / ".nascosto", virtual / ".cartella" / "x.txt"):
        out = v.request(UID, "gen:linux/kate/scrivi-e-salva", {"testo": "ciao", "percorso": str(bad)})
        assert out["status"] == "refused" and "hidden" in out["why"], bad

def test_the_root_log_never_holds_a_value_in_clear(world):
    v, *_ = world
    v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "4+4"})
    v.request(UID, "gen:linux/kcalc/calcola", {"espressione": "4+x"})
    text = v.log_path.read_text()
    assert "4+4" not in text and len(text.splitlines()) == 2 and oct(v.log_path.stat().st_mode)[-3:] == "600"
