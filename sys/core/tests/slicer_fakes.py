# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Stand-ins for N180 phase C's tests: the vendor's release page, git tree and profile files (invented, in the shape
the real ones have: measured 4 Dec on 2.5.3's), a network that answers only those addresses, and a `flatpak` that
keeps what is installed per installation. Nothing here reaches the network or runs a real program."""
from __future__ import annotations

import hashlib
import json
from urllib.parse import quote
import subprocess

from aurora import prt_release
from aurora.prt_update import NOZZLE, PLA, PLA2, PROCESS

MACHINE = f"{prt_release.PRINTERS['cc2']} 0.4 nozzle"


def vendor_files(extra_key: bool = False, drop_key: bool = False) -> dict[str, bytes]:
    """{path under resources/profiles/: bytes}: one machine, one process, two filaments (and a common parent)."""
    common = {"name": "fdm_test_common", "type": "machine", "instantiation": "false", "gcode_flavor": "klipper",
              "printable_height": "256"}
    if drop_key:
        common.pop("printable_height")
    m = {"name": MACHINE, "type": "machine", "instantiation": "true", "inherits": "fdm_test_common",
         "nozzle_diameter": [NOZZLE], "default_bed_type": "Textured PEI Plate"}
    p = {"name": PROCESS, "type": "process", "instantiation": "true", "compatible_printers": [MACHINE],
         "layer_height": "0.2", "line_width": "0.42", "sparse_infill_density": "15%"}
    if extra_key:
        p["new_key_of_the_new_version"] = "1"
    f = [{"name": n, "type": "filament", "instantiation": "true", "compatible_printers": [MACHINE]} for n in (PLA, PLA2)]
    v = prt_release.VENDOR
    out = {f"{v}/machine/fdm_test_common.json": common, f"{v}/machine/ECC2/{MACHINE}.json": m,
           f"{v}/process/ECC2/{PROCESS}.json": p, **{f"{v}/filament/ECC2/{x['name']}.json": x for x in f}}
    return {k: json.dumps(d, indent=1).encode() for k, d in out.items()}


def tree_json(files: dict[str, bytes], truncated: bool = False) -> bytes:
    rows = [{"path": f"resources/profiles/{k}", "type": "blob", "sha": prt_release.blob_sha(b)} for k, b in files.items()]
    rows.append({"path": "resources/profiles/Other/x.json", "type": "blob", "sha": "0" * 40})   # another vendor
    return json.dumps({"sha": "t", "tree": rows, "truncated": truncated}).encode()


def release_json(version: str, bundle: bytes, digest: str | None = None, names: tuple[str, ...] | None = None) -> bytes:
    sha = digest if digest is not None else "sha256:" + hashlib.sha256(bundle).hexdigest()
    names = names or (f"OrcaSlicer-Linux-flatpak_V{version}_x86_64.flatpak", f"OrcaSlicer_Linux_AppImage_V{version}.AppImage")
    assets = [{"name": n, "size": len(bundle), "digest": sha,
               "browser_download_url": f"https://github.com/{prt_release.REPO}/releases/download/v{version}/{n}"}
              for n in names]
    return json.dumps({"tag_name": f"v{version}", "html_url": f"https://github.com/{prt_release.REPO}/releases/tag/v{version}",
                       "published_at": "2026-12-01T00:00:00Z", "draft": False, "prerelease": False,
                       "assets": assets}).encode()


class Net:
    """A network of known addresses: {url: bytes}; every request kept in `asked`; anything else fails."""

    def __init__(self, pages: dict[str, bytes]):
        self.pages, self.asked = dict(pages), []

    def __call__(self, url: str, limit: int = prt_release.MAX_JSON, timeout: float = 60) -> bytes:
        self.asked.append(url)
        if url not in self.pages:
            raise OSError(f"no such page in the test: {url}")
        return self.pages[url]


def site(version: str, bundle: bytes = b"bundle-bytes", files: dict | None = None, latest: bool = True,
         digest: str | None = None) -> dict[str, bytes]:
    files = files if files is not None else vendor_files()
    tag = f"v{version}"
    pages = {f"{prt_release.API}/releases/tags/{tag}": release_json(version, bundle, digest),
             f"{prt_release.API}/git/trees/{tag}?recursive=1": tree_json(files),
             f"https://github.com/{prt_release.REPO}/releases/download/{tag}/OrcaSlicer-Linux-flatpak_V{version}_x86_64.flatpak": bundle}
    pages.update({f"{prt_release.RAW}/{tag}/resources/profiles/{quote(k)}": b for k, b in files.items()})   # as GitHub wants
    if latest:
        pages[f"{prt_release.API}/releases/latest"] = pages[f"{prt_release.API}/releases/tags/{tag}"]
    return pages


class Flatpak:
    """`run` for flatpak, apt-get and the rest: what is installed per installation, every command kept."""

    def __init__(self, have_flatpak: bool = True, version_after: str | None = None, runtime_there: bool = False,
                 other_app_on_runtime: bool = False):
        self.calls: list[list[str]] = []
        self.apps: dict[str, str] = {}             # installation → version
        self.runtimes = {"system": {"org.gnome.Platform"}} if runtime_there else {"system": set()}
        self.remotes = {"system": set()}
        self.version_after, self.other = version_after, other_app_on_runtime
        self.have = have_flatpak

    def __call__(self, cmd, check=False, capture_output=False, text=False, **kw):
        self.calls.append(list(cmd))
        code, out = 0, ""
        where = "user" if "--user" in cmd else "system"
        if cmd[0] == "apt-get":
            self.have = self.have or cmd[1:] == ["install", "-y", "flatpak"]
        elif cmd[0] != "flatpak":
            code = 0
        elif not self.have:
            raise FileNotFoundError("flatpak")
        elif cmd[1] == "remotes":
            out = "\n".join(sorted(self.remotes["system"]))
        elif cmd[1] == "remote-add":
            self.remotes["system"].add(cmd[-2])
        elif cmd[1] == "remote-delete":
            self.remotes["system"].discard(cmd[-1])
        elif cmd[1] == "list" and "--runtime" in cmd:
            out = "\n".join(sorted(self.runtimes["system"]))
        elif cmd[1] == "list":
            out = "org.example.Other org.gnome.Platform/x86_64/50" if self.other else ""
        elif cmd[1] == "install":
            ver = self.version_after or kw.get("version") or self._bundle_version(cmd[-1])
            self.apps[where] = ver
            self.runtimes["system"].add("org.gnome.Platform")
            self.remotes["system"].add("orcaslicer-origin")
        elif cmd[1] == "info":
            if where in self.apps:
                out = (f"Ref: app/{prt_release.APP}/x86_64/stable\nVersion: {self.apps[where]}\n"
                       "Origin: orcaslicer-origin\nRuntime: org.gnome.Platform/x86_64/50\n")
            else:
                code = 1
        elif cmd[1] == "uninstall":
            if cmd[-1] == prt_release.APP:
                self.apps.pop(where, None)
            else:
                self.runtimes["system"].discard(cmd[-1].split("/")[0])
        if check and code:
            raise subprocess.CalledProcessError(code, cmd)
        return subprocess.CompletedProcess(cmd, code, out if text else out.encode(), "")

    @staticmethod
    def _bundle_version(path: str) -> str:
        return path.rsplit("_V", 1)[1].split("_")[0]
