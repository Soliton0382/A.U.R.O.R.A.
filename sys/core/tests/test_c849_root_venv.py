# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C849: the signed plugins run on root's own venv, built at signing from the owner's .venv — the copy checked against
each distribution's RECORD, refused when the .venv is writable by others; plg_host falls back to the .venv (and the
health page says which plugin and why) whenever root's venv is missing, switched off, or not whole for that plugin.
A temporary «root's venv» stands for the real one; root's ownership is what the check sees (uid 0 made up here)."""
import base64
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aurora import plg_host, plg_rootvenv, plg_rootvenv_build as B, plg_venv_closure as C, sys_health

PYV = f"python{sys.version_info[0]}.{sys.version_info[1]}"
# where the venv's interpreter really lives (C975: GitHub's runner keeps it in its tool cache, not under /usr)
INTERPRETER = (Path(sys.base_prefix).resolve(), Path(os.path.realpath(sys.executable)), Path("/usr"))
# root's venv is aurora-root's, a Linux installation's: a port has none (its layout, Scripts/ and Lib/, never built)
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="root's venv: Linux only")


def _rec(rel: str, data: bytes) -> str:
    h = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"{rel},sha256={h},{len(data)}"


def _dist(site: Path, name: str, files: dict[str, bytes], requires=()) -> None:
    info = site / f"{name}-1.0.dist-info"
    info.mkdir(parents=True)
    meta = f"Metadata-Version: 2.1\nName: {name}\nVersion: 1.0\n" + "".join(f"Requires-Dist: {r}\n" for r in requires)
    (info / "METADATA").write_text(meta + "\nbody\n")
    rows = [_rec(f"{info.name}/METADATA", (info / "METADATA").read_bytes())]
    for rel, data in files.items():
        (site / rel).parent.mkdir(parents=True, exist_ok=True)
        (site / rel).write_bytes(data)
        rows.append(_rec(rel, data))
    rows.append(f"{info.name}/RECORD,,")
    (info / "RECORD").write_text("\n".join(rows) + "\n")


@pytest.fixture()
def source(tmp_path) -> Path:
    """A minimal owner's .venv: two libraries, one requiring the other, and one nobody needs."""
    v = tmp_path / "src" / ".venv"
    site = v / "lib" / PYV / "site-packages"
    site.mkdir(parents=True)
    (v / "pyvenv.cfg").write_text(f"home = /usr/bin\nversion = {sys.version.split()[0]}\n")
    _dist(site, "fakelib", {"fakelib/__init__.py": b"import fakedep\nVALUE = 42\n"}, requires=["fakedep>=1", "extra-x; extra == 'x'", "fakeextra; extra == 'cli'"])
    _dist(site, "fakedep", {"fakedep.py": b"DEP = 1\n"})
    _dist(site, "fakeextra", {"fakeextra.py": b"E = 1\n"})           # an extra's requirement, installed
    _dist(site, "unused", {"unused.py": b"X = 0\n"})
    for p in [v, *v.rglob("*")]:
        os.chmod(p, 0o755 if p.is_dir() else 0o644)
    return v


FILES = {"sys/plugins/p/server.py": b"def tool():\n    import fakelib\n    from aurora import core_mod\n",
         "sys/core/aurora/__init__.py": b"", "sys/core/aurora/core_mod.py": b"import json\n",
         "sys/plugins/q/server.py": b"import json\n"}
PLUGINS = {"p": {"name": "p", "command": ["{python}", "server.py"]}, "q": {"name": "q", "command": ["{python}", "server.py"]}}


def _as_root(monkeypatch, *roots: Path) -> None:
    """os.lstat/os.stat in plg_rootvenv see root's alone under the given folders: uid 0 and no group or world write
    (the files are the test's own; C975: a runner's interpreter is 0775 and its user's, root's on an installation)."""
    real_l, real_s = os.lstat, os.stat

    class St:
        def __init__(self, st):
            self._st = st

        def __getattr__(self, k):
            if k == "st_uid":
                return 0
            return self._st.st_mode & ~0o022 if k == "st_mode" else getattr(self._st, k)

    def wrap(f):
        return lambda p, *a, **k: St(f(p, *a, **k)) if any(str(p).startswith(str(r)) for r in roots) else f(p, *a, **k)
    monkeypatch.setattr(plg_rootvenv.os, "lstat", wrap(real_l))
    monkeypatch.setattr(plg_rootvenv.os, "stat", wrap(real_s))
    plg_rootvenv._hashed.clear()
    plg_rootvenv._manifest.update(key=None, data=None)


def test_the_closure_follows_imports_and_requirements(source):
    site = source / "lib" / PYV / "site-packages"
    names, n = C.modules(FILES, *C.plugin_entries("p", PLUGINS["p"], FILES))
    assert names == {"fakelib"} and n == 3                     # server, aurora/__init__, core_mod; json is stdlib
    want, unknown = C.needed(names | {"nothere"}, C.dists(site))
    assert want == {"fakelib", "fakedep", "fakeextra"} and unknown == {"nothere"}   # extra-x not installed: left out


def test_build_copies_only_what_is_needed_checked(source, tmp_path):
    prefix = tmp_path / "lib" / "aurora-venv"
    r = B.build(source, prefix, FILES, PLUGINS, log=lambda m: None)
    assert r["ok"] and r["dists"] == 3 and r["refused"] == 0 and r["whole"] == 2
    m = json.loads((prefix / plg_rootvenv.MANIFEST).read_text())
    assert set(m["dists"]) == {"fakelib", "fakedep", "fakeextra"}
    assert m["plugins"]["p"]["dists"] == ["fakedep", "fakeextra", "fakelib"]
    assert m["plugins"]["q"]["dists"] == [] and m["source"] == str(source)
    site = prefix / "lib" / PYV / "site-packages"
    data = (site / "fakelib/__init__.py").read_bytes()
    assert m["dists"]["fakelib"]["files"]["fakelib/__init__.py"] == hashlib.sha256(data).hexdigest()
    assert not (site / "unused.py").exists() and (prefix / "bin" / "python3").exists()
    assert (site / plg_rootvenv.FALLBACK_PTH).read_text().splitlines()[0] == str(source / "lib" / PYV / "site-packages")
    assert not any(os.lstat(p).st_mode & 0o022 for p in prefix.rglob("*") if not p.is_symlink())
    out = subprocess.run([str(prefix / "bin" / "python3"), "-I", "-c", "import fakelib, unused; print(fakelib.__file__, "
                          "unused.__file__)"], capture_output=True, text=True, timeout=60)
    a, b = out.stdout.split()
    assert a.startswith(str(prefix)) and b.startswith(str(source))    # root's copy first, the .venv only behind it


def test_a_writable_source_is_refused_and_nothing_changes(source, tmp_path):
    prefix = tmp_path / "lib" / "aurora-venv"
    os.chmod(source / "lib" / PYV / "site-packages" / "fakedep.py", 0o664)
    r = B.build(source, prefix, FILES, PLUGINS)
    assert not r["ok"] and "C876" in r["why"] and not prefix.exists()


def test_a_file_not_as_its_record_refuses_that_library_only(source, tmp_path):
    (source / "lib" / PYV / "site-packages" / "fakedep.py").write_bytes(b"DEP = 2\n")     # changed after install
    prefix = tmp_path / "lib" / "aurora-venv"
    r = B.build(source, prefix, FILES, PLUGINS, log=lambda m: None)
    m = json.loads((prefix / plg_rootvenv.MANIFEST).read_text())
    assert r["ok"] and r["refused"] == 1 and "RECORD" in m["refused"]["fakedep"]
    assert m["plugins"]["p"]["missing"] == ["fakedep"] and not m["plugins"]["q"]["missing"]


def test_check_per_plugin(source, tmp_path, monkeypatch):
    prefix = tmp_path / "lib" / "aurora-venv"
    B.build(source, prefix, FILES, PLUGINS)
    assert "missing" in plg_rootvenv.check("p", prefix)                  # the test's own files: not root's
    _as_root(monkeypatch, prefix, *INTERPRETER)
    assert plg_rootvenv.check("p", prefix) == "" and plg_rootvenv.check("q", prefix) == ""
    assert "not in root's venv" in plg_rootvenv.check("new", prefix)
    f = prefix / "lib" / PYV / "site-packages" / "fakelib" / "__init__.py"
    os.chmod(f, 0o644)
    f.write_bytes(b"import os\n")                                         # changed after the build
    assert "differs" in plg_rootvenv.check("p", prefix) and plg_rootvenv.check("q", prefix) == ""


def _host_params(cfg, name="p", manifest=None):
    folder = cfg.root / "sys" / "plugins" / name
    folder.mkdir(parents=True, exist_ok=True)
    p = plg_host.Plugin(name=name, folder=folder, manifest=manifest or {"name": name, "command": ["{python}", "x.py"],
                                                                         "sandbox": {"network": False}})
    cfg.values["AURORA_PLUGIN_SANDBOX"] = False
    return plg_host.PluginHost(cfg)._params(p)


def test_plg_host_chooses_root_s_venv_or_falls_back(cfg, source, tmp_path, monkeypatch):
    prefix = tmp_path / "lib" / "aurora-venv"
    B.build(source, prefix, FILES, PLUGINS)
    launcher = tmp_path / "aurora-root"
    launcher.write_text("#!/bin/sh\n")
    monkeypatch.setattr(plg_rootvenv, "PREFIX", prefix)
    monkeypatch.setattr(plg_rootvenv, "LAUNCHER", launcher)
    monkeypatch.delenv("PLG_TREE_CORE_FOR_TESTS", raising=False)
    monkeypatch.setattr(plg_rootvenv.sys, "platform", "linux")
    assert _host_params(cfg).command == sys.executable                   # not root's: the .venv, the reason kept
    assert "not root's" in plg_rootvenv._why["p"] or "missing" in plg_rootvenv._why["p"]
    _as_root(monkeypatch, prefix, *INTERPRETER)
    assert _host_params(cfg).command == str(prefix / "bin" / "python3") and plg_rootvenv._why["p"] == ""
    assert _host_params(cfg, "new").command == sys.executable            # signed after the build: the .venv
    forged = {"name": "p", "command": ["{python}", "x.py"], "forged": True}
    assert plg_rootvenv.python(cfg, "p", forged, prefix) == sys.executable   # Aurora's own plugin: by design
    assert plg_rootvenv.python(cfg, "projects", PLUGINS["p"], prefix) == sys.executable
    cfg.values[plg_rootvenv.SETTING] = False                             # the way back, at once
    assert _host_params(cfg).command == sys.executable and "switched off" in plg_rootvenv._why["p"]
    cfg.values[plg_rootvenv.SETTING] = True
    monkeypatch.setattr(plg_rootvenv.sys, "platform", "darwin")          # the ports: the .venv, nothing said
    assert _host_params(cfg).command == sys.executable


def test_a_broken_check_never_stops_a_plugin(cfg, tmp_path, monkeypatch):
    launcher = tmp_path / "aurora-root"
    launcher.write_text("#!/bin/sh\n")
    monkeypatch.setattr(plg_rootvenv, "LAUNCHER", launcher)
    monkeypatch.delenv("PLG_TREE_CORE_FOR_TESTS", raising=False)
    monkeypatch.setattr(plg_rootvenv.sys, "platform", "linux")
    monkeypatch.setattr(plg_rootvenv, "check", lambda *a, **k: 1 / 0)
    assert plg_rootvenv.python(cfg, "p", PLUGINS["p"], tmp_path) == sys.executable
    assert "ZeroDivisionError" in plg_rootvenv._why["p"]


def test_health_line(cfg, source, tmp_path, monkeypatch):
    launcher = tmp_path / "aurora-root"
    launcher.write_text("#!/bin/sh\n")
    plugins = cfg.path("AURORA_PLUGINS_DIR")
    for n, m in PLUGINS.items():
        (plugins / n).mkdir(parents=True, exist_ok=True)
        (plugins / n / "plugin.json").write_text(json.dumps(m))
    prefix = tmp_path / "lib" / "aurora-venv"
    assert plg_rootvenv.health_line(cfg, tmp_path / "none", prefix) is None          # no aurora-root: nothing said
    level, text, fix = plg_rootvenv.health_line(cfg, launcher, prefix)
    assert level == "warn" and "p:" in text and "sign" in fix                         # no venv yet: each plugin named
    B.build(source, prefix, FILES, PLUGINS)
    _as_root(monkeypatch, prefix, *INTERPRETER)
    assert plg_rootvenv.health_line(cfg, launcher, prefix)[0] == "ok"
    cfg.values[plg_rootvenv.SETTING] = False
    assert plg_rootvenv.health_line(cfg, launcher, prefix)[0] == "warn"


def test_owner_prefix_inside_root_s_venv(source, tmp_path, monkeypatch):
    prefix = tmp_path / "lib" / "aurora-venv"
    B.build(source, prefix, FILES, PLUGINS)
    _as_root(monkeypatch, prefix)
    monkeypatch.setattr(plg_rootvenv, "PREFIX", prefix)
    monkeypatch.setattr(plg_rootvenv.sys, "prefix", str(prefix))
    assert plg_rootvenv.owner_prefix() == source                          # prj_run binds the owner's .venv
    monkeypatch.setattr(plg_rootvenv.sys, "prefix", str(source))
    assert plg_rootvenv.owner_prefix() == source


def test_signed_plugins_and_after_sign(source, tmp_path, capsys):
    snap = {"sys/plugins/p/plugin.json": json.dumps(PLUGINS["p"]).encode(),
            "sys/plugins/f/plugin.json": json.dumps({"name": "f", "command": ["{python}", "s.py"], "forged": True}).encode(),
            "sys/plugins/projects/plugin.json": json.dumps({"name": "projects", "command": ["{python}", "s.py"]}).encode(),
            "sys/plugins/g/plugin.json": json.dumps({"name": "g", "command": ["{root}/bin/g"]}).encode(), **FILES}
    assert set(B.signed_plugins(snap)) == {"p"}
    repo = source.parent
    assert B.after_sign(repo, snap, tmp_path / "v") and "1/1 plugin completi" in capsys.readouterr().out
    assert not B.after_sign(tmp_path / "nowhere", snap, tmp_path / "w") and "non costruita" in capsys.readouterr().out


def test_sys_root_does_not_grow_and_builds_at_signing():
    src = (Path(__file__).resolve().parents[1] / "script" / "sys_root.py").read_text(encoding="utf-8")
    assert len(src.splitlines()) <= 709                                   # C849: split, never grown
    assert src.count("plg_rootvenv_build.after_sign(") == 1
    import aurora.sys_ethics as E
    assert {"sys/core/aurora/plg_rootvenv.py", "sys/core/aurora/plg_rootvenv_build.py",
            "sys/core/aurora/plg_venv_closure.py"} <= set(E.PROTECTED)
