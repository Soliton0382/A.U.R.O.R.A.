# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N175: the forge improves a plugin that exists instead of writing a duplicate (the owner, 1 Dec, after «docdates»
and «fbposts»: «aurora queste cose dovrebbe sapere come farle... altrimenti è inutile farle gestire i plugin»).

 target   a request whose need or why names one tool of a plugin that exists (by its name; the plugin's name decides
          when two plugins have it) is an update of that tool, never a new plugin with a second copy of its settings
 build    the plugin's folder copied to the stage; the reasoner rewrites that tool's function only (helpers of new
          names and standard-library imports allowed); the manifest is never touched, every other tool stays the same
          code, nothing new that runs programs or opens sockets; the copy must start in the cage and list the same
          tools (no public host before the owner's yes: a tool that needs the network is not called there)
 apply    after the owner's approval only (never by the forge alone, whatever its mode): server.py replaced, the old
          one kept in <status>/forge/versions/<plugin>/<time>/ — `revert` puts it back
A built-in plugin changed this way differs from the owner's signature until the owner signs (sys_ethics_sign.py).
"""
from __future__ import annotations

import ast
import difflib
import hashlib
import re
import shutil
import sys
import time
from pathlib import Path

from . import sys_config, sys_log

# C801 (audit 1 Dec): an allow list, not a deny list — what an update may newly import (pure data and text work)
SAFE_IMPORTS = {"json", "re", "datetime", "time", "math", "statistics", "collections", "itertools", "functools", "html",
                "textwrap", "string", "unicodedata", "hashlib", "base64", "urllib.parse", "dataclasses", "typing",
                "decimal", "fractions", "difflib", "zoneinfo", "calendar", "enum", "uuid", "copy", "bisect", "heapq",
                "operator", "email.utils"}
# names and attributes new code may use only where the old tool already did (programs, files, the network, the
# interpreter's own doors); every dunder is refused outright
DANGER = {"os", "posix", "nt", "sys", "builtins", "eval", "exec", "compile", "open", "getattr", "setattr", "delattr",
          "globals", "locals", "vars", "breakpoint", "input", "system", "popen", "fork", "forkpty", "urlopen",
          "urlretrieve", "Request", "HTTPConnection", "HTTPSConnection", "socket", "create_connection", "subprocess",
          "Popen", "ctypes", "importlib", "environ", "getenv", "putenv", "unlink", "remove", "rmdir", "rename",
          "chmod", "chown", "write_text", "write_bytes", "mkdir", "makedirs", "symlink_to", "rmtree", "kill",
          "io", "pathlib", "Path", "shutil", "tempfile", "pickle", "marshal", "signal", "asyncio", "threading"}
DANGER_PREFIX = ("spawn", "exec", "popen", "fork")
SYS_UPDATE = ("You are Aurora's forge. A tool of a plugin that exists does not do enough for a NEED. Rewrite THAT TOOL "
              "only, keeping its name, its @server.tool() decorator and its arguments (you may add arguments with "
              "defaults); you may add helper functions or constants with NEW names and imports from Python's standard "
              "library. Keep the plugin's style: docstrings and comments in English, what the tool returns as it did. "
              "Never touch the other tools, never read settings the plugin does not read already. Reply with exactly "
              "one ```python block holding: the imports you add (if any), your helpers (if any), then the whole new "
              "decorated function.")


def _tools(src: str) -> dict:
    """The plugin's tools: top-level functions decorated by server.tool(...)."""
    out = {}
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                "server.tool" in ast.unparse(d) for d in n.decorator_list):
            out[n.name] = n
    return out


def _names(src: str) -> set[str]:
    out = set()
    for n in ast.parse(src).body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
        elif isinstance(n, (ast.Assign, ast.AnnAssign)):
            for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                out |= {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
    return out


def _mods(src: str) -> set[str]:
    out = set()
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and not n.level:
            out.add(n.module)
    return out


def _idents(node) -> set[str]:
    """Every name and attribute a piece of code touches (and string keys of a subscript: __builtins__["ev"+"al"])."""
    out = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            out.add(n.id)
        elif isinstance(n, ast.Attribute):
            out.add(n.attr)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            out |= {(a.asname or a.name).split(".")[0] for a in n.names}
    return out


def _bound(n) -> set[str]:
    """The top-level names a statement binds."""
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {n.name}
    if isinstance(n, (ast.Import, ast.ImportFrom)):
        return {(a.asname or a.name).split(".")[0] for a in n.names}
    return {x.id for x in ast.walk(n) if isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store)}


def _literal(node) -> bool:
    try:
        ast.literal_eval(node)
        return True
    except (ValueError, TypeError, SyntaxError, RecursionError):
        return False


def _dangerous(names: set[str], allowed: set[str]) -> list[str]:
    return sorted(x for x in names - allowed
                  if x in DANGER or x.startswith(DANGER_PREFIX) or (x.startswith("__") and x.endswith("__")))


def _start(n) -> int:
    return min([d.lineno for d in getattr(n, "decorator_list", [])] + [n.lineno]) - 1


def target(host, need: str, why: str = "") -> tuple[str, str] | None:
    """(plugin, tool) when the request names one tool of an existing plugin, else None. The need decides first (the
    why quotes the routine's goal, which may name other tools it used: «fbposts», 1 Dec, named linkcheck too); among
    plugins with the same tool, the one named."""
    def has(word: str, text: str) -> bool:
        return bool(re.search(rf"(?i)(?<![\w]){re.escape(word)}(?![\w])", text))
    tools = []
    for p in host.plugins(with_tools=False):
        try:
            names = _tools((Path(p.folder) / "server.py").read_text(encoding="utf-8"))
        except (OSError, SyntaxError, ValueError):
            continue
        tools += [(p.name, t) for t in names if len(t) > 3]
    both = f"{need}\n{why}"
    for text in (need, both):
        hits = [(pl, t) for pl, t in tools if has(t, text)]
        named = [h for h in hits if has(h[0], both)] or hits
        if len(set(named)) == 1:
            return named[0]
        if named:
            return None                                  # two tools named: not guessed
    return None


def tool_source(src: str, tool: str) -> str:
    n = _tools(src)[tool]
    return "".join(src.splitlines(keepends=True)[_start(n):n.end_lineno])


def splice(src: str, tool: str, reply_code: str) -> str:
    """The plugin's source with the tool's function replaced by the reply's; the reply's imports go under the
    plugin's own, its helpers right above the tool. Raises ValueError when the reply is not that."""
    try:
        new = ast.parse(reply_code)
    except SyntaxError as e:
        raise ValueError(f"the reply does not compile: {e}") from None
    funcs = [n for n in new.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == tool]
    if len(funcs) != 1 or not any("server.tool" in ast.unparse(d) for d in funcs[0].decorator_list):
        raise ValueError(f"the reply must hold one function {tool} decorated with @server.tool()")
    rl = reply_code.splitlines(keepends=True)
    imports, helpers = [], []
    for n in new.body:
        seg = "".join(rl[_start(n):n.end_lineno]).rstrip("\n") + "\n"
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            imports.append(seg)
        elif n is not funcs[0] and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)):
            helpers.append(seg)
    old_tool = _tools(src)[tool]
    lines = src.splitlines(keepends=True)
    fseg = "".join(rl[_start(funcs[0]):funcs[0].end_lineno]).rstrip("\n") + "\n"
    body = ("".join(lines[:_start(old_tool)]) + ("\n\n".join(h.rstrip("\n") for h in helpers) + "\n\n\n" if helpers else "")
            + fseg + "".join(lines[old_tool.end_lineno:]))
    if imports:                                          # under the last top-level import of the plugin
        tree = ast.parse(body)
        last = max((n.end_lineno for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))), default=0)
        bl = body.splitlines(keepends=True)
        have = {ln.strip() for ln in bl}
        body = "".join(bl[:last] + [i for i in imports if i.strip() not in have] + bl[last:])
    return body


def check(old: str, new: str, tool: str) -> list[str]:
    """What makes an update refused (empty: fine)."""
    try:
        ot, nt, new_tree = _tools(old), _tools(new), ast.parse(new)
    except SyntaxError as e:
        return [f"server.py does not compile: {e}"]
    errs = []
    if set(ot) != set(nt):
        errs.append(f"the tools must stay the same: {sorted(ot)} became {sorted(nt)}")
    for t in sorted(set(ot) & set(nt)):
        if t != tool and ast.dump(ot[t]) != ast.dump(nt[t]):
            errs.append(f"{t} changed: only {tool} may change")
    kept = {ast.dump(n) for n in new_tree.body}
    if any(ast.dump(n) not in kept for n in ast.parse(old).body
           if not (isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == tool)):
        errs.append("code outside the tool changed or went away: only new helpers and imports may be added")
    for m in sorted(_mods(new) - _mods(old)):
        if m not in SAFE_IMPORTS:
            errs.append(f"import {m}: an update may add only {', '.join(sorted(SAFE_IMPORTS))}")
    old_body = {ast.dump(n) for n in ast.parse(old).body}
    added = [n for n in new_tree.body if ast.dump(n) not in old_body]
    taken = _names(old) | {b for n in ast.parse(old).body if isinstance(n, (ast.Import, ast.ImportFrom)) for b in _bound(n)}
    was = set().union(*[_idents(n) for n in ast.parse(old).body
                        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == tool])
    for n in added:
        # C801: nothing new runs at import — a function, an import, or a constant; and a helper has no decorator
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if n.name == tool:
                if [ast.dump(d) for d in n.decorator_list] != [ast.dump(d) for d in ot[tool].decorator_list]:
                    errs.append(f"{tool}: its decorator must stay {', '.join(ast.unparse(d) for d in ot[tool].decorator_list)}")
            elif n.decorator_list:
                errs.append(f"{n.name}: a new helper takes no decorator")
            if not all(_literal(d) for d in n.args.defaults + [d for d in n.args.kw_defaults if d is not None]):
                errs.append(f"{n.name}: a default argument must be a plain value (it runs at import)")
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            pass
        elif isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and _literal(n.value):
            pass
        else:
            errs.append(f"line {getattr(n, 'lineno', '?')}: only functions, imports and constants may be added at "
                        "the top (nothing may run when the plugin starts)")
        # C802: a new name never rebinds one the plugin has (the other tools would call the new code)
        if clash := sorted((_bound(n) & taken) - {tool}):
            errs.append(f"{', '.join(clash)}: a name the plugin has already — a new helper needs a new name")
        # C801: programs, files, the network and the interpreter's doors only where the old tool already used them
        if bad := _dangerous(_idents(n), was):
            errs.append(f"{', '.join(bad)}: not in an update unless the tool used it already")
    if "server.run(" not in new:
        errs.append('server.py must still end with server.run("stdio")')
    return errs


def diff(old: str, new: str, name: str) -> str:
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        f"{name}/server.py (ora)", f"{name}/server.py (proposto)", n=2))


def _stage_root(cfg: sys_config.Config) -> Path:
    from .agt_forge import _dir
    return _dir(cfg) / "stage"


def stage_manifest(manifest: dict) -> dict:
    """C800 (audit 1 Dec): the copy not yet approved starts with none of the plugin's settings, sealed keys, network
    or writable folders — an owner's plugin would have handed all of them to code the model wrote."""
    sb = {k: v for k, v in (manifest.get("sandbox") or {}).items() if k not in ("write", "devices")}
    return {**manifest, "hosts": [], "env": [], "env_as": {}, "seal_keys": [], "requires": [],
            "sandbox": {**sb, "network": False}}


def stage_plugin(host, manifest: dict, stage: Path):
    """A copy not yet approved — updated, or new (the forge's build test: C877, C878, N176 M2 and M3, which started it
    with the cage off and with the projects folder writable) — only in the cage, under stage_manifest: (Plugin, []) or
    (None, [why])."""
    from .plg_host import Plugin
    if not host.cfg["AURORA_PLUGIN_SANDBOX"]:
        return None, ["the cage is off: code not yet approved is never started outside it"]
    return Plugin(manifest["name"], stage, stage_manifest(manifest)), []


def started(host, manifest: dict, stage: Path, want: set[str]) -> list[str]:
    """The updated copy starts in the cage (no public host) and lists the same tools."""
    p, why = stage_plugin(host, manifest, stage)
    if why:
        return why

    async def tools(session):
        return await session.list_tools()
    try:
        listed = {t.name for t in host._run(host._session(p, tools)).tools}
    except Exception as e:                               # noqa: BLE001 - reported to the next attempt
        return [f"the updated plugin does not start in the cage: {type(e).__name__}: {str(e)[:300]}"]
    return [] if listed == want else [f"the updated plugin lists {sorted(listed)}, it had {sorted(want)}"]


def build(cfg: sys_config.Config, llm, host, req: dict, emit, plugin: str, tool: str, masker=None) -> dict:
    """Write, check and start the updated copy (up to 3 attempts); {"ok", "stage", "diff", "errors", "manifest"}."""
    from . import agt_forge
    log = sys_log.get_logger("forge")
    p = next(x for x in host.plugins(with_tools=False) if x.name == plugin)
    live = Path(p.folder)
    old = (live / "server.py").read_text(encoding="utf-8")
    rid = req["id"] if re.fullmatch(r"[a-f0-9]{6,32}", str(req.get("id", ""))) else f"u{int(time.time())}"
    stage = _stage_root(cfg) / rid / plugin
    errors: list[str] = []
    for attempt in range(1, 4):
        ask = (f"NEED: {req['need']}\nWHY: {req.get('why', '')}\n\nPLUGIN: {plugin}\nTOOL TO REWRITE: {tool}\n\n"
               f"NAMES AND IMPORTS ALREADY IN THE PLUGIN: {', '.join(sorted(_names(old) | _mods(old)))}\n\n"
               f"THE TOOL NOW:\n```python\n{tool_source(old, tool)}```"
               + ("\n\nYOUR LAST ATTEMPT WAS REFUSED:\n" + "\n".join(errors) if errors else ""))
        if masker:                                       # C799: the cloud sees the request and the tool only masked
            ask = masker(ask)
        reply = llm.complete(SYS_UPDATE, ask, 3500).answer
        m = re.search(r"```python\s*(.*?)```", reply, re.S)
        new = ""
        try:
            new = splice(old, tool, m.group(1) if m else "")
            errors = check(old, new, tool)
        except ValueError as e:
            errors = [str(e)]
        if not errors:
            if stage.exists():
                shutil.rmtree(stage)
            stage.parent.mkdir(parents=True, exist_ok=True)
            agt_forge._copy_plain(live, stage)
            for junk in list(stage.rglob("__pycache__")):
                shutil.rmtree(junk, ignore_errors=True)
            (stage / "server.py").write_text(new, encoding="utf-8")
            errors = started(host, p.manifest, stage, set(_tools(old)))
            if errors:
                shutil.rmtree(stage, ignore_errors=True)
        emit("forge.attempt", {"attempt": attempt, "ok": not errors, "errors": errors[:5], "name": plugin,
                               "update": tool})
        log.info("forge %s update %s.%s attempt %d: %s", req["id"], plugin, tool, attempt,
                 "ok" if not errors else "; ".join(errors)[:300])
        if not errors:
            return {"ok": True, "stage": str(stage), "diff": diff(old, new, plugin), "errors": [],
                    "base": hashlib.sha256(old.encode("utf-8")).hexdigest(),     # C803: the file the diff is of
                    "manifest": p.manifest, "plugin": plugin, "tool": tool}
    return {"ok": False, "stage": None, "diff": "", "errors": errors, "manifest": p.manifest, "plugin": plugin,
            "tool": tool}


def digest(stage: str | Path) -> str:
    return hashlib.sha256((Path(stage) / "server.py").read_bytes()).hexdigest()


def versions(cfg: sys_config.Config, plugin: str) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "forge" / "versions" / plugin


def _put(dest: Path, data: bytes) -> None:
    """In place: the file keeps its owner, group and bits (the plugins' folder is the owner's, the group Aurora's)."""
    with open(dest, "r+b") as f:
        f.write(data)
        f.truncate()


def apply(cfg: sys_config.Config, stage: str, plugin: str, expect: str, base: str | None) -> Path:
    """The approved update goes live: only server.py, the old one kept. `expect`: the digest the owner approved;
    `base`: the digest of the live file the diff was made from (C803: changed since → the diff is not what was seen)."""
    data = (Path(stage) / "server.py").read_bytes()      # C803: read once — the bytes checked are the bytes written
    if hashlib.sha256(data).hexdigest() != expect:
        raise PermissionError(f"the update of {plugin} changed after it was proposed: not applied (forge it again)")
    dest = cfg.path("AURORA_PLUGINS_DIR") / plugin / "server.py"
    if not dest.is_file():
        raise FileNotFoundError(f"plugin {plugin} is not there any more")
    if not base or hashlib.sha256(dest.read_bytes()).hexdigest() != base:
        raise PermissionError(f"{plugin}/server.py changed since the update was proposed: not applied (forge it again)")
    keep = versions(cfg, plugin) / time.strftime("%Y%m%d-%H%M%S")
    keep.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(dest, keep / "server.py")
    _seal_kept(cfg, plugin, keep)
    _put(dest, data)
    st = Path(stage)
    shutil.rmtree(st.parent if st.parent.parent == _stage_root(cfg) else st, ignore_errors=True)
    return keep / "server.py"


def _seal_kept(cfg: sys_config.Config, plugin: str, keep: Path) -> None:
    """C818: the kept file's digest, sealed with the machine's key and bound to this plugin and this folder."""
    from . import sys_seal
    digest = hashlib.sha256((keep / "server.py").read_bytes()).hexdigest()
    (keep / "server.py.sealed").write_text(sys_seal.seal_text(cfg, digest, f"forge-version:{plugin}/{keep.name}"))


def _kept_intact(cfg: sys_config.Config, plugin: str, kept: Path) -> bytes:
    """C818: the kept bytes, only when they are what apply kept (a file changed, a digest missing, or one moved from
    another plugin's folder: ValueError)."""
    from . import sys_seal
    data, mark = kept.read_bytes(), kept.parent / "server.py.sealed"
    value = mark.read_text().strip() if mark.is_file() else ""
    if not sys_seal.is_sealed(value):
        raise ValueError(f"{plugin}: the version kept has no seal: not put back")
    if sys_seal.open_text(cfg, value, f"forge-version:{plugin}/{kept.parent.name}") != hashlib.sha256(data).hexdigest():
        raise ValueError(f"{plugin}: the version kept changed after it was kept: not put back")
    return data


def revert(cfg: sys_config.Config, plugin: str) -> Path | None:
    """The last version kept goes back (the current one kept beside it, «-reverted»). None: nothing kept; ValueError:
    the version kept is not the one apply kept (C818)."""
    kept = sorted(p for p in versions(cfg, plugin).glob("*/server.py") if not p.parent.name.endswith("-reverted"))
    if not kept:
        return None
    back = _kept_intact(cfg, plugin, kept[-1])
    dest = cfg.path("AURORA_PLUGINS_DIR") / plugin / "server.py"
    now = versions(cfg, plugin) / (time.strftime("%Y%m%d-%H%M%S") + "-reverted")
    now.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(dest, now / "server.py")
    _put(dest, back)
    return kept[-1]
