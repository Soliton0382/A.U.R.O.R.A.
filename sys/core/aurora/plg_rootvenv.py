# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C849: the Python a signed plugin runs on — root's own venv when it is there and whole for that plugin, else the .venv.

`sudo aurora-root sign` builds /usr/local/lib/aurora-venv (plg_rootvenv_build): the system's interpreter, and a copy of
the distributions the signed plugins import, taken from the owner's .venv and checked against their RECORDs, each
file's SHA-256 in a manifest root writes beside them. Root's, nobody else's to write: a library a signed plugin imports
is what the owner signed with, not what the .venv holds now. The services keep the .venv; their units are unchanged.

python(cfg, name, manifest)  the interpreter for «{python}»: root's venv, or the API's own (sys.executable) with the
                             reason kept for the health page. A plugin never fails to start because of root's venv:
                             anything missing, changed or unreadable is a fallback, never an error.
owner_prefix()               the owner's .venv even inside a plugin on root's venv (prj_run binds it in its cage).
health_line(cfg)             «plugin: venv» on the health page: ok, or yellow naming the plugins on the .venv and why.
heard(path, line)            C948: plg_host's stderr pump; a module a plugin on root's venv took from the .venv at run
                             time (root's watcher said it) recorded per plugin, named on the health line, kept for
                             the next signature (RECORD beside the plugins' logs).

Not on root's venv by design: the plugins Aurora made (their code is the services' account's anyway), and OWNER_VENV —
the plugins whose tools run pip, a project's environment or the tests on Aurora's own environment. The ports (Mac,
Windows, Docker) have no aurora-root: the .venv, nothing said. AURORA_PLUGIN_ROOT_VENV=0 switches it off.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
import threading
from pathlib import Path

PREFIX = Path("/usr/local/lib/aurora-venv")
MANIFEST = "aurora-venv.json"
FALLBACK_PTH = "zz_aurora_owner_venv.pth"     # the owner's .venv after root's copies: a lazy import never fails
SETTING = "AURORA_PLUGIN_ROOT_VENV"
LAUNCHER = Path("/usr/local/sbin/aurora-root")
OWNER_VENV = {"projects": "its tools install into a project's environment and run its cage on Aurora's own (pip, "
                          "site-packages, prj_run)",
              "self": "it runs Aurora's tests with the .venv's pytest"}
_lock = threading.Lock()
_hashed: dict[str, tuple] = {}                # file -> the stat it had when its SHA-256 matched the manifest
_manifest: dict = {"key": None, "data": None}
_why: dict[str, str] = {}                     # plugin -> why it last started on the .venv ("" on root's venv)
WATCH = "aurora_venv_watch"                   # C948: root's venv's own module, named in the .pth after the fallback
WATCH_MARK = "aurora-venv-fallback:"          # its line on a plugin's stderr: a module found in the .venv at run time
RECORD = "venv_fallback.json"                 # beside the plugins' stderr logs: what the next signature adds
_fallback: dict[str, set[str]] = {}           # plugin -> the modules it took from the .venv since the API started


def heard(path: Path, line: str) -> str:
    """plg_host's stderr pump, for each line of a plugin's (its log `<name>.stderr.log`): the watcher's line recorded
    for that plugin and kept in RECORD (C948); the line itself goes on to the log unchanged."""
    if not line.startswith(WATCH_MARK):
        return line
    name, mod = Path(path).name.removesuffix(".stderr.log"), line[len(WATCH_MARK):].strip()
    if not mod.isidentifier():
        return line
    with _lock:
        if mod in _fallback.setdefault(name, set()):
            return line
        _fallback[name].add(mod)
        f = Path(path).with_name(RECORD)
        try:
            old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
            old = old if isinstance(old, dict) else {}
        except (OSError, ValueError):
            old = {}
        for n, mods in _fallback.items():
            old[n] = sorted(set(old.get(n) or []) | mods)
        try:
            f.write_text(json.dumps(old, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        except OSError:
            pass
    return line


def watcher(fallback_site: Path) -> str:
    """The module root's venv carries beside the .pth: it reports, once per module, a top-level import found in the
    owner's .venv behind root's copies (never changes what is imported: it only looks)."""
    return (f'"""C948: a module root\'s venv lacks, found in the owner\'s .venv behind it: one line on stderr."""\n'
            "import sys\nfrom importlib.machinery import PathFinder\n\n"
            f"FALLBACK = {str(fallback_site).rstrip('/') + '/'!r}\nMARK = {WATCH_MARK!r}\n\n\n"
            "class _Watch:\n    seen = set()\n\n    @classmethod\n"
            "    def find_spec(cls, name, path=None, target=None):\n"
            "        if path is None and name not in cls.seen:\n"
            "            cls.seen.add(name)\n"
            "            spec = PathFinder.find_spec(name, None, target)\n"
            "            where = [getattr(spec, 'origin', None) or '', *(getattr(spec, 'submodule_search_locations', None) or [])]\n"
            "            where = [str(w) for w in where if w]\n"
            "            # only what root's venv lacks: a namespace package split between the two is not a miss (C986)\n"
            "            if where and all(w.startswith(FALLBACK) for w in where):\n"
            "                print(MARK, name, file=sys.stderr, flush=True)\n"
            "        return None\n\n\n"
            "sys.meta_path.insert(0, _Watch)\n")


def _root_only(p: Path, kind=stat.S_ISDIR) -> bool:
    try:
        st = os.lstat(p)
    except OSError:
        return False
    return st.st_uid == 0 and not st.st_mode & 0o022 and kind(st.st_mode)


def _site(prefix: Path) -> Path:
    return prefix / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"


def _load(prefix: Path) -> tuple[dict | None, str]:
    f = prefix / MANIFEST
    if not _root_only(f, stat.S_ISREG):
        return None, "its manifest is missing or not root's alone"
    st = os.lstat(f)
    key = (str(f), st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    with _lock:
        if _manifest["key"] == key:
            return _manifest["data"], ""
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return None, f"its manifest is unreadable ({type(e).__name__})"
    with _lock:
        _manifest.update(key=key, data=data)
    return data, ""


def _files_ok(site: Path, files: dict[str, str]) -> str:
    """"" when every file is root's alone and has the SHA-256 the manifest records (hashed again only when its stat
    changed), else the first problem."""
    for rel, want in files.items():
        p = site / rel
        try:
            st = os.lstat(p)
        except OSError:
            return f"{rel} is missing"
        if st.st_uid != 0 or st.st_mode & 0o022 or not stat.S_ISREG(st.st_mode):
            return f"{rel} is not root's alone"
        key = (st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        if _hashed.get(str(p)) == key:
            continue
        h = hashlib.sha256()
        try:
            with open(p, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
        except OSError:
            return f"{rel} is unreadable"
        if h.hexdigest() != want:
            return f"{rel} differs from the manifest"
        _hashed[str(p)] = key
    return ""


def check(name: str, prefix: Path | None = None) -> str:
    """"" when root's venv at `prefix` is there and whole for the plugin `name`, else why not (one line)."""
    prefix = PREFIX if prefix is None else prefix
    for d in (prefix, prefix / "bin", prefix / "lib", _site(prefix)):
        if not _root_only(d):
            return "root's venv is missing (sudo aurora-root sign)" if d == prefix else f"{d} is not root's alone"
    py = prefix / "bin" / "python3"
    try:
        target = py.resolve(strict=True)
        tst = os.stat(target)
    except OSError:
        return "its interpreter is missing"
    if tst.st_uid != 0 or tst.st_mode & 0o022 or os.lstat(py).st_uid != 0:     # a link's own mode means nothing
        return "its interpreter is not root's alone"
    data, why = _load(prefix)
    if data is None:
        return why
    if str(data.get("python", "")).split(".")[:2] != [str(x) for x in sys.version_info[:2]]:
        return f"built for Python {data.get('python')}, Aurora runs {sys.version_info[0]}.{sys.version_info[1]}"
    entry = (data.get("plugins") or {}).get(name)
    if entry is None:
        return "not in root's venv (signed after it was built: sudo aurora-root sign)"
    if entry.get("missing"):
        return "root's venv lacks " + ", ".join(entry["missing"][:4])
    dists = data.get("dists") or {}
    for d in entry.get("dists", []):
        if d not in dists:
            return f"root's venv lacks {d}"
        if (bad := _files_ok(_site(prefix), dists[d].get("files") or {})):
            return bad
    return ""


def wanted(cfg, manifest: dict) -> bool:
    """Whether this machine and this plugin should run on root's venv at all (False: the .venv, nothing to say)."""
    from . import plg_sandbox
    return (sys.platform.startswith("linux") and LAUNCHER.exists() and not plg_sandbox.forged(manifest)
            and str((manifest.get("command") or [""])[0]) == "{python}" and not manifest.get("url")
            and not os.environ.get("AURORA_PLUGIN_GATEWAY") and not os.environ.get(plg_sandbox.TREE_FOR_TESTS))


def python(cfg, name: str, manifest: dict, prefix: Path | None = None) -> str:
    """The interpreter «{python}» stands for: root's venv when wanted, on, and whole for this plugin; else the API's."""
    prefix = PREFIX if prefix is None else prefix
    if not wanted(cfg, manifest) or name in OWNER_VENV:
        _why.pop(name, None)
        return sys.executable
    try:
        on = bool(cfg[SETTING])
    except Exception:                                 # noqa: BLE001 — a setting not known yet: on, its default
        on = True
    try:
        why = check(name, prefix) if on else f"switched off ({SETTING}=0)"
    except Exception as e:                            # noqa: BLE001 — never a plugin lost to root's venv
        why = f"not checked ({type(e).__name__})"
    _why[name] = why
    return sys.executable if why else str(prefix / "bin" / "python3")


def owner_prefix() -> Path:
    """sys.prefix, the Python environment Aurora runs on — inside a plugin on root's venv, the owner's .venv it was copied
    from (its manifest says which), so a cage that binds Aurora's environment binds the same one as from the API."""
    here = Path(sys.prefix)
    try:
        if here.resolve() != PREFIX.resolve():
            return here
        data, _ = _load(PREFIX)
        src = Path(str((data or {}).get("source") or ""))
        return src if src.is_absolute() and src.is_dir() else here
    except OSError:
        return here


def health_line(cfg, launcher: Path | None = None, prefix: Path | None = None) -> tuple[str, str, str] | None:
    """«plugin: venv»: None where there is no aurora-root (the ports); ok when every signed plugin of Aurora's Python
    runs on root's venv (but those that keep the .venv by design), else yellow naming them and why."""
    from .sys_lang import say as _t
    if not Path(launcher or LAUNCHER).exists():
        return None
    try:
        if not bool(cfg[SETTING]):
            return ("warn", _t("venv di root spenta: i plugin firmati usano la .venv", "root's venv switched off: the "
                               "signed plugins use the .venv"), f"{SETTING}=1 (C849)")
    except Exception:                                 # noqa: BLE001 — unknown setting: on
        pass
    names, fallen = [], {}
    for mf in sorted(cfg.path("AURORA_PLUGINS_DIR").glob("*/plugin.json")):
        try:
            m = json.loads(mf.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        name = str(m.get("name") or mf.parent.name)
        if str((m.get("command") or [""])[0]) != "{python}" or m.get("forged") or m.get("url") or name in OWNER_VENV:
            continue
        names.append(name)
        try:
            why = check(name, prefix)
        except Exception as e:                        # noqa: BLE001
            why = f"not checked ({type(e).__name__})"
        if why:
            fallen[name] = why
    keep = ", ".join(sorted(OWNER_VENV))
    with _lock:                                       # C948: what a plugin on root's venv took from the .venv
        late = {n: sorted(m) for n, m in _fallback.items() if m and n not in fallen}
    if late:
        said = "; ".join(f"{n}: {', '.join(m[:4])}" for n, m in list(late.items())[:5])
        return ("warn", _t(f"{len(late)} plugin hanno preso librerie dalla .venv mentre giravano — {said}",
                           f"{len(late)} plugins took libraries from the .venv while running — {said}"),
                "sudo aurora-root sign: the next venv includes them (C948)")
    if not fallen:
        return ("ok", _t(f"{len(names)} plugin firmati sulla venv di root; sulla .venv per scelta: {keep} e quelli di "
                         "Aurora", f"{len(names)} signed plugins on root's venv; on the .venv by design: {keep} and "
                         "Aurora's own"), "")
    first = "; ".join(f"{n}: {w}" for n, w in list(fallen.items())[:5]) + (" …" if len(fallen) > 5 else "")
    return ("warn", _t(f"{len(fallen)} plugin su {len(names)} usano la .venv invece della venv di root — {first}",
                       f"{len(fallen)} of {len(names)} plugins use the .venv instead of root's venv — {first}"),
            "sudo aurora-root sign (C849)")
