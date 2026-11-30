# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The bench's procedure runner (desk/bench/lib_run.py) on fake accessibles: anchors and announced popups (C790).
Needs gi (libatspi), as the bench does; skips where it is missing (the .venv, CI, the ports)."""
import pytest

pytest.importorskip("gi")
from desk.bench import a11y, lib_run  # noqa: E402


class Node:
    def __init__(self, role, ident="", name="", kids=(), shown=True, pid=7, path="/n"):
        self.role, self.ident, self.name, self.kids, self.shown = role, ident, name, list(kids), shown
        self.pid, self.path = pid, path

    def get_role_name(self):
        return self.role

    def get_accessible_id(self):
        return self.ident

    def get_name(self):
        return self.name

    def get_process_id(self):
        return self.pid

    def get_child_count(self):
        return len(self.kids)

    def get_child_at_index(self, i):
        return self.kids[i]


class Ev:
    def __init__(self, src, on):
        self.source, self.detail1 = src, on


def test_c790_an_anchor_may_be_the_whole_id_of_a_window_with_no_parent():
    field = Node("text", "QApplication.NewFileDialog.lineEdit")
    assert lib_run.matches(field, {"role": "text", "id_end": ".QApplication.NewFileDialog.lineEdit"}, "it", {})
    assert lib_run.matches(field, {"role": "text", "id_end": ".NewFileDialog.lineEdit"}, "it", {})
    assert not lib_run.matches(field, {"role": "text", "id_end": ".OtherDialog.lineEdit"}, "it", {})


def test_c790_an_announced_popup_is_searched_even_when_qt_calls_its_items_hidden(monkeypatch):
    monkeypatch.setattr(a11y, "apps", lambda: [])
    monkeypatch.setattr(lib_run, "showing", lambda n: n.shown)
    item = Node("menu item", "QApplication.Main#1.QMenuBar.file.file.new_menu", "Crea", shown=False)
    popup = Node("popup menu", "QApplication.ContextMenu", "Prog", [item], path="/p1")
    t = lib_run.Task(before=set(), portal_pid=0, listen=False)
    target = {"role": "menu item", "id_end": ".new_menu", "name": {"it": "Crea"}}
    assert t.find(target, "it", {}) is None                          # nothing announced yet
    t._on_showing(Ev(popup, 1))
    assert t.find(target, "it", {}) is item
    t._on_showing(Ev(popup, 0))                                       # closed: gone from the roots
    assert t.find(target, "it", {}) is None


def test_c790_only_popups_of_the_task_are_kept(monkeypatch):
    monkeypatch.setattr(a11y, "apps", lambda: [])
    t = lib_run.Task(before={5}, portal_pid=0, listen=False)
    t._on_showing(Ev(Node("popup menu", "QApplication.QMenu", pid=5, path="/x"), 1))       # a program from before
    t._on_showing(Ev(Node("check box", "QApplication.QMenu.QWidget", pid=7, path="/y"), 1))  # not a popup
    assert t.popups == {}
    t._on_showing(Ev(Node("popup menu", "QApplication.QMenu", pid=7, path="/z"), 1))
    assert list(t.popups) == [(7, "/z")]


def test_c791_a_submenu_of_kde_s_main_menu_is_opened_by_keys_counting_only_enabled_items(monkeypatch):
    """C791 (30 Nov, bench): Dolphin fills «Crea»'s submenu only when really shown; ShowMenu left it empty (0/3),
    Down to the item and Right opened it (3/3; D1 Dolphin 5/5). Qt skips disabled items and separators."""
    from gi.repository import Atspi
    monkeypatch.setattr(a11y, "apps", lambda: [])
    on = {Atspi.StateType.ENABLED, Atspi.StateType.VISIBLE}

    class St:
        def __init__(self, s):
            self.s = s

        def contains(self, x):
            return x in self.s
    taps = []
    monkeypatch.setitem(lib_run.KEYS, "kb", type("Kb", (), {"tap": lambda self, *k: taps.append(k)})())
    monkeypatch.setattr(lib_run.time, "sleep", lambda s: None)
    kids = [Node("menu item", "a.undo", "Annulla"), Node("separator"), Node("menu item", "a.find", "Filtro"),
            Node("menu item", "QApplication.Main#1.QMenuBar.file.file.new_menu", "Crea")]
    states = [set(), on, on, on]
    for n, s in zip(kids, states):
        n.get_state_set = (lambda s=s: St(s))
    menu = Node("popup menu", "QApplication.QMenu", "Prog", kids)
    rec = {}
    lib_run.act(kids[3], {"do": "open_menu"}, {}, rec, menu)
    assert taps == [("Down",), ("Down",), ("Right",)] and rec["via"].startswith("keys")
    taps.clear()                                                          # another popup: its own action, no keys
    other = Node("popup menu", "QApplication.ContextMenu", "Prog", kids)
    monkeypatch.setattr(lib_run.a11y, "do_action", lambda n, names: "ShowMenu")
    lib_run.act(kids[3], {"do": "open_menu"}, {}, rec, other)
    assert taps == [] and rec["via"] == "ShowMenu"
