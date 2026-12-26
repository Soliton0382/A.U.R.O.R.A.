# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ The slicer's published releases, checked (N180 phase C): which version exists, the official Linux bundle and its
SHA-256 as the vendor's release page gives it, and the vendor's profile sources of that version, each file checked
against the git tree of the release's tag.

Used by root's installer (sys_root_slicer: the system's Python, nothing but the standard library) and by Aurora's
weekly check (prt_update). Every network call goes through `get(url) -> bytes`, so a test never reaches the network.

Why the bundle and not the app store's build (owner, 4 Dec, N180 §6): the release's own JSON gives each asset's
`digest` (sha256:…) — the bytes the vendor published are checked before anything is installed; a store's build is
another build of the same source, whose link to a release version cannot be checked here.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import urllib.request
from urllib.parse import quote
from pathlib import Path

REPO = "OrcaSlicer/OrcaSlicer"
APP = "com.orcaslicer.OrcaSlicer"
API = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}"
VENDOR = "Elegoo"                          # the vendor folder of the printers Aurora builds presets for
PRINTERS = {"cc2": "Elegoo Centauri Carbon 2"}   # presets folder → the printer's name in the sources
KNOWN_GOOD = ("2.5.3",)                    # measured here (M416, M418); the installer's default is the last one
VERSION = re.compile(r"^\d{1,3}\.\d{1,3}\.\d{1,3}$")
MAX_JSON = 16 * 1024 * 1024                # a release page or a git tree (2.5.3's tree: 23 228 entries)
MAX_BUNDLE = 1024 * 1024 * 1024            # the bundle (2.5.3: about 150 MB)
MAX_PROFILE = 2 * 1024 * 1024              # one profile file
UA = "aurora-slicer-check/1"


class ReleaseError(RuntimeError):
    """The release, an asset or a file is not as published: the text says which and why."""


def get(url: str, limit: int = MAX_JSON, timeout: float = 60) -> bytes:
    """GET over HTTPS, at most `limit` bytes; no redirect to a plain-HTTP address."""
    if not url.startswith("https://"):
        raise ReleaseError(f"not HTTPS: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:       # noqa: S310 — https only, checked above
        if not r.geturl().startswith("https://"):
            raise ReleaseError(f"redirected off HTTPS: {r.geturl()}")
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ReleaseError(f"larger than {limit} bytes: {url}")
    return data


def arch() -> str:
    m = platform.machine().lower()
    return {"amd64": "x86_64", "arm64": "aarch64"}.get(m, m)


def parse(raw: bytes, version: str | None = None, machine: str | None = None) -> dict:
    """{"version", "tag", "notes", "published", "asset": {"name", "url", "size", "sha256"}} from a release's JSON.
    Exactly one Flatpak bundle for this machine must be there, with its digest: otherwise ReleaseError."""
    try:
        d = json.loads(raw)
    except ValueError:
        raise ReleaseError("the release page is not JSON") from None
    if not isinstance(d, dict):
        raise ReleaseError("the release page is not an object")
    tag = str(d.get("tag_name") or "")
    ver = tag[1:] if tag.startswith("v") else tag
    if not VERSION.match(ver):
        raise ReleaseError(f"not a release version: {tag!r}")
    if version and ver != version:
        raise ReleaseError(f"asked {version}, the page says {ver}")
    if d.get("draft") or d.get("prerelease"):
        raise ReleaseError(f"{tag} is a draft or a pre-release")
    want = f"_V{ver}_{machine or arch()}.flatpak"           # «OrcaSlicer-Linux-flatpak_V2.5.3_x86_64.flatpak»
    pat = re.compile(r"^[A-Za-z0-9._-]+" + re.escape(want) + "$")
    hits = [a for a in d.get("assets") or [] if isinstance(a, dict) and pat.match(str(a.get("name", "")))]
    if len(hits) != 1:
        raise ReleaseError(f"{tag}: {len(hits)} assets ending in {want}, not one")
    a = hits[0]
    dig = str(a.get("digest") or "")
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", dig):
        raise ReleaseError(f"{a['name']}: no sha256 digest on the release page")
    url = str(a.get("browser_download_url") or "")
    if not url.startswith(f"https://github.com/{REPO}/releases/download/"):
        raise ReleaseError(f"{a['name']}: an unexpected download address")
    return {"version": ver, "tag": tag, "notes": str(d.get("html_url") or f"https://github.com/{REPO}/releases/tag/{tag}"),
            "published": str(d.get("published_at") or ""),
            "asset": {"name": str(a["name"]), "url": url, "size": int(a.get("size") or 0), "sha256": dig[7:]}}


def release(version: str | None = None, fetch=get) -> dict:
    """The latest release, or the one of `version` (x.y.z)."""
    if version is not None and not VERSION.match(version):
        raise ReleaseError(f"a version is x.y.z, not {version!r}")
    url = f"{API}/releases/tags/v{version}" if version else f"{API}/releases/latest"
    return parse(fetch(url), version)


def newer(a: str, b: str) -> bool:
    """Is version a newer than b (x.y.z)?"""
    return tuple(int(x) for x in a.split(".")) > tuple(int(x) for x in b.split("."))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(asset: dict, dest: Path, fetch=get) -> Path:
    """The bundle into `dest` (a folder of the caller's own), its SHA-256 checked against the release page's; a file
    that does not match is removed and ReleaseError raised."""
    if asset["size"] and asset["size"] > MAX_BUNDLE:
        raise ReleaseError(f"{asset['name']}: {asset['size']} bytes, more than the {MAX_BUNDLE} allowed")
    name = Path(asset["name"]).name
    if name != asset["name"] or not name.endswith(".flatpak"):
        raise ReleaseError(f"an unexpected asset name: {asset['name']!r}")
    out = dest / name
    data = fetch(asset["url"], MAX_BUNDLE)           # urllib's timeout is per read, not for the whole file
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    got = sha256_file(out)
    if got != asset["sha256"]:
        out.unlink()
        raise ReleaseError(f"{name}: sha256 {got[:16]}… is not the release's {asset['sha256'][:16]}…")
    return out


def blob_sha(data: bytes) -> str:
    """git's id of a file's bytes (what a tree lists for it)."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()   # noqa: S324 — git's own id, not a password


def profile_files(tree_raw: bytes, vendor: str = VENDOR) -> dict[str, str]:
    """{path under resources/profiles/: git blob id} of the vendor's JSON files in a release's git tree."""
    try:
        t = json.loads(tree_raw)
    except ValueError:
        raise ReleaseError("the git tree is not JSON") from None
    if t.get("truncated"):
        raise ReleaseError("the git tree came truncated: its files cannot all be checked")
    top = f"resources/profiles/{vendor}/"
    out = {}
    for e in t.get("tree") or []:
        p = str(e.get("path", ""))
        if e.get("type") == "blob" and p.startswith(top) and p.endswith(".json"):
            rel = p[len("resources/profiles/"):]
            if ".." in Path(rel).parts or rel.startswith("/"):
                raise ReleaseError(f"an odd path in the tree: {p!r}")
            out[rel] = str(e.get("sha", ""))
    if not out:
        raise ReleaseError(f"no {vendor} profiles in the tree")
    return out


def tree(tag: str, fetch=get) -> bytes:
    return fetch(f"{API}/git/trees/{tag}?recursive=1")


def sources(tag: str, dest: Path, fetch=get, local: Path | None = None, tree_raw: bytes | None = None) -> dict:
    """The vendor's profile sources of `tag` written under `dest` (dest/<vendor>/…), every file's bytes checked
    against the tag's git tree. A file of `local` (an earlier copy, e.g. the services' own) is used when its bytes
    match; the others are fetched. {"files", "fetched", "reused", "tree"}."""
    raw = tree_raw if tree_raw is not None else tree(tag, fetch)
    want = profile_files(raw)
    reused = fetched = 0
    for rel, sha in sorted(want.items()):
        data = None
        if local is not None:
            p = local / rel
            try:
                b = p.read_bytes() if p.is_file() and not p.is_symlink() else None
            except OSError:
                b = None
            if b is not None and blob_sha(b) == sha:
                data, reused = b, reused + 1
        if data is None:
            data = fetch(f"{RAW}/{tag}/resources/profiles/{quote(rel)}", MAX_PROFILE)   # C1023: «… @base.json»
            if blob_sha(data) != sha:
                raise ReleaseError(f"{rel}: not the file of {tag}'s tree")
            fetched += 1
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    (dest / "tree.json").write_bytes(raw)
    return {"files": len(want), "fetched": fetched, "reused": reused, "tree": hashlib.sha256(raw).hexdigest()}
