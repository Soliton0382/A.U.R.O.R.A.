# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 (PRED_N157_TRUST 24b74cba, T1 T2 T5 T7): root approves a draft (that file alone signed) and keeps the owner's
trust list in the format the verifier reads. Invented keys, folders and drafts."""
import hashlib
import json
import os
import sys
import types
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))
import sys_root_desk_trust as T  # noqa: E402
from aurora import sys_ethics  # noqa: E402
from desk import verifier as V  # noqa: E402

KEY = Ed25519PrivateKey.generate()
PUB = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
LIB_SRC = Path(__file__).resolve().parents[1] / "desk" / "library"
ME = (os.getuid(), os.getgid())


def _ethics():
    return types.SimpleNamespace(owner_public_key=lambda: (PUB, ""), MANIFEST=sys_ethics.MANIFEST,
                                 _canonical=sys_ethics._canonical, _verify=sys_ethics._verify)


def _write(path, data, mode, owner=None):
    path.write_bytes(data)
    os.chmod(path, mode)


def _draft(home, name="somma", program="kcalc", **change):
    d = json.loads((LIB_SRC / "linux" / "kcalc" / "calcola.json").read_text(encoding="utf-8"))
    d["id"] = f"per:linux/{program}/{name}"
    d.update(change)
    f = home / T.DRAFTS / "linux" / program / f"{name}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d), encoding="utf-8")
    return f


@pytest.fixture
def world(tmp_path):
    repo, lib, home = tmp_path / "repo", tmp_path / "lib", tmp_path / "home"
    for top in (repo, lib):
        (top / T.LIBRARY / "linux" / "kcalc").mkdir(parents=True)
        (top / T.LIBRARY / "linux" / "kcalc" / "calcola.json").write_bytes(
            (LIB_SRC / "linux" / "kcalc" / "calcola.json").read_bytes())
        (top / sys_ethics.MANIFEST).parent.mkdir(parents=True)
    code = {"sys/core/x.py": "ab" * 32}
    m = {"files": {}, "signature": "", "code": code, "code_signature": KEY.sign(sys_ethics._canonical(code)).hex()}
    (repo / sys_ethics.MANIFEST).write_text(json.dumps(m))
    home.mkdir()
    return repo, lib, home, tmp_path


def test_t1_a_draft_is_approved_for_its_person_never_into_the_general_library(world):
    repo, lib, home, tmp = world
    _draft(home)
    public = tmp / "public"
    before = (repo / sys_ethics.MANIFEST).read_text()
    out = T.approve(_write, "linux/kcalc/somma", False, home, 1000, tmp / "chk", public)
    f = public / "users" / "1000" / "linux" / "kcalc" / "somma.json"
    assert out["id"] == "per:linux/kcalc/somma" and json.loads(f.read_bytes())["id"] == out["id"]
    assert oct(f.parent.stat().st_mode)[-3:] == "755"
    assert not (repo / T.LIBRARY / "linux" / "kcalc" / "somma.json").exists()           # the owner: «le generali noi 2»
    assert (repo / sys_ethics.MANIFEST).read_text() == before                              # nothing signed by a click
    with pytest.raises(T.Refused, match="sostituisci"):
        T.approve(_write, "linux/kcalc/somma", False, home, 1000, tmp / "chk", public)
    assert T.approve(_write, "linux/kcalc/somma", True, home, 1000, tmp / "chk", public)["replaced"]


@pytest.mark.parametrize("rel", ["linux/kcalc/../x", "linux/kcalc", "linux/KCalc/x", "beos/kcalc/x", "linux/kc alc/x"])
def test_t5_a_bad_name_is_refused_before_any_read(world, rel):
    repo, lib, home, tmp = world
    with pytest.raises(T.Refused, match="not a draft's name"):
        T.approve(_write, rel, False, home, 1000, tmp / "chk", tmp / "public")


def test_t5_a_link_on_the_way_is_not_followed_and_a_foreign_id_is_refused(world):
    repo, lib, home, tmp = world
    real = _draft(home, name="vera")
    (real.parent / "finta.json").symlink_to(real)
    with pytest.raises(T.Refused, match="no link is followed"):
        T.approve(_write, "linux/kcalc/finta", False, home, 1000, tmp / "chk", tmp / "public")
    _draft(home, name="altra", id="per:linux/kate/altra")
    with pytest.raises(T.Refused, match="id is not its folder"):
        T.approve(_write, "linux/kcalc/altra", False, home, 1000, tmp / "chk", tmp / "public")


def test_t3_the_verifier_runs_an_approved_personal_one_and_nothing_else_from_there(world):
    from cryptography.hazmat.primitives.asymmetric import ec
    repo, lib, home, tmp = world
    _draft(home)
    public = tmp / "public"
    T.approve(_write, "linux/kcalc/somma", False, home, 1000, tmp / "chk", public)
    (home / "Documenti").mkdir()
    v = V.Verifier(library=LIB_SRC, signed={}, key=ec.generate_private_key(ec.SECP256R1()), aurora_uid=os.getuid(),
                   home=home, allowed=[home / "Documenti"], log_path=tmp / "log" / "v.log",
                   app_key=ec.generate_private_key(ec.SECP256R1()).public_key(), personal=public / "users" / "1000")
    v.personal_owner = os.getuid()                                                       # root, on the real machine
    out = v.request(os.getuid(), "per:linux/kcalc/somma", {"espressione": "2*3"})
    assert out["status"] == "approve" and json.loads(out["r"])["procedure"] == "per:linux/kcalc/somma"
    assert v.request(os.getuid(), "per:linux/kcalc/altra", {"espressione": "1"})["status"] == "refused"
    os.chmod(public / "users" / "1000" / "linux" / "kcalc", 0o777)                          # someone else may write
    assert v.request(os.getuid(), "per:linux/kcalc/somma", {"espressione": "1"})["status"] == "refused"
    v.personal_owner = 0
    os.chmod(public / "users" / "1000" / "linux" / "kcalc", 0o755)
    assert "root's alone" in v.request(os.getuid(), "per:linux/kcalc/somma", {"espressione": "1"})["why"]


def test_t4_t7_the_trust_list_is_the_verifier_s_own_format(world):
    repo, lib, home, tmp = world
    etc, public = tmp / "etc", tmp / "public"
    etc.mkdir()
    shown = T.trust(_write, lib, "gen:linux/kcalc/calcola", 3, _ethics(), KEY, etc, public, uid=1000)
    assert shown == [{"id": "gen:linux/kcalc/calcola", "per_day": 3}]
    t = json.loads((etc / "trust.json").read_text())
    got = V.Verifier._trusted(t, PUB)                                         # what root's verifier will read
    raw = (lib / T.LIBRARY / "linux" / "kcalc" / "calcola.json").read_bytes()
    assert got["gen:linux/kcalc/calcola"]["sha256"] == hashlib.sha256(raw).hexdigest()
    assert oct((etc / "trust.json").stat().st_mode)[-3:] == "600"
    assert json.loads((public / "trust.json").read_text()) == {"entries": shown}
    assert T.trust(_write, lib, "gen:linux/kcalc/calcola", None, _ethics(), KEY, etc, public) == []
    assert V.Verifier._trusted(json.loads((etc / "trust.json").read_text()), PUB) == {}
    with pytest.raises(T.Refused, match="approve it first"):
        T.trust(_write, lib, "per:linux/kate/nessuna", 1, _ethics(), KEY, etc, public, uid=1000)
    with pytest.raises(T.Refused, match="from 1 to"):
        T.trust(_write, lib, "gen:linux/kcalc/calcola", 0, _ethics(), KEY, etc, public)


def test_the_new_root_file_is_protected_and_in_root_s_copy():
    src = (Path(__file__).resolve().parents[1] / "script" / "sys_root.py").read_text(encoding="utf-8")
    assert '"sys_root_desk_trust.py"' in src and "sys_root_desk_trust.main(args[1:], _write, REPO, LIB)" in src
    assert "sys/core/script/sys_root_desk_trust.py" in sys_ethics.PROTECTED
