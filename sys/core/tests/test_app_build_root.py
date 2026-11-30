# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C822: the app's build had its work folder in sys/app/out/work, writable by Aurora's group (a classes.dex swapped
between two steps would have been signed with the real key), passed the key's password on the command line, and ran
from the writable tree. C823: root's copy held no signed manifest, so the desktop verifier refused every procedure.
Invented keys and folders; no real build (the tools are not needed)."""
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

REPO = Path(__file__).resolve().parents[3]


def _load():
    spec = importlib.util.spec_from_file_location("app_build_c822", REPO / "sys" / "app" / "build.py")
    b = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(b)
    return b


def test_the_work_folder_is_the_builder_s_own_and_outside_the_repository(monkeypatch, tmp_path):
    b = _load()
    monkeypatch.setattr(b, "missing", lambda: [])
    monkeypatch.setattr(b, "trusted", lambda: [])
    seen = {}

    def fake(work):
        st = os.stat(work)
        seen.update(mode=stat.S_IMODE(st.st_mode), owner=st.st_uid, path=work)
        return tmp_path / "x.apk"
    monkeypatch.setattr(b, "_build_in", fake)
    b.build()
    assert seen["mode"] == 0o700 and seen["owner"] == os.getuid()
    assert REPO not in seen["path"].parents and not seen["path"].exists()      # removed after


def test_the_password_never_on_a_command_line():
    src = (REPO / "sys" / "app" / "build.py").read_text(encoding="utf-8")
    assert '"pass:' not in src and "f\"pass:" not in src and "-storepass\", secret" not in src
    assert "file:{KEYS / 'password'}" in src and '"-storepass:file", pw' in src


def test_signed_inside_the_private_folder_then_copied_out(monkeypatch, tmp_path):
    b = _load()
    runs = []
    def fake_run(*a, **k):
        args = [str(x) for x in a]
        runs.append(args)
        if "--java" in args:                             # aapt2 link writes R.java's package folder
            (Path(args[args.index("--java") + 1]) / b.PACKAGE.replace(".", "/")).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(b, "run", fake_run)
    monkeypatch.setattr(b, "brain", lambda res: None)
    monkeypatch.setattr(b, "key", lambda: (tmp_path / "k.jks", "unused"))
    monkeypatch.setattr(b, "OUT", tmp_path / "out")
    monkeypatch.setattr(b, "copy", lambda apk, dest, alone=False: dest / apk.name)
    work = tmp_path / "work"
    work.mkdir()
    (work / "classes.dex").write_bytes(b"dex")
    (work / "base.apk").write_bytes(b"PK\x05\x06" + b"\0" * 18)          # an empty zip
    out = b._build_in(work)
    sign = next(r for r in runs if r[0].endswith("apksigner") and r[1] == "sign")
    assert sign[sign.index("--out") + 1].startswith(str(work))
    assert out == tmp_path / "out" / f"aurora-app-{b.VERSION}.apk"


def test_from_the_writable_tree_it_refuses_once_root_s_launcher_exists(monkeypatch, tmp_path):
    b = _load()
    shim = tmp_path / "aurora-root"
    monkeypatch.setattr(b, "SHIM", shim)
    assert b.from_root_copy() == ""                       # no launcher: a machine without aurora-root
    shim.write_text("x")
    assert "sudo aurora-root app build" in b.from_root_copy()
    monkeypatch.setattr(b, "LIB", b.ROOT.parents[1])      # as if this file were root's copy
    assert b.from_root_copy() == ""


def test_home_points_tools_keys_and_output_at_the_owner_s_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["build.py", "--home", str(tmp_path), "--dist"])
    b = _load()
    assert b.TOOLS == tmp_path / "tools" and b.KEYS == tmp_path / "keys" and b.OUT == tmp_path / "out"
    assert b.APP == b.ROOT / "android"                   # the sources stay root's copy


def test_root_s_copy_takes_the_app_the_icon_s_source_and_the_signed_manifest():
    src = (REPO / "sys" / "core" / "script" / "sys_root.py").read_text(encoding="utf-8")
    i = src.index("def sync_lib(")
    body = src[i:src.index("\nROOT_UNITS", i)]
    for needle in ('rel == "sys/app/build.py"', 'rel.startswith("sys/app/android/")', "brain_gray.js",
                   "dst = new / sys_ethics.MANIFEST", "sys_ethics._verify("):
        assert needle in body, needle
    assert '"/usr/sbin/runuser", "-u", owner' in src and '"--home", str(REPO / "sys" / "app")' in src


def test_c823_the_verifier_reads_the_signed_list_in_root_s_copy(tmp_path, monkeypatch):
    sys.path.insert(0, str(REPO / "sys" / "core"))
    from aurora import sys_ethics
    from desk import verifier_service as S
    owner = Ed25519PrivateKey.generate()
    code = {"sys/core/desk/library/linux/kcalc/calcola.json": "ab" * 32}
    mf = tmp_path / sys_ethics.MANIFEST
    assert S.signed_code(tmp_path) == {}                 # no manifest in the copy: everything refused (the bug)
    mf.parent.mkdir(parents=True)
    mf.write_text(json.dumps({"code": code, "code_signature": owner.sign(sys_ethics._canonical(code)).hex()}))
    monkeypatch.setattr(sys_ethics, "owner_public_key", lambda: (owner.public_key().public_bytes_raw().hex(), ""))
    assert S.signed_code(tmp_path) == code
    other = Ed25519PrivateKey.generate()
    mf.write_text(json.dumps({"code": code, "code_signature": other.sign(sys_ethics._canonical(code)).hex()}))
    assert S.signed_code(tmp_path) == {}                 # not the owner's signature: nothing trusted
