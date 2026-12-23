# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's narrated videos (owner, 2026-10-06): a script only from the verified answer, sentences it does not support
cut, subtitles in time with the voice, a scene made by ffmpeg."""
import io
import shutil
import subprocess
import wave
from types import SimpleNamespace

import pytest

from aurora import kno_story


def llm(*outs):
    it = iter(outs)
    return SimpleNamespace(complete=lambda s, u, n: SimpleNamespace(answer=next(it)))


def test_the_scenes_are_read_from_the_model_and_cleaned():
    out = ('Ecco: [{"say": "La luce si piega [2].", "image": "a prism, cinematic"}, {"say": "", "image": "x"}, '
           '{"say": "Il cielo è blu [1, 3].", "image": "blue sky"}] fine')
    got = kno_story.scenes(llm(out), "risposta")
    lesson = {"badge": "", "beat": ""}          # N184: the citation marks become the scene's sources
    assert got == [{"say": "La luce si piega.", "image": "a prism, cinematic", "source": [2], **lesson},
                   {"say": "Il cielo è blu.", "image": "blue sky", "source": [1, 3], **lesson}]
    assert kno_story.scenes(llm("non JSON"), "x") == []


def test_what_the_answer_does_not_say_is_cut():
    items = [{"say": "Il cielo è blu. La Luna è di formaggio.", "image": "a"}, {"say": "Lo scattering di Rayleigh.", "image": "b"},
             {"say": "Einstein lo scoprì nel 1950.", "image": "c"}]
    kept, cut = kno_story.check(llm("2, 4"), "risposta", items)
    assert [k["say"] for k in kept] == ["Il cielo è blu.", "Lo scattering di Rayleigh."]
    assert cut == ["La Luna è di formaggio.", "Einstein lo scoprì nel 1950."]
    assert kno_story.check(llm("NONE"), "r", items)[0] == items


def test_subtitles_follow_the_voice():
    srt = kno_story.subtitles([("Uno. Due due.", 4.0), ("Tre.", 2.0)])
    assert "1\n00:00:00,000 --> 00:00:01,333\nUno." in srt                      # 4 of 12 characters of 4 s
    assert "00:00:01,333 --> 00:00:04,000\nDue due." in srt and "00:00:04,000 --> 00:00:06,000\nTre." in srt


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_a_scene_is_a_clip_of_its_words(tmp_path):
    from PIL import Image
    Image.new("RGB", (96, 160), (30, 60, 120)).save(tmp_path / "p.png")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050); w.writeframes(b"\0\0" * 22050)
    (tmp_path / "v.wav").write_bytes(buf.getvalue())
    assert kno_story._seconds(buf.getvalue()) == 1.0
    kno_story._clip(tmp_path / "p.png", tmp_path / "v.wav", 1.6, tmp_path / "c.mp4")
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "csv=p=0",
                            str(tmp_path / "c.mp4")], capture_output=True, text=True).stdout
    assert "video,1080,1920" in probe and "audio" in probe


def test_the_music_is_aurora_s_own_follows_the_mood_and_is_credited(cfg, monkeypatch, tmp_path):
    monkeypatch.setattr(kno_story, "music_dir", lambda c: tmp_path)
    assert kno_story.pick_music(cfg, "calm") is None                         # nothing made yet: a video without music
    assert "tracks" not in kno_story.catalog()                               # no downloaded recordings any more (24 Dec)
    (tmp_path / "wonder-a1b2c3d4e5.ogg").write_bytes(b"ogg")                 # an old downloaded recording: never taken
    (tmp_path / "wonder-1.mp3").write_bytes(b"mp3")                          # no .song.json: not proven hers, not taken
    assert kno_story.pick_music(cfg, "wonder") is None
    (tmp_path / "wonder-1.song.json").write_text("{}")
    (tmp_path / "ghost-1.mp3").write_bytes(b"mp3")                           # a mood that does not exist: not taken
    (tmp_path / "ghost-1.song.json").write_text("{}")
    path, wonder = kno_story.pick_music(cfg, "wonder")
    assert path.name == "wonder-1.mp3" and wonder["mood"] == "wonder" and "Aurora" in wonder["credit"]
    assert kno_story.pick_music(cfg, "calm")[0].name == "wonder-1.mp3"       # another mood rather than silence
    (tmp_path / "calm-1.mp3").write_bytes(b"mp3")
    (tmp_path / "calm-1.song.json").write_text("{}")
    assert {kno_story.pick_music(cfg, "calm")[0].name for _ in range(20)} == {"calm-1.mp3"}
    assert kno_story.mood(llm("Mood: Mystery."), "Paradosso di Zenone", "x") == "mystery"
    assert kno_story.mood(llm("boh"), "t", "x") == "calm"
    post = kno_story._post("Laser", [{"say": "Ciao."}], [{"title": "Laser"}], cfg, wonder)
    assert "Musica: " + wonder["credit"] in post and "Wikimedia Commons" not in post


def test_the_music_script_has_a_caption_for_every_mood():
    import importlib.util
    from pathlib import Path
    f = Path(kno_story.__file__).resolve().parents[1] / "script" / "story_music_make.py"
    spec = importlib.util.spec_from_file_location("story_music_make", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert set(m.CAPTIONS) == set(kno_story.catalog()["moods"])
    s = m.song("calm", 1)
    assert s["lyrics"] == "[instrumental]" and all("no vocals" in c for c in m.CAPTIONS.values())


def test_the_videos_made_are_listed_newest_first(cfg, tmp_path):
    import json as _json
    cfg.values["AURORA_IMAGE_DIR"] = str(tmp_path)
    for stamp, topic in (("20261006-211705", "Laser"), ("20261006-230557", "Buco nero")):
        d = tmp_path / "stories" / stamp
        d.mkdir(parents=True)
        (d / f"aurora-{stamp}.mp4").write_bytes(b"mp4")
        (d / "script.json").write_text(_json.dumps({"topic": topic, "length_s": 36.0}), encoding="utf-8")
        (d / "post.txt").write_text(f"{topic}\n\nFonti: x", encoding="utf-8")
    (tmp_path / "stories" / "20261007-000000").mkdir()                       # a video that failed: no file
    got = kno_story.stories(cfg)
    assert [s["topic"] for s in got] == ["Buco nero", "Laser"] and got[0]["video"] == "aurora-20261006-230557.mp4"
    assert got[0]["post"].startswith("Buco nero") and got[0]["length_s"] == 36.0

