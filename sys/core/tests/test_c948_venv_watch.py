# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C948: a plugin on root's venv that imports a module the parse could not see takes it from the owner's .venv behind
root's copies — now said: the watcher root's venv carries prints one line on the plugin's stderr, plg_host's pump
records it per plugin (plg_rootvenv.heard, kept in venv_fallback.json beside the logs), the health line names it, and
the next signature copies that library too. Invented libraries in a temporary «.venv», as test_c849."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from aurora import plg_rootvenv, plg_rootvenv_build as B
from tests.test_c849_root_venv import FILES, INTERPRETER, PLUGINS, PYV, _as_root, source  # noqa: F401

pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="root's venv: Linux only")


@pytest.fixture(autouse=True)
def _clean():
    plg_rootvenv._fallback.clear()
    yield
    plg_rootvenv._fallback.clear()


def test_the_watcher_says_a_module_taken_from_the_venv_and_only_that(source, tmp_path):
    prefix = tmp_path / "lib" / "aurora-venv"
    B.build(source, prefix, FILES, PLUGINS, log=lambda m: None)
    out = subprocess.run([str(prefix / "bin" / "python3"), "-c", "import fakelib, unused, json; print('ran')"],
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "ran"                                  # it only looks: the import works as before
    said = [ln for ln in out.stderr.splitlines() if ln.startswith(plg_rootvenv.WATCH_MARK)]
    assert said == [f"{plg_rootvenv.WATCH_MARK} unused"]                 # fakelib is root's copy, json the stdlib


def test_heard_records_per_plugin_and_the_health_line_names_it(cfg, source, tmp_path, monkeypatch):
    log = tmp_path / "logs" / "plugins"
    log.mkdir(parents=True)
    line = f"{plg_rootvenv.WATCH_MARK} unused\n"
    assert plg_rootvenv.heard(log / "p.stderr.log", line) == line          # the log gets the line as it is
    assert plg_rootvenv.heard(log / "p.stderr.log", "anything else\n") == "anything else\n"
    plg_rootvenv.heard(log / "p.stderr.log", f"{plg_rootvenv.WATCH_MARK} ../../etc\n")   # not a module name: ignored
    assert plg_rootvenv._fallback == {"p": {"unused"}}
    assert json.loads((log / plg_rootvenv.RECORD).read_text()) == {"p": ["unused"]}
    launcher = tmp_path / "aurora-root"
    launcher.write_text("#!/bin/sh\n")
    plugins = cfg.path("AURORA_PLUGINS_DIR")
    for n, m in PLUGINS.items():
        (plugins / n).mkdir(parents=True, exist_ok=True)
        (plugins / n / "plugin.json").write_text(json.dumps(m))
    prefix = tmp_path / "lib" / "aurora-venv"
    B.build(source, prefix, FILES, PLUGINS)
    _as_root(monkeypatch, prefix, *INTERPRETER)
    level, text, fix = plg_rootvenv.health_line(cfg, launcher, prefix)
    assert level == "warn" and "p: unused" in text and "C948" in fix
    plg_rootvenv._fallback.clear()
    assert plg_rootvenv.health_line(cfg, launcher, prefix)[0] == "ok"


def test_the_next_signature_copies_what_was_taken(source, tmp_path):
    repo = source.parent
    (repo / "sys" / "logs" / "plugins").mkdir(parents=True)
    (repo / "sys" / "logs" / "plugins" / plg_rootvenv.RECORD).write_text(json.dumps({"q": ["unused", "not a name"]}))
    snap = {"sys/plugins/q/plugin.json": json.dumps(PLUGINS["q"]).encode(), **FILES}
    prefix = tmp_path / "v"
    assert B.after_sign(repo, snap, prefix)
    m = json.loads((prefix / plg_rootvenv.MANIFEST).read_text())
    assert m["plugins"]["q"]["dists"] == ["unused"] and "unused" in m["dists"]
    site = prefix / "lib" / PYV / "site-packages"
    assert (site / "unused.py").exists() and (site / f"{plg_rootvenv.WATCH}.py").exists()


def test_a_namespace_package_split_between_the_two_venvs_is_not_a_miss(tmp_path):
    # C986: opentelemetry is a namespace package; its part in root's venv and its part in the .venv made every
    # plugin «take it from the .venv» on the health line, though root's copy was there
    import sys
    root, fb = tmp_path / "root_site", tmp_path / "venv_site"
    for site, name in ((root, "x.py"), (fb, "y.py")):
        (site / "nspkg").mkdir(parents=True)
        (site / "nspkg" / name).write_text("")
    (fb / "onlyfb").mkdir()
    (fb / "onlyfb" / "__init__.py").write_text("")
    w = tmp_path / "watch.py"
    w.write_text(plg_rootvenv.watcher(fb))
    code = (f"import sys; sys.path[:0] = [{str(root)!r}, {str(fb)!r}]; exec(open({str(w)!r}).read()); "
            "import nspkg.x, onlyfb; print('ran')")
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "ran"
    said = [ln for ln in out.stderr.splitlines() if ln.startswith(plg_rootvenv.WATCH_MARK)]
    assert said == [f"{plg_rootvenv.WATCH_MARK} onlyfb"]
