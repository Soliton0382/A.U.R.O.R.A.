# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N152 version 1: from recorded demonstrations to drafts (desk/app/draft.py). The events are three real
recordings on the virtual bench with invented text (M336): Kate saved with Ctrl+S, Kate saved from the File menu,
KCalc computing 12+30 with Enter."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from desk import library_check  # noqa: E402
from desk.app import draft  # noqa: E402

FX = json.loads((Path(__file__).parent / "data" / "desk_demo_events.json").read_text(encoding="utf-8"))
KATE = {"name": "kate", "package": "kate", "exe": "/usr/bin/kate", "version": "4:25.12", "args": ["/x/nota.txt"]}
KCALC = {"name": "kcalc", "package": "kcalc", "exe": "/usr/bin/kcalc", "version": "4:25.12"}


def _steps(d):
    return [(s["do"], s.get("keys") or s.get("target", {}).get("id_end", "")) for s in d["procedure"]["steps"]]


def test_shortcut_save_is_a_flagged_key_step():
    d = draft.build(FX["A"], KATE, network=False)
    assert [s[0] for s in _steps(d)] == ["type", "key"]
    assert _steps(d)[1][1] == "Ctrl+S"
    assert d["examples"] == {"p1": "Ciao mondo"}
    assert any("scorciatoia" in f for f in d["flags"])


def test_menu_save_is_the_last_item_with_an_effect_and_no_double_step():
    d = draft.build(FX["B"], KATE, network=False)
    st = _steps(d)
    assert [s[0] for s in st] == ["type", "open_menu", "press"]
    # C789: a menu item anchored by its own last segment and its name (one action lives in many menus)
    assert [x["target"] for x in d["procedure"]["steps"][1:]] == [
        {"role": "menu item", "id_end": ".file", "name": {"it": "File"}},
        {"role": "menu item", "id_end": ".file_save", "name": {"it": "Salva"}, "offscreen_ok": True}]
    assert d["flags"] == [] and d["examples"] == {"p1": "Riga B"}


def test_calculator_keeps_what_was_typed_not_the_result():
    d = draft.build(FX["C"], KCALC, network=False)
    assert [s[0] for s in _steps(d)] == ["type", "key", "read"]
    assert d["examples"] == {"p1": "12+30"}
    assert any("tasto" in f for f in d["flags"])


def test_launch_paths_become_parameters_never_stored():
    d = draft.build(FX["A"], KATE, network=False)
    la = d["procedure"]["program"]["launch"]
    assert la["args"] == ["{f1}"] and d["procedure"]["params"]["f1"] == {"kind": "path"}
    assert "/x/nota.txt" not in json.dumps(d)


def test_with_a_network_every_write_leaves():
    d = draft.build(FX["B"], KATE, network=True)
    assert {s["class"] for s in d["procedure"]["steps"] if s["do"] != "open_menu"} == {"esce"}


@pytest.mark.parametrize("key,prog", [("A", KATE), ("B", KATE), ("C", KCALC)])
def test_drafts_are_valid_personal_procedures(tmp_path, key, prog):
    d = draft.build(FX[key], prog, network=False)
    proc = dict(d["procedure"], id=f"per:linux/{prog['name']}/prova")
    f = tmp_path / "linux" / prog["name"] / "prova.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(proc, ensure_ascii=False))
    assert library_check.check(f, tmp_path, ns="per") == []
    assert library_check.check(f, tmp_path, ns="gen") != []           # never valid as a general procedure


def test_an_unknown_version_only_in_personal(tmp_path):
    d = draft.build(FX["C"], dict(KCALC, version=""), network=False)
    assert d["procedure"]["program"]["versions"]["min"] == "sconosciuta"
    proc = dict(d["procedure"], id="gen:linux/kcalc/prova")
    f = tmp_path / "linux" / "kcalc" / "prova.json"
    f.parent.mkdir(parents=True)
    f.write_text(json.dumps(proc, ensure_ascii=False))
    assert any("unknown version" in e for e in library_check.check(f, tmp_path, ns="gen"))


def test_a_long_text_is_never_an_example():
    ev = [dict(e) for e in FX["A"]]
    long = "x" * 300
    for e in ev:
        if e["kind"] == "Object:TextChanged" and e.get("text_after"):
            e["text_after"] = long
    d = draft.build(ev, KATE, network=False)
    assert d["examples"] == {} and any("testo lungo" in f for f in d["flags"])


def test_a_file_name_as_anchor_is_flagged():
    t, flags = draft.target({"role": "push button", "name": "relazione-2026.pdf", "id": ""}, "it")
    assert t == {"role": "push button", "name": {"it": "relazione-2026.pdf"}} and flags


def test_qml_ids_are_not_anchors():
    assert draft.id_end("QApplication.MainWindow#1.PageRow_QMLTYPE_8_QML_144.Foo") == ""
    assert draft.id_end("QApplication.MainWindow#1.KCalculator.pbEqual") == ".KCalculator.pbEqual"


DOLPHIN = {"name": "dolphin", "package": "dolphin", "exe": "/usr/bin/dolphin", "version": "4:25.12",
           "args": ["--new-window", "/x/lavoro"]}


def test_dolphin_menu_button_submenu_dialog_and_enter():
    ev = json.loads((Path(__file__).parent / "data" / "desk_demo_dolphin.json").read_text(encoding="utf-8"))
    d = draft.build(ev, DOLPHIN, network=False)
    st = [(s["do"], s.get("target", {}).get("name", {}).get("it") or s.get("target", {}).get("id_end", "")
           or s.get("keys")) for s in d["procedure"]["steps"]]
    assert st[0] == ("key", "F10")                          # C791: KDE's «Apri menu» has no action; F10 opens it
    assert any("F10" in f for f in d["flags"])
    assert st[1] == ("open_menu", "Crea") and d["procedure"]["steps"][1]["target"]["id_end"] == ".new_menu"
    assert st[2] == ("press", "Cartella...")
    assert st[3][0] == "type" and d["examples"] == {"p1": "Ricette"}     # not the dialog's own «Nuova cartella»
    assert st[4] == ("key", "Enter") and any("dialogo chiuso" in f for f in d["flags"])
    assert d["procedure"]["program"]["launch"]["args"] == ["--new-window", "{f1}"]


def test_c791_kde_main_menu_button_reported_as_a_plain_button_opens_by_f10():
    """C791 (30 Nov, bench): Qt reports Dolphin's «Apri menu» as a plain «button» with no action (grab_focus refused,
    Space/Enter 0/3, F10 3/3). Its name change right before the popup makes it the opener; the draft writes F10."""
    ev = json.loads((Path(__file__).parent / "data" / "desk_demo_dolphin.json").read_text(encoding="utf-8"))
    ev = [dict(e, role="button") if e.get("role") == "button menu" else e for e in ev]
    st = draft.build(ev, DOLPHIN, network=False)["procedure"]["steps"]
    assert (st[0]["do"], st[0].get("keys")) == ("key", "F10") and "target" not in st[0]
    assert st[1]["do"] == "open_menu" and st[1]["target"]["id_end"] == ".new_menu"
    cl = library_check.CLASSES
    assert cl.index(st[0]["class"]) >= cl.index(library_check.computed_class(st[0], False))   # not refused by the check


def test_a_protected_field_leaves_only_a_note():
    ev = [dict(e) for e in FX["A"]]
    ev.insert(3, {"t": ev[3]["t"], "kind": "Suppressed", "detail": "", "path": "", "role": "", "name": "", "id": "",
                  "top": "", "top_role": ""})
    d = draft.build(ev, KATE, network=False)
    assert any("campo protetto" in f for f in d["flags"])
    assert "Suppressed" not in json.dumps(d["procedure"])


def test_secret_names_are_recognised():
    pytest.importorskip("gi")
    from desk.app import recorder
    for name in ("Password:", "Codice OTP", "PIN", "IBAN", "Frase segreta", "Codice fiscale"):
        assert recorder.SECRET_NAME.search(name), name
    for name in ("Nome", "a.txt", "Pinguino", "Ricette"):
        assert not recorder.SECRET_NAME.search(name), name


def test_no_text_events_are_asked_while_a_password_field_has_the_focus():
    """C745: Qt sends a password field's characters in text-changed; the recorder stops asking for them while such a
    field is focused (a toolkit emits only what someone listens to) and asks again when the focus leaves it."""
    pytest.importorskip("gi")
    from types import SimpleNamespace
    from desk.app import recorder
    calls = []
    r = recorder.Recorder("unix:x", ":1.9", "/frame")
    r.conn = SimpleNamespace(call_sync=lambda *a: calls.append(a[3]))
    roles = {"/pw": {"role": "password text", "name": "Password"}, "/user": {"role": "text", "name": "Nome"}}
    r.app = SimpleNamespace(info=lambda p: roles[p], top=lambda p: {"path": "/frame", "role": "frame"})
    r.started = __import__("time").monotonic()
    r.tops_at_start = {"/frame"}
    focus = lambda path: r._handle(1.0, ":1.9", "Object", "StateChanged", path, SimpleNamespace(unpack=lambda: ("focused", 1, 0, 0, {})))  # noqa: E731
    focus("/user")
    assert calls == [] and r.text_on
    focus("/pw")
    assert calls == ["DeregisterEvent"] and not r.text_on
    focus("/pw")
    assert calls == ["DeregisterEvent"]                                   # asked once
    focus("/user")
    assert calls == ["DeregisterEvent", "RegisterEvent"] and r.text_on
    assert r.counters["text_paused"] == 1
    assert not any(e.get("name") == "Password" for e in r.events)        # the field itself never kept


def test_c792_events_nothing_uses_are_dropped_before_any_question_and_the_lag_is_counted():
    """C792 (30 Nov): on the owner's desktop the recorder fell behind 1926 events and asked about menu items Qt had
    already destroyed. Object events neither the draft nor the recorder uses are dropped before a question; the lag
    and the D-Bus error names (never a path) are counted."""
    pytest.importorskip("gi")
    import time
    from types import SimpleNamespace
    from desk.app import recorder
    asked = []
    r = recorder.Recorder("unix:x", ":1.9", "/frame")
    r.app = SimpleNamespace(info=lambda p: asked.append(p) or {"role": "list item", "name": "a"},
                            top=lambda p: {"path": "/frame", "role": "frame"}, errors={})
    r.started = time.monotonic()
    r.tops_at_start = {"/frame"}
    body = lambda *u: SimpleNamespace(unpack=lambda: u)                   # noqa: E731
    for member, detail in (("StateChanged", "visible"), ("StateChanged", "selected"), ("ChildrenChanged", "add"),
                           ("SelectionChanged", ""), ("PropertyChange", "accessible-description")):
        r._handle(time.monotonic() - 0.4, ":1.9", "Object", member, "/x", body(detail, 1, 0, 0, {}))
    assert asked == [] and r.counters["unused_dropped"] == 5
    r._handle(time.monotonic(), ":1.9", "Object", "StateChanged", "/y", body("showing", 1, 0, 0, {}))
    assert asked == ["/y"]                                                # what the draft uses is still asked
    assert r.counters["lag_max_ms"] >= 400


def test_c792d_a_failed_question_is_never_cached_so_it_hides_nothing_later():
    """C792d (30 Nov): one UnknownObject on an ancestor, cached as role «?», made 615 later events of the owner's
    teaching look like an unknown window. A failure is counted and asked again next time. Invented paths."""
    pytest.importorskip("gi")
    from types import SimpleNamespace
    from gi.repository import Gio
    from desk.app import recorder
    menu_item = next(k for k, v in recorder.ROLE_NAMES.items() if v == "menu item")
    failed = []

    def call_sync(bus, path, iface, method, params, *rest):
        if method == "GetRole" and path == "/m" and not failed:
            failed.append(1)
            raise Gio.DBusError.new_for_dbus_error("org.freedesktop.DBus.Error.UnknownObject", "not yet")
        if method == "GetRole":
            return SimpleNamespace(unpack=lambda: (menu_item,))
        if method == "GetState":
            return SimpleNamespace(unpack=lambda: ([0, 0],))
        prop = params.unpack()[1]
        val = {"Name": "Nuovo", "AccessibleId": "m", "Parent": (":1.9", "/org/a11y/atspi/accessible/root")}[prop]
        return SimpleNamespace(unpack=lambda: (val,))
    app = recorder.App(SimpleNamespace(call_sync=call_sync), ":1.9")
    assert app.info("/m")["role"] == "?" and app.errors == {"org.freedesktop.DBus.Error.UnknownObject": 1}
    assert app.info("/m")["role"] == "menu item" and app.top("/m")["name"] == "Nuovo"


def test_c745_a_qt_program_is_never_asked_for_its_typing_and_a_field_is_read_when_left():
    """C745 part 3 (owner, 30 Nov: option A, a limit chosen for privacy): a Qt program's text-changed is never asked
    nor delivered (the bus's rules name the other members only); a plain field's text is read once as the focus
    leaves it, a protected field never; the draft gets the typed value. Invented field names and values."""
    pytest.importorskip("gi")
    from types import SimpleNamespace
    from desk.app import recorder
    calls, rules = [], []

    def call_sync(*a):
        calls.append((a[3], str(a[4])))
        if a[3] == "AddMatch":
            rules.append(a[4].unpack()[0])
    texts = {"/user": "", "/pw": ""}
    roles = {"/pw": {"role": "password text", "name": "Password", "editable": True},
             "/user": {"role": "text", "name": "Nome", "id": "f.nome", "editable": True, "read_only": False},
             "/ok": {"role": "button", "name": "Accedi"}}
    fake_app = SimpleNamespace(info=lambda p: roles[p], top=lambda p: {"path": "/frame", "role": "frame"},
                               children=lambda p: ["/frame"], toolkit=lambda: "Qt", text=lambda p: texts[p], text_or_none=lambda p: texts[p],
                               focused=lambda top: "/user")         # already in focus at start: no focus event
    r = recorder.Recorder("unix:x", ":1.9", "/frame")
    monkey = pytest.MonkeyPatch()
    monkey.setattr(recorder, "connect", lambda addr: SimpleNamespace(call_sync=call_sync, add_filter=lambda f: None))
    monkey.setattr(recorder, "App", lambda conn, bus: fake_app)
    monkey.setattr(recorder, "QT_NO_TYPING", True)                 # off by default (C789): the path itself tested
    try:
        r.start()
    finally:
        monkey.undo()
    asked = [c[1] for c in calls if c[0] == "RegisterEvent"]
    assert r.no_text and not any("text-changed" in a for a in asked) and len(asked) == len(recorder.EVENTS) - 1
    obj = [x for x in rules if "Event.Object" in x]
    assert obj and all("member=" in x for x in obj) and not any("TextChanged" in x for x in rules)
    focus = lambda path, t: r._handle(t, ":1.9", "Object", "StateChanged", path, SimpleNamespace(unpack=lambda: ("focused", 1, 0, 0, {})))  # noqa: E731
    texts["/user"] = "Ricette"                                            # typed: never seen as it is typed
    r._handle(r.started + 1.5, ":1.9", "Object", "TextChanged", "/pw", SimpleNamespace(unpack=lambda: ("insert", 0, 3, "abc", {})))
    assert r.counters["qt_text_arrived"] == 1 and not any(e.get("kind") == "Suppressed" for e in r.events)
    focus("/pw", 2.0 + r.started)                                          # leaves Nome: read once
    texts["/pw"] = "segreto"
    focus("/ok", 3.0 + r.started)
    read = [e for e in r.events if e.get("detail") == "insert:read"]
    assert [(e["path"], e["text_after"]) for e in read] == [("/user", "Ricette")] and r.counters["text_read"] == 1
    assert "segreto" not in json.dumps(r.events) and "segreto" not in json.dumps(r.texts)
    assert not any(c[0] in ("RegisterEvent", "DeregisterEvent") and "text-changed" in c[1] for c in calls)
    d = draft.build(r.events, KATE, network=False)
    assert d["examples"] == {"p1": "Ricette"} and any(s["do"] == "type" for s in d["procedure"]["steps"])


def test_c745_a_gtk_program_is_still_asked_for_its_typing():
    pytest.importorskip("gi")
    from types import SimpleNamespace
    from desk.app import recorder
    calls = []
    fake_app = SimpleNamespace(children=lambda p: ["/frame"], toolkit=lambda: "GTK", focused=lambda top: "")
    r = recorder.Recorder("unix:x", ":1.9", "/frame")
    monkey = pytest.MonkeyPatch()
    monkey.setattr(recorder, "connect", lambda addr: SimpleNamespace(call_sync=lambda *a: calls.append(str(a[4])), add_filter=lambda f: None))
    monkey.setattr(recorder, "App", lambda conn, bus: fake_app)
    try:
        r.start()
    finally:
        monkey.undo()
    assert not r.no_text and any("text-changed" in c for c in calls)
    assert any(x.endswith(f"sender=':1.9'") and "Event.Object" in x for x in r.match_rules())


def test_c788_a_draft_s_name_is_made_valid_never_refused_after_the_demonstration(tmp_path, monkeypatch):
    """C788 (30 Nov): a name with capitals and «_» made save_draft raise after the raw events were gone: the teaching
    was lost without a word. The name is made valid; the app keeps the demonstration and asks again on any refusal.
    Invented names."""
    from desk.app import store
    assert store.slug("Avvio_Win11_Apertura_PS") == "avvio-win11-apertura-ps"
    assert store.slug("  Città: prova #2 ") == "citta-prova-2" and store.slug("org.remmina.Remmina") == "org-remmina-remmina"
    assert store.slug("___") == "" and len(store.slug("x" * 90)) == 60
    for typed in ("Avvio_Win11_Apertura_PS", "Città: prova #2", "x" * 90):
        assert store.NAME.match(store.slug(typed))
    with pytest.raises(ValueError):
        store.draft_path("linux", "kate", store.slug("___"))              # nothing left: refused, the app asks again
    src = (Path(__file__).resolve().parents[1] / "desk" / "app" / "aurora_desk.py").read_text(encoding="utf-8")
    body = src[src.index("    def finish(self)"):src.index("    def put_back(self)")]
    assert "while True:" in body and "except (ValueError, OSError)" in body and "store.slug(typed)" in body


def test_c745_a_qt_password_field_taking_the_focus_makes_the_app_warn_once(tmp_path):
    """C745 (owner, 30 Nov: «lasciamo la decisione all'utente»): Qt programs are asked for their typing again (the
    no-typing path off, C789); when a protected field of a Qt program takes the focus the recorder writes a
    content-free file the app watches, once; never for GTK. Invented names."""
    pytest.importorskip("gi")
    from types import SimpleNamespace
    from desk.app import recorder
    assert recorder.QT_NO_TYPING is False
    roles = {"/pw": {"role": "password text", "name": "Password"}, "/user": {"role": "text", "name": "Nome"}}
    for kit, want in (("Qt", True), ("GTK", False)):
        warn = tmp_path / f"{kit}.warn"
        r = recorder.Recorder("unix:x", ":1.9", "/frame", str(warn))
        monkey = pytest.MonkeyPatch()
        monkey.setattr(recorder, "connect", lambda addr: SimpleNamespace(call_sync=lambda *a: None, add_filter=lambda f: None))
        monkey.setattr(recorder, "App", lambda conn, bus: SimpleNamespace(
            children=lambda p: ["/frame"], toolkit=lambda: kit, focused=lambda top: "", info=lambda p: roles[p],
            top=lambda p: {"path": "/frame", "role": "frame"}))
        try:
            r.start()
        finally:
            monkey.undo()
        assert not r.no_text and r.counters["text_events_asked"]
        focus = lambda path: r._handle(r.started + 1, ":1.9", "Object", "StateChanged", path, SimpleNamespace(unpack=lambda: ("focused", 1, 0, 0, {})))  # noqa: E731
        focus("/user")
        assert not warn.exists()
        focus("/pw")
        assert warn.exists() is want and (not want or warn.read_text() == "1")
        if want:
            warn.unlink()
            focus("/user"); focus("/pw")
            assert not warn.exists()                                      # once per recording
    src = (Path(__file__).resolve().parents[1] / "desk" / "app" / "aurora_desk.py").read_text(encoding="utf-8")
    assert "ti sconsiglio" in src and "a tuo rischio" in src and '"--warn", str(self.warn)' in src


def test_c792f_the_empty_space_s_menu_clears_the_selection_first_an_item_s_menu_does_not():
    """C792f (1 Dec, bench 0/5 → 5/5): a folder just made stays selected, so Shift+F10 opened the folder's menu, not the
    empty space's the owner had shown; Esc first clears the selection. An item's own menu keeps its selection."""
    def menu(crea_id):
        steps, flags = [], []
        pm = {"top": None, "opener": {"context": True, "view": None}, "closed": 1.0,
              "ancestors": [{"role": "menu item", "id": "QApplication.DolphinContextMenu" + crea_id, "name": "Crea"}],
              "item": {"role": "menu item", "id": "QApplication.DolphinContextMenu.QAction", "name": "File di testo..."}}
        draft._emit_menu(pm, steps, "it", flags, "scrive in locale")
        return [(s["do"], s.get("keys")) for s in steps]
    assert menu(".new_menu")[:2] == [("key", "Esc"), ("key", "Shift+F10")]
    assert menu(".DolphinNewFileMenu")[0] == ("key", "Shift+F10")



def test_c808_launch_arguments_other_than_bare_flags_are_never_stored():
    """C808 (audit 1 Dec): /proc/<pid>/cmdline may hold --password=…, a URL with a token, a home path."""
    ev = json.loads((Path(__file__).parent / "data" / "desk_demo_dolphin.json").read_text(encoding="utf-8"))
    prog = dict(DOLPHIN, args=["--new-window", "--password=segreto", "https://h.example/?token=abc", "-b", "/x/y"])
    d = draft.build(ev, prog, network=False)
    text = json.dumps(d)
    assert "segreto" not in text and "token=abc" not in text and "/x/y" not in text
    assert d["procedure"]["program"]["launch"]["args"] == ["--new-window", "{a1}", "{a2}", "-b", "{f1}"]
    assert d["procedure"]["params"]["a1"] == {"kind": "text", "max": 400}


def test_c809_a_password_field_focused_when_recording_starts_is_paused_and_warned(tmp_path):
    """C809 (audit 1 Dec): no focus event comes for the field focused at the start; Qt would send its characters for
    as long as it kept the focus. Invented names."""
    pytest.importorskip("gi")
    from types import SimpleNamespace
    from desk.app import recorder
    calls = []
    warn = tmp_path / "qt.warn"
    r = recorder.Recorder("unix:x", ":1.9", "/frame", str(warn))
    monkey = pytest.MonkeyPatch()
    monkey.setattr(recorder, "connect", lambda addr: SimpleNamespace(call_sync=lambda *a: calls.append(a[3]),
                                                                    add_filter=lambda f: None))
    monkey.setattr(recorder, "App", lambda conn, bus: SimpleNamespace(
        children=lambda p: ["/frame"], toolkit=lambda: "Qt", focused=lambda top: "/pw",
        info=lambda p: {"role": "password text", "name": "Password"}, top=lambda p: {"path": "/frame", "role": "frame"}))
    try:
        r.start()
    finally:
        monkey.undo()
    assert "DeregisterEvent" in calls and calls.index("DeregisterEvent") > calls.index("RegisterEvent") and not r.text_on and r.counters["secret_at_start"] == 1
    assert warn.read_text() == "1" and r.counters["warned"] == 1
