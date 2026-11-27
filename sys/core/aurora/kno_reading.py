# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📰→🧠 From what Aurora reads to what she keeps (N154; owner, 26 Nov: «possibile che di queste cose aurora non salvi
niente in memoria?»). Before: a science item read by a routine left only the routine's last report.

seen()   called with every real result of a routine (sys_routines.record): the arXiv ids and DOIs it cites.
         - the arXiv papers are queued to the harvester («batch»: it imports each with its licence; a DOI is kept and
           said, not imported — the harvester reads arXiv and Wikipedia only);
         - a short memory of her own, per user (state/readings.json, the last KEEP): when, which routine, its first line,
           the ids, the projects it touches — read by the morning greeting and by recent();
         - a line in the matching project's novita.md: a project matches when the item says two of its words or more
           (its folder's name and its README's title, words of 5 letters or more, matched on their first 6); never a
           reserved project («riservato») nor an archived one (_name).
Nothing here may break a routine: seen() never raises.
"""
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path

from . import sys_config

KEEP = 500
ARXIV = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|arxiv:\s?)(\d{4}\.\d{4,5})(?:v\d+)?", re.I)
DOI = re.compile(r"(?<!\w)(10\.\d{4,9}/[^\s\"'<>«»()\[\]{}]+[^\s\"'<>«»()\[\]{}.,;:])")
URL = re.compile(r"https?://[^\s\"'<>«»()\[\]{}]+[^\s\"'<>«»()\[\]{}.,;:]")
WORD = re.compile(r"[a-zà-ù]{5,}")
MAX_LINKS = 12
# the plugins whose results are readings (a link checker's links are not what she read: «Report link rotti»)
READERS = {"news", "web", "publications"}


def reads_of(agent, sep: str = "__") -> str:
    """What a run's reading tools gave back (agt_loop keeps 1200 characters of each read)."""
    return "\n".join(text for name, text in getattr(agent, "reads", []) if name.split(sep)[0] in READERS)
STOP = {"della", "delle", "degli", "dalla", "nella", "sulla", "questo", "questa", "progetto", "project", "paper", "versione",
        "studio", "about", "which", "their", "there", "these", "where", "nuovo", "nuova", "prima", "dopo", "senza", "magnetic"}
log = logging.getLogger("aurora.reading")


def found(text: str) -> dict:
    """{"arxiv", "doi", "links"} in the order they appear, each once (an arXiv DOI counted as its arXiv id; links: the
    other pages cited — news articles —, their tracking parameters left out). R1 (28 Nov): the routines' results cite
    news pages, not papers (0 of 45 cited an arXiv id or a DOI): the links are what she read."""
    text = str(text or "")
    arxiv = list(dict.fromkeys(m.group(1) for m in ARXIV.finditer(text)))
    doi = []
    for m in DOI.finditer(text):
        d = m.group(1)
        a = re.fullmatch(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})(?:v\d+)?", d, re.I)
        if a:
            if a.group(1) not in arxiv:
                arxiv.append(a.group(1))
        elif d not in doi:
            doi.append(d)
    links = []
    for m in URL.finditer(text):
        u = re.sub(r"[?&](?:at_medium|at_campaign|utm_[a-z]+)=[^&#]*", "", m.group(0)).rstrip("?&")
        if not re.search(r"//(?:www\.)?(?:arxiv\.org|doi\.org)/", u) and u not in links:
            links.append(u)
    return {"arxiv": arxiv, "doi": doi, "links": links[:MAX_LINKS]}


def _file(cfg: sys_config.Config) -> Path:
    from . import sys_users_layout
    d = sys_users_layout.place(cfg, "state", getattr(cfg, "user", None))
    d.mkdir(parents=True, exist_ok=True)
    return d / "readings.json"


def recent(cfg: sys_config.Config, since: float = 0.0) -> list[dict]:
    try:
        rows = json.loads(_file(cfg).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in rows if float(r.get("at", 0)) >= since]


def _stem(w: str) -> str:
    return w[:6]


def words_of(folder: Path) -> set[str]:
    """A project's words: its name's and its README title's, 5 letters or more, as their first 6."""
    raw = folder.name.replace("-", " ").replace("_", " ")
    try:
        head = next((ln for ln in (folder / "README.md").read_text(encoding="utf-8").splitlines() if ln.startswith("#")), "")
    except OSError:
        head = ""
    return {_stem(w) for w in WORD.findall(f"{raw} {head}".lower()) if w not in STOP}


def projects_for(cfg: sys_config.Config, text: str, base: Path | None = None) -> list[str]:
    from . import prj_policy
    base = base or cfg.path("AURORA_PROJECTS_DIR")
    said = {_stem(w) for w in WORD.findall(str(text).lower())}
    out = []
    for d in sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []:
        if d.name.startswith(("_", ".")) or not prj_policy.NAME.fullmatch(d.name):
            continue
        if prj_policy.load(cfg, d.name)["riservato"]:
            continue
        if len(words_of(d) & said) >= 2:
            out.append(d.name)
    return out


def _line(entry: dict) -> str:
    day = time.strftime("%Y-%m-%d", time.localtime(entry["at"]))
    refs = [f"arXiv:{a}" for a in entry["arxiv"]] + [f"https://doi.org/{d}" for d in entry["doi"]] + entry.get("links", [])[:3]
    return f"- {day} · {entry['title']} — da «{entry['routine']}» · {' · '.join(refs)}\n"


def seen(cfg: sys_config.Config, routine: dict, text: str, now: float | None = None) -> dict | None:
    """The reading kept (and queued, and linked), or None when the result cites nothing new. Never raises."""
    try:
        return _seen(cfg, routine, text, now)
    except Exception as e:                               # noqa: BLE001 — a routine never fails for this
        log.warning("reading not kept: %s", type(e).__name__)
        return None


def _seen(cfg, routine, text, now):
    f = found(text)
    if not f["arxiv"] and not f["doi"] and not f["links"]:
        return None
    rows = recent(cfg)
    known = {x for r in rows for x in r.get("arxiv", []) + r.get("doi", []) + r.get("links", [])}
    from . import kno_harvest
    arxiv = [a for a in f["arxiv"] if a not in known and kno_harvest.possible(a)]
    doi = [d for d in f["doi"] if d not in known]
    links = [u for u in f["links"] if u not in known]
    if not arxiv and not doi and not links:
        return None
    first = next((ln.strip(" #*-·") for ln in str(text).splitlines() if ln.strip(" #*-·")), "")[:160]
    entry = {"at": now or time.time(), "routine": str(routine.get("title") or routine.get("id") or "")[:80],
             "routine_id": routine.get("id"), "title": first, "arxiv": arxiv, "doi": doi, "links": links,
             "projects": projects_for(cfg, text), "queued": bool(arxiv)}
    if arxiv:
        kno_harvest.send(cfg, "batch", ids=arxiv)       # imported with its licence by the harvester
    base = cfg.path("AURORA_PROJECTS_DIR")
    for p in entry["projects"]:
        with open(base / p / "novita.md", "a", encoding="utf-8") as fh:
            fh.write(_line(entry))
    rows = (rows + [entry])[-KEEP:]
    out = _file(cfg)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out)
    return entry
