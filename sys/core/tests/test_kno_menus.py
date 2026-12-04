# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part C (PRED_N179_C 797fa5d1): a program's own menus, read on the bench, merged into the actions' memory —
the same action from the manual and from the menu is one, a menu item no manual speaks of is new, data lists folded.
Invented programs and tasks only."""
import json
import types
from pathlib import Path

import numpy as np
import pytest

from aurora import kno_actions, kno_menus as M


class Enc:
    dim = 64

    def _v(self, t):
        v = np.zeros(self.dim, dtype=np.float32)
        for w in t.lower().replace(".", " ").replace(":", " ").split():
            v[hash(w) % self.dim] += 1
        return v / (np.linalg.norm(v) or 1)

    def encode_documents(self, texts):
        return np.stack([self._v(t) for t in texts]).astype(np.float16) if texts else np.zeros((0, self.dim))


@pytest.fixture
def cfg(tmp_path):
    return types.SimpleNamespace(path=lambda k: tmp_path / "status")


@pytest.fixture(autouse=True)
def _quiet_log(monkeypatch):
    import logging
    from aurora import sys_log
    monkeypatch.setattr(sys_log, "get_logger", lambda name: logging.getLogger(f"test.{name}"))


def test_a_mnemonic_is_no_shortcut_and_keys_are_read_as_keys():
    assert M.shortcut("Alt+S", "Salva i baci") == ""                     # Qt's underlined letter
    assert M.shortcut("Alt+Shift+C", "Conta") == "Alt+Shift+C"
    assert M.shortcut("s;;Ctrl+Q", "Esci") == "Ctrl+Q"                   # AT-SPI's «mnemonic;sequence;shortcut»
    assert M.keyset("Ctrl+C / Ctrl+Ins") == {"ctrl+c", "ctrl+ins"}
    assert M.keyset("Ctrl+Maiusc+Spazio") == {"ctrl+shift+space"}
    assert M.keyset("Ctrl++") != M.keyset("Ctrl+/")                      # C859: both were «ctrl»
    assert M.keyset("Copia") == set() and M.keyset("Ctrl+A. Questo seleziona") == {"ctrl+a"}


def test_a_list_of_data_is_one_entry_never_its_items():
    raw = [{"path": ["Registri", "Diari", "Diario locale", f"unita-{i}"], "keys": ""} for i in range(60)]
    raw += [{"path": ["Visualizza", "Zoom", "Più"], "keys": "Ctrl++"}, {"path": ["File", "Esci"], "keys": "Ctrl+Q"}]
    got = M.items(raw)
    folded = [x for x in got if x.get("list")]
    assert len(folded) == 1 and folded[0]["path"] == ["Registri", "Diari"] and folded[0]["list"] == 60
    assert folded[0]["choices"] == ["Diario locale"] and not any("unita-" in json.dumps(x) for x in got)
    assert len(got) == 3


def _card():
    return {"program": "baciometro", "sections": [
        {"section": "Manuale › Uso › Contare", "tasks": [
            {"task": "contare i baci", "how": ["Strumenti › Conta...", "Ctrl+K"]},
            {"task": "mandare i baci a tutti", "how": ["Modifica › Copia baci a › Tutti"]},
            {"task": "disattivare i suoni", "how": ["Impostazioni › Configura Baciometro..."]}],
         "shortcuts": [{"keys": "Ctrl+U", "does": "cancellare la riga"}]}]}


def _menu(program="baciometro", extra=()):
    raw = [{"path": ["Strumenti", "Conta…"], "keys": "Ctrl+K"},
           {"path": ["Strumenti", "Azzera"], "keys": "Alt+Z"},                     # a mnemonic: no shortcut
           {"path": ["Modifica", "Copia"], "keys": "Ctrl+C"},
           {"path": ["Impostazioni", "Configura Baciometro…"], "keys": "Ctrl+Shift+,"},
           {"path": ["Selezione", "Maiuscolo"], "keys": "Ctrl+U"}, *extra]
    return M.card(program, raw)


def test_the_same_action_from_the_manual_and_the_menu_is_one_with_both_sources():
    stats = {}
    sols = kno_actions.from_cards([("linux", _card())], menus=[_menu(), _menu("bacioscopio")], stats=stats)
    count = [s for s in sols if s.title == "contare i baci"]
    assert len(count) == 1 and count[0].extra["source"] == ["manuale", "menu"]
    assert ["baciometro", "Strumenti › Conta…", "Ctrl+K"] in count[0].extra["menu"]
    new = {s.title: s for s in sols if s.extra["source"] == ["menu"]}
    assert set(new) == {"Azzera", "Copia", "Configura Baciometro", "Maiuscolo", "Conta"}
    assert new["Conta"].extra["programs"] == ["bacioscopio"]        # another program's manual never speaks for it
    assert new["Copia"].extra["programs"] == ["baciometro", "bacioscopio"]       # the same item in two: one action
    assert "(menu Modifica › Copia , Ctrl+C)" in new["Copia"].text
    assert new["Azzera"].extra["how"] == ["Strumenti › Azzera"]                  # the mnemonic dropped
    assert stats == {"items": 10, "known": 1, "new": 9}


def test_an_item_a_task_only_passes_through_is_not_merged_into_it():
    sols = kno_actions.from_cards([("linux", _card())], menus=[_menu()])
    by = {s.title: s for s in sols}
    assert "menu" not in by["mandare i baci a tutti"].extra       # «Copia» is not «Copia baci a › Tutti»
    assert "menu" not in by["disattivare i suoni"].extra          # a dialog joins a task named with one of its words
    assert "menu" not in by["cancellare la riga"].extra           # the same keys, no word in common


def test_the_chat_says_an_action_comes_from_the_program_s_own_menu():
    hit = {"level": "manuale", "program": "baciometro", "section": "menu › Strumenti › Azzera", "source": ["menu"],
           "where": [["baciometro", "menu › Strumenti › Azzera"]], "text": "baciometro: Azzera"}
    assert "FROM THE PROGRAM'S OWN MENU of baciometro" in kno_actions.answer([hit], [0])
    hit["source"] = ["manuale", "menu"]
    assert "FROM THE MANUAL of baciometro" in kno_actions.answer([hit], [0])


def test_rebuild_reads_the_menus_kept_beside_the_cards(cfg):
    d = kno_actions.cards_dir(cfg) / "linux"
    d.mkdir(parents=True)
    (d / "baciometro.json").write_text(json.dumps(_card()), encoding="utf-8")
    assert kno_actions.rebuild(Enc(), [], cfg) == 4
    m = kno_actions.menus_dir(cfg) / "linux"
    m.mkdir(parents=True)
    (m / "baciometro.json").write_text(json.dumps(_menu()), encoding="utf-8")
    (m / "rotto.json").write_text("{", encoding="utf-8")
    assert kno_actions.rebuild(Enc(), [], cfg) == 4 + 4


def test_the_bench_reader_never_presses_an_item_and_runs_without_cores():
    src = (Path(__file__).resolve().parents[1] / "desk" / "bench" / "menu_read.py").read_text(encoding="utf-8")
    assert 'SHOW = ("Show Menu", "ShowMenu", "showMenu")' in src and "do_action(i)" in src
    assert src.count("do_action(") == 1                          # only in _show, after a SHOW name matched
    assert "RLIMIT_CORE, (0, 0)" in src and '"KDE_DEBUG": "1"' in src
    assert 'os.environ.pop(k, None)' in src                      # never a window on the owner's desktop


# ---- part D (PRED_N179_D 2c39bd66): C860's meaning check, context menus, toolbars, settings ----------------------
class Rer:
    """A reranker of invented pairs: alike when they share the item's first word, by table otherwise."""

    def __init__(self, table=None):
        self.table = table or {}

    def score(self, pairs):
        out = []
        for a, b in pairs:
            key = next((v for k, v in self.table.items() if k[0] in a and k[1] in b), None)
            out.append(key if key is not None else (0.99 if a.split()[0].lower()[:5] in b.lower() else 0.01))
        return out


def test_c860_the_same_key_with_other_modifiers_is_another_action():
    card = {"program": "baciometro", "sections": [{"section": "Partite", "tasks": [
        {"task": "iniziare un nuovo bacio dello stesso tipo", "how": ["Partita › Nuova partita", "Ctrl+N"]}]}]}
    raw = [{"path": ["Partita", "Nuova partita…"], "keys": "Ctrl+Shift+N"}]
    sols = kno_actions.from_cards([("linux", card)], menus=[M.card("baciometro", raw)])
    assert {s.title: s.extra["source"] for s in sols} == {"iniziare un nuovo bacio dello stesso tipo": ["manuale"],
                                                          "Nuova partita": ["menu"]}
    assert not M._conflict({"backspace"}, {"alt+left"})               # a second shortcut of the same action
    assert M.keyset("Alt+Shift+↑") == {"alt+shift+up"}                 # C910: the handbooks' arrows


def test_c860_meaning_drops_a_far_merge_and_joins_a_near_new_item():
    from aurora.kno_menus_meaning import Meaning
    card = {"program": "baciometro", "sections": [{"section": "Uso", "tasks": [
        {"task": "chiudere i baci non più accessibili", "how": ["File › Chiudi orfani"]},
        {"task": "mettere un bacio in un pulsante", "how": ["clic destro su un pulsante", "Impostazioni › Pulsanti dei baci"]},
        {"task": "mostrare i pulsanti dei baci", "how": ["Impostazioni › Pulsanti dei baci"]}]}]}
    raw = [{"path": ["File", "Chiudi gli orfani"], "keys": ""},
           {"path": ["Impostazioni", "Pulsanti dei baci"], "keys": ""}]
    rer = Rer({("Chiudi gli orfani", "chiudere i baci non più accessibili"): 0.98,
               ("Pulsanti dei baci", "mettere un bacio"): 0.3, ("Pulsanti dei baci", "mostrare i pulsanti"): 0.99,
               ("mettere un bacio", "Pulsanti dei baci"): 0.3, ("mostrare i pulsanti", "Pulsanti dei baci"): 0.99})
    stats = {}
    sols = kno_actions.from_cards([("linux", card)], menus=[M.card("baciometro", raw)], stats=stats,
                                  meaning=Meaning(Enc(), rer))
    by = {s.title: s for s in sols}
    assert by["chiudere i baci non più accessibili"].extra["source"] == ["manuale", "menu"]      # joined by meaning
    assert "menu" in by["mostrare i pulsanti dei baci"].extra and "menu" not in by["mettere un bacio in un pulsante"].extra
    assert stats["joined"] == 1 and stats["dropped"] == 1 and stats["new"] == 0


def test_part_d_a_toolbar_s_button_is_its_menu_item_and_a_setting_is_its_own_source():
    raw = [{"path": ["Modifica", "Copia baci"], "keys": "Ctrl+C", "src": "menu"},
           {"path": ["Barra «Principale»", "Copia baci"], "keys": "", "tip": "Copia i baci negli appunti", "src": "barra"},
           {"path": ["Tasto destro sulla vista", "Copia baci\tCtrl+C"], "keys": "", "src": "contesto"},
           {"path": ["Impostazioni", "Configura Baciometro…", "Generale", "Conta i baci all'avvio"], "keys": "",
            "src": "impostazioni"},
           {"path": ["Impostazioni", "Configura Baciometro…", "Generale", f"opzione {0}"], "src": "segreta"}]
    m = M.card("baciometro", raw)
    assert m["sources"] == {"menu": 1, "barra": 1, "contesto": 1, "impostazioni": 1}       # an unknown source dropped
    stats = {}
    sols = kno_actions.from_cards([], menus=[m], stats=stats)
    by = {s.title: s for s in sols}
    assert by["Copia baci"].extra["source"] == ["menu", "barra", "contesto"] and stats["same_item"] == 2
    assert by["Conta i baci all'avvio"].extra["source"] == ["impostazioni"]
    assert "(impostazioni Impostazioni › Configura Baciometro… › Generale" in by["Conta i baci all'avvio"].text
    hit = {"level": "manuale", "program": "baciometro", "source": ["impostazioni"], "section": "s",
           "where": [["baciometro", "impostazioni › …"]], "text": "baciometro: Conta i baci all'avvio"}
    assert "FROM THE PROGRAM ITSELF (impostazioni)" in kno_actions.answer([hit], [0])


def test_part_d_settings_options_are_never_folded_as_a_data_list():
    raw = [{"path": ["Impostazioni", "Configura…", "Editor", f"Opzione {i}"], "keys": "", "src": "impostazioni"}
           for i in range(60)]
    assert len(M.items(raw)) == 60 and not any(x.get("list") for x in M.items(raw))


def test_part_d_the_ui_reader_presses_only_cancel_and_the_configure_item():
    src = (Path(__file__).resolve().parents[1] / "desk" / "bench" / "ui_read.py").read_text(encoding="utf-8")
    assert src.count("do_action(") == 2                          # Cancel, «Configura …» (item or button), nothing else
    assert 'CANCEL = ("Annulla", "Cancel", "Chiudi", "Close")' in src and '"OK"' in src and '"Applica"' in src
    assert "RLIMIT_CORE, (0, 0)" in src and "os.environ.pop(k, None)" in src
