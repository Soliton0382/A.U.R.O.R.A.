# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 2: the numbered element table (desk/element_table.py, adapted from third-party MIT code) and the AT-SPI reader
(desk/app/a11y_table.py) on fake nodes — never on the owner's session."""
import pytest

from desk import element_table as T
from desk.app import a11y_table as R

FRAME = (100, 50, 800, 600)


def el(role, name="", x=120, y=60, w=40, h=20, **k):
    return {"role": role, "name": name, "x": x, "y": y, "w": w, "h": h, **k}


def test_numbers_layers_and_actionable_first_and_drops_what_is_off_the_window():
    raw = [el("label", "Titolo"), el("push button", "Salva", x=500), el("menu item", "Apri", layer="menu"),
           el("push button", "Fuori", x=2000), el("push button", "Spento", enabled=False)]
    t = T.build("kate", 42, FRAME, raw)
    roles = [(e["role"], e.get("name")) for e in t.elements.values()]
    assert roles[0] == ("menu item", "Apri") and roles[1] == ("push button", "Salva")
    assert ("push button", "Fuori") not in roles and len(t) == 4
    assert t.lines()[1] == '#2 push button "Salva" @420,20'


def test_text_is_one_printable_line_and_format_characters_vanish():
    t = T.build("kate", 1, FRAME, [el("push button", "Se​nd\nnow")])
    assert t.get(1)["name"] == "Send now"


def test_malformed_input_is_refused():
    with pytest.raises(ValueError):
        T.build("kate", 1, (0, 0, 0, 10), [])
    with pytest.raises(ValueError):
        T.build("kate", 1, FRAME, [{"role": "button", "x": "1"}])
    with pytest.raises(ValueError):
        T.build("kate", 1, FRAME, [el("button")] * (T.MAX_INPUT + 1))


def test_stale_check_before_acting():
    old = T.build("kate", 1, FRAME, [el("push button", "Salva")]).get(1)
    assert T.stale(old, el("push button", "Salva", x=122)) == ""
    assert T.stale(old, el("push button", "Elimina")) == "its name changed"
    assert T.stale(old, el("push button", "Salva", x=300)) == "it moved or changed size"
    assert T.stale(old, None) == "the element is gone"


class Rect:
    def __init__(self, x, y, w, h):
        self.x, self.y, self.width, self.height = x, y, w, h


class Node:
    def __init__(self, role, name="", box=(120, 60, 40, 20), kids=(), text=None):
        self.role, self.name, self.box, self.kids, self.text = role, name, box, list(kids), text

    def get_role_name(self): return self.role
    def get_name(self): return self.name
    def get_child_count(self): return len(self.kids)
    def get_child_at_index(self, i): return self.kids[i]
    def get_state_set(self): return None
    def get_value_iface(self): return None

    def get_component_iface(self):
        node = self

        class C:
            def get_extents(self, screen): return Rect(*node.box) if node.box else None
        return C()

    def get_text_iface(self):
        if self.text is None:
            return None
        s = self.text

        class Tx:
            def get_character_count(self): return len(s)
            def get_text(self, a, b): return s[a:b]
        return Tx()


def test_reader_walks_one_app_hides_passwords_and_marks_layers():
    app = Node("application", "kate", kids=[Node("frame", "kate", box=FRAME, kids=[
        Node("push button", "Salva"), Node("password text", "", text="segreto"),
        Node("entry", "", text="ciao"), Node("dialog", "Conferma", kids=[Node("push button", "OK")])])])
    raw = R.read(app, screen=0, state_enabled=0, state_sensitive=0)
    by = {(r["role"], r.get("name")) : r for r in raw}
    assert "value" not in by[("password text", "")]
    assert by[("entry", "")]["value"] == "ciao" and by[("entry", "")]["ancestor"] == "kate"
    assert by[("push button", "OK")]["layer"] == "dialog"
    t = T.build("kate", 7, FRAME, raw)
    assert t.get(1)["layer"] == "dialog" and t.get(1)["name"] == "OK"


def test_sensitive_values_never_enter_the_table():
    raw = [el("entry", "Numero carta", value="4111 1111"), el("entry", "Titolo", x=300, value="Relazione"),
           el("password text", "", x=400, value="segreto")]
    t = T.build("app", 1, FRAME, raw)
    vals = {e.get("name", ""): e.get("value") for e in t.elements.values()}
    assert vals["Numero carta"] is None and vals[""] is None and vals["Titolo"] == "Relazione"


def test_find_by_full_identity_and_refuse_ambiguity():
    t = T.build("app", 1, FRAME, [el("push button", "Grassetto", description="testo")])
    old = t.get(1)
    assert T.find(old, [el("push button", "Grassetto", description="testo", x=121)]) is not None
    assert T.find(old, [el("push button", "Grassetto", description="altro")]) is None
    two = [el("push button", "Grassetto", description="testo"), el("push button", "Grassetto", description="testo", x=122)]
    assert T.find(old, two) is None


def test_stale_sees_layer_ancestor_and_enabled():
    old = T.build("app", 1, FRAME, [el("push button", "Grassetto", ancestor="Barra")]).get(1)
    assert T.stale(old, el("push button", "Grassetto", ancestor="Barra")) == ""
    assert "ancestor" in T.stale(old, el("push button", "Grassetto", ancestor="Dialogo"))
    assert "layer" in T.stale(old, el("push button", "Grassetto", ancestor="Barra", layer="dialog"))
    assert "enabled" in T.stale(old, el("push button", "Grassetto", ancestor="Barra", enabled=False))


def test_review3_values_of_lookalike_unnamed_or_leet_sensitive_fields_are_dropped():
    raw = [el("entry", "\u0420\u0430ssword", value="s1"), el("entry", "p4ssword", x=200, value="s2"),
           el("entry", "", x=300, value="s3"), el("entry", "Note", x=400, value="ok", dialog="Inserisci il PIN"),
           el("entry", "Titolo", x=500, value="Relazione")]
    vals = [e.get("value") for e in T.build("app", 1, FRAME, raw).elements.values()]
    assert "s1" not in vals and "s2" not in vals and "s3" not in vals and "Relazione" in vals


def test_review3_missing_or_odd_coordinates_never_match():
    old = T.build("app", 1, FRAME, [el("push button", "Grassetto")]).get(1)
    odd = el("push button", "Grassetto")
    odd["x"] = "120"
    assert T.find(old, [odd]) is None and T.stale(old, odd) == "it moved or changed size"
