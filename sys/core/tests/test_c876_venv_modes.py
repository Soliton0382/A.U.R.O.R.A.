# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C876 (N176 H1): the .venv is the owner's code. A group- or world-writable entry in it (the owner's umask 002 under
the setgid «aurora» folder) is refused by `aurora-root verify` — so publish, install and uninstall stop as they stop
for unsigned code — and is a red line of the health page with the command that puts it right. Temporary trees only."""
import os
import sys
from pathlib import Path

from aurora import sys_health, sys_venv_modes

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "script"))
import sys_root as R  # noqa: E402
from test_root_launcher import repo  # noqa: E402,F401 — the signed temporary repository


def _venv(root: Path) -> Path:
    v = root / ".venv"
    (v / "lib" / "site-packages" / "opentelemetry" / "context").mkdir(parents=True)
    for d in (v, *v.rglob("*")):
        if d.is_dir():
            os.chmod(d, 0o755)
    f = v / "lib" / "site-packages" / "opentelemetry" / "context" / "__init__.py"
    f.write_text("# fine\n")
    os.chmod(f, 0o644)
    (v / "bin").mkdir()
    os.chmod(v / "bin", 0o755)
    os.symlink("/usr/bin/python3", v / "bin" / "python")        # a link's own mode means nothing: never counted
    return v


def test_problems_counts_group_and_world_writable_entries_only(tmp_path):
    v = _venv(tmp_path)
    assert sys_venv_modes.problems(v) == (0, [])
    f = v / "lib" / "site-packages" / "opentelemetry" / "context" / "__init__.py"
    os.chmod(f, 0o664)
    os.chmod(f.parent, 0o2775)
    (v / ".lock").write_text("")
    os.chmod(v / ".lock", 0o646)
    n, first = sys_venv_modes.problems(v)
    assert n == 3 and "lib/site-packages/opentelemetry/context/__init__.py" in first and ".lock" in first
    assert sys_venv_modes.problems(tmp_path / "none") == (0, [])


def test_the_health_page_says_it_in_red_with_the_command(tmp_path):
    v = _venv(tmp_path)
    assert sys_health.venv_line(v, now=1.0)[0] == "ok"
    os.chmod(v / "lib" / "site-packages" / "opentelemetry" / "context" / "__init__.py", 0o664)
    assert sys_health.venv_line(v, now=2.0)[0] == "ok"                 # walked at most every 10 minutes
    level, text, detail = sys_health.venv_line(v, now=700.0)
    assert level == "down" and "1" in text and sys_venv_modes.FIX in detail and "sys_venv_sync.py" in detail


def test_verify_refuses_a_writable_venv_even_when_the_code_is_signed(repo, capsys):   # noqa: F811
    v = _venv(repo)
    R.sign(R.snapshot(), yes=True)
    assert R.verify() == 0
    os.chmod(v / "lib" / "site-packages" / "opentelemetry" / "context" / "__init__.py", 0o664)
    assert R.verify() == 1
    out = capsys.readouterr().out
    assert ".venv: 1 file" in out and "chmod -R g-w,o-w .venv" in out
    os.chmod(v / "lib" / "site-packages" / "opentelemetry" / "context" / "__init__.py", 0o644)
    assert R.verify() == 0


def test_every_pip_of_the_installer_runs_under_umask_022():
    root = Path(R.__file__).resolve().parents[3]
    text = (root / "install.sh").read_text()
    start, end = text.index("UMASK_WAS=$(umask); umask 022"), text.index('umask "$UMASK_WAS"')
    assert start < text.index(".venv/bin/pip install -q --upgrade pip") < text.index("--require-hashes -r requirements.lock") < end
    assert "(umask 022; .venv/bin/python -I -m pip download" in text
    assert "(umask 022; python3 -m venv .venv" in (root / "sys/core/script/sys_relocate.sh").read_text()


def test_c1110_a_file_of_another_account_is_a_problem(tmp_path, monkeypatch):
    """C1110 (audit 26 Dec): the modes alone passed a 0644 file owned by the services' account."""
    import os
    from aurora import sys_venv_modes as V
    v = tmp_path / "venv"
    (v / "lib").mkdir(parents=True)
    f = v / "lib" / "x.py"
    f.write_text("x")
    os.chmod(f, 0o644)
    os.chmod(v / "lib", 0o755)
    os.chmod(v, 0o755)
    assert V.problems(v)[0] == 0
    real = os.lstat

    def lstat(p, *a, **k):
        st = real(p, *a, **k)
        if str(p).endswith("x.py"):
            return os.stat_result((st.st_mode, st.st_ino, st.st_dev, st.st_nlink, st.st_uid + 4242, st.st_gid,
                                   st.st_size, int(st.st_atime), int(st.st_mtime), int(st.st_ctime)))
        return st
    monkeypatch.setattr(os, "lstat", lstat)
    assert V.problems(v) == (1, ["lib/x.py"])
