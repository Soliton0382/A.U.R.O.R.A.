# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1035: «Prepara e stampa» opens with the last choice; a slicer project's colours give one row each."""
import json
import zipfile

from aurora import prt_library_job


def test_a_projects_colours_come_in_its_order(tmp_path):
    p = tmp_path / "toy.3mf"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("Metadata/project_settings.config", json.dumps({"filament_colour": ["#00FF00", "#000000"]}))
    assert prt_library_job.colours(p) == ["#00FF00", "#000000"]


def test_anything_else_has_no_colours(tmp_path):
    (tmp_path / "a.stl").write_text("solid a\nendsolid a\n")
    (tmp_path / "b.3mf").write_bytes(b"not a zip")
    assert prt_library_job.colours(tmp_path / "a.stl") == []
    assert prt_library_job.colours(tmp_path / "b.3mf") == []
