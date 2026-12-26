# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧩 A slicer project (.3mf) read as the slicer places and colours it (C1034, C1036).

    read(path)  -> Painted(verts (m, 3) float32, faces (n, 3) int32, ext (n,) uint8, colours [hex, …])

Every triangle in the build's place (the build items' and the components' transforms, the production extension's
other model files), with the filament (1-based extruder, T0 = 1) that prints it:
  - the object's and the part's extruder from `Metadata/model_settings.config` (a part is matched by the component's
    object id, as the slicer project writes it, else by its order);
  - a triangle painted in colours (`paint_color`, or `slic3rpe:mmu_segmentation`): the painting is a tree of halved
    triangles written as hex nibbles, last character first. A whole triangle of one colour is its own state; a split
    one becomes its pieces, each with its colour (the split geometry: see _leaves).
The files can be large (hundreds of MB of XML for a scanned model): they are read as a stream, in chunks, and the
plain parts (vertices, unpainted triangles) are turned into numbers by numpy, not by an XML parser.
"""
from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

CHUNK = 8 << 20
MOST = 12_000_000                                     # triangles read from one project
PAINT_MOST = 400_000                                  # painted triangles decoded into their pieces; the rest: one state
VERT_MOST = 3 * MOST                                  # C1101: vertices read from one project
BUF_MOST = 64 << 20                                   # C1101: one tag or one block piece never longer than this
PAINT_CODE_MOST = 4096                                # C1101: one triangle's paint code (its tree of pieces)
TAG_OBJ = re.compile(rb'<object\b([^>]*?)(/?)>|</object>|<component\b([^>]*?)/?>|<item\b([^>]*?)/?>')
ATTR = re.compile(rb'([\w:]+)="([^"]*)"')
VERT = re.compile(rb'<vertex\b([^>]*?)/?>')
TRI = re.compile(rb'<triangle\b([^>]*?)/?>')
PAINT = (b"paint_color", b"slic3rpe:mmu_segmentation")


class Unreadable(ValueError):
    """Not a slicer project this module can read."""


ZIP_MOST = 2 << 30                                    # C1101: a project's members, uncompressed, all together
ZIP_MEMBERS = 10_000


def check_zip(z: zipfile.ZipFile) -> None:
    """C1101 (audit 26 Dec): a zip bomb is refused before any member is read (ValueError) — the sizes the archive
    declares (zipfile reads no more than that of a member, and fails when the data says otherwise)."""
    items = z.infolist()
    if len(items) > ZIP_MEMBERS or sum(i.file_size for i in items) > ZIP_MOST:
        raise ValueError("an archive too large once uncompressed")


@dataclass
class Painted:
    verts: np.ndarray
    faces: np.ndarray
    ext: np.ndarray
    colours: list = field(default_factory=list)


def _attrs(raw: bytes) -> dict:
    out = {}
    for k, v in ATTR.findall(raw or b""):
        k = k.decode("ascii", "replace")
        out[k.split(":")[-1] if k.startswith("p:") else k] = v.decode("utf-8", "replace")
    return out


def matrix(text: str | None) -> np.ndarray:
    """A 3MF transform (12 numbers, row vectors) as a 4x3 matrix; the identity when missing or malformed."""
    m = np.eye(4, 3, dtype=np.float64)
    if text:
        try:
            vals = [float(x) for x in text.split()]
        except ValueError:
            vals = []
        if len(vals) == 12:
            m = np.asarray(vals, np.float64).reshape(4, 3)
    return m


PLAIN = {b"v": (b'<vertex x="', b'" y="', b'" z="'), b"t": (b'<triangle v1="', b'" v2="', b'" v3="')}
QUOTES = bytes.maketrans(b'"/>', b"   ")


def _numbers(block: bytes, kind: bytes, dtype) -> np.ndarray | None:
    """`<vertex x= y= z=/>` or `<triangle v1= v2= v3=/>` runs as numbers, quickly (byte replaces, no regex: a
    scanned model is hundreds of MB); None when they are not written in exactly that plain form."""
    n = block.count(b"<")
    if block.count(b'="') != 3 * n or any(block.count(p) != n for p in PLAIN[kind]):
        return None
    for p in PLAIN[kind]:
        block = block.replace(p, b" ")
    try:
        a = np.array(block.translate(QUOTES).split(), dtype=dtype)
    except ValueError:
        return None
    return a.reshape(-1, 3) if len(a) == 3 * n else None


class _Mesh:
    def __init__(self) -> None:
        self.v: list = []
        self.f: list = []
        self.paint: dict[int, str] = {}
        self.nf = 0

    def vertices(self, block: bytes, budget: list | None = None) -> None:
        a = _numbers(block, b"v", np.float32)
        if a is None:
            rows = [_attrs(r) for r in VERT.findall(block)]
            a = np.array([[float(r.get("x", 0)), float(r.get("y", 0)), float(r.get("z", 0))] for r in rows],
                         np.float32).reshape(-1, 3)
        if budget is not None:                         # C1101 (audit 26 Dec): vertices had no ceiling
            budget[1] -= len(a)
            if budget[1] < 0:
                raise ValueError("too many vertices")
        self.v.append(a)

    def triangles(self, block: bytes, budget: list) -> None:
        if budget[0] <= 0:
            return
        a = None if any(p in block for p in PAINT) else _numbers(block, b"t", np.int64)
        if a is None:
            rows = [_attrs(r) for r in TRI.findall(block)]
            a = np.array([[int(r.get("v1", 0)), int(r.get("v2", 0)), int(r.get("v3", 0))] for r in rows],
                         np.int64).reshape(-1, 3)
            for k, r in enumerate(rows):
                code = r.get("paint_color") or r.get("mmu_segmentation")
                if code and len(code) <= PAINT_CODE_MOST:      # C1101: a longer one is a bomb, not a painting
                    self.paint[self.nf + k] = code
        a = a[: budget[0]]
        budget[0] -= len(a)
        self.f.append(a)
        self.nf += len(a)

    def done(self) -> tuple:
        v = np.concatenate(self.v) if self.v else np.zeros((0, 3), np.float32)
        f = np.concatenate(self.f) if self.f else np.zeros((0, 3), np.int64)
        f = f[(f >= 0).all(1) & (f < len(v)).all(1)] if len(f) else f
        return v, f.astype(np.int32), self.paint


def _model(fh, budget: list) -> tuple[dict, list]:
    """One model file read as a stream: {object id: ("mesh", v, f, paint) | ("comps", [...])}, the build items."""
    objs: dict = {}
    build: list = []
    cur, mesh, comps = None, None, None
    mode, buf = b"", b""
    ends = {b"v": b"</vertices>", b"t": b"</triangles>"}
    while True:
        chunk = fh.read(CHUNK)
        buf += chunk
        if len(buf) > BUF_MOST:                          # C1101: a tag with no end grew the buffer without limit
            raise ValueError("a tag too long")
        while True:
            if mode:                                         # inside a vertices or triangles block
                end = buf.find(ends[mode])
                cut = end if end >= 0 else buf.rfind(b">") + 1
                if cut > 0:
                    (mesh.vertices(buf[:cut], budget) if mode == b"v" else mesh.triangles(buf[:cut], budget))
                if end < 0:
                    buf = buf[cut:]
                    break
                buf, mode = buf[end + len(ends[mode]):], b""
                continue
            iv, it = buf.find(b"<vertices>"), buf.find(b"<triangles>")
            nxt = min([i for i in (iv, it) if i >= 0], default=-1)
            head = buf[:nxt] if nxt >= 0 else buf[: max(buf.rfind(b"<"), 0)] if chunk else buf
            for m in TAG_OBJ.finditer(head):
                if m.group(1) is not None:                   # <object …>
                    cur, mesh, comps = _attrs(m.group(1)).get("id"), _Mesh(), []
                    if m.group(2):
                        cur = None
                elif m.group(3) is not None and cur is not None:
                    a = _attrs(m.group(3))
                    comps.append((a.get("objectid"), a.get("transform"), (a.get("path") or "").lstrip("/")))
                elif m.group(4) is not None:
                    a = _attrs(m.group(4))
                    build.append((a.get("objectid"), a.get("transform"), (a.get("path") or "").lstrip("/")))
                elif cur is not None:                        # </object>
                    objs[cur] = ("comps", comps) if comps and not mesh.v else ("mesh", *mesh.done())
                    cur = None
            if nxt < 0:
                buf = buf[len(head):]
                break
            if mesh is None:
                mesh = _Mesh()
            mode = b"v" if nxt == iv else b"t"
            buf = buf[nxt + (10 if mode == b"v" else 11):]
        if not chunk:
            return objs, build


def _settings(z: zipfile.ZipFile, names: dict) -> dict:
    """{object id: (its extruder, {part id: extruder}, [part extruders in order])} from model_settings.config."""
    out: dict = {}
    n = names.get("Metadata/model_settings.config")
    if not n or z.getinfo(n).file_size > 16 * 2**20:
        return out
    try:
        root = ET.fromstring(z.read(n))
    except ET.ParseError:
        return out

    def ext(e) -> int | None:
        for md in e.findall("metadata"):
            if md.get("key") == "extruder":
                try:
                    return int(md.get("value"))
                except (TypeError, ValueError):
                    return None
        return None

    for o in root.findall("object"):
        parts = [(p.get("id"), ext(p)) for p in o.findall("part")]
        out[o.get("id")] = (ext(o) or 1, {pid: e for pid, e in parts if e}, [e for _, e in parts])
    return out


def colours(z: zipfile.ZipFile, names: dict) -> list[str]:
    n = names.get("Metadata/project_settings.config")
    try:
        if n and z.getinfo(n).file_size <= 4 * 2**20:
            got = json.loads(z.read(n)).get("filament_colour") or []
            return [str(c)[:9] for c in got if isinstance(c, str)][:16]
    except (ValueError, KeyError):
        pass
    return []


def _leaves(tri: np.ndarray, code: str) -> list[tuple[np.ndarray, int]]:
    """A painted triangle's pieces and their states. The stream is the hex string read from its LAST character;
    each nibble's low 2 bits = sides split (0: a leaf), its high 2 bits = the leaf's state (3: one more nibble + 3,
    and 15 there: one more + 18) or the special side of a split; the children follow, last child first."""
    try:
        nib = [int(c, 16) for c in reversed(code)]
    except ValueError:
        return [(tri, 0)]
    pos = [0]
    out: list = []

    def take() -> int:
        if pos[0] >= len(nib):
            raise IndexError
        pos[0] += 1
        return nib[pos[0] - 1]

    def node(v: tuple, depth: int) -> None:
        c = take()
        sides = c & 3
        if not sides or depth > 12:
            st = c >> 2
            if st == 3:
                x = take()
                st = x + 3 if x != 15 else take() + 18
            out.append((np.array(v), st))
            return
        s = c >> 2
        v0, v1, v2 = v[s % 3], v[(s + 1) % 3], v[(s + 2) % 3]
        if sides == 1:                                     # the side opposite the special vertex halved
            m = (v1 + v2) / 2
            kids = [(v0, v1, m), (m, v2, v0)]
        elif sides == 2:                                   # the two sides of the special vertex halved
            a, b = (v0 + v1) / 2, (v2 + v0) / 2
            kids = [(v0, a, b), (a, v1, v2), (v2, b, a)]
        else:
            a, b, d = (v0 + v1) / 2, (v1 + v2) / 2, (v2 + v0) / 2
            kids = [(v0, a, d), (a, v1, b), (b, v2, d), (a, b, d)]
        for k in reversed(kids):
            node(k, depth + 1)

    try:
        node(tuple(tri), 0)
    except (IndexError, RecursionError):
        return [(tri, 0)] if not out else out
    return out


def read(path: Path, most: int = MOST) -> Painted:
    """The project's triangles in place, each with its filament (1-based); Unreadable when there are none."""
    path = Path(path)
    try:
        with zipfile.ZipFile(path) as z:
            check_zip(z)                                # C1101
            names = {n.lstrip("/"): n for n in z.namelist()}
            root = "3D/3dmodel.model"
            try:
                for r in ET.fromstring(z.read(names["_rels/.rels"])):
                    if r.get("Type", "").endswith("/3dmodel"):
                        root = r.get("Target", root).lstrip("/")
            except (KeyError, ET.ParseError):
                pass
            files: dict = {}
            budget = [most, VERT_MOST]

            def load(name: str) -> tuple[dict, list]:
                if name not in files:
                    with z.open(names[name]) as fh:
                        files[name] = _model(fh, budget)
                return files[name]

            sets = _settings(z, names)
            cols = colours(z, names)
            V, F, E = [], [], []
            count = [0]
            painted = [0]
            emitted = [0]

            def emit(v, f, paint, m, ext):
                emitted[0] += len(f)                    # C1101 (audit 26 Dec): one mesh named by many components,
                if emitted[0] > most:                   # 8 levels deep, multiplied the triangles past every budget
                    raise ValueError("too many triangles placed")
                v = (v.astype(np.float64) @ m[:3] + m[3]).astype(np.float32)
                e = np.full(len(f), ext, np.uint8)
                extra_v, extra_f, extra_e = [], [], []
                if paint:
                    keep = np.ones(len(f), bool)
                    for k, code in paint.items():
                        if k >= len(f):
                            continue
                        leaves = _leaves(v[f[k]].astype(np.float64), code) if painted[0] < PAINT_MOST else []
                        painted[0] += 1
                        if len(leaves) == 1 or not leaves:
                            st = leaves[0][1] if leaves else _first_state(code)
                            e[k] = st or ext
                            continue
                        keep[k] = False
                        for tri, st in leaves:
                            extra_f.append(np.arange(3) + len(v) + 3 * len(extra_v))
                            extra_v.append(tri.astype(np.float32))
                            extra_e.append(st or ext)
                    f, e = f[keep], e[keep]
                    if extra_v:
                        v = np.concatenate([v, np.concatenate(extra_v)])
                        f = np.concatenate([f, np.asarray(extra_f, np.int32)])
                        e = np.concatenate([e, np.asarray(extra_e, np.uint8)])
                F.append(f + count[0])
                V.append(v)
                E.append(e)
                count[0] += len(v)

            def walk(name, oid, m, ext, part_ext, depth=0):
                if depth > 8 or name not in names:
                    return
                kind, *val = load(name)[0].get(oid, (None,))
                if kind == "mesh":
                    emit(*val, m, ext)
                elif kind == "comps":
                    for i, (cid, tr, cpath) in enumerate(val[0]):
                        e = part_ext[0].get(cid) or (part_ext[1][i] if i < len(part_ext[1]) and part_ext[1][i] else ext)
                        walk(cpath or name, cid, _compose(matrix(tr), m), e, ({}, []), depth + 1)

            for oid, tr, bpath in load(root)[1]:
                ext, by_id, order = sets.get(oid, (1, {}, []))
                walk(bpath or root, oid, matrix(tr), ext, (by_id, order))
    except (OSError, KeyError, zipfile.BadZipFile, ET.ParseError, ValueError) as e:
        raise Unreadable(f"{path.name}: {type(e).__name__}") from None
    if not F or not sum(len(f) for f in F):
        raise Unreadable(f"{path.name}: no triangles")
    return Painted(np.concatenate(V), np.concatenate(F).astype(np.int32), np.concatenate(E), cols)


def _first_state(code: str) -> int:
    try:
        c = int(code[-1], 16)
    except (ValueError, IndexError):
        return 0
    return c >> 2 if c & 3 == 0 and c >> 2 != 3 else 0


def _compose(inner: np.ndarray, outer: np.ndarray) -> np.ndarray:
    """inner then outer (3MF row-vector transforms, 4x3)."""
    a = np.hstack([inner, [[0], [0], [0], [1]]])
    b = np.hstack([outer, [[0], [0], [0], [1]]])
    return (a @ b)[:, :3]
