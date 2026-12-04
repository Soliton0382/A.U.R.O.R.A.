# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🎭 Her moods in the voice (N73): a preset per sentence from what it says, Piper's arguments inside the measured
bounds, the voice exactly as before when off. Invented sentences only."""
import io
import os
import wave

import numpy as np
import pytest

from aurora import mdl_tts, mdl_tts_mood as M
from test_tts import fake

TUNE = ["1.08", "0.5", "0.6", "0.35"]


@pytest.mark.parametrize("sentence, preset", [
    ("Attenzione: la porta del garage è rimasta aperta.", "careful"),
    ("Non toccare il forno, è ancora caldo.", "careful"),
    ("Purtroppo il calcolo non è riuscito.", "serious"),
    ("Scusa, non sono riuscita a trovare il file.", "serious"),
    ("Perfetto, la copia è finita!", "cheerful"),
    ("Ahah, questa era buona 😄", "cheerful"),
    ("Buongiorno, oggi c'è il sole.", "warm"),
    ("Grazie per avermelo detto.", "warm"),
    ("La copia è finita senza nessun errore.", None),          # «nessun errore» is not an error
    ("Il treno parte alle otto.", None),
])
def test_a_preset_from_what_the_sentence_says(sentence, preset):
    got = M.cue(sentence)
    assert (got[0] if got else None) == preset


def test_a_long_technical_sentence_is_said_calmly():
    s = ("La scheda usa 12 GB di memoria a 1,5 V con un clock di 2400 MHz, e il file config/rete.json imposta "
         "il timeout a 30 s e la soglia al 75 % per ogni nodo del gruppo")
    assert M.cue(s) == ("calm", "una spiegazione tecnica lunga")
    assert M.cue("Ho letto 12 GB.") is None                  # short: nothing to set


def _cfg(cfg, **kw):
    cfg.values.update({"AURORA_TTS_MOOD": True, "AURORA_TTS_MOOD_STRENGTH": 0.6, "AURORA_MOOD": False, **kw})
    return cfg


def clean(s):
    return " ".join(mdl_tts.EMOJI.sub(" ", s).split())


def test_a_warning_inside_a_cheerful_answer_keeps_its_own_tone(cfg):
    segs = M.plan(_cfg(cfg), "Evviva, la stampa è finita! Attenzione però: il piatto è ancora caldo. Il pezzo pesa 12 grammi.",
                  clean, 6000)
    assert [s["preset"] for s in segs] == ["cheerful", "careful", "neutral"]
    assert segs[1]["why"] == "un avvertimento"


def test_sentences_of_one_tone_are_said_together_and_emoji_dropped(cfg):
    segs = M.plan(_cfg(cfg), "Perfetto! 🎉 Ottimo lavoro. Il treno parte alle otto.", clean, 6000)
    assert segs == [{"text": "Perfetto! Ottimo lavoro.", "preset": "cheerful", "why": "una bella notizia o uno scherzo"},
                    {"text": "Il treno parte alle otto.", "preset": "neutral", "why": ""}]


def test_off_or_nothing_to_set_means_the_voice_as_before(cfg):
    assert M.plan(_cfg(cfg), "Il treno parte alle otto. Arriva alle dieci.", clean, 6000) is None
    assert M.plan(_cfg(cfg, AURORA_TTS_MOOD=False), "Attenzione: è caldo.", clean, 6000) is None
    assert M.plan(_cfg(cfg, AURORA_TTS_MOOD_STRENGTH=0.0), "Attenzione: è caldo.", clean, 6000) is None
    assert M.key(None, 0.6) == ""


def test_the_measured_mood_sets_the_base_of_the_untoned_sentences(cfg, monkeypatch):
    from aurora import kno_mood
    monkeypatch.setattr(kno_mood, "last", lambda c, max_age_s=900: {"on": True, "dominant": "joy", "emotions": {}})
    monkeypatch.setattr(kno_mood, "with_anger", lambda c, m: m)
    segs = M.plan(_cfg(cfg, AURORA_MOOD=True), "Il treno parte alle otto. Attenzione al binario.", clean, 6000)
    assert [(s["preset"], s["why"]) for s in segs] == [("warm", "umore: joy"), ("careful", "un avvertimento")]
    monkeypatch.setattr(kno_mood, "last", lambda c, max_age_s=900: None)          # not recent: no base
    assert M.plan(_cfg(cfg, AURORA_MOOD=True), "Il treno parte alle otto.", clean, 6000) is None


@pytest.mark.parametrize("preset", list(M.PRESETS))
@pytest.mark.parametrize("strength", [0.0, 0.6, 1.0, 5.0])
def test_the_parameters_stay_in_the_measured_bounds(preset, strength):
    a = M.params(TUNE, preset, strength)
    assert M.PITCH[0] <= a["pitch"] <= M.PITCH[1] and M.VOLUME[0] <= a["volume"] <= M.VOLUME[1]
    assert M.LENGTH[0] <= a["length"] / a["pitch"] ** (1 / M.ELASTIC) <= M.LENGTH[1] + 1e-3
    assert 0 <= a["noise"] <= 1 and 0 <= a["noise_w"] <= 1 and 0 <= a["pause"] <= M.PAUSE_MAX
    if strength == 0 or preset == "neutral":
        assert a == {"length": 1.08, "noise": 0.5, "noise_w": 0.6, "pause": 0.35, "pitch": 1.0, "volume": 1.0}
    assert a == M.params(TUNE, preset, min(strength, 1.0))      # above 1: the full preset, never beyond


def test_the_owners_own_tuning_is_never_moved_by_the_bounds():
    assert M.params(["1.45", "0.5", "0.6", "0.35"], "neutral", 1.0)["length"] == 1.45


def test_the_tones_go_the_way_they_say():
    c, w, k, s = (M.params(TUNE, p, 1.0) for p in ("cheerful", "warm", "careful", "serious"))
    assert c["length"] < 1.08 < k["length"]                               # cheerful faster, a warning slower
    assert c["pitch"] > w["pitch"] > 1 > s["pitch"] >= k["pitch"]
    assert k["pause"] > 0.35 and c["noise"] > 0.5 > s["noise"]


def test_the_pitch_shift_keeps_the_length_it_was_given():
    x = np.sin(np.arange(22050) / 10).astype(np.float32)
    assert len(M.shift(x, 1.03)) == round(22050 / 1.03)
    assert M.shift(x, 1.0) is x


def _wav(seconds, rate=22050):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(rate)
        w.writeframes((np.sin(np.arange(int(seconds * rate)) / 8) * 30000).astype("<i2").tobytes())
    return buf.getvalue()


@pytest.mark.skipif(os.name == "nt", reason="Aurora's voice is not on Windows yet")
def test_speak_passes_each_tone_to_piper_and_joins_one_wav(cfg, tmp_path, monkeypatch):
    fake(tmp_path, cfg)
    _cfg(cfg)
    seen = []

    def run(cmd, input, capture_output, timeout):              # Piper's arguments, a WAV of a second per call
        a = dict(zip(cmd[1::2], cmd[2::2]))
        seen.append((input.decode(), a))
        open(a["-f"], "wb").write(_wav(1.0))
        return type("R", (), {"returncode": 0, "stderr": b""})()
    monkeypatch.setattr(M.subprocess, "run", run)
    data = mdl_tts.speak(cfg, "Perfetto, è finita! Attenzione: il piatto scotta.", "it")
    assert [t for t, _ in seen] == ["Perfetto, è finita!", "Attenzione: il piatto scotta."]
    cheer, care = M.params(TUNE, "cheerful", 0.6), M.params(TUNE, "careful", 0.6)
    assert float(seen[0][1]["--length-scale"]) == cheer["length"] and float(seen[1][1]["--length-scale"]) == care["length"]
    assert float(seen[1][1]["--sentence-silence"]) == care["pause"]
    with wave.open(io.BytesIO(data)) as w:
        frames = w.getnframes()
    assert frames == round(22050 / cheer["pitch"]) + round(22050 / care["pitch"])
    assert mdl_tts.speak(cfg, "Perfetto, è finita! Attenzione: il piatto scotta.", "it") == data and len(seen) == 2   # kept


@pytest.mark.skipif(os.name == "nt", reason="Aurora's voice is not on Windows yet")
def test_tiredness_is_kept_inside_the_tones(cfg, tmp_path, monkeypatch):
    from aurora import kno_mood
    fake(tmp_path, cfg)
    _cfg(cfg, AURORA_MOOD=True)
    monkeypatch.setattr(kno_mood, "tiredness", lambda c: {"value": 1.0, "causes": []})
    monkeypatch.setattr(kno_mood, "last", lambda c, max_age_s=900: None)
    seen = []

    def run(cmd, input, capture_output, timeout):
        a = dict(zip(cmd[1::2], cmd[2::2]))
        seen.append(float(a["--length-scale"]))
        open(a["-f"], "wb").write(_wav(0.5))
        return type("R", (), {"returncode": 0, "stderr": b""})()
    monkeypatch.setattr(M.subprocess, "run", run)
    mdl_tts.speak(cfg, "Attenzione: il piatto scotta.", "it")
    assert seen == [M.params([str(round(1.08 * 1.08, 3)), "0.5", "0.6", "0.35"], "careful", 0.6)["length"]]


@pytest.mark.skipif(os.name == "nt", reason="Aurora's voice is not on Windows yet")
def test_the_videos_are_never_toned(cfg, tmp_path):
    calls = fake(tmp_path, cfg)
    _cfg(cfg)
    cfg.values["AURORA_VIDEO_VOICE"] = "piper"
    assert mdl_tts.speak(cfg, "Attenzione: il piatto scotta.", "it", use="video") == b"Attenzione: il piatto scotta."
    assert calls.read_text().count("x") == 1

