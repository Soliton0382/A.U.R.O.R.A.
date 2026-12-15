# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🎭 Her moods in the voice (N73; owner, 3 Nov: «gli stati d'animo mentre risponde e parla in base al contesto e a
quello che sta dicendo»).

What the chat's voice can vary was measured first (M436): Piper (it_IT paola) takes a speed (length scale), the noise
of its sound and of its rhythm, the silence after a sentence and a volume; it has one speaker, no pitch, no SSML, no
emotion tags. The pitch is made here: the sentence is said a little slower by the factor p and then played p times
faster (resampled), so its length stays and its pitch moves by p. The natural voice (Qwen3-TTS base, the videos) takes
no style at all: it is left as it is.

Each sentence gets one of six presets from what it says, never from nothing, and its cause is kept in words:
    careful   a warning («attenzione», «non toccare», ⚠️)              slower, lower, a longer pause after
    serious   an error or an apology («purtroppo», «non sono riuscita») slower, a little lower, steadier
    cheerful  good news, a joke («perfetto», «evviva», ahah, 🎉)        a little faster, higher, livelier
    warm      a greeting, thanks, affection («buongiorno», «grazie»)    a little slower, a little higher
    calm      a long technical sentence (numbers, units, code)          slower, steadier
    neutral   anything else: the answer's base, from her measured mood (kno_mood: joy → warm; worry, stress,
              melancholy → calm; anger → serious; else neutral)
A warning inside a cheerful answer is said as a warning: the presets are per sentence. AURORA_TTS_MOOD off, or every
sentence neutral, = the voice exactly as before (the same Piper command, the same clip). AURORA_TTS_MOOD_STRENGTH scales
every preset's distance from neutral (0 = none, 1 = the full preset, still inside the measured safe range).
"""
from __future__ import annotations

import io
import re
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

# length ×, noise ×, rhythm noise ×, pause + s, pitch ×, volume ×  — at strength 1 (M436: the safe ranges)
# C932, the owner's ear (16 Dec, A/B at 0 / 0.6 / 1.0): strength now 1.0; «allegro e serio leggermente di più,
# prudente va bene così»; warm and calm, liked at 0.6, rescaled to sound at 1.0 as they did at 0.6
PRESETS = {"neutral": (1.00, 1.00, 1.00, 0.00, 1.000, 1.00),
           "calm": (1.036, 0.91, 0.91, 0.048, 0.991, 0.97),
           "warm": (1.018, 1.06, 1.00, 0.024, 1.009, 1.00),
           "cheerful": (0.90, 1.25, 1.20, 0.00, 1.035, 1.00),
           "serious": (1.10, 0.82, 0.82, 0.12, 0.975, 1.00),
           "careful": (1.12, 0.80, 0.80, 0.15, 0.975, 1.00)}
# the bounds (M436): Whisper's errors did not grow anywhere in 0.80–1.50 and in pitch 0.96–1.04, but its noise is ±3
# points on 6 sentences, so a narrower range is kept; Piper's audio already peaks at full scale, so never louder
LENGTH = (0.92, 1.30)
PITCH = (0.96, 1.04)
VOLUME = (0.8, 1.0)
PAUSE_MAX = 1.0
ELASTIC = 0.66                 # M436: Piper's duration moves by 0.66 × the length scale's change (not 1 ×)

_W = r"(?<![\w'])"
CUES = (  # (preset, cause, pattern) in order of priority: a warning wins over an apology, an apology over good news
    ("careful", "un avvertimento", re.compile(
        _W + r"(attenzion\w*|attent[oaie]|pericol\w*|occhio|avviso|non (toccare|aprire|spegnere|usare|lasciare|dimenticare)"
        r"|ricordati di|importante|warning|careful|danger\w*|beware|do not|don't)\b|⚠", re.I)),
    ("serious", "un errore o delle scuse", re.compile(
        _W + r"(purtroppo|scusa\w*|mi dispiace|non (sono|è|e') riuscit\w*|non riesco|non ci sono riuscit\w*|errore|errori"
        r"|fallit\w*|guast\w*|sorry|unfortunately|failed|error|couldn't|could not|apolog\w*)\b|❌", re.I)),
    ("cheerful", "una bella notizia o uno scherzo", re.compile(
        _W + r"(evviva|perfett\w*|ottim\w*|fantastic\w*|benissimo|che bello|bellissim\w*|congratulazioni|complimenti|auguri"
        r"|ce l'ho fatta|ce l'abbiamo fatta|ci sono riuscit\w*|fatto!|a(h)?a(h)+|e(h)?e(h)+|hurra|great|awesome|congratulations"
        r"|hooray|done!|ha(ha)+)\b|[😀😁😂😃😄😆😊🤣🥳🎉✅✨]", re.I)),
    ("warm", "un saluto o un grazie", re.compile(
        _W + r"(buongiorno|buonanotte|buonasera|ciao|grazie|a presto|un abbraccio|ti voglio bene|bentornat\w*|good morning"
        r"|good night|thank\w*|welcome back)\b|[❤💗💕🤗]", re.I)),
)
NOT_BAD = re.compile(_W + r"(nessun|senza|zero|niente|no) (error[ei]|problem[ai]|guast[oi])\b", re.I)
TECH = re.compile(r"\d+[.,]?\d*\s?(%|°|gb|mb|kb|ms|s|v|w|a|hz|mm|cm|km|kg)\b|[=_/\\{}]|\w\(\)", re.I)
LONG = 160                     # a sentence this long, with numbers or code, is said calmly
SPLIT = re.compile(r"(?<=[.!?…])\s+|\n+")
BASE = {"joy": "warm", "longing": "warm", "worry": "calm", "stress": "calm", "melancholy": "calm", "anger": "serious"}


def cue(sentence: str) -> tuple[str, str] | None:
    """(preset, cause) of one sentence, or None when it says nothing that sets a tone."""
    s = NOT_BAD.sub(" ", sentence)                    # «nessun errore» is good news, not an error
    for preset, why, pat in CUES:
        if pat.search(s):
            return preset, why
    if len(sentence) >= LONG and len(TECH.findall(sentence)) >= 2:
        return "calm", "una spiegazione tecnica lunga"
    return None


def base(cfg) -> tuple[str, str]:
    """The answer's base preset from her measured mood (kno_mood.last): neutral when the mood is off or not recent."""
    if not cfg["AURORA_MOOD"]:
        return "neutral", ""
    from . import kno_mood
    try:
        m = kno_mood.with_anger(cfg, kno_mood.last(cfg))
    except Exception:  # noqa: BLE001 — a mood that cannot be read leaves the voice as it is
        m = None
    top = (m or {}).get("dominant") or "serenity"
    return (BASE[top], f"umore: {top}") if top in BASE else ("neutral", "")


def plan(cfg, text: str, clean, limit: int) -> list[dict] | None:
    """[{"text", "preset", "why"}] of the text, consecutive sentences of one preset together; None when the setting is
    off or every sentence is neutral (the voice exactly as before). `clean`: the text made sayable (no emoji)."""
    if not cfg["AURORA_TTS_MOOD"] or float(cfg["AURORA_TTS_MOOD_STRENGTH"]) <= 0:
        return None
    b, bwhy = base(cfg)
    out: list[dict] = []
    size = 0
    for raw in SPLIT.split(str(text or "")):
        say = clean(raw)
        if not say or size >= limit:
            continue
        say = say[:limit - size]
        size += len(say) + 1
        p, why = cue(raw) or (b, bwhy)
        if out and out[-1]["preset"] == p:
            out[-1]["text"] += " " + say
        else:
            out.append({"text": say, "preset": p, "why": why})
    return None if all(s["preset"] == "neutral" for s in out) else out


def key(segs: list[dict] | None, strength: float) -> str:
    """What the plan adds to a clip's name: nothing without one (the clips of before stay valid)."""
    return "" if segs is None else f"mood {strength:g} " + "|".join(f"{s['preset']}:{len(s['text'])}" for s in segs) + "\n"


def params(tune: list[str], preset: str, strength: float) -> dict:
    """Piper's arguments and the pitch and volume made here, for one preset at `strength` (0–1), from the voice's own
    tuning `tune` (length — tiredness included —, noise, rhythm noise, pause); always inside the measured bounds."""
    s = max(0.0, min(1.0, float(strength)))
    mL, mN, mW = (1 + s * (v - 1) for v in PRESETS[preset][:3])
    dP = s * PRESETS[preset][3]
    mP, mV = (1 + s * (v - 1) for v in PRESETS[preset][4:])
    pitch = min(max(mP, PITCH[0]), PITCH[1])
    own = float(tune[0])                              # the owner's tuning is never moved by the bounds, only the preset
    length = min(max(own * mL, min(LENGTH[0], own)), max(LENGTH[1], own))
    return {"length": round(length * pitch ** (1 / ELASTIC), 4),   # said slower by p, then played p times faster
            "noise": round(min(max(float(tune[1]) * mN, 0.0), 1.0), 4),
            "noise_w": round(min(max(float(tune[2]) * mW, 0.0), 1.0), 4),
            "pause": round(min(max(float(tune[3]) + dP, 0.0), PAUSE_MAX), 4),
            "pitch": round(pitch, 4), "volume": round(min(max(mV, VOLUME[0]), VOLUME[1]), 4)}


def shift(x: np.ndarray, p: float) -> np.ndarray:
    """The audio played p times faster (its pitch × p, its length / p): linear resampling, as sys_call.pcm16k."""
    if abs(p - 1) < 1e-4 or not x.size:
        return x
    n = max(1, int(round(x.size / p)))
    return np.interp(np.linspace(0, x.size - 1, n), np.arange(x.size), x).astype(np.float32)


def _say(binary: Path, voice: Path, text: str, a: dict) -> tuple[np.ndarray, int]:
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.wav"
        r = subprocess.run([str(binary), "-m", str(voice), "-f", str(out), "--length-scale", str(a["length"]),
                            "--noise-scale", str(a["noise"]), "--noise-w-scale", str(a["noise_w"]),
                            "--sentence-silence", str(a["pause"])], input=text.encode(), capture_output=True, timeout=120)
        if r.returncode != 0 or not out.is_file():
            raise RuntimeError(f"piper failed: {r.stderr.decode(errors='replace')[-300:]}")
        with wave.open(str(out)) as w:
            rate, raw = w.getframerate(), w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768, rate


def render(segs: list[dict], tune: list[str], strength: float, binary: Path, voice: Path) -> bytes:
    """The plan said piece by piece, each with its preset, joined in one WAV (16-bit mono, Piper's rate)."""
    parts, rate = [], 22050
    for s in segs:
        a = params(tune, s["preset"], strength)
        x, rate = _say(binary, voice, s["text"], a)
        x = shift(x, a["pitch"]) * a["volume"]
        peak = float(np.max(np.abs(x))) if x.size else 0.0
        parts.append(x * (0.98 / peak) if peak > 0.98 else x)          # louder, never clipped
    y = np.concatenate(parts) if parts else np.zeros(0, np.float32)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(y, -1, 1) * 32767).astype("<i2").tobytes())
    return buf.getvalue()
