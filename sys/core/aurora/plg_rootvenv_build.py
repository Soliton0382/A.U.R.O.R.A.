# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C849: root builds the signed plugins' own venv at `sudo aurora-root sign`, after its copy of the code (sync_lib).

build(source, prefix, files, plugins)
    1. the owner's .venv refused when any entry of it is group- or world-writable (sys_venv_modes, C876), or when it
       runs another Python than the one building (a compiled library is bound to its version);
    2. `venv --without-pip` with the system's interpreter, in prefix + ".new";
    3. the distributions the plugins need (plg_venv_closure: their code and the core it imports, parsed, never run)
       copied file by file from the .venv's site-packages: each file read once, its SHA-256 checked against the
       distribution's RECORD and written from those very bytes (a link, a file outside site-packages, a hash that
       differs: that distribution is not copied, and the plugins needing it keep the .venv); compiled caches never;
    4. the manifest (aurora-venv.json): Python, source, every file's SHA-256, each plugin's distributions and what is
       missing; a .pth naming the .venv's site-packages after root's copies (a library imported in a way the parsing
       cannot see is found there, as today, never a plugin broken) and a watcher that says so on the plugin's stderr
       (C948: plg_rootvenv.heard records it; the next build adds those modules, plan's `seen`);
    5. everything root's, 0755/0644, then moved into place in one rename (the old one set aside, then removed).
No network, no pip, nothing of the .venv run: only files read and written. after_sign() is what aurora-root calls: it
never fails the signature — a venv not built is said, and the plugins keep the .venv (the health page names them).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import stat
import sys
import time
from pathlib import Path, PurePosixPath

from . import plg_rootvenv, plg_venv_closure as C, sys_venv_modes


def _version(source: Path) -> str:
    try:
        for line in (source / "pyvenv.cfg").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() in ("version", "version_info"):
                return v.strip()
    except OSError:
        pass
    return ""


def _record_hash(h: str) -> str:
    """RECORD's «sha256=<urlsafe base64, no padding>» as hex; "" when it gives none or another algorithm."""
    algo, _, b64 = h.partition("=")
    if algo != "sha256" or not b64:
        return ""
    return base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)).hex()


def _read_regular(path: Path) -> bytes | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as fh:
        if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
            return None
        return fh.read()


def _copy_dist(d: C.Dist, site: Path, dst_site: Path) -> tuple[dict[str, str], int, str]:
    """(file -> SHA-256, bytes, why it was refused or ""). Nothing is written when it is refused."""
    planned: list[tuple[str, bytes, str]] = []
    total = 0
    for rel, h, _size in C.record(d.info):
        p = PurePosixPath(rel)
        if not rel or p.is_absolute() or ".." in p.parts:
            continue                                  # a script in bin/, data outside site-packages: not a library
        if "__pycache__" in p.parts or rel.endswith((".pyc", ".pyo")):
            continue                                  # compiled caches: the plugins compile in memory (C810)
        data = _read_regular(site / rel)
        if data is None:
            return {}, 0, f"{rel}: not a regular file of the .venv"
        sha = hashlib.sha256(data).hexdigest()
        want = _record_hash(h)
        if want and want != sha:
            return {}, 0, f"{rel}: differs from its RECORD"
        if not want and p.name != "RECORD" and not p.parts[0].endswith(".dist-info"):
            return {}, 0, f"{rel}: no hash in its RECORD"
        planned.append((rel, data, sha))
        total += len(data)
    out = {}
    for rel, data, sha in planned:
        dst = dst_site / rel
        dst.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o644)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        out[rel] = sha
    return out, total, ""


def plan(files: dict[str, bytes], plugins: dict[str, dict], table: dict[str, C.Dist],
         seen: dict[str, list] | None = None) -> dict[str, dict]:
    """Each plugin's distributions (normalised names) and the import names nothing installed provides; `seen`: the
    modules each plugin took from the .venv while running (C948, plg_rootvenv.RECORD), added to what the parse found."""
    out, memo = {}, {}
    for name, manifest in sorted(plugins.items()):
        entries, roots = C.plugin_entries(name, manifest, files)
        names, _n = C.modules(files, entries, roots, memo)
        names = set(names) | {str(m) for m in (seen or {}).get(name) or [] if str(m).isidentifier()}
        want, unknown = C.needed(names, table)
        out[name] = {"dists": sorted(want), "unknown": sorted(unknown)}
    return out


def build(source: Path, prefix: Path, files: dict[str, bytes], plugins: dict[str, dict], log=print,
          seen: dict[str, list] | None = None) -> dict:
    """Root's venv at `prefix` from the owner's .venv at `source`; {"ok": False, "why": …} and nothing changed when it
    is refused."""
    t0 = time.time()
    source = Path(source)
    if not source.is_dir() or source.is_symlink():
        return {"ok": False, "why": f"no .venv at {source}"}
    n, first = sys_venv_modes.problems(source)
    if n:
        return {"ok": False, "why": f".venv: {n} entries group- or world-writable ({', '.join(first[:3])}): "
                                    f"{sys_venv_modes.FIX} (C876)"}
    version = _version(source)
    if version.split(".")[:2] != [str(x) for x in sys.version_info[:2]]:
        return {"ok": False, "why": f".venv runs Python {version or '?'}, root's {sys.version.split()[0]}"}
    site = source / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"
    if not site.is_dir():
        return {"ok": False, "why": f"no site-packages in {source}"}
    table = C.dists(site)
    want = plan(files, plugins, table, seen)
    new = prefix.with_name(prefix.name + ".new")
    if new.exists():
        shutil.rmtree(new)
    import venv
    venv.EnvBuilder(system_site_packages=False, clear=True, symlinks=True, with_pip=False).create(new)
    dst_site = new / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"
    dists, refused, size = {}, {}, 0
    for key in sorted({d for w in want.values() for d in w["dists"]}):
        d = table[key]
        copied, nbytes, why = _copy_dist(d, site, dst_site)
        if why:
            refused[key] = why
            log(f"  (venv di root: {d.name} non copiato — {why})")
            continue
        dists[key] = {"name": d.name, "version": d.version, "files": copied}
        size += nbytes
    # C948: the watcher beside it reports a module found in the .venv at run time (plg_rootvenv.heard records it)
    (dst_site / f"{plg_rootvenv.WATCH}.py").write_text(plg_rootvenv.watcher(site), encoding="utf-8")
    (dst_site / plg_rootvenv.FALLBACK_PTH).write_text(f"{site}\nimport {plg_rootvenv.WATCH}\n", encoding="utf-8")
    manifest = {"format": 1, "python": sys.version.split()[0], "source": str(source), "built": int(time.time()),
                "dists": dists, "refused": refused,
                "plugins": {n: {"dists": w["dists"], "missing": [d for d in w["dists"] if d not in dists],
                                "unknown": w["unknown"]} for n, w in want.items()}}
    (new / plg_rootvenv.MANIFEST).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    for p in [new, *new.rglob("*")]:
        if getattr(os, "geteuid", lambda: 1)() == 0:      # root at signing; a port never builds it
            os.chown(p, 0, 0, follow_symlinks=False)
        if not p.is_symlink():
            os.chmod(p, 0o755 if p.is_dir() else 0o644)
    old = prefix.with_name(prefix.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if prefix.exists():
        prefix.rename(old)
    new.rename(prefix)
    if old.exists():
        shutil.rmtree(old)
    whole = sum(1 for w in manifest["plugins"].values() if not w["missing"])
    return {"ok": True, "dists": len(dists), "refused": len(refused), "bytes": size, "plugins": len(want),
            "whole": whole, "seconds": round(time.time() - t0, 1)}


def signed_plugins(snap: dict[str, bytes]) -> dict[str, dict]:
    """The signed plugins that run on Aurora's Python, from their manifests in the bytes just signed (never a forged
    one: its code is not in the signature, and is the services' account's to write anyway)."""
    out = {}
    for rel, b in snap.items():
        p = PurePosixPath(rel)
        if len(p.parts) == 4 and p.parts[:2] == ("sys", "plugins") and p.name == "plugin.json":
            try:
                m = json.loads(b)
            except ValueError:
                continue
            name = str(m.get("name") or p.parts[2])
            if str((m.get("command") or [""])[0]) == "{python}" and not m.get("forged") and not m.get("url") \
                    and name not in plg_rootvenv.OWNER_VENV and name == p.parts[2]:
                out[name] = m
    return out


def after_sign(repo: Path, snap: dict[str, bytes], prefix: Path | None = None) -> bool:
    """aurora-root sign's last step: build, and say it in one line. Never raises: the signature stands either way."""
    prefix = plg_rootvenv.PREFIX if prefix is None else prefix
    try:                                              # C948: what the plugins took from the .venv while running
        raw = _read_regular(Path(repo) / "sys" / "logs" / "plugins" / plg_rootvenv.RECORD)   # never through a link
        seen = json.loads(raw) if raw else {}
        seen = seen if isinstance(seen, dict) else {}
    except (OSError, ValueError):
        seen = {}
    try:
        r = build(Path(repo) / ".venv", prefix, snap, signed_plugins(snap), seen=seen)
    except Exception as e:                            # noqa: BLE001 — the signature is done; the plugins keep the .venv
        print(f"  (venv di root dei plugin non costruita: {type(e).__name__}: {e}; i plugin usano la .venv)")
        return False
    if not r.get("ok"):
        print(f"  (venv di root dei plugin non costruita: {r.get('why')}; i plugin usano la .venv)")
        return False
    print(f"  venv di root dei plugin: {r['dists']} librerie ({r['bytes'] / 1e6:.0f} MB), {r['whole']}/{r['plugins']} "
          f"plugin completi, {r['seconds']} s" + (f"; {r['refused']} librerie rifiutate" if r["refused"] else ""))
    return True
