# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C900 (N176 M1, the owner's default of 4 Dec): the services' units hide the homes (ProtectHome=tmpfs) and bind back
the installation and, read-only, what the settings and the projects' links name inside a home; root's unit checker
takes BindPaths. The confinement block moved to aurora/sys_unit_hardening (the size rule): its old text is kept for
binds=None. Temporary trees; nothing installed."""
import importlib.util
import os
import pwd
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ME = pwd.getpwuid(os.getuid()).pw_name


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "script" / f"{name}.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_the_homes_are_an_empty_tmpfs():
    from aurora import sys_unit_hardening as H
    block = H.hardening(Path("/home/someone/Aurora"), ME, False, binds=[])
    assert "ProtectHome=tmpfs" in block and "ProtectHome=read-only" not in block


def test_the_installation_is_bound_back():
    from aurora import sys_unit_hardening as H
    block = H.hardening(Path("/home/someone/Aurora"), ME, False, binds=["-/home/someone/.local/bin/tool"])
    assert "BindPaths=/home/someone/Aurora" in block          # (and the test runner's own HOME, outside it)
    assert "BindReadOnlyPaths=-/home/someone/.local/bin/tool\n" in block


def test_the_settings_and_the_projects_links_in_a_home_are_found(cfg, tmp_path_factory, monkeypatch):
    from aurora import sys_unit_hardening as H
    homes = tmp_path_factory.mktemp("home")
    monkeypatch.setattr(H, "HOMES", (homes,))
    prog = homes / "owner" / ".local" / "share" / "tool" / "versions" / "1.0"
    prog.parent.mkdir(parents=True)
    prog.write_text("x")
    (homes / "owner" / ".local" / "bin").mkdir(parents=True)
    (homes / "owner" / ".local" / "bin" / "tool").symlink_to(prog)
    darks = homes / "owner" / "Pictures With Space" / "darks"
    darks.mkdir(parents=True)
    data = homes / "owner" / "data" / "proj"
    data.mkdir(parents=True)
    proj = cfg.root / "usr" / "anna" / "projects" / "p1"
    proj.mkdir(parents=True)
    (proj / "dati").symlink_to(data)
    cfg.values.update(AURORA_CLAUDE_CODE_BIN=str(homes / "owner" / ".local" / "bin" / "tool"),
                      AURORA_ASTRO_DARKS_DIR=str(darks))
    got = H.home_binds(cfg)
    assert f"-{homes}/owner/.local/bin/tool" in got and f"-{prog.parent}" in got
    assert f'"-{darks}"' in got and f"-{data}" in got
    assert not any(str(cfg.root) in g for g in got)


def test_root_s_checker_takes_bindpaths():
    R = _load("sys_root")
    unit = ("[Service]\nUser=aurora\nExecStart=/bin/true\nProtectHome=tmpfs\nBindPaths=/home/x/Aurora\n"
            "BindReadOnlyPaths=-/home/x/.local/bin/tool\n")
    assert R.unit_problems({"sys/deploy/systemd/aurora-x.service": unit.encode()}) == []
