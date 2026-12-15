# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1006: an async route never lists the plugins on the event loop (the list hashes the signed plugins' files: 41 s
with the API's other threads, 16 Dec, the owner's phone opening the app)."""
import ast
import re
from pathlib import Path

API = Path(__file__).resolve().parents[1] / "aurora" / "api"
BLOCKING = re.compile(r"\.plugins\(|unsigned_plugins\(|code_drift\(")
OWN = {"autonomy.py": re.compile(r"^(shown|_view)\(")}   # autonomy's helpers list the plugins


def test_no_async_route_lists_the_plugins_on_the_loop():
    bad = []
    for f in sorted(API.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for fn in (n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)):
            nested = {id(x) for d in ast.walk(fn) if isinstance(d, (ast.FunctionDef, ast.Lambda)) and d is not fn
                      for x in ast.walk(d)}                  # code inside a def/lambda handed to a thread is fine
            for node in ast.walk(fn):
                if isinstance(node, ast.Call) and id(node) not in nested:
                    src = ast.unparse(node.func)
                    own = OWN.get(f.name)
                    if (BLOCKING.search(src + "(") or (own and own.search(src + "("))) and \
                            not any(t in src for t in ("in_thread", "to_thread")):
                        bad.append(f"{f.name}:{node.lineno} {fn.name}: {src}")
    allowed = {"plugin_files.py"}                          # the icon of one plugin: a rare admin click
    bad = [b for b in bad if b.split(":")[0] not in allowed]
    assert not bad, "\n".join(bad)
