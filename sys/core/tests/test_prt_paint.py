# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1036 / C1034: a slicer project (.3mf) read as the slicer places and colours it (prt_3mf) and drawn in the colours
of the spools chosen (prt_paint). Invented projects: parts placed by the build's and the components' transforms, a
part with its own extruder (Metadata/model_settings.config), triangles painted whole and split in two."""
import zipfile

import numpy as np
import pytest
from PIL import Image

NS = ('xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" '
      'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06"')
RELS = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Target="/3D/3dmodel.model" Id="r0" '
        'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
# a 10 mm square in z=0 (two triangles) and a 10 mm cube's corners
SQUARE_V = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)]


def cube_mesh(paint=None):
    vs = [(x, y, z) for x in (0, 10) for y in (0, 10) for z in (0, 10)]
    q = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    ts = [t for a, b, c, d in q for t in ((a, b, c), (a, c, d))]
    paint = paint or {}
    return ("<mesh>\n <vertices>\n" + "".join(f'  <vertex x="{x}" y="{y}" z="{z}"/>\n' for x, y, z in vs)
            + " </vertices>\n <triangles>\n"
            + "".join(f'  <triangle v1="{a}" v2="{b}" v3="{c}"' + (f' paint_color="{paint[k]}"' if k in paint else "")
                      + "/>\n" for k, (a, b, c) in enumerate(ts)) + " </triangles>\n</mesh>")


def project(path, paint=None, part_ext=(1, 2), colours=("#FF0000", "#00FF00", "#0000FF")):
    """Object 2 = two components (the same cube, the second 30 mm along x) in another model file; the build item
    scales it by 2 and moves it to (100, 100, 0). Parts 1 and 3 print with the extruders `part_ext`."""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("_rels/.rels", RELS)
        z.writestr("3D/Objects/object_1.model",
                   f'<model {NS}><resources><object id="1" type="model">{cube_mesh(paint)}</object>'
                   f'<object id="3" type="model">{cube_mesh()}</object></resources><build/></model>')
        z.writestr("3D/3dmodel.model",
                   f'<model {NS}><resources><object id="2" type="model"><components>'
                   '<component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>'
                   '<component p:path="/3D/Objects/object_1.model" objectid="3" transform="1 0 0 0 1 0 0 0 1 30 0 0"/>'
                   '</components></object></resources>'
                   '<build><item objectid="2" transform="2 0 0 0 2 0 0 0 2 100 100 0"/></build></model>')
        z.writestr("Metadata/model_settings.config",
                   '<config><object id="2"><metadata key="extruder" value="1"/>'
                   f'<part id="1"><metadata key="extruder" value="{part_ext[0]}"/></part>'
                   f'<part id="3"><metadata key="extruder" value="{part_ext[1]}"/></part></object></config>')
        z.writestr("Metadata/project_settings.config", '{"filament_colour": %s}' % str(list(colours)).replace("'", '"'))
    return path


@pytest.fixture
def P(cfg):
    from aurora import prt_3mf
    return prt_3mf


def test_parts_are_placed_by_the_build_and_the_components(P, tmp_path):
    p = P.read(project(tmp_path / "a.3mf"))
    tris = p.verts[p.faces]
    assert tris.shape == (24, 3, 3)
    first, second = tris[:12].reshape(-1, 3), tris[12:].reshape(-1, 3)
    assert first.min(0).tolist() == [100, 100, 0] and first.max(0).tolist() == [120, 120, 20]
    assert second.min(0).tolist() == [160, 100, 0] and second.max(0).tolist() == [180, 120, 20]
    assert p.colours == ["#FF0000", "#00FF00", "#0000FF"]


def test_each_part_prints_with_its_own_extruder(P, tmp_path):
    p = P.read(project(tmp_path / "a.3mf", part_ext=(1, 3)))
    assert p.ext[:12].tolist() == [1] * 12 and p.ext[12:].tolist() == [3] * 12


def test_painted_triangles_whole_and_split(P, tmp_path):
    # "8": the whole triangle in filament 2; "0C": filament 3 (state 3 = one more nibble + 3);
    # "481": read from the end — 1 = one side split, then the last child "8" (filament 2), then "4" (filament 1)
    p = P.read(project(tmp_path / "a.3mf", paint={0: "8", 1: "0C", 2: "481"}))
    assert len(p.faces) == 25                                     # triangle 2 became its two halves
    assert p.ext[0] == 2 and p.ext[1] == 3
    halves = p.ext[11:13].tolist()                               # after the part's 11 others, before part 2
    assert sorted(halves) == [1, 2]
    a = p.verts[p.faces[11:13]].astype(float)
    area = 0.5 * np.linalg.norm(np.cross(a[:, 1] - a[:, 0], a[:, 2] - a[:, 0]), axis=1)
    assert np.allclose(area, area.sum() / 2)                      # two halves of the same triangle
    assert P._leaves(np.eye(3), "zz") == [] or len(P._leaves(np.eye(3), "zz")) == 1   # bad hex: one piece


def test_the_drawing_shows_each_filament_in_the_colour_chosen(cfg, tmp_path):
    from aurora import prt_paint, prt_thumb
    verts, faces, ext, cols = prt_thumb.painted(project(tmp_path / "a.3mf", part_ext=(1, 2)))
    r = prt_paint.raster(verts, faces, ext, 128)
    assert r.used == [0, 1] and set(np.unique(r.ext).tolist()) == {0, 1, 2}
    import io
    im = Image.open(io.BytesIO(prt_paint.colourise(r, ["#FF0000", "#0000FF"], 128))).convert("RGB")
    px = np.asarray(im).reshape(-1, 3).astype(int)
    reds = ((px[:, 0] > 120) & (px[:, 1] < 60) & (px[:, 2] < 60)).sum()
    blues = ((px[:, 2] > 120) & (px[:, 0] < 60) & (px[:, 1] < 60)).sum()
    assert reds > 200 and blues > 200 and tuple(px[0]) == prt_paint.BG


def test_an_stl_is_one_filament(cfg, tmp_path):
    from aurora import prt_thumb
    (tmp_path / "c.stl").write_text("solid c\nfacet normal 0 0 1\nouter loop\nvertex 0 0 0\nvertex 1 0 0\n"
                                    "vertex 0 1 0\nendloop\nendfacet\nendsolid c\n")
    verts, faces, ext, cols = prt_thumb.painted(tmp_path / "c.stl")
    assert ext.tolist() == [1] and cols == []


def test_the_preview_is_kept_and_the_oldest_go(cfg, tmp_path, monkeypatch):
    from aurora import prt_library, prt_paint
    root = prt_library.ensure(cfg, "boss")
    project(root / "a.3mf")
    item = {"id": "abc123", "rel": "a.3mf", "name": "a.3mf"}
    monkeypatch.setattr(prt_paint, "PREP", 64)
    monkeypatch.setattr(prt_paint, "KEEP", 2)
    r, cols = prt_paint.prepared(cfg, "boss", item)
    assert r.used == [0, 1] and cols[0] == "#FF0000"
    assert (root / ".thumbs" / "abc123.paint.npz").is_file()
    outs = [prt_paint.preview(cfg, "boss", item, [c], 64) for c in ("#111111", "#222222", "", "#333333")]
    assert outs[0] != outs[1] and outs[2].is_file()
    assert prt_paint.preview(cfg, "boss", item, ["#333333"], 64) == outs[3]
    assert len(list((root / ".thumbs" / "colours").glob("*.png"))) == 2
    assert oct((root / ".thumbs" / "colours").stat().st_mode & 0o7777) == "0o770"


def test_the_gcode_thumbnail_is_the_placed_and_coloured_drawing(cfg, tmp_path):
    from aurora import prt_thumb
    import io
    png = prt_thumb.picture([project(tmp_path / "a.3mf")], prt_thumb.GCODE)
    im = Image.open(io.BytesIO(png)).convert("RGB")
    px = np.asarray(im).reshape(-1, 3).astype(int)
    assert im.size == (144, 144)
    assert ((px[:, 0] > 120) & (px[:, 1] < 60)).sum() > 50 and ((px[:, 1] > 120) & (px[:, 0] < 60)).sum() > 50
