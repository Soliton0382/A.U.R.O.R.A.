# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N205: the DJ composes with a form — pick, fit, marks, and aud_song.sing sending the marks for an instrumental."""
from __future__ import annotations

import contextlib
import json
import re
from types import SimpleNamespace

import pytest

from aurora import aud_song, aud_song_form as F, aud_song_style as St


# — pick

@pytest.mark.parametrize("text,name", [
    ("uplifting trance, supersaw", "trance"), ("early 2000s peak-time techno", "techno"), ("deep house, groovy", "house"),
    ("pop ballad, piano", "pop"), ("heavy metal, guitar solo", "rock"), ("boom bap hip hop", "hiphop"),
    ("lo-fi beats, chill", "ambient"), ("cinematic score, epic orchestra", "cinematic"), ("jazz trio", "generic"),
    ("", "generic")])
def test_pick_finds_the_form_from_the_words(text, name):
    assert F.pick(text)["name"] == name


def test_pick_takes_the_genre_chosen_before_a_word_of_the_caption():
    song = {"style": {"genre": "dark_prog_trance"}, "caption": "cinematic deep space atmosphere"}
    assert F.pick(song)["name"] == "trance"
    assert F.pick(["techno", "ambient pads"])["name"] == "techno"
    assert all(F.pick({"style": {"genre": g}})["name"] in F.FORMS for g in St.GENRES)


def test_pick_returns_a_copy():
    f = F.pick("trance")
    f["sections"][0]["bars"] = 1
    assert F.FORMS["trance"]["sections"][0]["bars"] == 32


def test_the_trance_form_is_the_one_asked():
    kinds = [(s["kind"], s["bars"], s["motif"]) for s in F.FORMS["trance"]["sections"]]
    assert kinds == [("intro", 32, "none"), ("build", 16, "none"), ("breakdown", 16, "A"), ("buildup", 8, "A"),
                     ("drop", 32, "A"), ("breakdown", 16, "B"), ("buildup", 8, "B"), ("drop", 32, "A"),
                     ("outro", 32, "none")]
    assert all(0 <= s["energy"] <= 1 and s["role"] for f in F.FORMS.values() for s in f["sections"])


# — fit

@pytest.mark.parametrize("seconds", [30, 60, 90, 180, 240, 300])
@pytest.mark.parametrize("name", list(F.FORMS))
@pytest.mark.parametrize("bpm", [None, 72, 138, 174])
def test_fit_keeps_the_phrases_and_the_length(name, seconds, bpm):
    form = {"name": name, **F.FORMS[name]}
    f = F.fit(form, seconds, bpm)
    bar_s = 4 * 60 / (bpm or form["bpm"])
    assert abs(f["bars"] - seconds / bar_s) <= 1                          # the total within one bar
    assert all(s["bars"] % F.PHRASE == 0 for s in f["sections"][:-1])     # whole phrases, the tail in the last
    assert f["sections"][0]["kind"] == "intro" and f["sections"][-1]["kind"] in ("outro", "coda")
    assert abs(sum(s["seconds"] for s in f["sections"]) - seconds) <= bar_s + 0.1
    assert f["sections"][0]["start_s"] == 0


def test_fit_keeps_the_whole_trance_form_when_there_is_room():
    f = F.fit(F.pick("trance"), 300, 138)
    assert len(f["sections"]) == 9 and f["bars"] == round(300 / (4 * 60 / 138))
    short = F.fit(F.pick("trance"), 90, 136)
    assert [s["kind"] for s in short["sections"]][:1] == ["intro"] and "drop" in [s["kind"] for s in short["sections"]]


def test_fit_reads_the_meter():
    f = F.fit(F.pick("pop"), 120, 90, "3")
    assert f["beats_per_bar"] == 3 and abs(f["bars"] - 120 / (3 * 60 / 90)) <= 1


# — marks

def test_marks_are_only_documented_tags_and_no_words():
    for name in F.FORMS:
        text = F.marks(F.fit({"name": name, **F.FORMS[name]}, 180, None))
        lines = [x for x in text.splitlines() if x.strip()]
        assert lines and all(re.fullmatch(r"\[[A-Za-z -]+\]", x) for x in lines)
        assert all(x[1:-1].split(" - ")[0] in F.TAGS for x in lines)
        assert F.wordless(text)


def test_wordless_refuses_words_even_dressed_as_a_tag():
    assert F.wordless("[instrumental]") and F.wordless("") and F.wordless("[Intro - atmospheric]\n\n[Drop]")
    assert not F.wordless("[Verse]\nla la la")
    assert not F.wordless("[Verse - sing about the moon]")
    assert not F.wordless("[Moon]")


# — aud_song.sing

@pytest.fixture
def singer(cfg, tmp_path, monkeypatch):
    from aurora import aud_analysis as A, mdl_image, sys_age_gate
    home, models = tmp_path / "ace", tmp_path / "weights"
    home.mkdir(); (home / "pyproject.toml").write_text("")
    models.mkdir(); (models / "x").write_text("")
    cfg.values.update(AURORA_SONG_DIR=str(home), AURORA_SONG_MODELS=str(models), AURORA_SONG_TIMEOUT_S=120)
    monkeypatch.setattr(mdl_image, "gpu_lock", lambda c, w, what: contextlib.nullcontext())
    monkeypatch.setattr(mdl_image, "_active", lambda u: False)
    monkeypatch.setattr(mdl_image, "_wait", lambda cond, limit, step=2.0: cond())
    monkeypatch.setattr(aud_song, "_server", lambda c, key, port, pick=None: SimpleNamespace(
        poll=lambda: None, terminate=lambda: None, wait=lambda t: 0))
    monkeypatch.setattr(sys_age_gate, "song_instrumental", lambda c, u: False)
    sent = {}

    def post(url, headers=None, timeout=None, json=None):
        if url.endswith("/release_task"):
            sent.update(json)
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": {"task_id": "t"}})
        return SimpleNamespace(json=lambda: {"data": [{"status": 1, "result": '[{"file": "/f.mp3", "seed_value": "4242"}]'}]})
    monkeypatch.setattr(aud_song.httpx, "post", post)
    monkeypatch.setattr(aud_song.httpx, "get", lambda url, headers=None, timeout=None: SimpleNamespace(
        status_code=200, raise_for_status=lambda: None, content=b"raw"))
    monkeypatch.setattr(A, "load", lambda p, s=None: "audio")
    monkeypatch.setattr(A, "save", lambda x, out, title="", made="": out.write_bytes(b"mp3"))
    return SimpleNamespace(cfg=cfg, sent=sent, out=tmp_path / "t.mp3", gate=lambda on: monkeypatch.setattr(
        sys_age_gate, "song_instrumental", lambda c, u: on))


def _inst(**kw):
    return {"title": "T", "caption": "uplifting trance, supersaw", "lyrics": "[instrumental]", "language": "en",
            "bpm": 138, **kw}


def test_an_instrumental_is_sent_with_its_form_and_the_plan_is_kept(singer):
    aud_song.sing(singer.cfg, _inst(), 180, singer.out)
    lyrics = singer.sent["lyrics"]
    assert lyrics != "[instrumental]" and lyrics.startswith("[Intro") and "[Drop" in lyrics and F.wordless(lyrics)
    assert "seed" not in singer.sent                                        # ACE-Step draws one
    rec = json.loads(singer.out.with_suffix(".song.json").read_text())
    assert rec["form"]["name"] == "trance" and rec["form"]["bpm"] == 138 and rec["seed"] == 4242
    assert all({"kind", "tag", "bars", "seconds", "start_s", "energy", "motif"} <= set(s) for s in rec["form"]["sections"])
    assert rec["lyrics"] == lyrics


def test_the_same_form_with_another_seed(singer):
    f = F.fit(F.pick("techno"), 120, 130)
    aud_song.sing(singer.cfg, _inst(lyrics=F.marks(f), form=f, seed=7), 120, singer.out)
    assert singer.sent["lyrics"] == F.marks(f) and singer.sent["seed"] == 7 and singer.sent["use_random_seed"] is False


def test_sung_lyrics_and_covers_are_untouched(singer):
    aud_song.sing(singer.cfg, _inst(lyrics="[verse]\nIn the dark wood"), 60, singer.out)
    assert singer.sent["lyrics"] == "[verse]\nIn the dark wood"
    assert F.plan(singer.cfg, _inst(cover={"path": "x", "strength": 0.5}), 60)["lyrics"] == "[instrumental]"


def test_a_minor_s_song_has_a_form_and_no_words(singer):
    singer.gate(True)
    aud_song.sing(singer.cfg, _inst(lyrics="[verse]\nwords nobody checked"), 90, singer.out)
    lyrics = singer.sent["lyrics"]
    assert "words" not in lyrics and F.wordless(lyrics) and lyrics.startswith("[Intro")
    singer.sent.clear()
    aud_song.sing(singer.cfg, _inst(lyrics="[Verse - sing this]"), 90, singer.out)   # words dressed as a mark
    assert F.wordless(singer.sent["lyrics"]) and "sing this" not in singer.sent["lyrics"]


def test_a_minor_s_song_with_the_form_off_is_the_bare_instrumental(singer):
    singer.gate(True)
    singer.cfg.values["AURORA_SONG_FORM"] = "off"
    aud_song.sing(singer.cfg, _inst(lyrics="[verse]\nla"), 90, singer.out)
    assert singer.sent["lyrics"] == "[instrumental]"


def test_the_setting_off_restores_the_bare_instrumental(singer):
    assert singer.cfg["AURORA_SONG_FORM"] == "on"                          # the schema's default
    singer.cfg.values["AURORA_SONG_FORM"] = "off"
    aud_song.sing(singer.cfg, _inst(), 180, singer.out)
    assert singer.sent["lyrics"] == "[instrumental]"
    assert "form" not in json.loads(singer.out.with_suffix(".song.json").read_text())
