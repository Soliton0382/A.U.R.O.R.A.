# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1079 (audit 26 Dec): a project folder replaced by a link was accepted, and the cage then bound the link's target
writable (bwrap resolves bind sources). A project is a real folder of the projects' folder."""
import pytest


def test_c1079_a_project_that_is_a_link_is_refused(cfg, tmp_path):
    from aurora import prj_run
    base = cfg.path("AURORA_PROJECTS_DIR")
    base.mkdir(parents=True, exist_ok=True)
    target = tmp_path / "elsewhere"
    target.mkdir()
    (base / "swapped").symlink_to(target, target_is_directory=True)
    with pytest.raises(ValueError, match="link"):
        prj_run.project_dir(cfg, "swapped")
    (base / "real").mkdir()
    assert prj_run.project_dir(cfg, "real") == base / "real"
