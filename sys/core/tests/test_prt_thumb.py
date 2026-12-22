# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1028: Aurora draws a model's picture (the slicer's command line, with no window, does not) and puts it in the
G-code's header in the slicers' thumbnail block — read back here as the printer would: the length said, lines of 78,
a PNG of 144×144. STL (binary and text), OBJ, 3MF with components in another model file (the production extension),
the models page's tile drawn once and kept in a hidden folder, a model that cannot be read never failing a slice."""
import base64
import io
import re
import struct
import zipfile

import pytest
from PIL import Image

CUBE = [((0, 0, 0), (1, 0, 0), (1, 1, 0)), ((0, 0, 0), (1, 1, 0), (0, 1, 0)), ((0, 0, 1), (1, 1, 1), (1, 0, 1)),
        ((0, 0, 1), (0, 1, 1), (1, 1, 1)), ((0, 0, 0), (1, 0, 1), (1, 0, 0)), ((0, 0, 0), (0, 0, 1), (1, 0, 1)),
        ((0, 1, 0), (1, 1, 0), (1, 1, 1)), ((0, 1, 0), (1, 1, 1), (0, 1, 1)), ((0, 0, 0), (0, 1, 0), (0, 1, 1)),
        ((0, 0, 0), (0, 1, 1), (0, 0, 1)), ((1, 0, 0), (1, 1, 1), (1, 1, 0)), ((1, 0, 0), (1, 0, 1), (1, 1, 1))]


@pytest.fixture
def T(cfg):
    from aurora import prt_thumb
    return prt_thumb


def binary_stl(path):
    path.write_bytes(b"\0" * 80 + struct.pack("<I", len(CUBE)) + b"".join(
        struct.pack("<12fH", 0, 0, 0, *[c * 20 for v in t for c in v], 0) for t in CUBE))
    return path


def text_stl(path):
    path.write_text("solid c\n" + "".join("facet normal 0 0 0\nouter loop\n" + "".join(
        f"vertex {x} {y} {z}\n" for x, y, z in t) + "endloop\nendfacet\n" for t in CUBE) + "endsolid c\n")
    return path


def three_mf(path):
    verts = sorted({v for t in CUBE for v in t})
    idx = {v: k for k, v in enumerate(verts)}
    mesh = ("<mesh><vertices>" + "".join(f'<vertex x="{x*10}" y="{y*10}" z="{z*10}"/>' for x, y, z in verts)
            + "</vertices><triangles>" + "".join(f'<triangle v1="{idx[a]}" v2="{idx[b]}" v3="{idx[c]}"/>'
                                                 for a, b, c in CUBE) + "</triangles></mesh>")
    ns = 'xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02" ' \
         'xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06"'
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="r0" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>')
        z.writestr("3D/Objects/object_1.model", f'<model {ns}><resources><object id="1" type="model">{mesh}</object>'
                   '</resources><build/></model>')
        z.writestr("3D/3dmodel.model", f'<model {ns}><resources><object id="2" type="model"><components>'
                   '<component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>'
                   '<component p:path="/3D/Objects/object_1.model" objectid="1" transform="1 0 0 0 1 0 0 0 1 30 0 0"/>'
                   '</components></object></resources><build><item objectid="2" transform="1 0 0 0 1 0 0 0 1 100 100 0"/>'
                   '</build></model>')
    return path


def obj(path):
    verts = sorted({v for t in CUBE for v in t})
    idx = {v: k + 1 for k, v in enumerate(verts)}
    path.write_text("".join(f"v {x} {y} {z}\n" for x, y, z in verts)
                    + "".join(f"f {idx[a]}/1 {idx[b]}/1 {idx[c]}/1\n" for a, b, c in CUBE))
    return path


def test_every_format_is_read(T, tmp_path):
    assert T.triangles(binary_stl(tmp_path / "a.stl")).shape == (12, 3, 3)
    assert T.triangles(text_stl(tmp_path / "b.stl")).shape == (12, 3, 3)
    assert T.triangles(obj(tmp_path / "c.obj")).shape == (12, 3, 3)
    m = T.triangles(three_mf(tmp_path / "d.3mf"))
    assert m.shape == (24, 3, 3)                                          # two components of the other file
    assert m[..., 0].min() == 100 and m[..., 0].max() == 140              # the components' and the build's moves
    (tmp_path / "e.stl").write_bytes(b"not a model")
    with pytest.raises(T.Unreadable):
        T.triangles(tmp_path / "e.stl")


def test_the_picture_goes_in_the_gcode_header_once(T, tmp_path):
    g = tmp_path / "plate_1.gcode"
    g.write_text("; HEADER_BLOCK_START\n; total layer number: 5\n; HEADER_BLOCK_END\n\n; body\nG1 X1\n")
    assert T.for_slice([g], [binary_stl(tmp_path / "a.stl")]) == 1
    assert T.for_slice([g], [binary_stl(tmp_path / "a.stl")]) == 0          # already there: not twice
    s = g.read_text()
    head, _, rest = s.partition("; HEADER_BLOCK_END\n")
    assert rest.startswith("\n; THUMBNAIL_BLOCK_START\n; thumbnail begin 144x144 ")
    m = re.search(r"; thumbnail begin 144x144 (\d+)\n(.*?); thumbnail end\n; THUMBNAIL_BLOCK_END\n", s, re.S)
    lines = m.group(2).splitlines()
    assert all(len(x) <= 80 and x.startswith("; ") for x in lines) and max(len(x) for x in lines) == 80
    b64 = "".join(x[2:] for x in lines)
    assert len(b64) == int(m.group(1))
    im = Image.open(io.BytesIO(base64.b64decode(b64)))
    assert im.format == "PNG" and im.size == (144, 144)
    assert im.getpixel((0, 0)) == __import__("aurora.prt_paint", fromlist=["BG"]).BG and len(im.getcolors(10000) or []) > 20    # the grey ground and a shaded model
    assert s.endswith("; body\nG1 X1\n")


def test_a_model_that_cannot_be_read_never_fails_the_slice(T, tmp_path):
    g = tmp_path / "plate_1.gcode"
    g.write_text("; HEADER_BLOCK_START\n; HEADER_BLOCK_END\nG1\n")
    bad = tmp_path / "x.3mf"
    bad.write_bytes(b"PK\x03\x04 broken")
    assert T.for_slice([g], [bad]) == 0 and g.read_text() == "; HEADER_BLOCK_START\n; HEADER_BLOCK_END\nG1\n"


def test_the_tile_is_drawn_once_beside_the_models(T, cfg, tmp_path, monkeypatch):
    from aurora import prt_library
    monkeypatch.setattr(prt_library, "folder", lambda cfg, user: tmp_path / "3d_models")
    d = tmp_path / "3d_models" / "cube"
    d.mkdir(parents=True)
    three_mf(d / "cube.3mf")
    (d / "part.step").write_text("ISO-10303-21;")
    items = {i["name"]: i for i in prt_library.items(cfg, "boss")}
    assert set(items) == {"cube.3mf", "part.step"}                        # STEP listed too
    p = T.tile(cfg, "boss", items["cube.3mf"])
    assert p.parent.name == ".thumbs" and Image.open(p).size == (512, 512)
    assert oct(p.stat().st_mode & 0o777) == "0o664"
    first = p.stat().st_mtime_ns
    assert T.tile(cfg, "boss", items["cube.3mf"]).stat().st_mtime_ns == first   # drawn once
    assert T.tile(cfg, "boss", items["part.step"]) is None                # no picture: the page shows an icon
    assert (p.parent / f"{items['part.step']['id']}.none").is_file()


def test_the_slicer_wrapper_puts_the_picture_in(cfg, tmp_path):
    import test_printers_slice as S
    from aurora import prt_slice
    S.use_fake(cfg, tmp_path)
    r = prt_slice.slice_models(cfg, [binary_stl(tmp_path / "cube.stl")], "0.4", S.STD, ["Test PLA"], out=tmp_path / "o")
    assert "; thumbnail begin 144x144" in r["plates"][0]["gcode"].read_text()
