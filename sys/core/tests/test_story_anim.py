# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N184 step 2: animated scenes only from what the source states (numbers, equations, terms), else Ken Burns; the
badge on screen; the end card with the references. Invented cases, no real chat."""
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from aurora import kno_story, kno_story_anim as A

ANSWER = ("Il pendolo semplice ha periodo T = 2π √(L/g) per piccole oscillazioni [1]. Un pendolo lungo 1 metro "
          "oscilla con un periodo di circa 2,0 secondi [1]. La Torre misura 300 metri [2].")
SOURCES = [{"n": 1, "title": "Small oscillations", "source": "legacy:arxiv_small_osc", "doi": "10.1234/abc"},
           {"n": 2, "title": "A tall tower", "source": "legacy:wiki_tower"}]


def scene(say, source=(1,), **kw):
    return {"say": say, "image": "x", "source": list(source), "badge": "literature", "beat": "in", **kw}


def test_only_the_sentences_that_cite_the_scene_are_its_source():
    assert A.cited(ANSWER, [2]) == ["La Torre misura 300 metri."]
    assert len(A.cited(ANSWER, [1])) == 2 and A.cited(ANSWER, [3]) == []
    assert A.cited("", [1], [{"n": 1, "text": "Chunk text. Second."}]) == ["Chunk text.", "Second."]


def test_numbers_in_the_source_become_figures_with_their_own_words():
    got = A.choose(scene("Un pendolo lungo un metro oscilla in circa due secondi."), ANSWER, SOURCES)
    assert got["kind"] == "figures"
    assert [(f["token"], f["unit"]) for f in got["figures"]] == [("1", "metro"), ("2,0", "secondi")]
    assert "periodo di circa 2,0 secondi" in got["figures"][1]["context"]
    assert [(n["token"], n["unit"]) for n in A.numbers("massicci (M > 10^6 M☉), 3 e 7 metri")] == \
        [("10^6", "M☉"), ("7", "metri")]                     # a bare digit alone says nothing: not a figure
    assert A._values("10^6") == {1e6} and A._pretty("10^-6") == "10⁻⁶"
    assert A.numbers("vale 1066 come anno")[0]["unit"] == ""     # a function word is not a unit


def test_a_number_the_source_does_not_write_drops_the_planner_spec():
    bad = A.choose(scene("Il cielo è blu.", anim={"kind": "figures", "values": ["2,0", 42]}), ANSWER, SOURCES)
    assert bad["kind"] == "kenburns" and "not in the source" in bad["why"]
    ok = A.choose(scene("Il cielo è blu.", anim={"kind": "figures", "values": [2.0]}), ANSWER, SOURCES)
    assert ok["kind"] == "figures" and [f["token"] for f in ok["figures"]] == ["2,0"]


def test_numbers_of_another_statement_are_not_shown():
    # the scene cites [2] but says something else than the tower's height: nothing to compute, Ken Burns
    assert A.choose(scene("Le onde del mare sono lente e regolari.", (2,)), ANSWER, SOURCES)["kind"] == "kenburns"


def test_an_equation_only_when_written_in_the_source():
    auto = A.choose(scene("Il periodo del pendolo semplice per piccole oscillazioni."), ANSWER, SOURCES)
    assert auto == {"kind": "equation", "equation": "T = 2π √(L/g)", "why": "an equation in the source"}
    fake = A.choose(scene("Il cielo.", anim={"kind": "equation", "equation": "E = mc^2"}), ANSWER, SOURCES)
    assert fake["kind"] == "kenburns" and "equation not in the source" in fake["why"]
    assert A.equations("il valore = alto") == [] and A.equations("vale E = mc^2 per una massa") == ["E = mc^2"]


def test_terms_must_be_in_the_scene_or_its_source():
    got = A.choose(scene("Il pendolo oscilla.", anim={"kind": "terms", "terms": ["pendolo", "drago", "piccole oscillazioni"]}),
                   ANSWER, SOURCES)
    assert got["kind"] == "terms" and got["terms"] == ["pendolo", "piccole oscillazioni"]
    none = A.choose(scene("Le onde del mare.", anim={"kind": "terms", "terms": ["drago"]}), ANSWER, SOURCES)
    assert none["kind"] == "kenburns"
    assert A.choose(scene("x", anim={"kind": "lasers"}), ANSWER, SOURCES)["why"].startswith("unknown kind")


def test_a_figure_shows_only_the_source_token_on_every_frame(tmp_path):
    plan = {"kind": "figures", "figures": [{"token": "2,0", "unit": "secondi", "context": "circa 2,0 secondi"}]}
    seen = []

    class Spy:                                   # every text drawn, frame by frame
        def text(self, xy, text, **kw):
            seen.append(text)

        def rounded_rectangle(self, *a, **kw):
            pass
    for i in range(30):
        A._overlay(Spy(), plan, i / 10, 3.0, (1080, 1920))
    assert {x for x in seen if any(c.isdigit() for c in x) and not x.startswith("«")} == {"2,0"}


def test_references_one_per_work_with_doi_and_kind():
    refs = A.references(SOURCES + [{"n": 3, "title": "Small oscillations", "source": "legacy:arxiv_small_osc"}])
    assert refs == ["Small oscillations — preprint, non revisionato — doi:10.1234/abc", "A tall tower — enciclopedia"]
    assert A.source_line(scene("x", (2,)), SOURCES) == "Fonte: A tall tower (enciclopedia)"
    assert A.source_line(scene("x", (9,)), SOURCES) == ""


def test_the_planner_may_propose_an_animation_and_silent_scenes_have_no_caption():
    out = '[{"say": "Il pendolo [1].", "image": "a pendulum", "anim": {"kind": "kenburns"}}, {"say": "B [2].", "image": "b"}]'
    got = kno_story.scenes(SimpleNamespace(complete=lambda s, u, n: SimpleNamespace(answer=out)), "r")
    assert got[0]["anim"] == {"kind": "kenburns"} and "anim" not in got[1]
    srt = kno_story.subtitles([("Uno.", 2.0), ("", 5.0), ("Due.", 1.0)])
    assert srt.count("-->") == 2 and "00:00:07,000 --> 00:00:08,000\nDue." in srt
    assert kno_story._animate({}) is True and kno_story._animate({"AURORA_STORY_ANIMATE": False}) is False


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
@pytest.mark.parametrize("plan", [{"kind": "kenburns"}, {"kind": "figures", "figures": [{"token": "2,0", "unit": "s",
                                  "context": "circa 2,0 secondi"}]}, {"kind": "equation", "equation": "T = 2π √(L/g)"},
                                  {"kind": "terms", "terms": ["pendolo"]}])
def test_every_kind_renders_a_clip_as_long_as_its_words(tmp_path, plan):
    from PIL import Image
    Image.new("RGB", (96, 168), (30, 60, 120)).save(tmp_path / "p.png")
    got = A.render(plan, tmp_path / "p.png", 1.0, tmp_path / "a.mp4", "theorem", "Fonte: x", size=(216, 384), fps=10)
    assert got["kind"] == plan["kind"] and got["frames"] == 10
    probe = subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-show_entries", "stream=width,height,nb_read_frames",
                            "-of", "csv=p=0", str(tmp_path / "a.mp4")], capture_output=True, text=True).stdout
    assert probe.strip() == "216,384,10"
    assert A.end_card(["A — rivista"], 0.5, tmp_path / "e.mp4", size=(216, 384), fps=10)["frames"] == 5
