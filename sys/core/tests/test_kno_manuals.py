# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part A (PRED_N179_A 9162f37c): manuals found, cut by section, a model's lines anchored to their section.
An invented handbook and an invented man page; the machine's own handbooks only where they exist (U1, S1, S2, S3)."""
import gzip
import re
from pathlib import Path

import pytest

from aurora import kno_manual_anchor as A
from aurora import kno_manuals as K

BOOK = """<?xml version="1.0" ?>
<!DOCTYPE book PUBLIC "-//KDE//DTD DocBook XML V4.5-Based Variant V1.1//EN" "dtd/kdedbx45.dtd" [
  <!ENTITY comandi SYSTEM "comandi.docbook">
  <!ENTITY xxe SYSTEM "/etc/passwd">
  <!ENTITY bomba "&bomba;&bomba;">
]>
<book id="contabaci" lang="&language;">
<bookinfo><title>Manuale di &contabaci;</title><author>&Ada.Rossi;</author></bookinfo>
<chapter id="uso"><title>Uso</title>
<para>Per contare i baci premi <keycombo>&Ctrl;<keycap>K</keycap></keycombo> e scegli
<menuchoice><guimenu>Strumenti</guimenu><guimenuitem>Conta</guimenuitem></menuchoice>.</para>
<sect1 id="azzera"><title>Azzerare</title><para>Il pulsante Azzera riporta il conto a zero, con &percnt; e &xxe;.</para></sect1>
</chapter>
&comandi;
<chapter id="credits"><title>Riconoscimenti e licenza</title><para>Scritto da &Ada.Rossi;.</para></chapter>
</book>"""
CMDS = """<?xml version="1.0" ?>
<chapter id="commands"><title>Guida ai comandi</title><para>La voce <menuchoice><guimenu>File</guimenu>
<guimenuitem>Esci</guimenuitem></menuchoice> chiude il programma.</para></chapter>"""
ENT = {"contabaci": "<application>ContaBaci</application>", "Ctrl": "<keycap>Ctrl</keycap>"}


@pytest.fixture
def book(tmp_path):
    d = tmp_path / "HTML" / "it" / "contabaci"
    d.mkdir(parents=True)
    (d / "index.docbook").write_text(BOOK, encoding="utf-8")
    (d / "comandi.docbook").write_text(CMDS, encoding="utf-8")
    return d / "index.docbook"


def test_u1b_a_name_that_is_not_a_slug_is_refused_before_the_disk(tmp_path):
    for bad in ("../x", "kc alc", ""):
        with pytest.raises(K.Refused):
            K.find(bad, doc_html=tmp_path, man=tmp_path, gnome=tmp_path)


def test_u1_found_in_the_language_first(book, tmp_path):
    (tmp_path / "man" / "it" / "man1").mkdir(parents=True)
    (tmp_path / "man" / "it" / "man1" / "contabaci.1.gz").write_bytes(gzip.compress(b".SH NOME\ncontabaci\n"))
    got = K.find("contabaci", doc_html=tmp_path / "HTML", man=tmp_path / "man", gnome=tmp_path / "none")
    assert [(s.kind, s.lang) for s in got] == [("docbook", "it"), ("man", "it")]
    assert K.find("altro", doc_html=tmp_path / "HTML", man=tmp_path / "man", gnome=tmp_path / "none") == []


def test_s1_s2_s3_sections_with_titles_paths_no_entity_left_credits_marked(book):
    secs = K.docbook_sections(book, entities=ENT)
    assert [s.title for s in secs] == ["Uso", "Azzerare", "Guida ai comandi", "Riconoscimenti e licenza"]
    assert all(s.title and len(s.path) >= 2 for s in secs)
    assert secs[1].path == ["Manuale di ContaBaci", "Uso", "Azzerare"]
    text = " ".join(s.text for s in secs)
    assert not re.search(r"&[A-Za-z][\w.-]*;", text)
    assert "Ctrl+K" in secs[0].text and "Strumenti › Conta" in secs[0].text and "File › Esci" in secs[2].text
    assert "%" in secs[1].text and "root:" not in text                  # an external entity is never read
    assert "Azzera riporta" not in secs[0].text                          # a child section is its own
    assert [s.use for s in secs] == [True, True, True, False]


def test_a_manual_s_own_entity_is_not_expanded_and_a_path_is_not_included(tmp_path):
    d = tmp_path / "x"
    d.mkdir()
    (d / "index.docbook").write_text(BOOK.replace("comandi.docbook", "../segreto.docbook"), encoding="utf-8")
    (tmp_path / "segreto.docbook").write_text("<chapter><title>S</title><para>segreto</para></chapter>")
    secs = K.docbook_sections(d / "index.docbook", entities=ENT)
    assert "segreto" not in " ".join(s.text for s in secs)
    assert all(len(s.text) < 2000 for s in secs)                          # &bomba; stays a word


def test_man_page_cut_at_sh_and_see_also_not_use(tmp_path):
    f = tmp_path / "contabaci.1.gz"
    f.write_bytes(gzip.compress(".TH X 1\n.SH NOME\ncontabaci \\- conta\n.SH OPZIONI\n.B \\-n\nnuova finestra\n"
                                ".SH VEDI ANCHE\naltro(1)\n.SH AUTORI\nAda\n".encode()))
    secs = K.man_sections(f)
    assert [(s.title, s.use) for s in secs] == [("NOME", True), ("OPZIONI", True), ("VEDI ANCHE", False),
                                                ("AUTORI", False)]
    assert "-n" in secs[1].text


SECTION = "Per contare premi Ctrl+K e scegli Strumenti › Conta. Il comando `contabaci --zero` azzera."


def test_g1_lines_not_in_the_section_are_dropped_and_counted():
    answer = {"tasks": [{"task": "contare", "how": ["premi Ctrl+K", "scegli Strumenti › Conta"]},
                        {"task": "inventato", "how": ["premi Ctrl+Shift+Q"]},
                        {"task": "menu inventato", "how": ["scegli Strumenti › Moltiplica"]}],
              "shortcuts": [{"keys": "Ctrl+K", "does": "conta"}, {"keys": "Alt+F9", "does": "niente"}],
              "commands": [{"cmd": "contabaci --zero", "does": "azzera"}, {"cmd": "contabaci --rm", "does": "?"}],
              "cautions": [{"what": "premi Ctrl+X per cancellare", "why": "inventato"}]}
    kept, dropped = A.anchor(answer, SECTION)
    assert [t["task"] for t in kept["tasks"]] == ["contare"]
    assert [s["keys"] for s in kept["shortcuts"]] == ["Ctrl+K"]
    assert [c["cmd"] for c in kept["commands"]] == ["contabaci --zero"]
    assert kept["cautions"] == [] and len(dropped) == 5


def test_g2_true_lines_written_differently_are_kept():
    answer = {"tasks": [{"task": "contare", "how": ["premi ctrl + k", "scegli strumenti > conta"]}],
              "shortcuts": [{"keys": "CTRL+K", "does": "conta"}], "commands": [{"cmd": "contabaci  --zero",
                                                                                 "does": "azzera"}]}
    kept, dropped = A.anchor(answer, SECTION)
    assert dropped == [] and len(kept["tasks"]) == len(kept["shortcuts"]) == len(kept["commands"]) == 1


def test_x1_help_never_runs_a_program_outside_the_library():
    ran = []
    with pytest.raises(K.Refused, match="not among"):
        K.help_text("rm", {"kcalc": "/usr/bin/kcalc"}, run=lambda *a, **k: ran.append(a))
    assert ran == []
    assert set(K.known_programs()) >= {"kcalc", "kate"}
    assert all(exe.startswith("/usr/bin/") for exe in K.known_programs().values())


HTML = Path("/usr/share/doc/HTML/it")


@pytest.mark.skipif(not (HTML / "kcalc" / "index.docbook").is_file(), reason="KDE handbooks not on this machine")
def test_u1_s1_s2_s3_on_this_machine_s_handbooks():
    ent = K.kde_entities("it")
    for prog in ("kcalc", "kate", "dolphin"):
        if not (HTML / prog / "index.docbook").is_file():
            continue
        src = [s for s in K.find(prog) if s.kind == "docbook"][0]
        assert src.lang == "it"
        secs = K.docbook_sections(src.path, "it", ent)
        words = K.plain_words(src.path, ent)
        seen = set(re.findall(r"\w+", " ".join(s.title + " " + s.text for s in secs)))
        assert sum(w in seen for w in words) / len(words) >= 0.95
        assert not any(re.search(r"&[A-Za-z][\w.-]*;", s.text) for s in secs)
        assert [s.title for s in secs if not s.use] and all(
            not s.use for s in secs if re.search(r"licenz|ringraziament|riconosciment", s.title, re.I))
