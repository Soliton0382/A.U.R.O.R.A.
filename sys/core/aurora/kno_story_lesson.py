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
 sources      (C1001) what stands behind a video, from the vault's metadata only: reliability() journal / preprint /
              encyclopedia / unknown, «theorem» only with a published proof, a preprint-only scene said as one study's
              view, works() the independent works (fewer than two, and no encyclopedia article: no video), title_for()
              the title against the scenes and against an answer that rejects the topic's premise
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

LESSON = Path(__file__).resolve().parents[1] / "config" / "video_lesson.md"
RULES_CHARS = 2600                 # room for the rules: all 14 take 1,816 chars (13 took 1,624 and +496 tokens with FIELDS, M461)
BADGES = {"theorem": "🟢", "literature": "🔵", "illustration": "🟡"}
BEATS = ("open", "in", "core", "out", "close")
MAX_WORDS = 20                     # a spoken sentence a caption can carry (the lesson: one or two short sentences)
FIELDS = ('Each scene ALSO carries: "source": the list of the ANSWER\'s citation numbers that state what is said '
          '(for example [2] or [1, 3]; never empty); "badge": one of "theorem", "literature", "illustration"; '
          '"beat": where the scene stands in the story, one of "open", "in", "core", "out", "close" (the first scene '
          '"open", the last "close", in this order). "theorem" only when its source is marked peer-reviewed journal; '
          'a scene whose sources are all marked preprint says it as one study\'s view ("uno studio sostiene...").')
FICTION = re.compile(r"\b(?:imagine|let'?s dive|dive in|like in the movies|as in the movies|once upon a time|poof|"
                     r"immagin(?:a|ate|iamo)|tuffiamoci|come al cinema|come nei film|c'era una volta|buf)\b", re.I)
PLOT = re.compile(r"\b(?:chart|plot|graph|axes|axis|diagram|infographic|grafico|diagramma|assi)\b", re.I)
NO_PLOT = ", a physical scene, no chart, no axes, no diagram"
UNSAYABLE = re.compile(r"\[\d+(?:[,\s]*\d+)*\]|[*#_`|<>→←⇒~^]|[\U0001F300-\U0001FAFF☀-➿]")

# C1001 (12 Dec, a test video built on one arXiv paper against established physics, «theorem» badges on it, a title
# the scenes contradicted): the sources behind a video, read from the vault's metadata only (no network call)
LABEL = {"journal": "peer-reviewed journal (Europe PMC, or a DOI with its journal)",
         "preprint": "preprint only (arXiv: not peer-reviewed)",
         "encyclopedia": "encyclopedia article (a summary of many works)", "unknown": "unknown"}
ARXIV_ID = re.compile(r"arxiv(?:\.org/(?:abs|pdf)/|:)(\d{4}\.\d{4,5})", re.I)
DOI_IN = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>]+", re.I)
MIN_WORKS = 2                      # independent works a video rests on (an encyclopedia article counts as enough)
FRAMING = re.compile(r"\b(?:uno studio|un altro studio|un lavoro|un articolo|una ricerca|secondo (?:uno?|gli|i|questo|lo|la|il)\b|"
                     r"gli (?:stessi )?autori|i ricercatori|sostien|propon|ipotizz|a study|the authors|according to)", re.I)
FRAME = ("Secondo uno studio, ", "Per gli stessi autori, ", "Secondo un altro studio, ")   # first, same work, another
STARTERS = {"il", "lo", "la", "i", "gli", "le", "l", "un", "uno", "una", "questo", "questa", "questi", "queste", "in",
            "per", "con", "quando", "se", "non", "ogni", "anche", "nel", "nella", "nei", "nelle", "dal", "dalla", "al",
            "alla", "del", "della", "è", "c", "ci", "si", "tutti", "tutte", "esiste", "esistono",
            # C1003: more words a sentence opens with, never a name (lowercased after the prefix)
            "durante", "dopo", "prima", "oggi", "ora", "già", "più", "molti", "molte", "alcuni", "alcune", "tra", "fra",
            "su", "sul", "sulla", "sui", "sulle", "attraverso", "grazie", "circa", "quasi", "solo", "ne", "nessun",
            "nessuna", "sono", "era", "erano", "può", "possono", "ecco", "questa", "quello", "quella", "the", "a", "an",
            "this", "these", "it", "during", "after", "before", "many", "some", "when", "if", "each", "every", "there",
            # C1003, 14 Dec video: «Secondo un altro studio, Altre…» — determiners the first list missed
            "altro", "altra", "altri", "altre", "diversi", "diverse", "numerosi", "numerose", "entrambi", "entrambe",
            "tale", "tali", "certi", "certe", "parte", "spesso", "talvolta", "secondo", "other", "others", "most", "several"}
# C1003 (13 Dec, the first video of the routine): «Secondo uno studio, Tuttavia, la durata…» — a connective that opens
# the sentence makes no sense after the prefix: it is dropped (with its comma), the rest goes on in lower case
CONNECTIVE = re.compile(r"^(?:tuttavia|inoltre|infatti|invece|comunque|quindi|dunque|pertanto|perciò|però|infine|"
                        r"anzi|oltretutto|peraltro|altresì|ma|e|however|moreover|furthermore|additionally|also|"
                        r"therefore|thus|indeed|besides|but|and|in addition|in fact)\b,?\s*", re.I)
# the title: its words in the scenes (vowel-stripped stems), or an answer that rejects the topic's premise
MIN_OVERLAP = 0.2                  # M463: the 129 past videos score 0.25–1.0 (median 0.75); tonight's mismatch 0.60
STOP = set("come cosa perché perche quale quali quando dove della delle degli dello nella nelle negli nello sulla "
           "sulle sugli dalla dalle dagli alla alle agli allo sono essere viene vengono fanno fare possono davvero "
           "anche molto what does which from into with that this".split())
PREMISE = re.compile(r"\bpremessa\b[^.:\n]{0,40}?\b(?:errat|sbagliat|fals|inesatt|non (?:è )?(?:corrett|support|vera)|"
                     r"troppo generic)|\bnon supportano la premessa|\bthe premise\b[^.:\n]{0,30}?\b(?:wrong|false|"
                     r"incorrect|mistaken|not supported)", re.I)
TITLE_MAX = 110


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


def _kinds(src: dict) -> set[str]:
    """The origin words a source's metadata gives: «arxiv», «europepmc», «wikipedia», «doc»…"""
    from urllib.parse import urlparse
    out = set()
    for v in (src.get("origin"), src.get("source"), src.get("url")):
        v = str(v or "").strip().lower()
        if v.startswith("legacy:"):                         # the v1 import: legacy:arxiv_<title>, legacy:wiki_<title>
            out.add(v[7:].split("_", 1)[0])
        elif v.startswith(("http://", "https://")):
            host = urlparse(v).hostname or ""
            out |= {k for k, h in (("arxiv", "arxiv.org"), ("wikipedia", "wikipedia.org"), ("europepmc", "europepmc.org"),
                                   ("pmc", "ncbi.nlm.nih.gov")) if host == h or host.endswith("." + h)}
        elif v:
            out.add(re.split(r"[:/]", v, maxsplit=1)[0])
    return out


def reliability(src: dict) -> str:
    """journal, preprint, encyclopedia or unknown — from the metadata the vault keeps (its origin, url; a DOI and a
    journal when the import gave them). The vault keeps no DOI for an arXiv paper: one published later stays «preprint»."""
    k = _kinds(src)
    if k & {"europepmc", "pmc"} or (src.get("doi") and src.get("journal")):
        return "journal"
    if k & {"arxiv", "biorxiv", "medrxiv"}:
        return "preprint"
    if k & {"wikipedia", "wiki"}:
        return "encyclopedia"
    return "unknown"


def proof_marked(src: dict) -> bool:
    """A published proof can stand behind a «theorem»: a DOI, an explicit proof/theorem flag, or a journal's article."""
    return bool(src.get("doi") or src.get("proof") is True or src.get("theorem") is True or reliability(src) == "journal")


def _keys(src: dict) -> set[str]:
    out = set()
    for v in (src.get("doi"), src.get("origin"), src.get("source"), src.get("url")):
        if m := DOI_IN.search(str(v or "")):
            a = re.fullmatch(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})(?:v\d+)?", m.group(0).rstrip(".,;)"), re.I)
            out.add(f"arxiv:{a.group(1)}" if a else "doi:" + m.group(0).rstrip(".,;)").lower())
        if m := ARXIV_ID.search(str(v or "")):
            out.add(f"arxiv:{m.group(1)}")
    title = re.sub(r"[^\w]+", " ", str(src.get("title") or "").lower()).strip()
    if title:
        out.add("title:" + title[:80])
    return out or {"source:" + str(src.get("source") or src.get("sid") or id(src))}


def works(sources: list[dict]) -> list[list[dict]]:
    """The independent works behind `sources`: chunks of one paper (the same DOI, arXiv id or title) are one work."""
    groups: list[tuple[set[str], list[dict]]] = []
    for s in sources:
        keys, members = _keys(s), [s]
        for g in [g for g in groups if g[0] & keys]:        # merged with every group it shares a key with
            groups.remove(g)
            keys, members = keys | g[0], g[1] + members
        groups.append((keys, members))
    return [m for _, m in groups]


def enrich(reader, sources: list[dict]) -> list[dict]:
    """The answer's sources with the vault's metadata of each (origin, url, licence; a DOI, a journal and a proof flag
    when the import kept them) and their reliability. Never raises: a source not found is «unknown»."""
    try:
        found = reader.get_many([s["sid"] for s in sources if s.get("sid")]) if reader is not None else {}
    except Exception:                                       # noqa: BLE001 — the metadata is a help, never a failure
        found = {}
    out = []
    for s in sources:
        extra = dict(getattr(found.get(s.get("sid")), "extra", None) or {})
        s = {**s, **{k: str(extra[k])[:300] for k in ("origin", "url", "licence", "doi", "journal")
                     if extra.get(k) and not s.get(k)},
             **{k: True for k in ("proof", "theorem") if extra.get(k) is True}}
        out.append({**s, "reliability": reliability(s)})
    return out


def sources_block(sources: list[dict]) -> str:
    """What each source of the answer is, for the planner: «[2] Title — preprint only (arXiv: not peer-reviewed)»."""
    lines = [f"[{s['n']}] {str(s.get('title') or '')[:120]} — {LABEL[s.get('reliability') or reliability(s)]}"
             for s in sources if str(s.get("n", "")).isdigit()]
    return "SOURCES (what each one is):\n" + "\n".join(lines) if lines else ""


def frame(say: str, prefix: str = FRAME[0]) -> str:
    """The first statement of a scene said as one study's view («Secondo uno studio, …»); a question stays as it is."""
    parts = _sentences(say)
    for i, s in enumerate(parts):
        if s.endswith("?"):
            continue
        s = CONNECTIVE.sub("", s, count=1) or s
        first = re.match(r"[^\W\d_]+", s)
        word = first.group(0) if first else ""
        rest = say.replace(s[:len(word)], "", 1)
        common = word.lower() in STARTERS or re.search(rf"\b{re.escape(word.lower())}\b", rest) is not None
        s = s[0].lower() + s[1:] if word and common and word[1:] == word[1:].lower() else s   # never a name, an acronym
        parts[i] = prefix + s
        return " ".join(parts)
    return say


def _stem(w: str) -> str:
    return re.sub(r"[aeiouàèéìòù]$", "", w)[:5]


def _words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[^\W\d_]+", text.lower().replace("’", "'")) if len(w) >= 4 and w not in STOP}


def overlap(topic: str, text: str) -> float:
    """The share of the title's words (stems of 4+ letters, no function words) that the scenes say."""
    tw = _words(topic)
    return len(tw & _words(text)) / len(tw) if tw else 1.0


def title_for(topic: str, answer: str, items: list[dict]) -> tuple[str, dict | None]:
    """(the video's title, a flag or None). An answer that rejects the topic's premise, or scenes that share under
    MIN_OVERLAP of its words: the title becomes the video's own opening line (else the answer's first claim)."""
    said = " ".join(it.get("say", "") for it in items)
    rejected = PREMISE.search(answer[:500])
    score = overlap(topic, said)
    if not rejected and score >= MIN_OVERLAP:
        return topic, None
    why = "the answer rejects the topic's premise" if rejected else f"the scenes say {score:.0%} of the title's words"
    first = _sentences(items[0].get("say", "")) if items else []
    claim = first[0] if first and len(first[0]) <= TITLE_MAX else ""
    if not claim:                                           # the answer's first sentence, its premise clause cut
        text = re.sub(r"\*+|\[\d+(?:[,\s]*\d+)*\]", "", answer).strip()
        text = re.sub(r"^[^.\n]*?\bpremessa\b[^:.\n]*[:.]\s*", "", text, flags=re.I)
        sent = (_sentences(text.split("\n")[0]) or [""])[0].rstrip(".")
        claim = (sent[:1].upper() + sent[1:]) if 0 < len(sent) <= TITLE_MAX else ""
    if not claim:
        return topic, {"scene": 0, "check": "title", "note": f"{why}: no line short enough to title it, kept"}
    return claim, {"scene": 0, "check": "title", "note": f"{why}: retitled «{claim}»"}


def recheck(script: dict) -> str:
    """Why a video already made should wait for the owner rather than go out by itself, from its script.json (the
    videos made before C1001: one work behind it, a «theorem» with no published proof, a title whose premise the
    answer rejects); empty when none."""
    sources, scenes = script.get("sources") or [], script.get("scenes") or []
    by_n = {s.get("n"): s for s in sources}
    cited = {n for sc in scenes for n in sc.get("source", [])}
    used = [s for s in sources if not cited or s.get("n") in cited]
    out = []
    n_works = len(works(used))
    if used and n_works < MIN_WORKS and not any(reliability(s) == "encyclopedia" for s in used):
        out.append(f"{n_works} independent work behind it")
    if any(sc.get("badge") == "theorem" and not any(proof_marked(by_n[n]) for n in sc.get("source", []) if n in by_n)
           for sc in scenes):
        out.append("a theorem badge with no published proof")
    if not script.get("title") and PREMISE.search(str(script.get("answer") or "")[:500]):
        out.append("the answer rejects its title's premise")
    return "; ".join(out)


def stop_reason(flags: list[dict]) -> str:
    """Why the video is not made, from the checklist's flags (empty: it is made)."""
    return "; ".join(f["note"] for f in flags if f.get("stop"))


def review(items: list[dict], sources: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    """The checklist on a draft: (the scenes revised, flags {"scene", "check", "note"[, "stop"]}, the sentences cut).
    `sources`: the answer's ({"n", ...}, enrich()'s metadata when there); a scene must cite one of their numbers or it
    goes. C1001: a «theorem» needs a published proof in its source; a scene resting only on preprints is said as one
    study's view; fewer than MIN_WORKS independent works (and no encyclopedia article) stop the video (stop_reason)."""
    valid = {int(s["n"]) for s in sources if str(s.get("n", "")).isdigit()} or set(range(1, len(sources) + 1))
    by_n = {int(s["n"]) if str(s.get("n", "")).isdigit() else k: s for k, s in enumerate(sources, 1)}
    flags, cut, kept, framed = [], [], [], []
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
        srcs = [by_n[n] for n in it["source"] if n in by_n]
        if it["badge"] == "theorem" and not any(proof_marked(s) for s in srcs):
            it["badge"] = "literature"
            flags.append({"scene": i + 1, "check": "badge",
                          "note": "theorem without a published proof in its source (no DOI, journal or proof flag): literature"})
        # one preprint alone behind a statement: one study's view (two independent works behind it: corroborated)
        if (srcs and all(reliability(s) == "preprint" for s in srcs) and len(works(srcs)) == 1
                and not FRAMING.search(it.get("say", ""))):
            work = min(_keys(srcs[0]))
            it["say"] = frame(it.get("say", ""), FRAME[1] if work in framed else FRAME[2] if framed else FRAME[0])
            framed.append(work)
            flags.append({"scene": i + 1, "check": "preprint", "note": "only one preprint behind it: said as one study's view"})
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
    used = [by_n[n] for it in out for n in it["source"] if n in by_n]
    n_works = len(works(used))
    if out and n_works < MIN_WORKS and not any(reliability(s) == "encyclopedia" for s in used):
        flags.append({"scene": 0, "check": "sources", "stop": True, "works": n_works,
                      "note": f"{n_works} independent work behind the video (at least {MIN_WORKS}, or an encyclopedia article)"})
    return out, flags, cut

