# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""`aurora-root install slicer [--version X.Y.Z] [--dry-run]` / `uninstall slicer`: the 3D printing slicer for the
services' account (N180 phase C; owner, 4 Dec: «installer e uninstaller devono portarlo… di sistema»).

Run by root's copy of sys_root.py after the signature, with the system's Python (the standard library only):
  1. flatpak from apt when it is missing; the Flathub remote system-wide (the slicer's runtime comes from there);
  2. the release page of the version (default: the last one known to work here, prt_release.KNOWN_GOOD; a newer one
     only by name, after Aurora's trial and the admin's yes): exactly one Flatpak bundle for this machine, its SHA-256;
  3. the bundle downloaded into root's own temporary folder and checked against that SHA-256 — a mismatch stops here;
  4. installed SYSTEM-WIDE (`flatpak install --system --bundle`), its version read back from flatpak and compared;
  5. Aurora's presets for that version (prt_profiles) from the vendor's profile sources of the release's tag, every
     file checked against the tag's git tree (a copy the services fetched is reused only where its bytes match), into
     /var/lib/aurora-slicer/profiles/<tag>/<printer>/ — root's, readable by everyone;
  6. the record /var/lib/aurora-slicer/installed.json (root 0644): the active version, its bundle's SHA-256, its
     presets' folder, the release notes, what this step added (the runtime, the remote) for the uninstall.
The services then run `flatpak run --system --unshare=network …` (prt_slice.SYSTEM_CMD): the system's installation,
never a user's, no network. Uninstall: the app, its origin remote, the runtime and Flathub only when this step added
them and no other system app uses the runtime, then the folder. A user's own Flatpak (the owner's) is never touched:
every flatpak call here says --system. Every path sits under `prefix` (default /) so a test installs in its own folder.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from aurora import prt_profiles, prt_release

STATE = "var/lib/aurora-slicer"
RECORD = f"{STATE}/installed.json"
FLATHUB = "https://dl.flathub.org/repo/flathub.flatpakrepo"
APP = prt_release.APP
SYSTEM_HINT = "flatpak run --system --unshare=network …"       # prt_slice.SYSTEM_CMD's start (a test holds them equal)
SERVICE_SOURCES = "sys/runtime/orcaslicer/profiles-src"      # the services' copy (prt_update): reused when it matches


def _out(cmd: list[str], run) -> str:
    try:
        r = run(cmd, capture_output=True, text=True)
    except OSError:                                     # no flatpak at all
        return ""
    return (r.stdout or "") if r.returncode == 0 else ""


def _info(key: str, run) -> str:
    """One line of `flatpak info --system APP` (Version, Runtime, Origin…), '' when not installed."""
    for line in _out(["flatpak", "info", "--system", APP], run).splitlines():
        k, _, v = line.strip().partition(":")
        if k.strip().lower() == key.lower():
            return v.strip()
    return ""


def _runtime_users(runtime: str, run) -> list[str]:
    """The system's apps that run on `runtime` (name/arch/branch), the slicer left out."""
    rows = _out(["flatpak", "list", "--system", "--app", "--columns=application,runtime"], run).splitlines()
    return [r.split()[0] for r in rows if len(r.split()) >= 2 and r.split()[1] == runtime and r.split()[0] != APP]


def _record(prefix: Path) -> dict:
    try:
        return json.loads((prefix / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _put_tree(src: Path, dst: Path) -> None:
    """`src` moved to `dst` (replacing it), every folder 0755 and file 0644, owned by root when root runs it."""
    for p in [src, *src.rglob("*")]:
        os.chmod(p, 0o755 if p.is_dir() else 0o644)
        if os.geteuid() == 0:
            os.chown(p, 0, 0, follow_symlinks=False)
    if dst.is_dir() and not dst.is_symlink():
        shutil.rmtree(dst)
    dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    shutil.move(str(src), str(dst))


def presets(rel: dict, prefix: Path, repo: Path, fetch, work: Path) -> dict:
    """The vendor's sources of the release's tag (checked file by file), then Aurora's presets per printer."""
    tag = rel["tag"]
    src = work / "src"
    got = prt_release.sources(tag, src, fetch, local=repo / SERVICE_SOURCES / tag)
    out = {}
    for key, printer in prt_release.PRINTERS.items():
        tmp = work / "presets" / key
        report = prt_profiles.build(src / prt_release.VENDOR, printer, tmp)
        dst = prefix / STATE / "profiles" / tag / key
        _put_tree(tmp, dst)
        out[key] = {"folder": str(Path("/") / dst.relative_to(prefix)),
                    "nozzles": {n: [len(r["process"]), len(r["filament"])] for n, r in report["nozzles"].items()}}
    return {"sources": got, "printers": out}


def install(prefix: Path = Path("/"), version: str | None = None, repo: Path = Path("."), run=subprocess.run,
            fetch=prt_release.get, which=shutil.which, dry: bool = False) -> dict:
    os.umask(0o022)
    version = version or prt_release.KNOWN_GOOD[-1]
    steps: list[str] = []
    say = steps.append
    rel = prt_release.release(version, fetch)                    # the page first: nothing changes if it is wrong
    say(f"release {rel['tag']}: {rel['asset']['name']}, sha256 {rel['asset']['sha256'][:16]}…")
    if dry:
        steps += [("apt-get install -y flatpak" if not which("flatpak") else "flatpak: present"),
                  f"flatpak remote-add --system --if-not-exists flathub {FLATHUB}",
                  f"download {rel['asset']['url']} and check its sha256",
                  "flatpak install --system --noninteractive -y --reinstall --bundle <file>",
                  f"presets of {rel['tag']} into /{STATE}/profiles/{rel['tag']}/", f"record /{RECORD}"]
        return {"dry": True, "steps": steps, "release": rel}
    before = _record(prefix)
    if not which("flatpak"):
        env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        run(["apt-get", "update"], check=True, env=env)
        run(["apt-get", "install", "-y", "flatpak"], check=True, env=env)
        say("flatpak installed from apt")
    remotes = _out(["flatpak", "remotes", "--system", "--columns=name"], run).split()
    run(["flatpak", "remote-add", "--system", "--if-not-exists", "flathub", FLATHUB], check=True)
    added_flathub = before.get("added_flathub", "flathub" not in remotes)
    work = Path(tempfile.mkdtemp(prefix="aurora-slicer-"))      # root's own, 0700
    try:
        if _info("Version", run) == rel["version"] and before.get("active") == rel["version"]:
            say(f"{rel['version']} already installed system-wide: the bundle not fetched again")
            runtime_new = before.get("added_runtime", "")
        else:
            bundle = prt_release.download(rel["asset"], work, fetch)
            say(f"bundle checked: sha256 = the release page's ({rel['asset']['sha256'][:16]}…)")
            runtimes = set(_out(["flatpak", "list", "--system", "--runtime", "--columns=application"], run).split())
            run(["flatpak", "install", "--system", "--noninteractive", "-y", "--reinstall", "--bundle", str(bundle)],
                check=True)
            got = _info("Version", run)
            if got != rel["version"]:
                raise prt_release.ReleaseError(f"flatpak says version {got or 'none'} after installing {rel['version']}")
            say(f"installed system-wide: {APP} {got}")
            runtime = _info("Runtime", run)
            name = runtime.split("/")[0]
            runtime_new = before.get("added_runtime") or (runtime if name and name not in runtimes else "")
        old = (before.get("versions") or {}).get(rel["version"]) or {}
        have = {k: f for k, f in (old.get("printers") or {}).items() if (prefix / f.lstrip("/") / "index.json").is_file()}
        if before.get("active") == rel["version"] and set(have) == set(prt_release.PRINTERS):
            made = {"printers": {k: {"folder": f} for k, f in have.items()}}      # an update of Aurora: kept
            say(f"presets of {rel['tag']} already there: kept")
        else:
            made = presets(rel, prefix, repo, fetch, work)
            say(f"presets: {', '.join(f'{k} {v}' for k, v in made['printers'].items())} "
                f"({made['sources']['files']} files checked, {made['sources']['reused']} reused)")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    rec = {"active": rel["version"], "app": APP, "origin": _info("Origin", run), "added_runtime": runtime_new,
           "added_flathub": added_flathub, "versions": {**(before.get("versions") or {})}}
    rec["versions"][rel["version"]] = {"tag": rel["tag"], "sha256": rel["asset"]["sha256"], "notes": rel["notes"],
                                       "installed": time.strftime("%Y-%m-%d"),
                                       "profiles": made["printers"]["cc2"]["folder"],
                                       "printers": {k: v["folder"] for k, v in made["printers"].items()}}
    for v, row in list(rec["versions"].items()):       # only the active version's presets stay on disk
        if v != rel["version"]:
            old = prefix / STATE / "profiles" / row.get("tag", "")
            if row.get("tag") and old.is_dir() and not old.is_symlink():
                shutil.rmtree(old)
            rec["versions"][v] = {k: row[k] for k in ("tag", "sha256", "notes", "installed") if k in row}
    f = prefix / RECORD
    f.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    tmp = f.with_suffix(".new")
    tmp.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o644)
    os.replace(tmp, f)
    say(f"record {Path('/') / RECORD}: active {rel['version']}")
    return {"dry": False, "steps": steps, "record": rec}


def uninstall(prefix: Path = Path("/"), run=subprocess.run) -> list[str]:
    """The app (system-wide only), its origin remote, what this step added when nothing else uses it, the folder."""
    rec, gone = _record(prefix), []
    runtime = _info("Runtime", run) or rec.get("added_runtime", "")
    origin = _info("Origin", run) or rec.get("origin", "")
    if _info("Version", run):
        run(["flatpak", "uninstall", "--system", "--noninteractive", "-y", APP], check=False)
        gone.append(f"{APP} (system)")
    if origin and origin != "flathub":
        if run(["flatpak", "remote-delete", "--system", origin], capture_output=True).returncode == 0:
            gone.append(f"remote {origin}")
    if rec.get("added_runtime") and rec["added_runtime"] == runtime and not _runtime_users(runtime, run):
        run(["flatpak", "uninstall", "--system", "--noninteractive", "-y", runtime], check=False)
        gone.append(f"runtime {runtime}")
    elif runtime:
        gone.append(f"(runtime {runtime} kept: {'used by other apps' if _runtime_users(runtime, run) else 'there before Aurora'})")
    if rec.get("added_flathub"):                        # refused by flatpak while anything installed comes from it
        if run(["flatpak", "remote-delete", "--system", "flathub"], capture_output=True).returncode == 0:
            gone.append("remote flathub")
    d = prefix / STATE
    if d.is_dir() and not d.is_symlink():
        shutil.rmtree(d)
        gone.append(str(Path("/") / STATE))
    return gone


def main(action: str, write, repo: Path, yes: bool, extra: list[str] | None = None) -> int:
    """sys_root's entry (the same as the other add-ons'): `write` unused, the files here are root's own folder's."""
    extra = list(extra or [])
    version = extra[extra.index("--version") + 1] if "--version" in extra[:-1] else None
    try:
        if action == "install":
            out = install(version=version, repo=repo, dry="--dry-run" in extra)
            for s in out["steps"]:
                print(f"  {s}")
            if not out["dry"]:
                print(f"  Lo slicer {out['record']['active']} è installato per tutto il sistema: l'account dei servizi "
                      f"lo usa con «{SYSTEM_HINT}» (rete spenta). Nessun riavvio serve: Aurora lo vede al prossimo "
                      "controllo (al massimo 10 minuti).")
            return 0
        if action == "uninstall":
            for p in uninstall():
                print(f"  tolto {p}" if not p.startswith("(") else f"  {p}")
            print("  Il Flatpak del tuo utente (se c'è) non è stato toccato.")
            return 0
    except (prt_release.ReleaseError, prt_profiles.ProfileError, subprocess.CalledProcessError, OSError) as e:
        print(f"✗ slicer: {e}", file=sys.stderr)
        return 1
    print("slicer: install [--version X.Y.Z] [--dry-run] or uninstall", file=sys.stderr)
    return 1

