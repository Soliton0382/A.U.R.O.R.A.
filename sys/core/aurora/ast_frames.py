# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔭 The single frames of a night (ROADMAP N28): lights, flats, darks and dark-flats as the imaging program saved them
(XISF uncompressed, or FITS), found in the person's frames folder (AURORA_ASTRO_FRAMES_DIR, read only) by their
header — kind, exposure, gain, offset, filter, temperature, Bayer pattern, date — and their pixels read when a
measure needs them (ast_sensor). A camera writes whole numbers: an image in floating point is an integration (the
darks' library's, a stack), not a frame, and is left out."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

MOUNT = Path("/mnt/aurora-astro")                  # where aurora-mount puts a NAS frames folder, read only (N29)
SUFFIX = (".xisf", ".fits", ".fit", ".fts")
HEAD, MAX_HEAD = 16384, 262144                   # a header read in pieces, never past 256 KB
KEYS = ("IMAGETYP", "EXPTIME", "EXPOSURE", "GAIN", "OFFSET", "FILTER", "CCD-TEMP", "BAYERPAT", "DATE-OBS", "XBINNING", "OBJECT")
KIND = {"light": "light", "flat": "flat", "dark": "dark", "darkflat": "darkflat", "flatdark": "darkflat", "bias": "bias"}


def _num(x):
    try:
        return float(str(x).strip("' "))
    except (TypeError, ValueError):
        return None


def local(raw: str, mount: Path = MOUNT) -> tuple[Path | None, str]:
    """The frames folder on this machine and, when there is none, why: a NAS folder (smb://host/share/sub) is its
    share mounted by aurora-mount; a NAS asleep is said at once, never a wait on a hanging mount (C125)."""
    raw = raw.strip()
    if not raw.startswith("smb://"):
        return Path(raw), ""
    from aurora import sys_backup as B
    if not B.nas_reachable(raw):
        return None, f"the NAS ({raw[6:].split('/')[0]}) does not answer: off or asleep"
    if not B.mounted(mount):
        return None, f"the NAS frames folder is not mounted on {mount}: save the folder again (it mounts it)"
    sub = "/".join(raw[6:].strip("/").split("/")[2:])
    return (mount / sub if sub else mount), ""


def place(cfg, raw: str) -> tuple[Path | None, str]:
    """The frames' or darks' folder of cfg's user, and why not. C818 (audit 1 Dec): for a user who is not the admin
    only a folder inside their own usr/<name>/ — the API reads it outside any cage, and their setting named any folder
    of this machine (another user's frames, Aurora's own), or with smb:// a part of the admin's share, mounted with the
    admin's NAS user."""
    raw = raw.strip()
    root, why = local(raw)
    if root is not None and not root.is_absolute():
        root = cfg.root / root
    user = getattr(cfg, "user", None)
    if root is None or not user:
        return root, why
    from aurora import sys_log, sys_users_layout as L
    base = cfg.base or cfg
    admin = sys_log.admin_name(base)
    if not admin or admin == user:
        return root, why
    own = L.usr_home(base, user).resolve()
    if raw.startswith("smb://") or not root.resolve().is_relative_to(own):
        return None, f"only a folder of your own (usr/{user}/…): the NAS share and the other folders are the admin's"
    return root, why


def header(f: Path) -> dict | None:
    """The keywords that matter and where the pixels are; None when the file is not a single uncompressed 2-D frame."""
    with f.open("rb") as fh:                       # only the header: a frame over the network is megabytes
        head = fh.read(HEAD)
        if head.startswith(b"XISF0100"):
            size = 16 + int.from_bytes(head[8:12], "little")
            if size > len(head):
                head += fh.read(min(size, MAX_HEAD) - len(head))
        else:
            while b"END     " not in head and len(head) < MAX_HEAD and len(more := fh.read(HEAD)):
                head += more
    kw: dict = {}
    if head.startswith(b"XISF0100"):
        xml = head[16:].decode("utf-8", "replace")
        tag = re.search(r"<Image [^>]*>", xml)
        if not tag or "compression=" in tag.group(0):
            return None
        g = re.search(r'geometry="(\d+):(\d+):(\d+)"', tag.group(0))
        fmt = re.search(r'sampleFormat="(\w+)"', tag.group(0))
        loc = re.search(r'location="attachment:(\d+):(\d+)"', tag.group(0))
        if not (g and fmt and loc) or g.group(3) != "1":
            return None
        for k, v in re.findall(r'<FITSKeyword name="([A-Z0-9_-]+)" value="([^"]*)"', xml):
            kw.setdefault(k, v.strip("' "))
        it = re.search(r'imageType="(\w+)"', tag.group(0))
        if it:
            kw.setdefault("IMAGETYP", it.group(1))
        px = {"w": int(g.group(1)), "h": int(g.group(2)), "dtype": {"UInt16": "<u2", "Float32": "<f4"}.get(fmt.group(1)),
              "offset": int(loc.group(1)), "scale": 65535.0 if fmt.group(1) == "Float32" else 1.0, "bzero": 0.0}
    else:
        cards, end = {}, None
        for i in range(0, len(head) - 80, 80):
            card = head[i:i + 80].decode("ascii", "replace")
            k = card[:8].strip()
            if k == "END":
                end = i + 80
                break
            if card[8:10] == "= ":
                cards[k] = card[10:].split("/")[0].strip().strip("' ")
        if end is None or cards.get("NAXIS") != "2" or cards.get("BITPIX") not in ("16", "-32"):
            return None
        kw = cards
        px = {"w": int(cards["NAXIS1"]), "h": int(cards["NAXIS2"]), "dtype": ">i2" if cards["BITPIX"] == "16" else ">f4",
              "offset": -(-end // 2880) * 2880, "scale": 1.0, "bzero": _num(cards.get("BZERO")) or 0.0}
    if not px["dtype"]:
        return None
    kind = re.sub(r"[^a-z]", "", str(kw.get("IMAGETYP", "")).lower().replace("frame", ""))
    return {"kind": KIND.get(kind, kind or "unknown"), "exposure_s": _num(kw.get("EXPTIME") or kw.get("EXPOSURE")),
            "gain": _num(kw.get("GAIN")), "offset": _num(kw.get("OFFSET")), "filter": str(kw.get("FILTER", "")).strip(),
            "temp_c": _num(kw.get("CCD-TEMP")), "bayer": str(kw.get("BAYERPAT", "")).strip().upper(),
            "date": str(kw.get("DATE-OBS", ""))[:10], "binning": _num(kw.get("XBINNING")) or 1.0, "pixels": px,
            "object": str(kw.get("OBJECT", "")).strip()[:80], "night": night_of(str(kw.get("DATE-OBS", "")))}


def night_of(date_obs: str) -> str:
    """The night a frame belongs to: DATE-OBS (UTC) 12 hours back, so a session past midnight stays one night."""
    from datetime import datetime, timedelta
    try:
        return (datetime.fromisoformat(date_obs.strip().rstrip("Z")[:26]) - timedelta(hours=12)).date().isoformat()
    except ValueError:
        return date_obs[:10]


def pixels(f: Path, h: dict) -> np.ndarray:
    """The frame in 16-bit ADU (float), as the camera wrote it."""
    p = h["pixels"]
    a = np.fromfile(f, dtype=p["dtype"], count=p["w"] * p["h"], offset=p["offset"]).reshape(p["h"], p["w"])
    return a.astype(np.float64) * p["scale"] + p["bzero"]


def _files(folder: Path, depth: int):
    """The frame files under the folder, `depth` levels at most, in name order: the folders deeper are never walked
    (a NAS share of years of nights), nor hidden ones and a NAS's own (#recycle, @eaDir)."""
    import os
    for top, dirs, names in os.walk(folder):
        level = len(Path(top).relative_to(folder).parts)
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "#", "@"))) if level < depth - 1 else []   # NAS bins
        for n in sorted(names):
            if n.lower().endswith(SUFFIX):
                yield Path(top) / n


def scan(folder: Path, limit: int = 5000, cache: Path | None = None) -> list[dict]:
    """The single frames under the folder (three levels down), each with its header; integrations left out. With a
    cache file a header is read again only when its file changed (size, time): on a NAS a header is a round trip."""
    out = []
    if not folder.is_dir():
        return out
    try:
        known = json.loads(cache.read_text(encoding="utf-8")) if cache else {}
    except (OSError, ValueError):
        known = {}
    seen = {}
    for f in _files(folder, 4):
        if len(out) >= limit:
            break
        try:
            st = f.stat()
            k = known.get(str(f))
            if k and k["size"] == st.st_size and k["mtime"] == st.st_mtime and (not k["h"] or "object" in k["h"]):
                h = k["h"]                                       # a header cached before N173 is read again once
            else:
                h = header(f)
                h = h and {**h, "file": str(f), "mtime": st.st_mtime}
        except (OSError, ValueError, KeyError):
            continue
        seen[str(f)] = {"size": st.st_size, "mtime": st.st_mtime, "h": h}
        if h and h["pixels"]["dtype"] in ("<u2", ">i2"):           # whole numbers: a frame, not an integration
            out.append(h)
    if cache and seen != known:
        try:
            cache.write_text(json.dumps(seen), encoding="utf-8")
        except OSError:
            pass
    return out


def channels(a: np.ndarray, bayer: str, centre: bool = True) -> dict[str, np.ndarray]:
    """The colour channels of a raw frame (or the whole frame, «L», when it has no Bayer pattern); the centre half,
    from an even row and column so the pattern keeps its phase."""
    if centre:
        y0, x0 = a.shape[0] // 8 * 2, a.shape[1] // 8 * 2
        a = a[y0: y0 + a.shape[0] // 4 * 2, x0: x0 + a.shape[1] // 4 * 2]
    if len(bayer) != 4 or set(bayer) - set("RGB"):
        return {"L": a}
    pos = {(0, 0): bayer[0], (0, 1): bayer[1], (1, 0): bayer[2], (1, 1): bayer[3]}
    out: dict[str, list] = {}
    for (dy, dx), c in pos.items():
        out.setdefault(c, []).append(a[dy::2, dx::2])
    return {c: (v[0] if len(v) == 1 else np.vstack(v)) for c, v in out.items()}      # the two greens one above the other


def _key(name: str) -> str:
    """An object's name compared: case, spaces, dashes and underscores off (M 42 = m42 = M_42; NGC-7000 = NGC 7000)."""
    return re.sub(r"[\s_\-]+", "", name).lower()


def register(frames: list[dict]) -> list[dict]:
    """N173: the objects already photographed, from the lights' OBJECT header — per object the nights, the hours and
    the hours of each filter, the most hours first. A light without OBJECT takes the name of the folder above its
    LIGHT folder (the imaging programs' target/LIGHT layout), said as such; else it is counted apart («?»)."""
    out: dict[str, dict] = {}
    for h in frames:
        if h.get("kind") != "light":
            continue
        name, folder = h.get("object") or "", False
        up = Path(h.get("file") or "").parent
        if not name and up.name.lower() in ("light", "lights") and up.parent.name:
            name, folder = up.parent.name[:80], True
        name = name or "?"
        o = out.setdefault(_key(name), {"name": name, "nights": set(), "seconds": 0.0, "frames": 0, "filters": {},
                                        "from_folder": folder})
        s = h.get("exposure_s") or 0.0
        o["seconds"] += s
        o["frames"] += 1
        if h.get("night") or h.get("date"):
            o["nights"].add(h.get("night") or h.get("date"))
        flt = h.get("filter") or "-"
        o["filters"][flt] = o["filters"].get(flt, 0.0) + s
    rows = [{"name": o["name"], "key": k, "nights": sorted(o["nights"]), "hours": round(o["seconds"] / 3600, 2),
             "frames": o["frames"], "filters": {f: round(s / 3600, 2) for f, s in sorted(o["filters"].items())},
             "from_folder": o["from_folder"]}
            for k, o in out.items()]
    return sorted(rows, key=lambda r: (r["name"] == "?", -r["hours"], r["name"]))


def refresh(cfg) -> str:
    """The headers read again where the frames folder is reachable, into the astro folder's cache; '' when read, else
    why not. Called by the API (the night's plan), not by the astro plugin: its cage has no network, so the NAS never
    answers there and its tools read the cache alone (C787)."""
    from . import ast_inventory
    raw = str(cfg["AURORA_ASTRO_FRAMES_DIR"] or "").strip()
    if not raw:
        return "no frames folder (AURORA_ASTRO_FRAMES_DIR)"
    root, why = place(cfg, raw)
    if root is None or not root.is_dir():
        return why or "frames folder not found"
    scan(root, cache=ast_inventory.folder(cfg) / "frames.json")
    return ""


def register_cached(folder: Path) -> list[dict]:
    """The register from the headers already read (frames.json in the astro folder): no walk of the NAS."""
    try:
        known = json.loads((Path(folder) / "frames.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return register([v["h"] for v in known.values() if v.get("h") and v["h"]["pixels"]["dtype"] in ("<u2", ">i2")])


PART = re.compile(r"(?i)\b(panel|pannello|mosaic|mosaico|tile|pane)\s*\d*\b")
GENERIC = {"nebulosa", "nebula", "nebulae", "galassia", "galaxy", "ammasso", "cluster", "di", "del", "della", "dello",
           "the", "of", "la", "il", "lo", "nebulose"}


def _words(name: str) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ü0-9]+", PART.sub(" ", name).lower()) if w not in GENERIC}


def done(rows: list[dict], name: str, aliases: list[str], common: list[str] | None = None) -> dict | None:
    """The register's row for a catalogue object, or None: a designation (name, aliases) equal to the photographed
    name less its «Panel 2»; a common name whose words (less nebula, galaxy, of…) are all in the photographed name
    («Velo» in «Nebulosa Velo», «Galassia del Triangolo» in «Galassia del Triangolo Panel 2»)."""
    keys = {_key(x) for x in [name, *aliases] if x}
    commons = [w for w in (_words(c) for c in common or []) if w and max(len(x) for x in w) >= 4]
    for r in rows:
        if r["key"] in keys or _key(PART.sub(" ", r["name"])) in keys:
            return r
        mine = _words(r["name"])
        if any(w <= mine for w in commons):
            return r
    return None
