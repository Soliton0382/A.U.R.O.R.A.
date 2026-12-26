# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1137 (security audit 27 Dec): the owner's scripts write inside the installation never through a link — a link
planted at the target, at the old fixed «.tmp» name or as a folder on the way never sends the owner's text elsewhere."""
import os
import sys
from pathlib import Path

import pytest

from aurora import sys_owner_write as W

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))


def test_a_link_at_the_target_is_replaced_never_followed(tmp_path):
    root, victim = tmp_path / "inst", tmp_path / "bashrc"
    (root / "docs").mkdir(parents=True)
    victim.write_text("mine\n")
    os.symlink(victim, root / "docs" / "CALL_MAP.md")
    W.write_text(root / "docs" / "CALL_MAP.md", "$(evil)\n", root=root)
    assert victim.read_text() == "mine\n"
    assert not (root / "docs" / "CALL_MAP.md").is_symlink() and (root / "docs" / "CALL_MAP.md").read_text() == "$(evil)\n"


def test_a_folder_on_the_way_that_is_a_link_refuses(tmp_path):
    root, away = tmp_path / "inst", tmp_path / "away"
    root.mkdir()
    away.mkdir()
    os.symlink(away, root / "docs")
    with pytest.raises(OSError):
        W.write_text(root / "docs" / "x.md", "text", root=root)
    assert not (away / "x.md").exists()
    with pytest.raises(ValueError):
        W.write_text(tmp_path / "elsewhere.md", "text", root=root)


def test_the_mode_is_kept_and_no_temporary_is_left(tmp_path):
    (tmp_path / "f.json").write_text("{}")
    os.chmod(tmp_path / "f.json", 0o640)
    W.write_text(tmp_path / "f.json", '{"a": 1}', root=tmp_path)
    assert oct(os.stat(tmp_path / "f.json").st_mode)[-3:] == "640" and sorted(os.listdir(tmp_path)) == ["f.json"]


def test_i18n_align_s_old_fixed_temporary_link_writes_nothing_through(tmp_path):
    import i18n_align
    victim = tmp_path / "bashrc"
    victim.write_text("mine\n")
    os.symlink(victim, tmp_path / "xx_XX.tmp")                      # the name the old write() used
    i18n_align.write(tmp_path / "xx_XX.json", {"k": "$(evil)"})
    assert victim.read_text() == "mine\n" and "evil" in (tmp_path / "xx_XX.json").read_text()
