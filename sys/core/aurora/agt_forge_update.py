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

NEVER_IMPORT = {"subprocess", "socket", "ctypes", "multiprocessing", "pty", "signal", "importlib", "shutil", "pickle",
                "marshal", "code", "codeop", "runpy", "sys", "builtins"}
NEVER_CALL = ("eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "globals", "vars")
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


def _calls(src: str) -> set[str]:
    return {n.func.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}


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
        root = m.split(".")[0]
        if root in NEVER_IMPORT or root not in sys.stdlib_module_names:
            errs.append(f"import {m}: only the standard library, never what runs programs or opens sockets")
    before = _calls(old)
    if bad := sorted({c for c in _calls(new) if c in NEVER_CALL and c not in before}):
        errs.append(f"{', '.join(bad)}(): not in an update")
    if "server.run(" not in new:
        errs.append('server.py must still end with server.run("stdio")')
    return errs


def diff(old: str, new: str, name: str) -> str:
    return "".join(difflib.unified_diff(old.splitlines(keepends=True), new.splitlines(keepends=True),
                                        f"{name}/server.py (ora)", f"{name}/server.py (proposto)", n=2))


def _stage_root(cfg: sys_config.Config) -> Path:
    from .agt_forge import _dir
    return _dir(cfg) / "stage"


def started(host, manifest: dict, stage: Path, want: set[str]) -> list[str]:
    """The updated copy starts in the cage (no public host) and lists the same tools."""
    from .plg_host import Plugin
    p = Plugin(manifest["name"], stage, {**manifest, "hosts": []})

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


def apply(cfg: sys_config.Config, stage: str, plugin: str, expect: str) -> Path:
    """The approved update goes live: only server.py, the old one kept. `expect`: the digest the owner approved."""
    if digest(stage) != expect:
        raise PermissionError(f"the update of {plugin} changed after it was proposed: not applied (forge it again)")
    dest = cfg.path("AURORA_PLUGINS_DIR") / plugin / "server.py"
    if not dest.is_file():
        raise FileNotFoundError(f"plugin {plugin} is not there any more")
    keep = versions(cfg, plugin) / time.strftime("%Y%m%d-%H%M%S")
    keep.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(dest, keep / "server.py")
    _put(dest, (Path(stage) / "server.py").read_bytes())
    st = Path(stage)
    shutil.rmtree(st.parent if st.parent.parent == _stage_root(cfg) else st, ignore_errors=True)
    return keep / "server.py"


def revert(cfg: sys_config.Config, plugin: str) -> Path | None:
    """The last version kept goes back (the current one kept beside it, «-reverted»). None: nothing kept."""
    kept = sorted(p for p in versions(cfg, plugin).glob("*/server.py") if not p.parent.name.endswith("-reverted"))
    if not kept:
        return None
    dest = cfg.path("AURORA_PLUGINS_DIR") / plugin / "server.py"
    now = versions(cfg, plugin) / (time.strftime("%Y%m%d-%H%M%S") + "-reverted")
    now.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(dest, now / "server.py")
    _put(dest, kept[-1].read_bytes())
    return kept[-1]
