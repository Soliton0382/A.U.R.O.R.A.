# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📐 «Progetta da foto» (ROADMAP N189 F1; owner, 20 and 24 Dec): photos with a caliper and the measures written by
the user in, a parametric OpenSCAD model out, with its preview and STL; every version kept.

    create(cfg, user, name, measures)      a new design (its id); photos added with add_photo (JPEG/PNG, EXIF dropped)
    generate(cfg, user, did, llm, request) a new version by the designer (prt_design_scad.design): the first from the
                                           measures and photos, the next ones from the user's correction
    set_params(cfg, user, did, v, values)  a new version with some dimensions changed by hand (no model involved)
    to_library(cfg, user, did, v)          that version's STL into the user's models folder (prt_library), licence
                                           «own design»: from there the usual «Preparo e stampo?» and Approvals card
    review_version(cfg, user, did, v, llm) the reviewer again on a version (F2, prt_design_review: advisory; every
                                           designed version gets one by itself)
    slice_version(cfg, user, did, v, …)    a fit-test slice of a version as a new version (F3, prt_design_fit)
    weigh_version(cfg, user, did, v)       the slicer's grams and time recorded on a version (F3)
    lighten(cfg, user, did, v, llm, pct)   a lighter version by the designer, the fits kept (F3), weighed when done

Each design is a folder in the user's models folder, hidden from its list: `3d_models/.designs/<id>/` (design.json,
photos/, v1/, v2/ … each with model.scad, model.stl, preview.png). Like the models, never backed up, shared or
published (prt_library's marker covers the whole folder). One designer at a time on the machine (the local model).
Not yet (F4): the measure on the two cases done by hand.
"""
from __future__ import annotations

import io
import json
import os
import re
import secrets
import shutil
import threading
import time
from pathlib import Path

from . import prt_design_fit as fit, prt_design_review, prt_design_scad as scad, prt_dirs, prt_library, sys_config

DESIGNS = ".designs"
DID = re.compile(r"[0-9a-f]{12}")
MOST_PHOTOS = 8
PHOTO_BYTES = 20 * 2**20                # one photo as uploaded
PHOTO_PIXELS = 60_000_000               # refused above (a decompression bomb); a 50 MP phone photo passes
PHOTO_SIDE = 2048                       # kept at most this many px on its long side (what the model sees)
MOST_DESIGNS = 200
MOST_VERSIONS = 60
STALE = 30 * 60                         # a «working» older than this: the service stopped in the middle
Invalid = prt_library.Invalid
_one = threading.Lock()                 # one designer at a time (the local model)
_rec = threading.Lock()                 # one writer of a design.json at a time (a version's review, weight…)


def _root(cfg: sys_config.Config, user: str | None) -> Path:
    return prt_dirs.shared(prt_library.ensure(cfg, user) / DESIGNS)


def _dir(cfg: sys_config.Config, user: str | None, did: str) -> Path:
    if not DID.fullmatch(did or ""):
        raise KeyError(did)
    d = _root(cfg, user) / did
    if d.is_symlink() or not (d / "design.json").is_file():
        raise KeyError(did)
    return d


def _save(d: Path, rec: dict) -> dict:
    tmp = d / ".design.json.tmp"
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(tmp, 0o664)
    os.replace(tmp, d / "design.json")
    return rec


def get(cfg: sys_config.Config, user: str | None, did: str) -> dict:
    rec = json.loads((_dir(cfg, user, did) / "design.json").read_text(encoding="utf-8"))
    if rec.get("state") == "working" and time.time() - rec.get("since", 0) > STALE:
        rec |= {"state": "failed", "error": "interrupted (the service stopped while designing)"}
    return rec


def items(cfg: sys_config.Config, user: str | None) -> list[dict]:
    """The user's designs, newest first: id, name, state, versions, the last version's number."""
    root = prt_library.folder(cfg, user) / DESIGNS
    out = []
    if root.is_dir():
        for d in root.iterdir():
            if DID.fullmatch(d.name) and not d.is_symlink() and (d / "design.json").is_file():
                try:
                    r = get(cfg, user, d.name)
                except (OSError, ValueError, KeyError):
                    continue
                out.append({k: r.get(k) for k in ("id", "name", "state", "created", "updated")}
                           | {"versions": len(r.get("versions", [])),
                              "last": (r["versions"][-1]["n"] if r.get("versions") else None)})
    return sorted(out, key=lambda x: -(x.get("updated") or 0))


def create(cfg: sys_config.Config, user: str | None, name: str, measures: str) -> dict:
    name = re.sub(r"[\x00-\x1f\x7f]", " ", str(name or "")).strip()[:80]
    if not name:
        raise Invalid("name: a few words for the part")
    if len(items(cfg, user)) >= MOST_DESIGNS:
        raise Invalid(f"at most {MOST_DESIGNS} designs")
    did = secrets.token_hex(6)
    d = prt_dirs.shared(_root(cfg, user) / did)
    prt_dirs.shared(d / "photos")
    now = int(time.time())
    return _save(d, {"id": did, "name": name, "measures": str(measures or "")[:6000], "photos": [], "versions": [],
                     "state": "new", "created": now, "updated": now})


def set_measures(cfg: sys_config.Config, user: str | None, did: str, measures: str) -> dict:
    d = _dir(cfg, user, did)
    with _rec:                                                # C1156: read and written under the lock
        rec = json.loads((d / "design.json").read_text(encoding="utf-8"))
        rec |= {"measures": str(measures or "")[:6000], "updated": int(time.time())}
        return _save(d, rec)


def add_photo(cfg: sys_config.Config, user: str | None, did: str, data: bytes) -> dict:
    """A photo kept as JPEG at most PHOTO_SIDE px, turned upright, without its EXIF (no GPS, no camera serial)."""
    from PIL import Image, ImageOps
    d, rec = _dir(cfg, user, did), get(cfg, user, did)
    if len(rec["photos"]) >= MOST_PHOTOS:
        raise Invalid(f"at most {MOST_PHOTOS} photos per design")
    if not data or len(data) > PHOTO_BYTES:
        raise Invalid(f"a photo of at most {PHOTO_BYTES // 2**20} MB")
    try:
        with Image.open(io.BytesIO(data)) as im:
            if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > PHOTO_PIXELS:
                raise Invalid("a JPEG, PNG or WebP photo of at most 60 megapixels")
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((PHOTO_SIDE, PHOTO_SIDE))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)                  # no exif= given: nothing of the original's metadata
    except Invalid:
        raise
    except Exception:                                         # noqa: BLE001 — any undecodable file
        raise Invalid("not a photo Aurora can read (JPEG, PNG or WebP)") from None
    with _rec:                                                # C1156: read again under the lock
        rec = json.loads((d / "design.json").read_text(encoding="utf-8"))
        if len(rec["photos"]) >= MOST_PHOTOS:
            raise Invalid(f"at most {MOST_PHOTOS} photos per design")
        n = max([p["n"] for p in rec["photos"]], default=0) + 1
        f = d / "photos" / f"p{n}.jpg"
        f.write_bytes(buf.getvalue())
        os.chmod(f, 0o664)
        rec["photos"].append({"n": n, "bytes": f.stat().st_size, "at": int(time.time())})
        rec["updated"] = int(time.time())
        return _save(d, rec)


def file(cfg: sys_config.Config, user: str | None, did: str, what: str, n: int) -> Path:
    """A photo (what="photo") or a version's preview/stl/scad; KeyError when there is none."""
    d = _dir(cfg, user, did)
    names = {"photo": f"photos/p{n}.jpg", "preview": f"v{n}/preview.png", "stl": f"v{n}/model.stl",
             "scad": f"v{n}/model.scad"}
    if what not in names:
        raise KeyError(what)
    p = d / names[what]
    if p.is_symlink() or not p.is_file():
        raise KeyError(what)
    return p


def _version(rec: dict, n: int) -> dict:
    for v in rec.get("versions", []):
        if v["n"] == n:
            return v
    raise KeyError(n)


def _start(cfg, user, did) -> tuple[Path, dict, int]:
    """The design claimed for a new version, its number (C1156: checked and marked «working» under the lock, so two
    builds never take the same number and the trash refuses it meanwhile); _finish, _fail or _release end it."""
    d = _dir(cfg, user, did)
    with _rec:
        rec = get(cfg, user, did)
        if rec.get("state") == "working":
            raise Invalid("this design is already being worked on")
        if len(rec["versions"]) >= MOST_VERSIONS:
            raise Invalid(f"at most {MOST_VERSIONS} versions per design: start a new one from the last")
        n = max([v["n"] for v in rec["versions"]], default=0) + 1
        rec |= {"state": "working", "since": int(time.time()), "error": ""}
        _save(d, rec)
    return d, rec, n


def _release(d: Path, n: int) -> None:
    """The claim given back without a version (a build refused at once: the user is told by the error)."""
    shutil.rmtree(d / f"v{n}", ignore_errors=True)
    with _rec:
        rec = json.loads((d / "design.json").read_text(encoding="utf-8"))
        rec |= {"state": "ready" if rec["versions"] else "new", "updated": int(time.time())}
        _save(d, rec)


def _finish(d: Path, n: int, built: dict, base: dict) -> dict:
    """The version recorded in design.json (read again: the user may have added a photo meanwhile)."""
    for f in (d / f"v{n}").iterdir():
        os.chmod(f, 0o664)
    with _rec:
        rec = json.loads((d / "design.json").read_text(encoding="utf-8"))
        rec["versions"].append(base | {"n": n, "at": int(time.time()), "params": scad.params(built["code"]),
                                       **{k: built[k] for k in ("size_mm", "triangles", "warnings", "caged", "checks",
                                                                "verified", "designer", "tries") if k in built},
                                       **({"repaired": built["repaired"]} if built.get("repaired") else {})})
        rec |= {"state": "ready", "error": "", "updated": int(time.time())}
        return _save(d, rec)


def _update(d: Path, n: int, **fields) -> dict:
    """Fields added to version `n` (read again: another writer may have just saved)."""
    with _rec:
        rec = json.loads((d / "design.json").read_text(encoding="utf-8"))
        _version(rec, n).update(fields)
        rec["updated"] = int(time.time())
        return _save(d, rec)


def _fail(d: Path, n: int, err: str) -> dict:
    shutil.rmtree(d / f"v{n}", ignore_errors=True)            # a half version is not kept
    with _rec:
        rec = json.loads((d / "design.json").read_text(encoding="utf-8"))
        rec |= {"state": "failed", "error": err[:800], "updated": int(time.time())}
        return _save(d, rec)


def _asked(rec: dict, request: str) -> str:
    """C1149: a correction is a new design from the measures — the corrections so far, in order, and the last
    version's values (the local model, given the old file, kept its wrong body beside the new one)."""
    shapes = [v for v in rec["versions"] if v.get("by") != "slice"]       # a fit slice is not a shape (F3)
    if not shapes:
        return request
    said = [v["request"] for v in shapes if v.get("request")] + [request]
    last = shapes[-1]
    values = "; ".join(f"{p['name']} = {p['value']:g}" + (f" ({p['note']})" if p.get("note") else "")
                       for p in last.get("params", []))
    return (f"The last version (v{last['n']}) had these values: {values or '(none named)'}\n"
            "The user's corrections, in order (the last one is new; each holds over those values):\n"
            + "\n".join(f"{k}. {r}" for k, r in enumerate(said, 1)))


def _review(llm, d: Path, n: int, photos: list, measures: str, code: str, checks: list, lang: str) -> dict:
    """F2: the reviewer's look at version n (advisory: a failure is «unknown», never a failed version)."""
    try:
        r = prt_design_review.review(llm, photos, (d / f"v{n}" / "preview.png").read_bytes(), measures=measures,
                                     params=scad.params(code), checks=checks, lang=lang)
    except Exception as e:                                     # noqa: BLE001 — the model down, no vision…
        return {"verdict": "unknown", "points": [], "error": type(e).__name__, "at": int(time.time())}
    return r | {"at": int(time.time())}


def generate(cfg: sys_config.Config, user: str | None, did: str, llm, request: str = "", lang: str = "it",
             wait: bool = False, cloud=None, weigh: dict | None = None, tag: dict | None = None,
             required: list[str] | None = None, judge=None) -> dict:
    """A new version by the designer, in a thread (the record says «working» until it ends); `wait` for the tests.
    With a version already there, `request` is the user's correction of the last one. C1149: the local model up to
    scad.MOST_TRIES times until its CHECKs hold on the mesh, then `cloud` once (the masked cloud model, when the
    owner assigned one; it gets the measures and what the photos showed in words, never a photo). F2: the reviewer
    (the local model) looks at the version when it is built. F3: `weigh` ({nozzle, process, filament}) has the
    slicer weigh it before it is shown (a lighter version compared with the one it lightens)."""
    request = str(request or "").strip()[:3000]
    if get(cfg, user, did)["versions"] and not request:
        raise Invalid("say what to change in the last version")
    d, rec, n = _start(cfg, user, did)
    previous = bool(rec["versions"])
    asked = _asked(rec, request)
    first_reading = next((v.get("reading", "") for v in rec["versions"] if v.get("reading")), "")
    designers = [("local", llm)] * scad.MOST_TRIES + ([(f"cloud {getattr(cloud, 'name', '')}".strip(), cloud)] if cloud is not None else [])
    photos = [(f"photo {p['n']}", (d / "photos" / f"p{p['n']}.jpg").read_bytes()) for p in rec["photos"]]

    def work() -> dict:
        with _one:
            try:
                reading = first_reading
                if photos and not previous:                    # the photos are read once, for the first version
                    try:
                        reading = scad.read_photos(llm, photos, lang)
                    except Exception as e:                     # noqa: BLE001 — no vision: the written measures only
                        reading = f"(the photos could not be read: {type(e).__name__})"
                built = scad.designed(designers, d / f"v{n}", required=required, extra=judge,
                                      measures=rec["measures"], reading=reading, lang=lang, request=asked, cfg=cfg)
                extra = {"review": _review(llm, d, n, photos, rec["measures"], built["code"], built["checks"], lang)}
                if weigh is not None:
                    try:
                        extra["weight"] = fit.weigh(cfg, d / f"v{n}" / "model.stl", d / f".weigh{n}", **weigh)
                    except fit.Invalid as e:
                        extra["weight_error"] = str(e)[:300]
                return _finish(d, n, built, {"by": "designer", "request": request, "notes": built["notes"],
                                             "reading": reading if not previous else "", "photos": len(photos)}
                               | extra | (tag or {}))
            except scad.Refused as e:
                return _fail(d, n, str(e))
            except Exception as e:                             # noqa: BLE001 — the model down, a timeout…
                return _fail(d, n, f"{type(e).__name__}: {e}")

    if wait:
        return work()
    threading.Thread(target=work, name=f"design-{did}", daemon=True).start()
    return rec


def set_params(cfg: sys_config.Config, user: str | None, did: str, base: int, values: dict) -> dict:
    """A new version from version `base` with some dimensions changed: built at once, no model involved."""
    d, rec, n = _start(cfg, user, did)
    try:
        _version(rec, int(base))
        code = scad.with_params((d / f"v{int(base)}" / "model.scad").read_text(encoding="utf-8"), values)
        built = scad.build(code, d / f"v{n}", cfg)
    except BaseException:
        _release(d, n)
        raise
    changed = ", ".join(f"{k} = {float(v):g}" for k, v in values.items())
    return _finish(d, n, {"code": code, **built}, {"by": "hand", "from": int(base), "request": changed, "notes": ""})


def to_library(cfg: sys_config.Config, user: str | None, did: str, n: int) -> dict:
    """The version's STL as a model of the user's folder (its own subfolder, licence «own design»)."""
    rec = get(cfg, user, did)
    _version(rec, int(n))
    src = file(cfg, user, did, "stl", int(n))
    root = prt_library.ensure(cfg, user)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", rec["name"]).strip(".-")[:50] or "design"
    stem, k = f"{stem}-v{int(n)}", 1
    while (root / (stem if k == 1 else f"{stem}-{k}")).exists():
        k += 1
    sub = prt_dirs.shared(root / (stem if k == 1 else f"{stem}-{k}"))
    dst = sub / f"{sub.name}.stl"
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o664)
    lic = prt_library.licence({"kind": "own", "title": rec["name"],
                               "notes": f"designed with Aurora from photos and measures (N189), version {int(n)}"})
    (sub / prt_library.LICENCE).write_text(json.dumps(lic, ensure_ascii=False, indent=1), encoding="utf-8")
    os.chmod(sub / prt_library.LICENCE, 0o664)
    rel = str(dst.relative_to(root))
    return {"id": prt_library._mid(rel), "name": dst.name, "rel": rel}


def _photos(d: Path, rec: dict) -> list[tuple[str, bytes]]:
    return [(f"photo {p['n']}", (d / "photos" / f"p{p['n']}.jpg").read_bytes()) for p in rec["photos"]]


def review_version(cfg: sys_config.Config, user: str | None, did: str, n: int, llm, lang: str = "it") -> dict:
    """F2: the reviewer on a version again (a version made before F2, or after new photos); a fit slice is not
    reviewed. Waits for the designer when it is at work (one local model)."""
    d, rec = _dir(cfg, user, did), get(cfg, user, did)
    v = _version(rec, int(n))
    if v.get("by") == "slice":
        raise Invalid("a fit slice is not reviewed: review the version it was cut from")
    if rec.get("state") == "working":
        raise Invalid("the designer is at work on this design: review when it is done")
    code = (d / f"v{int(n)}" / "model.scad").read_text(encoding="utf-8")
    checks = v.get("checks") or scad.verify(d / f"v{int(n)}" / "model.stl", code)
    with _one:
        r = _review(llm, d, int(n), _photos(d, rec), rec["measures"], code, checks, lang)
    return _update(d, int(n), review=r)


def slice_version(cfg: sys_config.Config, user: str | None, did: str, base: int, axis: str = "z",
                  start: float = 0, thick: float = 3) -> dict:
    """F3: a fit-test slice of version `base` as a new version (built at once, no model): the part between two
    planes across `axis`, laid flat; print it, try the fit, then correct the design."""
    d, rec, n = _start(cfg, user, did)
    folder = d / f"v{n}"
    try:
        v = _version(rec, int(base))
        if v.get("by") == "slice":
            raise Invalid("cut the slice from a whole version")
        src = file(cfg, user, did, "stl", int(base))
        try:
            code = fit.slab(src, axis, start, thick, int(base))
        except fit.Invalid as e:
            raise Invalid(str(e)) from None
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, folder / fit.SOURCE)
        try:
            built = scad.build(code, folder, cfg, trusted=True)
        finally:
            (folder / fit.SOURCE).unlink(missing_ok=True)      # the whole part stays in v<base>
    except BaseException:
        _release(d, n)
        raise
    said = f"{str(axis).lower()} {float(start):g}–{float(start) + float(thick):g} mm"
    return _finish(d, n, {"code": code, **built}, {"by": "slice", "from": int(base), "request": said, "notes": ""})


def weigh_version(cfg: sys_config.Config, user: str | None, did: str, n: int, nozzle: str = "", process: str = "",
                  filament: str = "") -> dict:
    """F3: the slicer's grams and time for version n, recorded on it."""
    d = _dir(cfg, user, did)
    _version(get(cfg, user, did), int(n))
    try:
        w = fit.weigh(cfg, file(cfg, user, did, "stl", int(n)), d / f".weigh{int(n)}", nozzle, process, filament)
    except fit.Invalid as e:
        raise Invalid(str(e)) from None
    return _update(d, int(n), weight=w | {"at": int(time.time())})


def lighten(cfg: sys_config.Config, user: str | None, did: str, n: int, llm, pct: int = 30, lang: str = "it",
            wait: bool = False, cloud=None) -> dict:
    """F3: a lighter version by the designer — the last whole version, weighed first if it was not; its CHECK lines
    kept word for word (the fits must not move); the new one weighed with the same presets."""
    d, rec = _dir(cfg, user, did), get(cfg, user, did)
    shapes = [v for v in rec["versions"] if v.get("by") != "slice"]
    if not shapes or shapes[-1]["n"] != int(n):
        raise Invalid("lighten the last whole version (corrections build on it)")
    try:
        pct = int(pct)
    except (TypeError, ValueError):
        raise Invalid("how much lighter: a percentage") from None
    if not 5 <= pct <= 70:
        raise Invalid("how much lighter: between 5 and 70 %")
    v = shapes[-1]
    if not v.get("weight"):
        v = _version(weigh_version(cfg, user, did, int(n)), int(n))
    w = v["weight"]
    code = (d / f"v{int(n)}" / "model.scad").read_text(encoding="utf-8")
    kept = [ln.strip() for ln in code.splitlines() if ln.strip().upper().startswith("// CHECK")]
    presets = {"nozzle": w["nozzle"], "process": w["process"], "filament": w["filament"]}
    most = round(w["weight_g"] * (1 - pct / 200), 2)            # at least half the aim, or the try is wrong

    def lighter(folder: Path) -> list[dict]:                   # C1157: the weight checked like a hole
        what = f"lighter: at most {most:g} g (v{int(n)}: {w['weight_g']:g} g, aim −{pct} %)"
        try:
            g = fit.weigh(cfg, folder / "model.stl", folder.with_name(folder.name + ".weigh"), **presets)["weight_g"]
        except fit.Invalid as e:
            return [{"what": what, "ok": False, "said": f"not weighed: {e}"}]
        return [{"what": what, "ok": g <= most, "said": f"{g:g} g", "measured": g}]

    return generate(cfg, user, did, llm, fit.lighter(w, kept, pct), lang, wait, cloud, weigh=presets,
                    tag={"lighter": {"pct": pct, "from": int(n), "weight_g": w["weight_g"]}}, required=kept,
                    judge=lighter)
