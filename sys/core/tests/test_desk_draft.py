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
    assert st[1][1].endswith(".QMenuBar.file") and st[2][1].endswith(".file_save")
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
    assert st[0] == ("open_menu", "Apri menu")               # the menu button touched right before the popup
    assert st[1][0] == "open_menu" and st[1][1].endswith(".new_menu")
    assert st[2] == ("press", "Cartella...")
    assert st[3][0] == "type" and d["examples"] == {"p1": "Ricette"}     # not the dialog's own «Nuova cartella»
    assert st[4] == ("key", "Enter") and any("dialogo chiuso" in f for f in d["flags"])
    assert d["procedure"]["program"]["launch"]["args"] == ["--new-window", "{f1}"]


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
