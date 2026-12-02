# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C818 (audit 1 Dec): a user's frames and darks folders are their own — the API reads them outside any cage."""
from pathlib import Path

import pytest

from aurora import ast_frames as F, ast_inventory as A, sys_log, sys_users_layout as L


class Cfg:
    def __init__(self, root: Path, user, values=None):
        self.root, self.user, self.base, self.values = root, user, None, values or {}

    def __getitem__(self, k):
        return self.values.get(k, "")


@pytest.fixture
def home(tmp_path, monkeypatch):
    usr = tmp_path / "usr"
    for n in ("anna", "bruno"):
        (usr / n / "astro").mkdir(parents=True)
    monkeypatch.setattr(sys_log, "admin_name", lambda c: "anna")
    monkeypatch.setattr(L, "usr_home", lambda c, n: usr / n)
    return tmp_path


def test_a_user_s_own_folder_is_theirs(home):
    root, why = F.place(Cfg(home, "bruno"), str(home / "usr/bruno/astro"))
    assert root == home / "usr/bruno/astro" and why == ""


def test_a_relative_folder_inside_their_own_is_theirs_too(home):
    root, _ = F.place(Cfg(home, "bruno"), "usr/bruno/astro")
    assert root == home / "usr/bruno/astro"


@pytest.mark.parametrize("where", ["usr/anna/astro", "/etc", "sys/status", "usr/bruno/../anna/astro"])
def test_another_s_folder_or_aurora_s_own_is_refused(home, where):
    root, why = F.place(Cfg(home, "bruno"), where)
    assert root is None and "usr/bruno" in why


def test_a_link_out_of_their_folder_is_refused(home):
    (home / "usr/bruno/astro/out").symlink_to(home / "usr/anna/astro")
    assert F.place(Cfg(home, "bruno"), str(home / "usr/bruno/astro/out"))[0] is None


def test_the_nas_share_is_the_admin_s_only(home, monkeypatch):
    from aurora import sys_backup as B
    monkeypatch.setattr(B, "nas_reachable", lambda url, timeout=1.5: True)
    monkeypatch.setattr(B, "mounted", lambda m: True)
    assert F.place(Cfg(home, "bruno"), "smb://nas/astro/bruno")[0] is None
    assert F.place(Cfg(home, "anna"), "smb://nas/astro/frames")[0] == F.MOUNT / "frames"


def test_the_admin_and_one_user_installs_are_unchanged(home, monkeypatch):
    assert F.place(Cfg(home, "anna"), "/etc")[0] == Path("/etc")
    assert F.place(Cfg(home, None), "/etc")[0] == Path("/etc")
    monkeypatch.setattr(sys_log, "admin_name", lambda c: None)
    assert F.place(Cfg(home, "bruno"), "/etc")[0] == Path("/etc")


def test_a_user_s_darks_elsewhere_are_not_read(home, monkeypatch):
    monkeypatch.setattr(A, "folder", lambda c: home / "usr/bruno/astro")
    out = A.darks_library(Cfg(home, "bruno", {"AURORA_ASTRO_DARKS_DIR": str(home / "usr/anna/astro")}))
    assert out["darks"] == [] and "usr/bruno" in out["error"]
