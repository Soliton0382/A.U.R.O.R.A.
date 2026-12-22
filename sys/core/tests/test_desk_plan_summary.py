# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 5, review F8: the phone's summary of a free plan (desk/plan_summary.py)."""
from desk import act_commands as C
from desk import element_table as T
from desk import plan_summary as S

FRAME = (0, 0, 1000, 800)


def table(*els):
    raw = [{"role": r, "name": n, "x": 10 + 50 * i, "y": 10, "w": 40, "h": 20} for i, (r, n) in enumerate(els)]
    return T.build("kate", 1, FRAME, raw)


def test_every_line_is_shown_with_its_target_class_and_totals():
    t = table(("entry", "Titolo"), ("push button", "Grassetto"))
    s = S.summary(C.parse('type #1 "Relazione"\npress #2\nwait 1500'), t, "PC di casa", "kate")
    assert "PC: PC di casa" in s and "App: kate" in s and "Classe: scrive in locale" in s
    assert '1. type #1 "Relazione"  → entry «Titolo»  [scrive in locale]' in s
    assert "2. press #2  → push button «Grassetto»" in s
    assert "Righe: 3 · caratteri scritti: 9 · attesa: 1.5 s" in s


def test_non_ascii_and_invisible_characters_are_made_visible():
    t = table(("push button", "Еlimina"))
    s = S.summary(C.parse('press #1\nsay "ok​‮"'), t, "pc", "kate")
    assert "\\u0415limina" in s and "\\u200B" in s and "\\u202E" in s
    assert "Е" not in s and "​" not in s


def test_long_names_are_cut_and_the_summary_is_deterministic():
    t = table(("push button", "x" * 80))
    a = S.summary(C.parse("press #1"), t, "pc", "kate")
    assert ("x" * 39 + "\\u2026") in a and "x" * 41 not in a
    assert a == S.summary(C.parse("press #1"), t, "pc", "kate")


def test_the_canonical_form_ignores_the_models_spelling():
    assert S.canonical(C.parse_line("premi   #3")) == "press #3"
    assert S.canonical(C.parse_line("scroll giù")) == "scroll down 3"


def test_review3_typed_text_cannot_fake_a_class_or_a_target():
    t = table(("entry", "Titolo"))
    s = S.summary(C.parse('type #1 "a\\" [legge] A"'), t, "pc", "kate")
    line = [x for x in s.splitlines() if x.startswith("1.")][0]
    assert line.count("[") == 1 and line.endswith("[scrive in locale]") and "\\u0022" in line


def test_review3_keys_are_made_visible_and_unnamed_targets_show_their_ancestor():
    assert S.canonical(C.parse_line("key ctrl+\u0430")) == "key ctrl+\\u0430"
    raw = [{"role": "entry", "name": "", "ancestor": "Barra", "x": 10, "y": 10, "w": 40, "h": 20}]
    t = T.build("kate", 1, FRAME, raw)
    assert "«Barra»" in S.summary(C.parse("focus #1"), t, "pc", "kate")
    assert "(elemento assente)" in S.summary(C.parse("press #1"), None, "pc", "kate")
