# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1106 (audit 26 Dec): a package or a compiled module of the same name is imported in place of a protected file,
which stays intact — the integrity check now names it."""


def test_c1106_a_package_shadowing_a_protected_module_is_named(tmp_path):
    from aurora import sys_ethics
    for f in sys_ethics.PROTECTED:
        (tmp_path / f).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / f).write_text("x")
    assert sys_ethics.shadowed(tmp_path) == []
    pkg = tmp_path / "sys/core/aurora/sys_ethics"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("def integrity(*a, **k): return True, 'intact'")
    (tmp_path / "sys/core/aurora/plg_host.cpython-314-x86_64-linux-gnu.so").write_bytes(b"\x7fELF")
    got = sys_ethics.shadowed(tmp_path)
    assert "sys/core/aurora/sys_ethics/__init__" in got
    assert any(g.endswith(".so") and "plg_host" in g for g in got)
