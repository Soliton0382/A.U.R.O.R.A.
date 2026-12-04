# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C849: which installed distributions a plugin needs — read from its code and the core it imports, never run.

Root builds the plugins' own venv (plg_rootvenv_build) from these lists, so nothing here imports, executes or compiles
the code it reads: the sources are parsed (ast), the distributions' metadata (dist-info: METADATA, RECORD, top_level)
is read as text. Every `import` and `from … import` anywhere in a module counts (inside functions and try blocks too:
a library imported lazily, by a tool, is needed as much as one imported at the top), and `__import__("x")` /
`importlib.import_module("x")` with a constant name.

modules(files, entries, roots)   the third-party top-level names reached from the entry files through local modules
dists(site)                      the distributions in a site-packages folder: name -> Dist (top-level names, requires)
needed(names, table)             the distributions those names come from, with their whole dependency closure
plugin_entries(name, manifest, files)   a plugin's entry files and the folders its imports resolve from
"""
from __future__ import annotations

import ast
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

STDLIB = frozenset(sys.stdlib_module_names) | {"__future__"}
_NAME = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_EXT = re.compile(r"\.(cpython|abi3|pypy)[^/]*\.(so|pyd)$|\.(so|pyd)$")


def norm(name: str) -> str:
    """A distribution's name as the packaging standard compares it (PEP 503)."""
    return re.sub(r"[-_.]+", "-", name).lower()


def _imports(tree: ast.AST, module: str, is_pkg: bool) -> set[str]:
    """Every module name this module asks for, absolute (relative imports resolved against its own package)."""
    out: set[str] = set()
    package = module if is_pkg else module.rpartition(".")[0]
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = package.split(".") if package else []
                base = parts[:len(parts) - node.level + 1] if node.level <= len(parts) else []
                head = ".".join(base + ([node.module] if node.module else []))
            else:
                head = node.module or ""
            if head:
                out.add(head)
                out |= {f"{head}.{a.name}" for a in node.names if a.name != "*"}
        elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                and isinstance(node.args[0].value, str):
            f = node.func
            fname = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""
            if fname in ("__import__", "import_module"):
                out.add(node.args[0].value)
    return {m for m in out if m and not m.startswith(".")}


def _local(name: str, files: dict[str, bytes], roots: list[str]) -> tuple[str, bool] | None:
    """The file of a module among the code given (rel path, is a package), or None when it is not local."""
    rel = name.replace(".", "/")
    for r in roots:
        base = f"{r}/{rel}" if r else rel
        if f"{base}.py" in files:
            return f"{base}.py", False
        if f"{base}/__init__.py" in files:
            return f"{base}/__init__.py", True
    return None


def _folders(files: dict[str, bytes]) -> set[str]:
    return {str(p) for k in files for p in PurePosixPath(k).parents}


def modules(files: dict[str, bytes], entries: list[str], roots: list[str],
            memo: dict | None = None) -> tuple[set[str], int]:
    """(the third-party top-level names, how many local modules were read) reached from `entries` (rel paths).
    `memo`: one dict shared by the calls over the same `files` (each module parsed once for every plugin)."""
    memo = {} if memo is None else memo
    if "folders" not in memo:
        memo["folders"] = _folders(files)
    folders = memo["folders"]
    seen: set[str] = set()
    third: set[str] = set()
    queue = [(e, "__main__", False) for e in entries if e in files]
    while queue:
        rel, mod, is_pkg = queue.pop()
        if rel in seen:
            continue
        seen.add(rel)
        key = (rel, mod, is_pkg)
        if key not in memo:
            try:
                memo[key] = _imports(ast.parse(files[rel], filename=rel), mod, is_pkg)
            except (SyntaxError, ValueError):
                memo[key] = set()
        for name in memo[key]:
            parts = name.split(".")
            hit = None
            for i in range(len(parts), 0, -1):            # the deepest local module of the name, and its packages
                hit = _local(".".join(parts[:i]), files, roots)
                if hit:
                    for j in range(1, i + 1):
                        q = _local(".".join(parts[:j]), files, roots)
                        if q:
                            queue.append((q[0], ".".join(parts[:j]), q[1]))
                    break
            # a folder of the local code is a namespace package of its own (aurora/api), never a distribution
            if hit or parts[0] in STDLIB or any((f"{r}/{parts[0]}" if r else parts[0]) in folders for r in roots):
                continue
            third.add(parts[0])
    return third, len(seen)


@dataclass
class Dist:
    name: str                                       # as its metadata says
    version: str
    info: Path                                      # its .dist-info folder
    tops: set[str] = field(default_factory=set)     # the top-level import names it provides
    requires: list[str] = field(default_factory=list)   # normalised names, its extras' too (followed if installed)


def _requires(meta: str) -> list[str]:
    out = []
    for line in meta.splitlines():
        if not line.startswith("Requires-Dist:"):
            if not line.strip():                     # the headers end at the first empty line
                break
            continue
        # an extra's requirement too: followed only when installed (needed), and what a library imports when it is
        # there (httpx2's command line imports rich, M440: every plugin loaded it from the .venv without these)
        m = _NAME.match(line.split(":", 1)[1].partition(";")[0])
        if m:
            out.append(norm(m.group(1)))
    return out


def dists(site: Path) -> dict[str, Dist]:
    """Every distribution installed in `site` (normalised name -> Dist), from its dist-info read as text."""
    out: dict[str, Dist] = {}
    for info in sorted(Path(site).glob("*.dist-info")):
        if info.is_symlink() or not info.is_dir():
            continue
        try:
            meta = (info / "METADATA").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        head = dict(line.split(": ", 1) for line in meta.split("\n\n", 1)[0].splitlines() if ": " in line)
        if not head.get("Name"):
            continue
        d = Dist(head["Name"].strip(), head.get("Version", "").strip(), info, requires=_requires(meta))
        try:
            d.tops |= {t.strip() for t in (info / "top_level.txt").read_text(encoding="utf-8").splitlines() if t.strip()}
        except OSError:
            pass
        for path, _h, _s in record(info):
            first = PurePosixPath(path).parts[0] if path else ""
            if not first or first in ("..", "__pycache__") or first.endswith((".dist-info", ".data", ".pth")):
                continue
            d.tops.add(_EXT.sub("", first).removesuffix(".py").split(".")[0])
        out[norm(d.name)] = d
    return out


def record(info: Path) -> list[tuple[str, str, str]]:
    """A dist-info's RECORD: (path relative to site-packages, «sha256=…» or "", size or "")."""
    import csv
    try:
        text = (Path(info) / "RECORD").read_text(encoding="utf-8")
    except OSError:
        return []
    return [(r[0], r[1] if len(r) > 1 else "", r[2] if len(r) > 2 else "") for r in csv.reader(text.splitlines()) if r]


def needed(names: set[str], table: dict[str, Dist]) -> tuple[set[str], set[str]]:
    """(the normalised distributions the import names come from, with every distribution they require that is
    installed — their extras' included;
    the names no installed distribution provides — optional imports of another platform, say)."""
    by_top: dict[str, set[str]] = {}
    for key, d in table.items():
        for t in d.tops:
            by_top.setdefault(t, set()).add(key)
    want, unknown = set(), set()
    for n in names:
        if n in by_top:
            want |= by_top[n]
        else:
            unknown.add(n)
    queue = list(want)
    while queue:
        for r in table[queue.pop()].requires:
            if r in table and r not in want:
                want.add(r)
                queue.append(r)
    return want, unknown


def plugin_entries(name: str, manifest: dict, files: dict[str, bytes]) -> tuple[list[str], list[str]]:
    """(entry files, import roots) of one plugin: every .py of its folder (its own modules), the scripts its command
    names inside the installation ({root}/… or root's copy /usr/local/lib/aurora/…), the core and the script folder."""
    folder = f"sys/plugins/{name}"
    entries = [k for k in files if k.startswith(folder + "/") and k.endswith(".py")
               and not any(p in (".deps", ".bin", "__pycache__") for p in PurePosixPath(k).parts)]
    roots = [folder, "sys/core", "sys/core/script"]
    for arg in manifest.get("command") or []:
        a = str(arg)
        for prefix in ("{root}/", "/usr/local/lib/aurora/"):
            if a.startswith(prefix) and a.endswith(".py"):
                rel = a[len(prefix):]
                entries.append(rel)
                p = PurePosixPath(rel)
                roots += [str(p.parent), str(p.parent.parent)]      # its folder, and the one it puts on its path
    return entries, list(dict.fromkeys(roots))
