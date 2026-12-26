# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1081 (audit 26 Dec): the routes that hand out a project's file by path (a CAD part's STL, the cover, the code
card) followed links planted in the project, so a user could read any file the service reads."""
import json

import pytest


def _proj(cfg, tmp_path):
    base = cfg.path("AURORA_PROJECTS_DIR")
    m = base / "demo" / "cad" / "x"
    m.mkdir(parents=True)
    secret = tmp_path / "secret.db"
    secret.write_text("not for the project")
    return base / "demo", m, secret


def test_c1081_a_part_that_is_a_link_is_not_served(cfg, tmp_path):
    from aurora import prj_view
    root, m, secret = _proj(cfg, tmp_path)
    (m / "parts.json").write_text(json.dumps({"parts": [{"name": "a"}]}))
    (m / "part_0.stl").symlink_to(secret)
    with pytest.raises(FileNotFoundError):
        prj_view.mesh(cfg, "demo", "x", 0)
    (m / "part_0.stl").unlink()
    (m / "part_0.stl").write_text("solid a\nendsolid a\n")
    assert prj_view.mesh(cfg, "demo", "x", 0) == m / "part_0.stl"


def test_c1081_a_linked_folder_or_parts_list_is_not_followed(cfg, tmp_path):
    from aurora import prj_print, prj_safeio
    root, m, secret = _proj(cfg, tmp_path)
    (m / "parts.json").symlink_to(secret)
    assert prj_print._listed(m) == []
    other = tmp_path / "other"
    other.mkdir()
    (other / "part_0.stl").write_text("x")
    (root / "cad" / "y").symlink_to(other, target_is_directory=True)
    assert not prj_safeio.plain(root, root / "cad" / "y" / "part_0.stl")


def test_c1081_the_cover_and_the_code_card_never_follow_a_link(cfg, tmp_path):
    from aurora import prj_cover
    root, m, secret = _proj(cfg, tmp_path)
    (root / "cover.png").symlink_to(secret)
    assert prj_cover._repo_cover(root) is None
    (root / "main.py").symlink_to(secret)
    assert prj_cover.main_file(root) is None
