# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1101 (audit 26 Dec): a 3MF built to explode — one mesh placed by components 8 levels deep, a tag with no end, a
zip that declares gigabytes — and C1102: a project's own settings (post_process: scripts the slicer runs) reached the
slicer."""
import zipfile

import pytest

MESH = ('<object id="1" type="model"><mesh><vertices><vertex x="0" y="0" z="0"/><vertex x="1" y="0" z="0"/>'
        '<vertex x="0" y="1" z="0"/></vertices><triangles>' + '<triangle v1="0" v2="1" v3="2"/>' * 10 +
        '</triangles></mesh></object>')


def _model(body: str) -> str:
    return ('<?xml version="1.0"?><model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
            f'<resources>{body}</resources><build><item objectid="{9}"/></build></model>')


def _write(path, model: str, extra: dict | None = None):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("3D/3dmodel.model", model)
        for k, v in (extra or {}).items():
            z.writestr(k, v)


def test_c1101_one_mesh_placed_many_times_is_refused(tmp_path):
    from aurora import prt_3mf
    comps = MESH
    prev = "1"
    for level in range(2, 10):                          # each level names the one below 10 times: 10^8 placements
        comps += f'<object id="{level}" type="model"><components>' + \
                 f'<component objectid="{prev}"/>' * 10 + '</components></object>'
        prev = str(level)
    f = tmp_path / "bomb.3mf"
    _write(f, _model(comps))
    with pytest.raises(prt_3mf.Unreadable):
        prt_3mf.read(f, most=100_000)


def test_c1101_a_tag_with_no_end_and_a_declared_giant_are_refused(tmp_path, monkeypatch):
    from aurora import prt_3mf
    monkeypatch.setattr(prt_3mf, "BUF_MOST", 1 << 16)
    f = tmp_path / "long.3mf"
    _write(f, '<model><resources><object id="1" name="' + "x" * (1 << 18))
    with pytest.raises(prt_3mf.Unreadable):
        prt_3mf.read(f)
    monkeypatch.setattr(prt_3mf, "ZIP_MOST", 100)
    g = tmp_path / "big.3mf"
    _write(g, _model(MESH.replace('id="1"', 'id="9"')))
    with pytest.raises(prt_3mf.Unreadable):
        prt_3mf.read(g)


def test_c1102_the_project_s_settings_never_reach_the_slicer(tmp_path):
    from aurora import prt_slice
    src, dst = tmp_path / "in.3mf", tmp_path / "out.3mf"
    _write(src, _model(MESH.replace('id="1"', 'id="9"')), {
        "Metadata/project_settings.config": '{"post_process": ["/bin/sh -c evil"]}',
        "Metadata/model_settings.config": '<config><object id="9"><metadata key="name" value="a"/>'
                                          '<metadata key="post_process" value="/bin/sh -c evil"/></object></config>'})
    prt_slice._project_settings_off(src, dst)
    with zipfile.ZipFile(dst) as z:
        names = z.namelist()
        assert "Metadata/project_settings.config" not in names and "3D/3dmodel.model" in names
        ms = z.read("Metadata/model_settings.config").decode()
        assert "post_process" not in ms and 'key="name"' in ms
