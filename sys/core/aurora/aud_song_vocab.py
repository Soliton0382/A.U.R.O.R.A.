# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The style field that guides (owner, 2026-12-12: like the query builders of an XDR console, two letters typed and the
matching words offered, «ma intelligente»: the genre typed first, then the choices of that genre, one facet after the
other, so nobody has to know the vocabulary by heart).

Pure and deterministic, no model asked, so it answers while one types. config/song_vocab.json holds, per genre, a few
English tags the music model understands, ordered by facet (subgenre and era, mood, key, BPM, rhythm and bass, pads
and leads, vocal, structure, production); a genre with «base» inherits its base's tags after its own, and every genre
ends with the generic ones. suggest() reads what is typed: the genre recognised (the longest of its words found), the
facets already covered, the next one missing with its tags, and the completions of the word being typed — the genre's
own first, then the generic ones, then any genre's, then Italian words that map onto an English tag.
"""
from __future__ import annotations

import functools
import json
import re
from pathlib import Path

VOCAB = Path(__file__).resolve().parents[1] / "config" / "song_vocab.json"
MIN_FRAGMENT = 2                                      # two letters, as in the consoles the owner named
LIMIT = 8


@functools.lru_cache(maxsize=1)
def vocab() -> dict:
    return json.loads(VOCAB.read_text(encoding="utf-8"))


def _has(text: str, words: str) -> bool:
    """`words` in `text` as whole words (case already lowered): «metal» is not in «metallic»."""
    return re.search(rf"(?<![\w-]){re.escape(words.lower())}(?![\w-])", text) is not None


def detect(text: str) -> str | None:
    """The genre of the text: the entry whose matching words are the longest found («progressive trance» beats «trance»)."""
    low, best, size = text.lower(), None, 0
    for gid, g in vocab()["genres"].items():
        for words in g["match"]:
            if len(words) > size and _has(low, words):
                best, size = gid, len(words)
    return best


def facets(genre: str | None) -> dict[str, list[str]]:
    """{facet: [tags]} for a genre: its own tags first, then its base's, then the generic ones; no tag twice."""
    v = vocab()
    chain, g = [], genre
    while g and g in v["genres"] and g not in chain:
        chain.append(g)
        g = v["genres"][g].get("base")
    out: dict[str, list[str]] = {}
    for src in [v["genres"][c]["facets"] for c in chain] + [v["generic"]]:
        for f, tags in src.items():
            have = out.setdefault(f, [])
            have += [t for t in tags if t.lower() not in {h.lower() for h in have}]
    return out


@functools.lru_cache(maxsize=1)
def _index() -> dict[str, set[str]]:
    """Every tag of every genre and of the generic list -> the facets it belongs to."""
    v = vocab()
    idx: dict[str, set[str]] = {}
    for src in [g["facets"] for g in v["genres"].values()] + [v["generic"]]:
        for f, tags in src.items():
            for t in tags:
                idx.setdefault(t.lower(), set()).add(f)
    return idx


def covered(text: str) -> set[str]:
    """The facets the text already speaks of: a tag of theirs in it, or their own pattern (a BPM, a key, a voice)."""
    low = text.lower()
    done = {"genre"} if detect(low) else set()
    for tag, fs in _index().items():
        if _has(low, tag):
            done |= fs
    for f, spec in vocab()["facets"].items():
        if spec.get("pattern") and re.search(spec["pattern"], low):
            done.add(f)
    return done


def _label(facet: str, lang: str) -> str:
    return vocab()["facets"][facet]["it" if lang.startswith("it") else "en"]


def _fragment(text: str) -> tuple[str, str]:
    """(what is typed after the last comma or line, its last word): the first for tags of several words, the second
    for prose (the idea field: «una trance progr…»)."""
    part = re.split(r"[,\n]", text)[-1]
    if part[-1:].isspace():                           # a space typed after a word: that word is done
        return "", ""
    part = part.strip()
    return part, (part.split()[-1] if part else "")


def complete(fragment: str, genre: str | None, present: set[str], lang: str = "it") -> list[dict]:
    """The tags that start with the fragment (or one of whose words does), the genre's own first."""
    frag = fragment.lower().strip()
    if len(frag) < MIN_FRAGMENT:
        return []
    v = vocab()
    pool: list[tuple[str, str]] = []                  # (tag, facet) in the order offered
    for f, tags in facets(genre).items():
        pool += [(t, f) for t in tags]
    for g in v["genres"].values():                    # any genre's name, then any genre's tags
        pool.append((g["tag"], "genre"))
    for g in v["genres"].values():
        pool += [(t, f) for f, tags in g["facets"].items() for t in tags]
    ranked, seen = [], set(present)
    for pos, (tag, f) in enumerate(pool):
        low = tag.lower()
        if low in seen:
            continue
        if low.startswith(frag):
            rank = 0
        elif any(w.startswith(frag) for w in re.split(r"[\s,-]+", low)):
            rank = 2
        else:
            continue
        seen.add(low)
        ranked.append((rank, pos, {"tag": tag, "facet": f, "label": _label(f, lang)}))
    for pos, (word, tag) in enumerate(v["aliases"].items()):     # Italian words that map onto an English tag
        if word.startswith(frag) and tag.lower() not in seen:
            seen.add(tag.lower())
            f = sorted(_index().get(tag.lower(), {"mood"}))[0]
            ranked.append((1, pos, {"tag": tag, "facet": f, "label": _label(f, lang), "via": word}))
    return [x for _, _, x in sorted(ranked, key=lambda r: (r[0], r[1]))][:LIMIT]


def suggest(text: str, lang: str = "it") -> dict:
    """What the page shows under the field: {"genre": {"id", "label"} | None, "fragment", "completions": [{"tag",
    "facet", "label", "via"?}], "next": {"facet", "label", "tags"} | None, "missing": [facets], "avoid": [tags]}."""
    from . import aud_song_style
    v = vocab()
    text = str(text or "")[-600:]
    whole, word = _fragment(text)
    genre = detect(text)
    present = {p.strip().lower() for p in re.split(r"[,\n]", text) if p.strip()}
    found = complete(whole, genre, present, lang) if whole else []
    used = whole
    if not found and word and word != whole and whole.lower() not in _index():   # prose: the last word alone
        found, used = complete(word, genre, present, lang), word
    done = covered(text[: len(text) - len(used)] if used else text)   # the word being typed is not chosen yet
    missing = [f for f in v["order"] if f not in done]
    tags = facets(genre)
    nxt = None
    for f in missing:
        offer = ([g["tag"] for g in v["genres"].values()] if f == "genre"
                 else [t for t in tags.get(f, []) if not _has(text.lower(), t)])
        if offer:
            nxt = {"facet": f, "label": _label(f, lang), "tags": offer[:LIMIT if f != "genre" else 24]}
            break
    k = 0 if lang.startswith("it") else 1
    named = None
    if genre:
        g = v["genres"][genre]
        own = aud_song_style.GENRES.get(genre)
        named = {"id": genre, "label": own[k] if own else g["it" if k == 0 else "en"]}
    return {"genre": named, "fragment": used if found else whole, "completions": found, "next": nxt,
            "missing": missing, "avoid": list(v["avoid"])}
