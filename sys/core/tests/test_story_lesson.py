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
