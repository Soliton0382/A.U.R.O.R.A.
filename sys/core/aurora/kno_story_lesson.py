# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The lesson of the science videos inside the story agent (N184, step 1; owner, 12 Dec: «le lezioni per il video
devono servire ad Aurora per crearli, quindi che li abbia dentro il codice, o almeno che vengano richiamate
dall'agente che crea i video»).

config/video_lesson.md is the method of a science video made by hand, written generically. Two uses here:
 plan_prompt  the planner's system prompt (kno_story.SYS_SCENES) + the fields each scene must carry (source, badge,
              beat) + the lesson's «Planning rules», whole bullets up to RULES_CHARS (the local model's room)
 review       the lesson's «Checklist» on a draft, deterministic, no model call: unsourced scenes cut, missing badges
              and beats set, fiction cues, plots in a picture prompt, an arc out of order, captions the voice cannot
              say as written: revised where a rule says how, flagged otherwise
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

LESSON = Path(__file__).resolve().parents[1] / "config" / "video_lesson.md"
RULES_CHARS = 2600                 # room for the rules: all 13 take 1,624 chars, +496 tokens with FIELDS (M-row, 12 Dec)
BADGES = {"theorem": "🟢", "literature": "🔵", "illustration": "🟡"}
BEATS = ("open", "in", "core", "out", "close")
MAX_WORDS = 20                     # a spoken sentence a caption can carry (the lesson: one or two short sentences)
FIELDS = ('Each scene ALSO carries: "source": the list of the ANSWER\'s citation numbers that state what is said '
          '(for example [2] or [1, 3]; never empty); "badge": one of "theorem", "literature", "illustration"; '
          '"beat": where the scene stands in the story, one of "open", "in", "core", "out", "close" (the first scene '
          '"open", the last "close", in this order).')
FICTION = re.compile(r"\b(?:imagine|let'?s dive|dive in|like in the movies|as in the movies|once upon a time|poof|"
                     r"immagin(?:a|ate|iamo)|tuffiamoci|come al cinema|come nei film|c'era una volta|buf)\b", re.I)
PLOT = re.compile(r"\b(?:chart|plot|graph|axes|axis|diagram|infographic|grafico|diagramma|assi)\b", re.I)
NO_PLOT = ", a physical scene, no chart, no axes, no diagram"
UNSAYABLE = re.compile(r"\[\d+(?:[,\s]*\d+)*\]|[*#_`|<>→←⇒~^]|[\U0001F300-\U0001FAFF☀-➿]")


@lru_cache(maxsize=4)
def _read(path: str, mtime: float) -> dict[str, str]:
    out, head = {}, ""
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            head = line[3:].strip()
            out[head] = ""
        elif head:
            out[head] += line + "\n"
    return {k: v.strip() for k, v in out.items()}


def load(path: Path = LESSON) -> dict[str, str]:
    """The lesson's sections, {heading: text}; read again when the file changes."""
    return _read(str(path), path.stat().st_mtime)


def rules(path: Path = LESSON) -> list[str]:
    return [ln[2:].strip() for ln in load(path).get("Planning rules", "").splitlines() if ln.startswith("- ")]


def rules_text(limit: int = RULES_CHARS, path: Path = LESSON) -> str:
    """The planning rules as a block, whole bullets only, the first ones first, within `limit` characters."""
    out, used = [], 0
    for r in rules(path):
        line = f"- {r}\n"
        if used + len(line) > limit:
            break
        out.append(line)
        used += len(line)
    return "".join(out).rstrip()


def plan_prompt(base: str, limit: int = RULES_CHARS) -> str:
    """The planner's system prompt with the lesson in it; the base alone if the lesson cannot be read."""
    try:
        block = rules_text(limit)
    except OSError:
        return base
    return f"{base}\n{FIELDS}\n\nTHE LESSON (rules every video follows):\n{block}" if block else base


def fields(raw: dict, say: str) -> dict:
    """The lesson's fields of one scene as the model wrote them; the citation marks in its words count as sources."""
    src = raw.get("source", raw.get("sources"))
    src = src if isinstance(src, list) else [src] if src not in (None, "") else []
    nums = {int(x) for s in src for x in re.findall(r"\d+", str(s))}
    nums |= {int(x) for m in re.findall(r"\[([\d,\s]+)\]", say) for x in re.findall(r"\d+", m)}
    badge, beat = str(raw.get("badge", "")).strip().lower(), str(raw.get("beat", "")).strip().lower()
    return {"source": sorted(nums), "badge": badge if badge in BADGES else "", "beat": beat if beat in BEATS else ""}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def _beat_at(i: int, n: int) -> str:
    if i == 0:
        return "open"
    if i == n - 1:
        return "close"
    return BEATS[1 + min(2, 3 * (i - 1) // max(1, n - 2))]


def review(items: list[dict], sources: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    """The checklist on a draft: (the scenes revised, flags {"scene", "check", "note"}, the sentences cut).
    `sources`: the answer's ({"n", ...}); a scene must cite one of their numbers or it goes."""
    valid = {int(s["n"]) for s in sources if str(s.get("n", "")).isdigit()} or set(range(1, len(sources) + 1))
    flags, cut, kept = [], [], []
    for i, it in enumerate(items):
        it = {**it, "source": [n for n in it.get("source", []) if n in valid]}
        if not it["source"]:
            flags.append({"scene": i + 1, "check": "source", "note": "no source in the answer: cut"})
            cut += _sentences(it.get("say", "")) or [it.get("say", "")]
            continue
        kept.append(it)
    out = []
    for i, it in enumerate(kept):
        it = dict(it)
        if it.get("badge") not in BADGES:
            it["badge"] = "literature"
            flags.append({"scene": i + 1, "check": "badge", "note": "missing: set to literature (it has a source)"})
        say = re.sub(r"\s+(?=[.,;:!?])", "", re.sub(r"\s{2,}", " ", UNSAYABLE.sub("", it.get("say", "")))).strip()
        if say != it.get("say", ""):
            flags.append({"scene": i + 1, "check": "captions", "note": "marks the voice cannot say: removed"})
            it["say"] = say
        for s in _sentences(say):
            if len(s.split()) > MAX_WORDS:
                flags.append({"scene": i + 1, "check": "captions", "note": f"a sentence of {len(s.split())} words"})
        if m := FICTION.search(say):
            flags.append({"scene": i + 1, "check": "fiction", "note": f"fiction cue «{m.group(0)}»"})
        if PLOT.search(it.get("image", "")):
            it["image"] = it["image"].rstrip(" .") + NO_PLOT
            flags.append({"scene": i + 1, "check": "plots", "note": "a plot in the picture prompt: now a physical scene"})
        out.append(it)
    for i, it in enumerate(out):
        if it.get("beat") not in BEATS:
            it["beat"] = _beat_at(i, len(out))
    order = [BEATS.index(it["beat"]) for it in out]
    if out and (out[0]["beat"] != "open" or out[-1]["beat"] != "close" or order != sorted(order)):
        flags.append({"scene": 0, "check": "arc", "note": "beats out of order: " + " → ".join(it["beat"] for it in out)})
    return out, flags, cut

