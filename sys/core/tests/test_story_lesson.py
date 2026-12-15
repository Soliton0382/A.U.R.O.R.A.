# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N184 step 1: the science-video lesson inside the story agent — loaded, in the planner's prompt, checked on a draft,
and public (nothing of the owner's in it)."""
import importlib.util
import os
import re
from pathlib import Path
from types import SimpleNamespace

from aurora import kno_story, kno_story_lesson as L

SOURCES = [{"n": 1, "title": "a"}, {"n": 2, "title": "b"}]


def test_the_lesson_loads_with_its_rules_and_checklist():
    sec = L.load()
    assert {"Planning rules", "Checklist", "Voice and captions", "Music"} <= set(sec)
    rules = L.rules()
    assert len(rules) >= 10 and any("No fiction" in r for r in rules) and any("badge" in r for r in rules)


def test_the_planning_prompt_carries_the_rules_within_its_room():
    seen = {}

    def complete(system, user, n):
        seen["system"] = system
        return SimpleNamespace(answer='[{"say": "Una stella collassa [1].", "image": "a star", "badge": "literature", '
                                      '"beat": "open"}]')
    got = kno_story.scenes(SimpleNamespace(complete=complete), "risposta")
    system = seen["system"]
    assert system.startswith(kno_story.SYS_SCENES) and "THE LESSON" in system and '"badge"' in system
    assert L.rules()[0] in system and "No fiction" in system
    assert len(L.rules_text()) <= L.RULES_CHARS
    assert got[0]["source"] == [1] and got[0]["badge"] == "literature" and got[0]["beat"] == "open"
    short = L.plan_prompt("BASE", limit=200)                    # trimmed by whole rules, never mid-sentence
    assert short.count("\n- ") >= 1 and all(line[2:] in L.rules() for line in short.split("\n") if line.startswith("- "))


def test_the_checklist_cuts_an_unsourced_scene_and_sets_a_missing_badge():
    items = [{"say": "Una stella collassa.", "image": "a star", "source": [1], "badge": "", "beat": ""},
             {"say": "Poi diventa un drago.", "image": "a dragon", "source": [], "badge": "illustration", "beat": ""},
             {"say": "Nasce un buco nero.", "image": "a black hole", "source": [9], "badge": "theorem", "beat": ""},
             {"say": "Resta un guscio.", "image": "a shell", "source": [2], "badge": "theorem", "beat": ""}]
    out, flags, cut = L.review(items, SOURCES)
    assert [o["say"] for o in out] == ["Una stella collassa.", "Resta un guscio."]
    assert cut == ["Poi diventa un drago.", "Nasce un buco nero."]          # [9] is not one of the answer's sources
    checks = {(f["check"], f["scene"]) for f in flags}
    assert ("source", 2) in checks and ("source", 3) in checks and ("badge", 1) in checks
    assert out[0]["badge"] == "literature" and [o["beat"] for o in out] == ["open", "close"]


def test_the_checklist_flags_fiction_plots_an_arc_out_of_order_and_unsayable_captions():
    items = [{"say": "Immagina di cadere [1].", "image": "a chart of the radius", "source": [1], "badge": "illustration",
              "beat": "core"},
             {"say": " ".join(["parola"] * 25) + ".", "image": "a star", "source": [2], "badge": "literature",
              "beat": "open"}]
    out, flags, _ = L.review(items, SOURCES)
    checks = [f["check"] for f in flags]
    assert {"fiction", "plots", "arc", "captions"} <= set(checks)
    assert out[0]["say"] == "Immagina di cadere." and out[0]["image"].endswith(L.NO_PLOT)
    clean, flags, _ = L.review([{"say": "Una stella.", "image": "a star", "source": [1], "badge": "literature",
                                 "beat": "open"},
                                {"say": "Un guscio.", "image": "a shell", "source": [2], "badge": "literature",
                                 "beat": "close"}], SOURCES)
    assert flags == [] and len(clean) == 2


def _doc_times():
    path = Path(__file__).resolve().parents[1] / "script" / "doc_times.py"
    spec = importlib.util.spec_from_file_location("doc_times_for_lesson", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_public_lesson_has_nothing_private():
    text = L.LESSON.read_text(encoding="utf-8")
    low = text.lower()
    assert "usr/" not in low and "docs/local" not in low and "10.5281" not in low and "zenodo" not in low
    nas_user, cloud = "ma" + "ster", "gem" + "ini"                        # spelled apart: this file is public too
    assert not re.search(rf"(?<!mix){nas_user}", low) and cloud not in low
    assert _doc_times().left(text) == []                                    # no time of day
    deny = Path(os.environ.get("AURORA_PUBLISH_DENY", Path.home() / ".config/aurora/publish_deny.txt"))
    if deny.is_file():                                                       # the owner's own list, on his machine
        for pat in (p.strip() for p in deny.read_text(encoding="utf-8").splitlines()):
            if pat and not pat.startswith("#"):
                assert not re.search(pat, text, re.I), "a pattern of the personal deny list is in the lesson"


# C1001: the test video of 12 Dec — six scenes from one arXiv paper against established physics, four «theorem»
# badges on it, a title whose premise the answer rejected. Invented wording, the same shape.
ONE_PAPER = "The Verifications of Something Unusual"
NIGHT = [{"n": n, "sid": f"s{n}", "title": ONE_PAPER, "source": f"legacy:arxiv_The_Verifications_of_Something_{n}_txt_done"}
         for n in (1, 2, 5, 6)]
NIGHT_SCENES = [{"say": "I nodi sono davvero bui? In realtà il campo è nullo.", "image": "a", "source": [2],
                 "badge": "theorem", "beat": "open"},
                {"say": "L'energia non attraversa i nodi.", "image": "b", "source": [2], "badge": "theorem", "beat": "in"},
                {"say": "Le frange calcolate risultano zero.", "image": "c", "source": [2], "badge": "theorem", "beat": "core"},
                {"say": "Le frange osservate erano di spessore uguale.", "image": "d", "source": [1], "badge": "literature",
                 "beat": "out"},
                {"say": "I nodi elettrici coincidono con quelli magnetici opposti.", "image": "e", "source": [6],
                 "badge": "theorem", "beat": "out"},
                {"say": "Le frange nascono dall'incrocio dei fasci.", "image": "f", "source": [5], "badge": "literature",
                 "beat": "close"}]
NIGHT_ANSWER = "La premessa è errata: i nodi non sono luminosi. In un'onda stazionaria il campo è nullo [2]."


def test_the_night_video_fails_on_its_single_work():
    out, flags, _ = L.review(NIGHT_SCENES, NIGHT)
    assert len(L.works(NIGHT)) == 1                                    # four chunks, one paper
    why = L.stop_reason(flags)
    assert "1 independent work" in why


def test_the_night_video_loses_its_theorem_badges_and_says_one_study():
    out, flags, _ = L.review(NIGHT_SCENES, NIGHT)
    assert [o["badge"] for o in out] == ["literature"] * 6
    assert sum(f["check"] == "badge" and "theorem" in f["note"] for f in flags) == 4
    assert out[0]["say"].startswith("I nodi sono davvero bui? Secondo uno studio, in realtà")   # the question stays
    assert out[1]["say"].startswith("Per gli stessi autori, l'energia")
    assert all(L.FRAMING.search(o["say"]) for o in out)


def test_the_night_video_is_retitled_from_its_own_opening():
    title, flag = L.title_for("Come si formano i nodi luminosi nella luce?", NIGHT_ANSWER, NIGHT_SCENES)
    assert flag and flag["check"] == "title" and "premise" in flag["note"]
    assert title == "I nodi sono davvero bui?"
    same, none = L.title_for("Perché i nodi sono bui?", "I nodi sono bui perché il campo vi è nullo [1].", NIGHT_SCENES)
    assert none is None and same == "Perché i nodi sono bui?"
    far, flag = L.title_for("Come volano le api?", "Le api volano.", NIGHT_SCENES)   # nothing of the title in the scenes
    assert flag and "0%" in flag["note"] and far == "I nodi sono davvero bui?"


def test_reliability_and_proof_from_the_vault_metadata_only():
    assert L.reliability({"origin": "arxiv:2609.38016"}) == "preprint"
    assert L.reliability({"source": "legacy:arxiv_Some_Title_txt_done"}) == "preprint"
    assert L.reliability({"origin": "arxiv"}) == "preprint"                      # the v1 import's bare origin
    assert L.reliability({"origin": "europepmc:PMC123"}) == "journal"
    assert L.reliability({"url": "https://en.wikipedia.org/wiki/Laser"}) == "encyclopedia"
    assert L.reliability({"origin": "wikipedia:Black hole"}) == "encyclopedia"
    assert L.reliability({"source": "doc:abc"}) == "unknown"
    assert L.reliability({"doi": "10.1000/x", "journal": "J"}) == "journal"
    assert not L.proof_marked({"origin": "arxiv:2609.38016"})
    assert L.proof_marked({"origin": "arxiv:2609.38016", "doi": "10.1000/x"})
    assert L.proof_marked({"origin": "arxiv:2609.38016", "proof": True})
    assert L.proof_marked({"origin": "europepmc:PMC123"})


def test_two_independent_works_pass_and_an_arxiv_doi_is_its_paper():
    two = [{"n": 1, "title": "A", "origin": "arxiv:2601.00001"}, {"n": 2, "title": "B", "origin": "arxiv:2601.00002"}]
    scenes = [{"say": "Il primo.", "image": "a", "source": [1], "badge": "literature", "beat": "open"},
              {"say": "Il secondo.", "image": "b", "source": [2], "badge": "literature", "beat": "close"}]
    out, flags, _ = L.review(scenes, two)
    assert L.stop_reason(flags) == ""
    assert out[0]["say"] == "Secondo uno studio, il primo." and out[1]["say"] == "Secondo un altro studio, il secondo."
    same = [{"n": 1, "title": "A", "origin": "arxiv:2601.00001"},
            {"n": 2, "title": "A (published)", "doi": "10.48550/arXiv.2601.00001"}]
    assert len(L.works(same)) == 1
    wiki = [{"n": 1, "title": "Laser", "url": "https://it.wikipedia.org/wiki/Laser"}]
    _, flags, _ = L.review([{**scenes[0], "source": [1]}], wiki)
    assert L.stop_reason(flags) == ""                                  # an encyclopedia article is enough on its own


def test_enrich_reads_the_vault_metadata_and_never_fails():
    sols = {"a": SimpleNamespace(extra={"origin": "arxiv:2601.00001", "url": "https://arxiv.org/abs/2601.00001"}),
            "b": SimpleNamespace(extra={"origin": "europepmc:PMC1", "licence": "cc by"})}
    reader = SimpleNamespace(get_many=lambda sids: {s: sols[s] for s in sids if s in sols})
    got = L.enrich(reader, [{"n": 1, "sid": "a", "title": "A"}, {"n": 2, "sid": "b", "title": "B"},
                            {"n": 3, "sid": "z", "title": "C"}])
    assert [g["reliability"] for g in got] == ["preprint", "journal", "unknown"] and got[1]["licence"] == "cc by"
    broken = SimpleNamespace(get_many=lambda sids: 1 / 0)
    assert [g["reliability"] for g in L.enrich(broken, [{"n": 1, "sid": "a"}])] == ["unknown"]
    block = L.sources_block(got)
    assert "[1] A — preprint only" in block and "[2] B — peer-reviewed journal" in block


def test_the_planner_is_told_what_each_source_is():
    seen = {}

    def complete(system, user, n):
        seen["user"], seen["system"] = user, system
        return SimpleNamespace(answer="[]")
    kno_story.scenes(SimpleNamespace(complete=complete), "risposta", [{"n": 1, "title": "A", "origin": "arxiv:2601.00001"}])
    assert "SOURCES" in seen["user"] and "preprint only" in seen["user"]
    assert "uno studio sostiene" in seen["system"]


def test_a_video_made_before_the_checks_is_rechecked_at_publishing():
    script = {"topic": "Come si formano i nodi luminosi?", "answer": NIGHT_ANSWER, "sources": NIGHT,
              "scenes": NIGHT_SCENES}
    why = L.recheck(script)
    assert "1 independent work" in why and "theorem" in why and "premise" in why
    good = {"topic": "Laser", "answer": "Il laser amplifica la luce [1].", "scenes": [{"say": "x", "source": [1]}],
            "sources": [{"n": 1, "title": "Laser", "url": "https://it.wikipedia.org/wiki/Laser"}]}
    assert L.recheck(good) == ""


def test_make_stops_a_one_paper_video_before_any_picture(monkeypatch, cfg):
    import pytest
    painted = []
    answer = SimpleNamespace(abstained=False, mode="knowledge", sources=NIGHT, text=NIGHT_ANSWER)
    replies = iter(['[' + ",".join(f'{{"say": "{s["say"]}", "image": "{s["image"]}", "source": {s["source"]}, '
                                   f'"badge": "{s["badge"]}", "beat": "{s["beat"]}"}}' for s in NIGHT_SCENES) + ']', "NONE"])
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=next(replies)))
    pipe = SimpleNamespace(run=lambda *a, **k: answer, llm=llm)
    monkeypatch.setattr("aurora.mdl_image.paint_many", lambda *a, **k: painted.append(1))
    with pytest.raises(ValueError, match="fonti insufficienti: 1 opera indipendente"):
        kno_story.make(pipe, cfg, "Come si formano i nodi luminosi?", lambda *a: None)
    assert painted == []


def test_c1003_a_connective_is_dropped_after_the_one_study_prefix():
    """C1003: «Secondo uno studio, Tuttavia, la durata…» in the first routine video's post and captions."""
    assert L.frame("Tuttavia, la durata osservata cambia con la banda.") == "Secondo uno studio, la durata osservata cambia con la banda."
    assert (L.frame("Quindi, la durata da sola non basta.", L.FRAME[2])
            == "Secondo un altro studio, la durata da sola non basta.")
    assert L.frame("However, the effect is small.") == "Secondo uno studio, the effect is small."
    assert L.frame("Durante la notte il disco si raffredda.") == "Secondo uno studio, durante la notte il disco si raffredda."
    assert L.frame("Inoltre Marte ha due lune.") == "Secondo uno studio, Marte ha due lune."            # a name stays
    assert L.frame("La NASA lo misura. NASA ne parla.").startswith("Secondo uno studio, la NASA")
    assert L.frame("ESA ha misurato la curva.") == "Secondo uno studio, ESA ha misurato la curva."    # an acronym
    assert L.frame("Perché? Infatti, Giove ruota in fretta.") == "Perché? Secondo uno studio, Giove ruota in fretta."
    assert L.frame("Ecco il disco.") == "Secondo uno studio, ecco il disco."      # «e» only as a whole word
    assert (L.frame("Altre misure danno lo stesso valore.", L.FRAME[2])          # the 14 Dec video
            == "Secondo un altro studio, altre misure danno lo stesso valore.")
