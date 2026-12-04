# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C955 (found by the owner, 4 Dec: with English chosen, parts of the WebUI stayed Italian): from now on the WebUI's
JavaScript carries no Italian sentence of its own — every visible word goes through t() — and the two tables have the
same keys with the same placeholders. The scanner is script/dev_i18n_scan.py; a literal it flags that is right as it is
goes in ALLOWED with its reason."""
import importlib.util
import json
import re
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("dev_i18n_scan_c955", CORE / "script" / "dev_i18n_scan.py")
scan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(scan)

# (file under webui/, the literal): why it may stay. The literal must match exactly; a changed one is flagged again.
_SEARCH = "an icon's search words: Italian and English on purpose (one picker for both readers)"
ALLOWED = {
    ("js/dates.js", "gg"): "the date placeholder for an Italian reader (gg/mm/aaaa), in the it_IT branch",
    ("js/modules/settings.js", "gg"): "the date placeholder for an Italian reader (gg/mm/aaaa), in the it_IT branch",
    ("js/diet.js", "oggi"): "the API's day parameter (the diet API reads oggi/domani/ieri), never shown",
    ("js/modules/approvals.js", "resta uguale"): "a key of the server's payload, never shown (its value is)",
    ("js/restore.js", "<copia>"): "the placeholder in the server's command, replaced by the snapshot's name",
    ("js/theme.js", "notte"): "a theme's id; its name is shown through t(\"theme.notte\")",
}
ICON_FILE = "js/icon_picker.js"
# the English values that quote, on purpose, a text the reader sees in Italian elsewhere
ALLOWED_EN = {
    "phoneapp.s5": "quotes the Android app's notification «Aurora è in linea»: the app has Italian strings only",
    "phoneapp.bg.check": "quotes the Android app's notification «Aurora è in linea»: the app has Italian strings only",
}


def test_the_tokenizer_finds_what_is_said_and_skips_comments_keys_and_classes():
    src = ('// Salva il file\nconst a = el("p", "muted con-url", t("con.edit"));\n/* nessun commento */\n'
           'b.textContent = `Rete: ${x ? `di ${y}` : ""} chiamate in corso`;\nconst r = /oggi|domani/i;\n')
    lits = scan.literals(src)
    assert [s for _, k, s in lits if k == "/"] == ["oggi|domani"]
    hits = [s for _, k, s in lits if k != "/" and scan.italian(s)]
    assert hits == ["Rete: ", "di ", " chiamate in corso"]              # comments, the key, the classes: not hits
    assert not scan.italian("Español") and not scan.italian("per day") and scan.italian("città")


def test_the_webui_s_javascript_speaks_only_through_its_tables():
    found = [(f, ln, s) for f, ln, s in scan.js_hits() + scan.html_hits()
             if (f, s) not in ALLOWED and f != ICON_FILE]
    assert found == [], "an Italian literal in the WebUI: move it to t() in both i18n tables, or allow it with a reason"


def test_the_icon_picker_s_words_are_only_search_words():
    """The picker's Italian is its search words, in pairs [icon, "words"] — never a label shown as it is."""
    src = (scan.WEB / ICON_FILE).read_text(encoding="utf-8")
    hits = [s for _, k, s in scan.literals(src) if k != "/" and scan.italian(s)]
    assert hits and all(re.search(rf'\["[^"]+", "{re.escape(s)}"\]', src) for s in hits)


def test_the_allow_list_has_no_stale_line():
    seen = {(f, s) for f, _, s in scan.js_hits()}
    assert sorted(k for k in ALLOWED if k not in seen) == []
    assert all(len(why) > 20 for why in list(ALLOWED.values()) + list(ALLOWED_EN.values()))


def test_both_tables_have_the_same_keys_and_the_same_placeholders():
    it, en = scan.tables()
    p = scan.table_problems(it, en)
    assert p["only_it"] == [] and p["only_en"] == [] and p["placeholders"] == []
    assert sorted(k for k in p["en_reads_italian"] if k not in ALLOWED_EN) == []
    assert all(isinstance(v, str) for v in list(it.values()) + list(en.values()))


def test_an_installation_s_own_pages_bring_both_languages():
    """js/local/strings.json (an installation's private pages, not in the published tree): the same rule."""
    f = scan.WEB / "js" / "local" / "strings.json"
    if not f.is_file():
        return
    d = json.loads(f.read_text(encoding="utf-8"))
    it, en = d.get("it_IT", {}), d.get("en_US", {})
    p = scan.table_problems(it, en)
    assert p["only_it"] == [] and p["only_en"] == [] and p["placeholders"] == []


def test_the_server_scan_runs_and_skips_two_language_choices(tmp_path):
    (tmp_path / "m.py").write_text(
        'from aurora import sys_lang\n'
        'A = sys_lang.say("nessun dato", "no data")\n'
        'B = {"it": "salvato", "en": "saved"}\n'
        'C_IT = "giorno"\nC_EN = "day"\n'
        'SYS_PROMPT = "Rispondi in una parola"\n'
        'D = "il backup non è riuscito"\n', encoding="utf-8")
    assert [s for _, _, s in scan.py_hits(tmp_path)] == ["il backup non è riuscito"]
