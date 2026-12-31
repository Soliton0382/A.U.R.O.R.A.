# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N205: the DJ composes with a form (owner, 1 Jan: «come si compongono i brani… hanno una intro, una chiusura e una
parte centrale… così modifichiamo dj in modo che cominci a comporre musica come si deve»).

Until N205 an instrumental song reached the music model with the lyrics field set to «[instrumental]» only: no form at
all. Here a form per genre — sections counted in phrases of 8 bars, each with an energy 0–1, the motif it carries
(A, B, break, none) and its role — is picked from the song's genre and caption (pick), fitted to the length asked at
the song's tempo (fit) and written as a block of section marks with no words (marks) for ACE-Step's lyrics field.

Tags: only those ACE-Step 1.5 documents for the lyrics field, in sys/runtime/ace-step/docs/en/Tutorial.md,
«Common Structure Tags» — [Intro] [Verse] [Pre-Chorus] [Chorus] [Bridge] [Outro] [Build] [Drop] [Breakdown]
[Instrumental] [Guitar Solo] [Piano Interlude] [Fade Out] — combined with one short modifier by «-» («[Chorus -
anthemic]», same page: «don't stack too many tags», the model may sing the tag's words), and its «Writing Instrumental
Music» example («[Intro - ambient] … [Outro - fade out]»); docs/en/ace_step_musicians_guide.md: structure tags with no
words give «a roadmap for energy and dynamics». The form's section kinds map to them:

    intro → Intro          build / buildup / riser / tension / layers in → Build      drop / full / variation → Drop
    breakdown / break / layers out → Breakdown    verse / groove / theme → Verse      pre-chorus → Pre-Chorus
    chorus / hook / climax → Chorus               bridge / development → Bridge       solo → Guitar Solo
    outro / coda → Outro

[Inst], [Build] and [Drop] need no mapping where the docs list them; «[inst]» is only ACE-Step's alias of
«[instrumental]» (acestep/api/server_utils.is_instrumental), not a section tag, so it is not used.

Not in the docs, so not sent: the length of a section. The bars and seconds go into the song's .song.json (the plan),
the model gets the order and the character of the sections. Whether it follows them is to be measured (ROADMAP N205
F2); when it does not, F3 generates the sections one by one and stitches them on the beat (N204).

Lengths: every section is a whole number of 8-bar phrases except the last one, which takes the remainder (the audio
length is fixed in seconds by the caller, the outro's tail absorbs it): the total is the target within one bar.
Sections of a higher `drop` rank leave first when the length is too short for the whole form.
"""
from __future__ import annotations

import re

PHRASE = 8                                           # bars in a phrase: the unit a section is counted in
TAGS = ("Intro", "Verse", "Pre-Chorus", "Chorus", "Bridge", "Outro", "Build", "Drop", "Breakdown", "Instrumental",
        "Guitar Solo", "Piano Interlude", "Fade Out")          # ACE-Step's documented structure tags (Tutorial.md)
KIND_TAG = {"intro": "Intro", "build": "Build", "buildup": "Build", "tension": "Build", "layers_in": "Build",
            "drop": "Drop", "full": "Drop", "variation": "Drop", "breakdown": "Breakdown", "break": "Breakdown",
            "layers_out": "Breakdown", "verse": "Verse", "groove": "Verse", "theme": "Verse", "pre": "Pre-Chorus",
            "chorus": "Chorus", "hook": "Chorus", "climax": "Chorus", "bridge": "Bridge", "development": "Bridge",
            "solo": "Guitar Solo", "outro": "Outro", "coda": "Outro"}


def _s(kind, bars, energy, motif, mod, role, drop=0):
    """One section: kind (→ tag), bars, energy 0–1, motif (A, B, break, none), the tag's modifier, its role; `drop`:
    0 always kept, higher ranks leave first when the song is too short."""
    return {"kind": kind, "bars": bars, "energy": energy, "motif": motif, "mod": mod, "role": role, "drop": drop}


FORMS: dict[str, dict] = {
    "trance": {"bpm": 138, "words": ("trance",), "sections": [
        _s("intro", 32, 0.35, "none", "atmospheric", "kick and pads, the DJ's mix-in"),
        _s("build", 16, 0.5, "none", "building energy", "bass and percussion layers come in", 2),
        _s("breakdown", 16, 0.3, "A", "main theme", "motif A presented on pads, no kick"),
        _s("buildup", 8, 0.65, "A", "riser", "riser and snare roll"),
        _s("drop", 32, 1.0, "A", "main theme", "motif A in full, kick back"),
        _s("breakdown", 16, 0.3, "B", "new melody", "motif B, the contrast", 3),
        _s("buildup", 8, 0.7, "B", "riser", "second riser", 3),
        _s("drop", 32, 1.0, "A", "main theme varied", "motif A varied, the peak", 3),
        _s("outro", 32, 0.35, "none", "fade out", "layers out, the DJ's mix-out")]},
    "techno": {"bpm": 130, "words": ("techno", "minimal", "industrial", "acid"), "sections": [
        _s("intro", 32, 0.35, "none", "minimal", "kick and hats, the mix-in"),
        _s("layers_in", 32, 0.55, "A", "building energy", "bass and the main loop come in", 2),
        _s("tension", 16, 0.7, "A", "building energy", "filter opening, tension"),
        _s("break", 16, 0.3, "break", "minimal", "kick out, the loop alone"),
        _s("full", 32, 1.0, "A", "full energy", "everything in, the main loop"),
        _s("variation", 32, 0.9, "B", "variation", "a new stab or percussion over the groove", 3),
        _s("layers_out", 16, 0.55, "none", "minimal", "layers leave", 3),
        _s("outro", 32, 0.35, "none", "fade out", "kick and hats, the mix-out")]},
    "house": {"bpm": 124, "words": ("house", "edm", "electro", "big room", "dance", "dubstep", "drum and bass",
                                    "dnb", "breakbeat", "garage", "disco", "eurodance", "future bass"), "sections": [
        _s("intro", 16, 0.35, "none", "groove", "drums and bass, the mix-in"),
        _s("groove", 16, 0.55, "A", "groove", "the chords' groove, motif A hinted", 2),
        _s("build", 8, 0.7, "A", "riser", "riser"),
        _s("drop", 16, 1.0, "A", "main theme", "motif A in full"),
        _s("breakdown", 16, 0.3, "B", "new melody", "motif B, space", 3),
        _s("build", 8, 0.7, "B", "riser", "second riser", 3),
        _s("drop", 16, 1.0, "A", "main theme varied", "motif A varied", 3),
        _s("outro", 16, 0.35, "none", "fade out", "drums and bass, the mix-out")]},
    "pop": {"bpm": 110, "words": ("pop", "ballad", "synthwave", "italo", "k-pop", "r&b", "soul", "funk"), "sections": [
        _s("intro", 8, 0.35, "A", "", "the hook hinted"),
        _s("verse", 16, 0.5, "none", "", "first verse"),
        _s("pre", 8, 0.65, "none", "", "lift toward the chorus", 2),
        _s("chorus", 16, 0.9, "A", "", "the hook"),
        _s("verse", 16, 0.5, "none", "", "second verse", 3),
        _s("pre", 8, 0.65, "none", "", "lift again", 3),
        _s("chorus", 16, 0.9, "A", "", "the hook again", 3),
        _s("bridge", 8, 0.55, "B", "", "the contrast", 1),
        _s("chorus", 16, 1.0, "A", "anthemic", "the last chorus, biggest"),
        _s("outro", 8, 0.35, "A", "fade out", "the hook fades")]},
    "rock": {"bpm": 120, "words": ("rock", "metal", "punk", "grunge"), "sections": [
        _s("intro", 8, 0.5, "A", "", "the riff"),
        _s("verse", 16, 0.6, "none", "", "first verse"),
        _s("chorus", 16, 0.9, "A", "", "the chorus"),
        _s("verse", 16, 0.6, "none", "", "second verse", 3),
        _s("chorus", 16, 0.9, "A", "", "the chorus again", 3),
        _s("solo", 16, 0.95, "B", "", "the solo, motif B", 1),
        _s("chorus", 16, 1.0, "A", "powerful", "the last chorus"),
        _s("outro", 8, 0.5, "A", "", "the riff closes")]},
    "hiphop": {"bpm": 90, "words": ("hip hop", "hip-hop", "hiphop", "rap", "trap", "boom bap", "drill"), "sections": [
        _s("intro", 8, 0.35, "A", "", "the sample alone"),
        _s("verse", 16, 0.6, "none", "groove", "the beat, first verse"),
        _s("hook", 8, 0.8, "A", "", "the hook"),
        _s("verse", 16, 0.6, "none", "groove", "second verse", 2),
        _s("hook", 8, 0.8, "A", "", "the hook again", 2),
        _s("bridge", 8, 0.45, "B", "", "a switch, motif B", 1),
        _s("hook", 8, 0.85, "A", "", "the last hook"),
        _s("outro", 8, 0.35, "A", "fade out", "the sample fades")]},
    "ambient": {"bpm": 80, "words": ("ambient", "lo-fi", "lofi", "chill", "downtempo", "drone", "meditative",
                                     "new age", "sleep"), "sections": [
        _s("intro", 16, 0.2, "none", "ambient", "space, a first pad"),
        _s("theme", 32, 0.4, "A", "main theme", "motif A, slow"),
        _s("build", 16, 0.55, "A", "slow swell", "a slow swell", 2),
        _s("bridge", 32, 0.45, "B", "new melody", "motif B", 1),
        _s("theme", 32, 0.5, "A", "main theme varied", "motif A returns, varied", 3),
        _s("outro", 16, 0.2, "none", "fade out", "the pads dissolve")]},
    "cinematic": {"bpm": 100, "words": ("cinematic", "classical", "orchestral", "orchestra", "soundtrack", "score",
                                        "epic", "chamber"), "sections": [
        _s("intro", 8, 0.25, "none", "ambient", "the scene opens"),
        _s("theme", 16, 0.45, "A", "main theme", "the main theme"),
        _s("theme", 16, 0.5, "B", "second theme", "the second theme", 2),
        _s("development", 16, 0.6, "A", "", "the themes developed", 3),
        _s("build", 8, 0.75, "A", "building energy", "the rise"),
        _s("climax", 16, 1.0, "A", "powerful", "the main theme at its full"),
        _s("coda", 8, 0.3, "none", "fade out", "the coda")]},
    "generic": {"bpm": 110, "words": (), "sections": [
        _s("intro", 8, 0.35, "none", "", "the opening"),
        _s("theme", 16, 0.55, "A", "main theme", "motif A"),
        _s("chorus", 16, 0.85, "A", "", "motif A at its full"),
        _s("theme", 16, 0.55, "A", "main theme varied", "motif A varied", 2),
        _s("bridge", 8, 0.5, "B", "new melody", "motif B, the contrast", 1),
        _s("chorus", 16, 0.9, "A", "", "motif A, the last time"),
        _s("outro", 8, 0.35, "none", "fade out", "the close")]},
}
MODS = frozenset(s["mod"] for f in FORMS.values() for s in f["sections"] if s["mod"])


def _genre_text(genre_or_tags) -> str:
    """The text a form is picked from: a string as it is; a song's dict → its genre's own tags (aud_song_style) first,
    then its caption (the genre chosen wins over a word of the caption)."""
    if isinstance(genre_or_tags, dict):
        style = genre_or_tags.get("style") or {}
        g = str(style.get("genre") or "") if isinstance(style, dict) else ""
        try:
            from . import aud_song_style
            g_tags = aud_song_style.GENRES.get(g, ("", "", ""))[2]
        except (ImportError, AttributeError):
            g_tags = ""
        return " , ".join(x for x in (g.replace("_", " "), g_tags, str(genre_or_tags.get("caption") or "")) if x)
    if isinstance(genre_or_tags, (list, tuple)):
        return ", ".join(map(str, genre_or_tags))
    return str(genre_or_tags or "")


def pick(genre_or_tags) -> dict:
    """The form for a genre, a list of tags, a style text or a song ({"style": {"genre"}, "caption"}): the form whose
    word comes first in the text (the longer word on a tie); «generic» when none. A copy: the caller may change it."""
    text = _genre_text(genre_or_tags).lower()
    best = None
    for name, f in FORMS.items():
        for w in f["words"]:
            m = re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", text)
            if m and (best is None or (m.start(), -len(w)) < best[0]):
                best = ((m.start(), -len(w)), name)
    name = best[1] if best else "generic"
    f = FORMS[name]
    return {"name": name, "bpm": f["bpm"], "sections": [dict(s) for s in f["sections"]]}


def _beats(time_signature) -> int:
    try:
        n = int(str(time_signature or "4").split("/")[0])
    except ValueError:
        n = 4
    return n if 2 <= n <= 12 else 4


def fit(form: dict, seconds: float, bpm: float | None = None, time_signature=None) -> dict:
    """The form scaled to `seconds` at `bpm` (the form's own when None): sections in whole 8-bar phrases (the last
    takes the remainder), the total within one bar of the target; each section's start and seconds from the tempo.
    Sections of the highest `drop` rank leave first while the target is shorter than one phrase per section."""
    bpm = float(bpm or form["bpm"])
    beats = _beats(time_signature)
    bar_s = beats * 60.0 / bpm
    target = max(PHRASE, int(round(float(seconds) / bar_s)))
    secs = [dict(s) for s in form["sections"]]
    while len(secs) > 2 and PHRASE * len(secs) > target:
        top = max(s["drop"] for s in secs)
        if top == 0:
            break
        secs = [s for s in secs if s["drop"] != top]
    while len(secs) > 2 and PHRASE * len(secs) > target:   # still too long: the middle sections leave, the ends stay
        secs.pop(len(secs) // 2)
    whole = sum(s["bars"] for s in secs)
    ideal = [s["bars"] * target / whole for s in secs]
    bars = [max(PHRASE, int(x // PHRASE) * PHRASE) for x in ideal]
    while sum(bars) + PHRASE <= target:                    # the phrases left go where the form wanted most
        i = max(range(len(bars)), key=lambda k: ideal[k] - bars[k])
        bars[i] += PHRASE
    while sum(bars) > target and any(b > PHRASE for b in bars):   # too long (the minimums): trim the longest
        i = max(range(len(bars)), key=lambda k: bars[k] - ideal[k] if bars[k] > PHRASE else -1e9)
        bars[i] -= PHRASE
    # the tail: the outro absorbs the remainder (< 8 bars); in a song shorter than two phrases it is shortened
    bars[-1] = max(1, bars[-1] + target - sum(bars))
    out, t = [], 0.0
    for s, b in zip(secs, bars):
        sec = round(b * bar_s, 2)
        out.append({**s, "bars": b, "start_s": round(t, 2), "seconds": sec, "tag": mark(s)})
        t += b * bar_s
    return {"name": form["name"], "bpm": round(bpm, 2), "beats_per_bar": beats, "bars": sum(bars),
            "seconds": round(t, 2), "target_s": float(seconds), "sections": out}


def mark(section: dict) -> str:
    """One section's mark: «[Tag]» or «[Tag - modifier]», only ACE-Step's documented tags."""
    tag = KIND_TAG.get(section["kind"], "Instrumental")
    return f"[{tag} - {section['mod']}]" if section.get("mod") else f"[{tag}]"


def marks(form: dict) -> str:
    """The instrumental «lyrics»: one mark per section, a blank line between (Tutorial.md: «Clear Section
    Separation»), no words."""
    return "\n\n".join(s.get("tag") or mark(s) for s in form["sections"])


_LINE = re.compile(r"^\[([A-Za-z -]+?)(?: - ([a-z ]+))?\]$")


def wordless(lyrics) -> bool:
    """True when the lyrics hold no words to sing: empty, «[instrumental]»/«[inst]», or only marks this module writes
    (a documented tag and one of its own modifiers per line). What a minor's song may carry (N197 F3b)."""
    text = str(lyrics or "").strip()
    if text.lower() in ("", "[instrumental]", "[inst]"):
        return True
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = _LINE.match(line)
        if not m or m.group(1) not in TAGS or (m.group(2) is not None and m.group(2) not in MODS):
            return False
    return True


def enabled(cfg) -> bool:
    """AURORA_SONG_FORM (on|off, default on): off sends the bare «[instrumental]» as before N205."""
    try:
        v = cfg["AURORA_SONG_FORM"]
    except KeyError:
        return True
    return str(v).strip().lower() not in ("off", "false", "0", "no")


def plan(cfg, song: dict, seconds: float) -> dict:
    """The song with its form: an instrumental («[instrumental]» or empty lyrics), not a cover (it keeps its source's
    shape), with AURORA_SONG_FORM on → lyrics = the marks, `form` = the plan for .song.json. A song that already
    carries marks (sung again: «same form, different seed») is left as it is. Anything else unchanged."""
    lyrics = str(song.get("lyrics") or "").strip().lower()
    if song.get("cover") or not enabled(cfg) or lyrics not in ("", "[instrumental]", "[inst]"):
        return song
    f = fit(pick(song), seconds, song.get("bpm"), song.get("time_signature"))
    return {**song, "lyrics": marks(f), "form": f}
