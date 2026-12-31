# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Owner, 12 Dec: the songs came out like an anime theme. The guided style field (aud_song_vocab: the genre recognised,
the next facet, the completions of the word typed), «Da evitare» merged into the planner's negative prompt, the dark
progressive trance with no «uplifting» words, the writer told to keep the genre's mood, and the ACE-Step models chosen
explicitly (aud_song_models: XL turbo and the 4B planner when downloaded and when they fit). Captions here are invented."""
import json

import pytest

from aurora import aud_song, aud_song_models as M, aud_song_style as St, aud_song_vocab as V
from aurora.mdl_llm import Completion


# — the guided style field

def test_the_genre_is_recognised_by_its_longest_words():
    assert V.detect("progressive trance, early 2000s") == "dark_prog_trance"
    assert V.detect("a vocal trance with a choir") == "vocal_trance"
    assert V.detect("some trance for the night") == "trance"
    assert V.detect("symphonic metal, choir") == "symphonic_metal"
    assert V.detect("metallic percussion only") is None                  # whole words: «metal» is not «metallic»
    assert V.detect("") is None


def test_every_genre_of_the_page_has_its_words():
    assert set(St.GENRES) <= set(V.vocab()["genres"])
    order = V.vocab()["order"]
    for gid in St.GENRES:
        f = V.facets(gid)
        assert set(f) <= set(order) and all(f.get(x) for x in order if x != "genre"), gid   # generic fills the gaps


def test_the_next_facet_follows_what_is_written():
    r = V.suggest("", "it")
    assert r["genre"] is None and r["next"]["facet"] == "genre" and "trance" in r["next"]["tags"]
    r = V.suggest("techno, ", "it")
    assert r["genre"]["id"] == "techno" and r["next"]["facet"] == "era" and r["next"]["label"] == "sottogenere ed epoca"
    assert "minimal techno" in r["next"]["tags"]
    r = V.suggest("progressive trance, early 2000s, dark and hypnotic, ", "en")
    assert r["genre"]["label"] == "Dark progressive trance" and r["next"]["facet"] == "key"
    r = V.suggest("progressive trance, early 2000s, dark and hypnotic, minor key, 132 BPM, ", "en")
    assert r["next"]["facet"] == "rhythm" and "deep rolling bassline" in r["next"]["tags"]
    assert "genre" not in r["missing"] and "bpm" not in r["missing"]
    full = ("progressive trance, early 2000s, melancholic, minor key, 130 BPM, deep rolling bassline, warm pads, "
            "female vocal, long breakdown, wide stereo, ")
    assert V.suggest(full, "en")["next"] is None and V.suggest(full, "en")["missing"] == []


def test_the_word_being_typed_is_completed_the_genre_s_own_first():
    r = V.suggest("progressive trance, early 2000s, deep ro", "en")
    assert r["fragment"] == "deep ro" and r["completions"][0]["tag"] == "deep rolling bassline"
    assert r["completions"][0]["facet"] == "rhythm" and r["completions"][0]["label"] == "rhythm and bass"
    r = V.suggest("techno, ac", "it")
    assert r["completions"][0]["tag"] == "acid 303 line"
    r = V.suggest("tr", "it")                                         # no genre yet: the genres offered
    assert "trance" in [c["tag"] for c in r["completions"]]
    assert V.suggest("trance, x", "it")["completions"] == []         # under two letters: nothing
    r = V.suggest("trance, dark and hypnotic, da", "en")              # what is already there is not offered again
    assert "dark and hypnotic" not in [c["tag"] for c in r["completions"]]


def test_italian_words_lead_to_english_tags_and_prose_works_too():
    r = V.suggest("techno, scu", "it")
    assert r["completions"][0] == {"tag": "dark", "facet": "mood", "label": "atmosfera", "via": "scuro"}
    r = V.suggest("una canzone trance progr", "it")                  # the idea field: the last word alone
    assert r["fragment"] == "progr" and r["completions"][0]["tag"] == "progressive trance"
    assert r["genre"]["id"] == "trance"


def test_the_suggestions_carry_the_avoid_chips():
    assert "anime opening" in V.suggest("", "it")["avoid"] and "anime opening" in St.options("it")["avoid"]


def test_the_endpoint_answers_without_a_model():
    from aurora.sys_config import ConfigError
    try:
        from aurora.api import dj
    except ConfigError:                                   # the API loads the configuration: none here (publish's run)
        pytest.skip("no configuration to load the API with")
    r = dj.dj_style_suggest(q="ambient, ", lang="en")
    assert r["genre"]["id"] == "ambient" and r["next"]["facet"] == "era"


# — «Da evitare»

def test_negatives_are_merged_once_each_in_order():
    assert St.negatives("piano, choir", "Choir, anime opening", None, "") == "piano, choir, anime opening"
    assert St.negatives("a\nb,,  c  d ") == "a, b, c d"
    assert len(St.negatives(", ".join(f"word{i}" for i in range(200)))) <= St.AVOID_MAX


class LLM:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def complete(self, system, user, max_tokens):
        self.asked.append(user)
        return Completion(self.answer, "", 10, 0.1, False)


def test_avoid_joins_the_mix_s_negative_and_the_writer_is_told():
    llm = LLM('{"title": "Deep", "caption": "progressive trance, dark", "lyrics": "[verse]\\nla"}')
    s = aud_song.write(llm, "a night flight", "en", style={"genre": "dark_prog_trance", "mix": {"piano": 0}},
                       avoid="anime opening, cheerful")
    assert s["negative"] == "piano, anime opening, cheerful" and s["avoid"] == "anime opening, cheerful"
    assert "Never put these in the caption: anime opening, cheerful" in llm.asked[0]
    assert "never add cheerful, catchy, anthem" in llm.asked[0]                  # a style chosen: keep its mood
    plain = aud_song.write(llm, "a night flight", "en")
    assert "negative" not in plain and "avoid" not in plain and "never add cheerful" not in llm.asked[1]


def test_the_negative_reaches_the_planner(cfg, monkeypatch, tmp_path):
    """sing() sends song["negative"] as ACE-Step's lm_negative_prompt (its only negative: the turbo DiT has no CFG)."""
    import contextlib
    from types import SimpleNamespace
    from aurora import aud_analysis as A, mdl_image
    home, models = tmp_path / "ace", tmp_path / "weights"
    home.mkdir(); (home / "pyproject.toml").write_text("")
    models.mkdir(); (models / "x").write_text("")
    cfg.values.update(AURORA_SONG_DIR=str(home), AURORA_SONG_MODELS=str(models), AURORA_SONG_TIMEOUT_S=120)
    monkeypatch.setattr(mdl_image, "gpu_lock", lambda c, w, what: contextlib.nullcontext())
    monkeypatch.setattr(mdl_image, "_active", lambda u: False)
    monkeypatch.setattr(mdl_image, "_wait", lambda cond, limit, step=2.0: cond())
    monkeypatch.setattr(aud_song, "_server", lambda c, key, port, pick=None: SimpleNamespace(poll=lambda: None, terminate=lambda: None, wait=lambda t: 0))
    sent = {}

    def post(url, headers=None, timeout=None, json=None):
        if url.endswith("/release_task"):
            sent.update(json)
            return SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"data": {"task_id": "t"}})
        return SimpleNamespace(json=lambda: {"data": [{"status": 1, "result": '[{"file": "/f.mp3"}]'}]})
    monkeypatch.setattr(aud_song.httpx, "post", post)
    monkeypatch.setattr(aud_song.httpx, "get", lambda url, headers=None, timeout=None: SimpleNamespace(
        status_code=200, raise_for_status=lambda: None, content=b"raw"))
    monkeypatch.setattr(A, "load", lambda p, s=None: "audio")
    monkeypatch.setattr(A, "save", lambda x, out, title="", made="": out.write_bytes(b"mp3"))
    song = {"title": "T", "caption": "techno", "lyrics": "[instrumental]", "language": "en", "negative": "cartoon theme"}
    aud_song.sing(cfg, song, 60, tmp_path / "t.mp3")
    assert sent["lm_negative_prompt"] == "cartoon theme"


# — the dark progressive trance

def test_the_dark_progressive_trance_has_no_uplifting_words():
    tags = St.GENRES["dark_prog_trance"][2].lower()
    assert not any(w in tags for w in ("uplifting", "euphoric", "big drop", "cheerful", "anthem"))
    assert St.GENRE_BPM["dark_prog_trance"] == 132
    r = St.resolve({"genre": "dark_prog_trance"})
    assert 130 <= r["bpm"] <= 134 and r["tags"][0].startswith("progressive trance")
    assert {o["id"] for o in St.options("it")["genre"]} >= {"dark_prog_trance"}


# — which models sing

def _model(root, name):
    (root / name).mkdir(parents=True)
    (root / name / "config.json").write_text("{}")
    (root / name / "model.safetensors").write_text("")


@pytest.fixture
def weights(cfg, tmp_path):
    root = tmp_path / "w"
    root.mkdir()
    cfg.values.update(AURORA_SONG_MODELS=str(root), AURORA_SONG_DIT="auto", AURORA_SONG_LM="auto")
    return root


def test_auto_prefers_the_xl_and_offloads_it(cfg, weights):
    _model(weights, "acestep-v15-turbo")
    _model(weights, "acestep-5Hz-lm-1.7B")
    p = M.choose(cfg, vram=15.9)
    assert p["dit"] == "acestep-v15-turbo" and "ACESTEP_OFFLOAD_DIT_TO_CPU" not in p["env"]
    assert p["env"]["ACESTEP_LM_MODEL_PATH"] == str(weights / "acestep-5Hz-lm-1.7B")
    (weights / "acestep-v15-xl-turbo").mkdir()                            # half downloaded: not chosen
    assert M.choose(cfg, vram=15.9)["dit"] == "acestep-v15-turbo"
    (weights / "acestep-v15-xl-turbo" / "config.json").write_text("{}")
    (weights / "acestep-v15-xl-turbo" / "model-00001.safetensors").write_text("")
    p = M.choose(cfg, vram=15.9)
    assert p["dit"] == "acestep-v15-xl-turbo" and p["env"]["ACESTEP_CONFIG_PATH"] == "acestep-v15-xl-turbo"
    assert p["env"]["ACESTEP_OFFLOAD_DIT_TO_CPU"] == "1" and p["env"]["ACESTEP_CHECKPOINTS_DIR"] == str(weights)
    assert M.record(p) == {"dit": "acestep-v15-xl-turbo", "lm": "acestep-5Hz-lm-1.7B",
                           "offload": ["ACESTEP_OFFLOAD_DIT_TO_CPU", "ACESTEP_OFFLOAD_TO_CPU"], "sft": False}


def test_the_4b_planner_only_where_ace_step_takes_it(cfg, weights):
    for m in ("acestep-v15-turbo", "acestep-5Hz-lm-4B", "acestep-5Hz-lm-1.7B", "acestep-5Hz-lm-0.6B"):
        _model(weights, m)
    p = M.choose(cfg, vram=15.9)                                          # a 16 GB card: ACE-Step would refuse it
    assert p["lm"] == "acestep-5Hz-lm-1.7B" and "20 GB" in p["notes"][0]
    assert M.choose(cfg, vram=None)["lm"] == "acestep-5Hz-lm-1.7B"         # unknown: the safe one
    p = M.choose(cfg, vram=24.0)
    assert p["lm"] == "acestep-5Hz-lm-4B" and p["env"]["ACESTEP_LM_OFFLOAD_TO_CPU"] == "1" and not p["notes"]


def test_the_settings_override_auto_and_a_missing_model_falls_back(cfg, weights):
    for m in ("acestep-v15-turbo", "acestep-v15-xl-turbo", "acestep-5Hz-lm-1.7B", "acestep-5Hz-lm-0.6B"):
        _model(weights, m)
    cfg.values.update(AURORA_SONG_DIT="acestep-v15-turbo", AURORA_SONG_LM="acestep-5Hz-lm-0.6B")
    p = M.choose(cfg, vram=15.9)
    assert p["dit"] == "acestep-v15-turbo" and p["lm"] == "acestep-5Hz-lm-0.6B" and not p["notes"]
    cfg.values.update(AURORA_SONG_LM="acestep-5Hz-lm-4B")                  # asked, not downloaded
    p = M.choose(cfg, vram=15.9)
    assert p["lm"] == "acestep-5Hz-lm-1.7B" and "not downloaded" in p["notes"][0]


def test_the_settings_are_declared():
    from aurora import sys_config
    schema = {s["key"]: s for s in json.loads(sys_config.SCHEMA_FILE.read_text(encoding="utf-8"))["settings"]}
    assert schema["AURORA_SONG_DIT"]["recommended"] == "auto" and set(M.DITS) < set(schema["AURORA_SONG_DIT"]["choices"])
    assert schema["AURORA_SONG_LM"]["recommended"] == "auto" and set(M.LMS) < set(schema["AURORA_SONG_LM"]["choices"])


def test_the_server_gets_the_models_chosen(cfg, weights, monkeypatch, tmp_path):
    _model(weights, "acestep-v15-xl-turbo")
    _model(weights, "acestep-5Hz-lm-1.7B")
    cfg.values.update(AURORA_SONG_DIR=str(tmp_path), AURORA_SONG_CMD="uv run acestep-api")
    seen = {}
    monkeypatch.setattr(aud_song.subprocess, "Popen", lambda cmd, cwd=None, env=None, **k: seen.update(env) or "proc")
    aud_song._server(cfg, "k", 8011, M.choose(cfg, vram=15.9))
    assert seen["ACESTEP_CONFIG_PATH"] == "acestep-v15-xl-turbo" and seen["ACESTEP_OFFLOAD_DIT_TO_CPU"] == "1"
    assert seen["ACESTEP_LM_MODEL_PATH"] == str(weights / "acestep-5Hz-lm-1.7B") and seen["HF_HUB_OFFLINE"] == "1"


def test_the_sft_first_split_on_two_cards_with_its_steps(cfg, weights):
    # owner, 31 Dec: the XL SFT when downloaded; DiT and planner on two GPUs, nothing parked on the CPU; 50 steps
    for m in ("acestep-v15-xl-turbo", "acestep-v15-xl-sft", "acestep-5Hz-lm-1.7B"):
        _model(weights, m)
    p = M.choose(cfg, vram=15.9, gpus=2)
    assert p["dit"] == "acestep-v15-xl-sft" and p["steps"] == M.SFT_STEPS == 50
    assert p["env"]["ACESTEP_DEVICE"] == "cuda" and p["env"]["ACESTEP_LM_DEVICE"] == "cuda:1"
    assert p["env"]["ACESTEP_OFFLOAD_DIT_TO_CPU"] == "1"                 # bf16 on the CPU before the card (C1194)
    one = M.choose(cfg, vram=15.9, gpus=1)                                # one card: back to one at a time
    assert one["env"]["ACESTEP_OFFLOAD_DIT_TO_CPU"] == "1" and "ACESTEP_DEVICE" not in one["env"]
    cfg.values.update(AURORA_SONG_DIT="acestep-v15-xl-turbo")
    assert M.choose(cfg, vram=15.9, gpus=2)["steps"] is None              # a turbo keeps the dress's steps


def test_the_dit_knobs_follow_the_model(cfg, weights):
    # C1195 (31 Dec): a turbo takes 8 steps whatever the dress says; the SFT its steps and guidance by «detail»/«adherence»
    assert M.knobs("acestep-v15-xl-turbo", {"steps": "max", "adherence": "strict"}) == {"inference_steps": 8}
    assert M.knobs("acestep-v15-xl-sft", {}) == {"inference_steps": 50, "guidance_scale": 7.0}
    assert M.knobs("acestep-v15-xl-sft", {"steps": "standard", "adherence": "loose"}) == {"inference_steps": 30, "guidance_scale": 5.0}
    assert M.knobs("acestep-v15-xl-sft", {"steps": "max", "adherence": "strict"}) == {"inference_steps": 70, "guidance_scale": 9.0}
    from aurora import aud_song_style as ST
    assert ST.options("it", sft=False)["steps"] == [] and len(ST.options("en", sft=True)["steps"]) == 3
