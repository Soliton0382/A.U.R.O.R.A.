# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 5: the plan executor's contract (desk/bench/lib_plan.execute, design v2 F2/F10), on lines from a real
plan_record signed by the verifier; the app read again from fake elements and fake nodes (no AT-SPI)."""
import copy
import json
import os
import shutil
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from desk import element_table, verifier as V
from desk.bench import lib_plan as LP

LIB = Path(__file__).resolve().parents[1] / "desk" / "library"
UID, OWNER, EDITOR = 997, 1000, "/usr/bin/kate"
FRAME = (0, 0, 1000, 800)
RAW = [{"role": "entry", "name": "Titolo", "x": 10, "y": 10, "w": 200, "h": 20, "value": "Relazione"},
       {"role": "push button", "name": "Grassetto", "x": 300, "y": 10, "w": 40, "h": 20},
       {"role": "push button", "name": "Corsivo", "x": 350, "y": 10, "w": 40, "h": 20}]


def approved(tmp_path, plan: str) -> dict:
    """The plan_record root signs for `plan` on RAW (verifier → phone → record)."""
    key, phone = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    lib = tmp_path / "library"
    shutil.copytree(LIB, lib)
    v = V.Verifier(library=lib, signed={}, key=key, aurora_uid=UID, home=tmp_path, allowed=[tmp_path],
                   log_path=tmp_path / "v.log", app_key=phone.public_key(), clock=lambda: 1.8e9, runner_uid=OWNER,
                   plan_apps=[EDITOR], machine="pc", proc_info=lambda pid: (EDITOR, OWNER))
    t = v.table_put(OWNER, 4242, FRAME, copy.deepcopy(RAW))
    a = v.plan_request(UID, t["table_id"], plan)
    assert a["status"] == "approve", a
    run = v.plan_answer(UID, json.loads(a["r"])["number"], phone.sign(a["r"], ec.ECDSA(hashes.SHA256())))
    return json.loads(run["record"][0])


class App:
    """The app as AT-SPI would show it: raw elements and their nodes; actions recorded."""

    def __init__(self, raw):
        self.raw, self.done, self.reads = copy.deepcopy(raw), [], 0

    def read(self):
        self.reads += 1
        return copy.deepcopy(self.raw), [f"node:{e['name']}" for e in self.raw]

    def act(self, cmd, node):
        self.done.append((cmd.verb, node, cmd.text))


def go(rec, app, **kw):
    table = element_table.build("kate", 4242, FRAME, copy.deepcopy(RAW))
    assert element_table.digest(EDITOR, 4242, table) == rec["table_sha256"]    # the runner's copy is root's table
    return LP.execute(rec["lines"], table, app.read, app.act, sleep=lambda s: None, **kw)


def test_the_approved_lines_run_on_the_same_elements(tmp_path):
    rec = approved(tmp_path, 'type #1 "Relazione \\"mensile\\""\npress #2\nsay "fatto"\ndone "ok"\npress #3')
    app = App(RAW)
    out = go(rec, app)
    assert out == {"state": "done", "said": ["fatto", "ok"]}
    assert app.done == [("type", "node:Titolo", 'Relazione "mensile"'), ("press", "node:Grassetto", "")]  # not #3


@pytest.mark.parametrize("change, why", [
    (lambda r: r[1].update(name="Elimina"), "name changed"),
    (lambda r: r[1].update(x=500), "moved"),
    (lambda r: r[1].update(enabled=False), "enabled or disabled"),
    (lambda r: r.append({"role": "push button", "name": "OK", "x": 1, "y": 1, "w": 9, "h": 9, "layer": "dialog"}),
     "new dialog"),
    (lambda r: r.append(dict(r[1])), "gone"),                       # two alike: ambiguous, never acts
])
def test_a_changed_window_stops_the_plan_before_acting(tmp_path, change, why):
    rec = approved(tmp_path, "press #2")
    app = App(RAW)
    change(app.raw)
    out = go(rec, app)
    assert out["state"] == "stopped" and why in out["why"], out
    assert app.done == []


def test_a_tampered_line_or_identity_stops_everything(tmp_path):
    rec = approved(tmp_path, 'press #2\ntype #1 "x"')
    bad = copy.deepcopy(rec)
    bad["lines"][1]["cmd"] = 'type #1  "x"'                         # does not print back to itself
    assert "read back" in go(bad, App(RAW))["why"]
    bad = copy.deepcopy(rec)
    bad["lines"][0]["identity"][1] = "Corsivo"
    app = App(RAW)
    assert "not the element root approved" in go(bad, app)["why"] and app.done == []
    bad = copy.deepcopy(rec)
    bad["lines"][0]["cmd"] = "key ctrl+s"
    assert go(bad, App(RAW))["state"] == "stopped"


def test_the_class_is_recomputed_live_and_never_rises(tmp_path):
    rec = approved(tmp_path, "press #2")
    lowered = copy.deepcopy(rec)
    lowered["lines"][0]["class"] = "legge"                          # approved lower than a press is
    app = App(RAW)
    out = go(lowered, app)
    assert out["state"] == "stopped" and "approved «legge»" in out["why"] and app.done == []


def test_waits_and_the_run_are_capped(tmp_path):
    rec = approved(tmp_path, "wait 10000\nwait 10000\nwait 10000\npress #2")
    extra = copy.deepcopy(rec)
    extra["lines"].insert(0, {"cmd": "wait 10", "class": "legge", "element": None, "identity": None})
    assert "waiting" in go(extra, App(RAW))["why"]
    t = [0.0]

    def clock():
        t[0] += 50.0
        return t[0]
    out = LP.execute(rec["lines"], element_table.build("kate", 4242, FRAME, copy.deepcopy(RAW)), App(RAW).read,
                     App(RAW).act, sleep=lambda s: None, clock=clock, run_s=120)
    assert out["state"] == "stopped" and "longer than 120" in out["why"]


def test_an_action_that_fails_or_the_brake_stops_it(tmp_path):
    rec = approved(tmp_path, "press #2\npress #3")
    app = App(RAW)

    def boom(cmd, node):
        raise RuntimeError("no press action")
    out = LP.execute(rec["lines"], element_table.build("kate", 4242, FRAME, copy.deepcopy(RAW)), app.read, boom,
                     sleep=lambda s: None)
    assert out["state"] == "stopped" and "no press action" in out["why"]
    out = go(rec, App(RAW), braked=lambda: True)
    assert out == {"state": "stopped", "why": "the brake", "said": []}


class FakePtr:
    def __init__(self, kwin, drift=0.0, hand=None):
        self.kwin, self.drift, self.hand, self.clicks, self.path = kwin, drift, hand, 0, []

    def glide(self, x, y, watch=None):
        mid = (x / 2, y / 2)
        self.kwin.cursor = {"x": mid[0], "y": mid[1]} if self.hand is None else self.hand
        if watch is not None:
            watch([mid])                                 # half way: the brake looks
        self.path.append((x, y))
        self.kwin.cursor = {"x": x + self.drift, "y": y}
        if watch is not None:
            watch([mid, (x, y)])

    def click(self):
        self.clicks += 1


class FakeKWin:
    def __init__(self, windows):
        self.windows, self.cursor = windows, {"x": 0, "y": 0}

    def read(self):
        return {"windows": self.windows, "cursor": self.cursor}, 0.01


class FakeA11y:
    @staticmethod
    def _box(node, coord):
        return (300, 10, 40, 20)


def pointer_act(windows, drift=0.0, hand=None):
    kwin = FakeKWin(windows)
    ptr = FakePtr(kwin, drift, hand)
    return LP._pointer_act(ptr, FakeA11y, kwin, 4242), ptr


def test_the_pointer_clicks_at_the_element_moved_by_the_window_s_origin():
    act, ptr = pointer_act([{"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563], "active": True},
                            {"pid": 7, "normal": True, "client": [0, 0, 10, 10]}])
    act(LP.act_commands.Command("press", element=2), NODE)
    assert ptr.path == [(100 + 300 + 20, 50 + 10 + 10)] and ptr.clicks == 1


def test_no_click_when_the_cursor_is_not_on_the_target_or_the_window_is_unclear():
    act, ptr = pointer_act([{"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563], "active": True}], drift=5)
    with pytest.raises(RuntimeError, match="not on the target|someone moved the mouse"):
        act(LP.act_commands.Command("press", element=2), NODE)
    assert ptr.clicks == 0
    for wins in ([], [{"pid": 4242, "normal": True, "client": [0, 0, 1, 1]}] * 2):
        act, ptr = pointer_act(wins)
        with pytest.raises(RuntimeError, match="window not found once"):
            act(LP.act_commands.Command("press", element=2), NODE)
        assert ptr.clicks == 0 and ptr.path == []


def test_a_hand_on_the_mouse_during_the_glide_stops_the_plan_before_any_click():
    act, ptr = pointer_act([{"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563], "active": True}], hand={"x": 900, "y": 20})
    with pytest.raises(RuntimeError, match="someone moved the mouse"):
        act(LP.act_commands.Command("press", element=2), NODE)
    assert ptr.clicks == 0 and ptr.path == []


def test_c1016_focus_never_clicks_in_pointer_mode(monkeypatch):
    seen = []
    monkeypatch.setattr(LP, "_act", lambda cmd, node: seen.append(cmd.verb))
    act, ptr = pointer_act([{"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563], "active": True}])
    act(LP.act_commands.Command("focus", element=2), "node")
    assert ptr.clicks == 0 and ptr.path == [] and seen == ["focus"]


class FakeAcc:
    def __init__(self, role, parent=None):
        self.role, self.parent = role, parent

    def get_role_name(self):
        return self.role

    def get_parent(self):
        return self.parent


NODE = FakeAcc("push button", FakeAcc("filler", FakeAcc("frame", FakeAcc("application"))))


def test_review9_no_pointer_in_a_dialog_or_a_menu_or_an_unreadable_window():
    for top in ("dialog", "popup menu", "window"):
        node = FakeAcc("push button", FakeAcc(top, FakeAcc("application")))
        act, ptr = pointer_act([{"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563], "active": True}])
        with pytest.raises(RuntimeError, match="main window"):
            act(LP.act_commands.Command("press", element=2), node)
        assert ptr.clicks == 0 and ptr.path == []
    act, ptr = pointer_act([{"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563], "active": True}])
    with pytest.raises(RuntimeError, match="main window"):
        act(LP.act_commands.Command("press", element=2), FakeAcc("push button"))     # no parent: unreadable


def test_review4_no_click_when_another_window_is_over_the_target_or_the_app_is_not_active():
    app = {"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563], "active": True}
    over = {"pid": 777, "normal": True, "client": [0, 0, 1280, 800], "frame": [0, 0, 1280, 800], "active": False,
            "caption": "Altro"}
    for wins, why in (([app, over], "another window is over"),
                      ([dict(app, active=False)], "not the active one"),
                      ([app, dict(over, minimized=True)], None),       # a minimized window over it does not count
                      ([app, dict(over, onCurrent=False)], None)):     # nor one on another desktop
        act, ptr = pointer_act(wins)
        if why is None:
            act(LP.act_commands.Command("press", element=2), NODE)
            assert ptr.clicks == 1
        else:
            with pytest.raises(RuntimeError, match=why):
                act(LP.act_commands.Command("press", element=2), NODE)
            assert ptr.clicks == 0


def test_review5_the_gate_stops_on_the_brake_and_on_a_locked_or_unknown_screen():
    import os
    r, w = os.pipe()
    try:
        g = LP.Gate(r)
        assert g() == ""
        os.close(w)                                                    # root closed its end
        w = None
        assert g() == "the brake"
    finally:
        os.close(r)
        if w is not None:
            os.close(w)
    assert LP.Gate(lock=True, locked=lambda: True)().startswith("the screen is locked")
    assert LP.Gate(lock=True, locked=lambda: False)() == ""
    assert LP.Gate(lock=False, locked=lambda: True)() == ""           # the bench: no lock to ask


def test_review5_execute_stops_with_the_gate_s_words_before_the_first_action(tmp_path):
    app = App(RAW)
    out = go(approved(tmp_path, "press #2"), app, braked=lambda: "the screen is locked (or its state is not known)")
    assert out["state"] == "stopped" and "screen is locked" in out["why"] and app.done == []


def test_review5_no_click_when_the_gate_closes_between_the_glide_and_the_button():
    kwin = FakeKWin([{"pid": 4242, "normal": True, "client": [100, 50, 800, 533], "frame": [100, 20, 800, 563],
                      "active": True}])
    ptr = FakePtr(kwin)
    act = LP._pointer_act(ptr, FakeA11y, kwin, 4242, gate=lambda: "the brake")
    with pytest.raises(RuntimeError, match="the brake"):
        act(LP.act_commands.Command("press", element=2), NODE)
    assert ptr.clicks == 0


def test_review8_on_a_real_desktop_the_app_gets_empty_settings_and_types_only_into_empty_fields(tmp_path):
    env, cwd = LP.app_env({"HOME": "/home/x", "XDG_CONFIG_HOME": "/home/x/.config"}, tmp_path, True, "/home/x")
    for k in ("CONFIG", "DATA", "STATE", "CACHE"):
        d = Path(env[f"XDG_{k}_HOME"])
        assert d.is_dir() and not any(d.iterdir()) and str(d).startswith(str(tmp_path))
    assert cwd.startswith(str(tmp_path))
    assert LP.app_env({"A": "1"}, tmp_path / "x", False, "/bench/home") == ({"A": "1"}, "/bench/home")
    done = []
    act = LP.empty_only(lambda c, n: done.append(c.verb), lambda node: node)
    with pytest.raises(RuntimeError, match="not empty"):
        act(LP.act_commands.Command("type", element=1, text="x"), "already here")
    act(LP.act_commands.Command("type", element=1, text="x"), "")
    act(LP.act_commands.Command("press", element=2), "anything")
    assert done == ["type", "press"]


def test_desktop_target_without_the_runner_s_addresses_nothing_starts(tmp_path, monkeypatch):
    # C1054: _Desktop writes the desktop's three addresses into os.environ; monkeypatch puts the real ones back,
    # otherwise every later test (systemd-run --user in test_longrun_meter) talked to /run/user/1
    for k in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS"):
        monkeypatch.setenv(k, os.environ.get(k, ""))
    with pytest.raises(RuntimeError, match="addresses are missing"):
        LP._Desktop(tmp_path, environ={"HOME": "/home/x", "N157_REAL_WAYLAND": "wayland-0"})
    d = LP._Desktop(tmp_path, environ={"HOME": "/home/x", "N157_REAL_WAYLAND": "wayland-0",
                                       "N157_REAL_BUS": "unix:path=/run/user/1/bus", "N157_REAL_RUNTIME": "/run/user/1"})
    env = d.wenv(LANG="it_IT.UTF-8")
    assert env["WAYLAND_DISPLAY"] == "wayland-0" and env["LANG"] == "it_IT.UTF-8" and "N152_BENCH" not in env
