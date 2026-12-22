# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4b part (b) (PRED_N157_4Bb af9ac043): lib_run's real mode without any desktop — the desktop's addresses
only from the runner's three names, the program's temporary config, N5's comparison, the checks before every action
(brake, lock, pid) and the runner passing the addresses for a desktop record only. Fakes for AT-SPI and the bus;
nothing here reaches a session."""
import os
from pathlib import Path

import pytest

from desk import runner as R
from desk.bench import lib_mode as M
from desk.bench import lib_real as L

S = {"N157_REAL_WAYLAND": "/run/user/4242/wayland-0", "N157_REAL_BUS": "unix:path=/run/user/4242/bus",
     "N157_REAL_RUNTIME": "/run/user/4242"}


def test_the_desktop_comes_only_from_the_runner_s_three_names():
    inherited = {"WAYLAND_DISPLAY": "wayland-0", "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
                 "XDG_RUNTIME_DIR": "/run/user/1000"}
    with pytest.raises(L.Stop, match="not given by the runner"):
        L.session(inherited)                                  # what a test (or a shell) inherits is never used
    for k in S:
        with pytest.raises(L.Stop):
            L.session({**S, k: ""})
    with pytest.raises(L.Stop, match="plain local"):
        L.session({**S, "N157_REAL_BUS": "tcp:host=10.0.0.1,port=1"})
    assert L.session(S) == {"wayland": S["N157_REAL_WAYLAND"], "bus": S["N157_REAL_BUS"], "runtime": "/run/user/4242"}
    assert M.NO_DESKTOP == "real mode: the desktop's addresses were not given by the runner"


def test_the_program_never_sees_the_owner_s_config(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", "/home/someone")
    monkeypatch.setenv("LIBGL_ALWAYS_SOFTWARE", "1")
    monkeypatch.setenv("SECRET_TOKEN", "x")
    env = L.program_env(L.session(S), "it", tmp_path)
    for k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        d = Path(env[k])
        assert d.parent == tmp_path and d.is_dir() and not any(d.iterdir()) and (d.stat().st_mode & 0o777) == 0o700
    assert env["HOME"] == "/home/someone" and env["LANG"] == "it_IT.UTF-8" and env["LIBGL_ALWAYS_SOFTWARE"] == "1"
    assert "SECRET_TOKEN" not in env and env["WAYLAND_DISPLAY"] == S["N157_REAL_WAYLAND"]


def test_n5_the_display_as_kcalc_writes_it():
    assert L.echo("12×3-4÷(5,6)+0") == "12*3-4/(5.6)+0"
    assert L.echo("7−2") == "7-2"
    assert L.echo("129") != "12"                                 # a key of the owner's in the display


class Node:
    def __init__(self, pid, app_pid=None):
        self.pid, self.app_pid = pid, pid if app_pid is None else app_pid

    def get_process_id(self):
        return self.pid

    def get_application(self):
        return Node(self.app_pid)

    def get_accessible_id(self):
        return "QApplication.MainWindow#1.KCalculator.numericPad.pb7"


def _watch(tmp_path, pid=10, armed=False, locked=False):
    w = object.__new__(L.Watch)
    w.pid, w.fd, w.safe, w.actions = pid, 3, lambda f, d="": f(), 0
    w.brake_armed = lambda fd: armed
    w.locked = lambda: locked
    w.log = os.open(tmp_path / "actions.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    return w


def test_every_action_is_checked_first_and_written_before_it_is_done(tmp_path):
    done = []
    w = _watch(tmp_path)
    w.act(Node(10), 2, "press 7", lambda: done.append(1))
    assert done == [1] and w.actions == 1
    line = (tmp_path / "actions.jsonl").read_text()
    assert '"pid": 10' in line and "pb7" in line
    for kw, why in (({"armed": True}, "the brake"), ({"locked": True}, "locked")):
        with pytest.raises(L.Stop, match=why):
            _watch(tmp_path, **kw).act(Node(10), 2, "press", lambda: done.append(2))
    for node in (Node(11), Node(10, app_pid=11)):             # another instance's node, or its application
        with pytest.raises(L.Stop, match="not the launched instance"):
            w.act(node, 2, "press", lambda: done.append(3))
    assert done == [1] and len((tmp_path / "actions.jsonl").read_text().splitlines()) == 1


def test_an_unknown_lock_is_a_lock():
    class Bus:
        def call_sync(self, *a):
            from gi.repository import GLib
            raise GLib.Error("no answer")
    pytest.importorskip("gi")
    w = object.__new__(L.Watch)
    from gi.repository import Gio
    w.Gio, w.bus = Gio, Bus()
    assert w.locked() is True


def test_the_runner_gives_the_desktop_s_addresses_for_a_desktop_record_only(tmp_path, monkeypatch):
    env = {"DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/4242/bus", "XDG_RUNTIME_DIR": "/run/user/4242",
           "GBM_BACKEND": "dri", "SECRET_TOKEN": "x"}
    got = R.real_session("/run/user/4242/wayland-0", env)
    assert {k: got[k] for k in S} == S and got["GBM_BACKEND"] == "dri" and "SECRET_TOKEN" not in got
    assert R.RENDER == L.RENDER
    src = Path(R.__file__).read_text(encoding="utf-8")
    assert 'if rec["target"] == "desktop":                       # N157 4b (b)' in src
    assert src.count("real_session(display)") == 2                  # runs (N157) and plan sessions (N178, 18 Dec)
    assert 'real = rec["target"] == "desktop"\n    if real:                                             # the owner\'s own session' in src


def test_lib_run_real_mode_goes_to_lib_real_and_never_to_the_bench():
    src = (Path(L.__file__).parent / "lib_run.py").read_text(encoding="utf-8")
    i = src.index('    if a.mode == "real":')
    j = src.index("    if a.inside:")
    block = src[i:j]
    assert "lib_real.main(" in block and "benchmod" not in block and "prepare" not in block
    real = Path(L.__file__).read_text(encoding="utf-8")
    assert "p4_measure" not in real and "ei_input" not in real and "set_text_contents" not in real
