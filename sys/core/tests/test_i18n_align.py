# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N181: every interface language made from English and kept aligned by itself (script/i18n_align.py)."""
import json
import sys
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CORE / "script"))
A = pytest.importorskip("i18n_align", reason="a port without the developer's scripts")

from aurora import sys_lang  # noqa: E402

WEB = CORE / "webui"


def _root(tmp_path, en):
    (tmp_path / "en_US.json").write_text(json.dumps(en), encoding="utf-8")
    (tmp_path / "it_IT.json").write_text(json.dumps({**{k: "it " + v for k, v in en.items()}, "lang.name": "Italiano"}),
                                         encoding="utf-8")
    return tmp_path


def _fake(calls):
    def ask(system, user, max_tokens):
        calls.append(user)
        chunk = json.loads(user)
        return json.dumps({k: ("FR " + v if "bad" not in k else "FR sans place") for k, v in chunk.items()})
    return ask


def test_only_what_is_new_or_changed_is_translated_and_what_english_dropped_goes(tmp_path):
    en = {"a.one": "One", "a.two": "Hello {name}", "a.bad": "Keep {n}"}
    root = _root(tmp_path, en)
    calls = []
    r = A.align("fr_FR", _fake(calls), en, root)
    fr = json.loads((root / "fr_FR.json").read_text(encoding="utf-8"))
    assert fr["a.two"] == "FR Hello {name}" and fr["lang.name"] == "Français"
    assert "a.bad" not in fr and r["rejected"] == 1                # a placeholder lost: English shown instead
    assert list(fr)[0] == "lang.name"
    calls.clear()
    r = A.align("fr_FR", _fake(calls), en, root)                    # nothing changed: only the refused key is asked
    assert r["done"] == 0 and json.loads(calls[0]) == {"a.bad": "Keep {n}"}
    en2 = {"a.one": "One more", "a.two": "Hello {name}", "a.new": "New"}   # one changed, one new, a.bad dropped
    calls.clear()
    r = A.align("fr_FR", _fake(calls), en2, root)
    fr = json.loads((root / "fr_FR.json").read_text(encoding="utf-8"))
    assert sorted(json.loads(calls[0])) == ["a.new", "a.one"]
    assert fr["a.one"] == "FR One more" and "a.bad" not in fr and r["left"] == 0


def test_without_the_model_nothing_is_lost(tmp_path):
    en = {"a.one": "One"}
    root = _root(tmp_path, en)
    A.align("de_DE", _fake([]), en, root)
    r = A.align("de_DE", None, {"a.one": "One", "a.two": "Two"}, root)
    de = json.loads((root / "de_DE.json").read_text(encoding="utf-8"))
    assert de["a.one"] == "FR One" and r["left"] == 1


def test_the_list_of_languages_comes_from_the_files(tmp_path):
    en = {"a.one": "One", "a.two": "Two"}
    root = _root(tmp_path, en)
    A.align("ja_JP", _fake([]), en, root, limit=1)
    rows = A.index(root)
    assert [r["code"] for r in rows] == ["it_IT", "en_US", "ja_JP"]
    assert rows[2]["name"] == "日本語" and rows[2]["share"] == 0.5
    assert json.loads((root / "languages.json").read_text(encoding="utf-8")) == rows
    assert sys_lang.available(root) == ("en_US", "it_IT", "ja_JP")   # the server's list, from the same files


def test_shape_check_holds_placeholders_and_tags():
    assert A.same_shape("Hi {n} <b>x</b>", "Ciao {n} <b>x</b>")
    assert not A.same_shape("Hi {n}", "Ciao {m}")
    assert not A.same_shape("<b>x</b>", "x")
    assert not A.same_shape("Hi", "  ")
    assert A.parse('```json\n{"a": "b"}\n```') == {"a": "b"} and A.parse("no") == {}


def test_a_reader_in_another_language_gets_the_servers_sentences_in_english(cfg, tmp_path):
    cfg.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "ui_prefs.json").write_text(json.dumps({"": {"lang": "fr_FR"}}), encoding="utf-8")
    assert sys_lang.reader(cfg) == "en"


def test_every_language_in_the_folder_keeps_englishs_keys_and_placeholders():
    en = json.loads((WEB / "i18n/en_US.json").read_text(encoding="utf-8"))
    for code in A.codes(WEB / "i18n"):
        if code in A.HAND:
            continue
        t = json.loads((WEB / f"i18n/{code}.json").read_text(encoding="utf-8"))
        assert sorted(set(t) - set(en)) == [], code
        assert [k for k in t if k != "lang.name" and not A.same_shape(en[k], t[k])] == [], code


def test_the_interface_shows_english_under_a_language_and_publishing_aligns_them():
    js = (WEB / "js/i18n.js").read_text(encoding="utf-8")
    assert 'table_of("en_US")' in js and "languages.json" in js
    pub = CORE / "script/publish.sh"
    if pub.exists():                                          # the developer's machine and its mirror
        text = pub.read_text(encoding="utf-8")
        assert text.index("i18n_align.py") < text.index('say "== the code of conduct"')


def test_an_answer_that_does_not_read_is_asked_again_in_halves():
    calls = []

    def ask(system, user, max_tokens):
        chunk = json.loads(user)
        calls.append(len(chunk))
        if "a.loop" in chunk:                                     # the model loops on this key: no JSON comes back
            return '{"a.loop": "x x x x'
        return json.dumps({k: "T " + v for k, v in chunk.items()})
    got = A.request(ask, "s", {"a.1": "1", "a.2": "2", "a.loop": "L", "a.4": "4"}, log=lambda *_: None)
    assert got == {"a.1": "T 1", "a.2": "T 2", "a.4": "T 4"} and calls[0] == 4


def test_the_android_app_gets_the_same_languages_escaped_for_aapt2(tmp_path):
    # N181b: values-<ll>/strings.xml from values-en by the same rules; a key not yet translated is written in English
    # (missing, Android would show values/'s Italian) and stays pending; quotes and apostrophes escaped for aapt2.
    D = pytest.importorskip("i18n_android")
    assert D.unescape(r"the PC\'s key") == "the PC's key" and D.escaped("l'«app» \"x\"") == "l\\'«app» \\\"x\\\""
    assert D.escaped("@home") == "\\@home" and D.escaped("a < b & c") == "a &lt; b &amp; c"
    res, i18n = tmp_path / "res", tmp_path / "i18n"
    (res / "values-en").mkdir(parents=True)
    (res / "values-en" / "strings.xml").write_text(
        '<resources><string name="a">Pairing failed: %1$s</string><string name="b">The PC\\\'s key</string>'
        '<string name="c">Wait</string></resources>', encoding="utf-8")

    def ask(system, user, max_tokens):
        chunk = json.loads(user)
        return json.dumps({"a": "Échec : %1$s", "b": "La clé de l'ordinateur"} if "a" in chunk else {})
    r = D.align("fr_FR", ask, res, i18n, log=lambda *_: None)
    out = D.load(res / "values-fr" / "strings.xml")
    assert out == {"a": "Échec : %1$s", "b": "La clé de l'ordinateur", "c": "Wait"} and r["left"] == 1
    assert "l\\'ordinateur" in (res / "values-fr" / "strings.xml").read_text(encoding="utf-8")
    assert D.folder("pt_BR") == "values-pt" and D.folder("en_US") == "values-en"


def test_every_android_language_keeps_englishs_keys_and_placeholders():
    D = pytest.importorskip("i18n_android")
    if not (D.RES / "values-en" / "strings.xml").exists():
        pytest.skip("no Android app in this tree")
    en = D.load(D.RES / "values-en" / "strings.xml")
    for code in A.codes(WEB / "i18n"):
        if code in A.HAND:
            continue
        t = D.load(D.RES / D.folder(code) / "strings.xml")
        assert set(t) == set(en), code
        assert [k for k in t if not A.same_shape(en[k], t[k])] == [], code


def test_aurora_speaks_of_herself_in_the_feminine():
    assert "feminine" in A.SYSTEM


def test_c1047_the_share_counts_what_each_language_lacks_and_the_list_follows_the_files(tmp_path):
    """C1047: languages.json said «share 1.0» for languages lacking 137 of 4,440 keys: it was written only by a full
    run. The share now comes from the files (the Italian by hand too), and the published list must match them."""
    root = _root(tmp_path, {"a": "One", "b": "Two", "c": "Three", "d": "Four"})
    it = json.loads((root / "it_IT.json").read_text(encoding="utf-8"))
    it.pop("d")
    (root / "it_IT.json").write_text(json.dumps(it), encoding="utf-8")
    (root / "fr_FR.json").write_text(json.dumps({"lang.name": "Français", "a": "Un"}), encoding="utf-8")
    (root / "_src").mkdir()
    (root / "_src" / "fr_FR.json").write_text(json.dumps({"a": A.digest("One")}), encoding="utf-8")
    shares = {r["code"]: r["share"] for r in A.shares(root)}
    assert shares == {"it_IT": 0.75, "en_US": 1.0, "fr_FR": 0.25}
    assert not (root / "languages.json").exists() and A.listed(root) == []     # shares() writes nothing
    A.index(root)
    assert A.listed(root) == A.shares(root)


def test_c1047_the_published_languages_json_is_not_behind_the_files():
    assert A.listed(WEB / "i18n") == A.shares(WEB / "i18n"), "run script/i18n_align.py (it rewrites languages.json)"


def test_c1047_an_empty_english_is_kept_and_one_key_short_is_never_1(tmp_path):
    root = _root(tmp_path, {"a": "One", "blank": "", **{f"k{i}": f"Key {i}" for i in range(1500)}})
    calls = []
    r = A.align("fr_FR", _fake(calls), A.read(root / "en_US.json"), root)
    assert r["left"] == 0 and A.read(root / "fr_FR.json")["blank"] == ""
    assert all('"blank"' not in c for c in calls)                       # never asked of the model
    fr = A.read(root / "fr_FR.json")
    fr.pop("k7")
    (root / "fr_FR.json").write_text(json.dumps(fr), encoding="utf-8")
    assert {r["code"]: r["share"] for r in A.shares(root)}["fr_FR"] == 0.999
