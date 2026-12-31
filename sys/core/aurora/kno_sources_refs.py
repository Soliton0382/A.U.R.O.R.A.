# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔎 The references of a project, read from its own files (ROADMAP N206, part of kno_sources_audit).

extract(root, paths) → the project's references, one per source, with where they are cited:
  - BibTeX (.bib): every entry, its key, type, title, year, venue, DOI and arXiv id (the «doi», «eprint» with
    «archivePrefix = arXiv», «url» and «note» fields are all read);
  - LaTeX (.tex): the keys of \\cite, \\citep, \\citet, \\parencite, \\autocite, \\nocite … (starred, with optional
    arguments), each with the file and line where it is cited; \\bibitem entries of a thebibliography with the DOI or
    arXiv id written in their text;
  - markdown, text and TeX: every DOI (10.NNNN/…) and arXiv id (arXiv:NNNN.NNNNN[vN], old style hep-th/NNNNNNN,
    arxiv.org/abs/… links) written in them — this covers a docs/sources list (docs/sources.md, docs/SOURCES.md …),
    which is read like any other document.
One source is one identity: a bib key, else its DOI, else its arXiv id; a DOI or arXiv id met in prose that is also a
bib entry's is the same source (its places are added to the entry's). Aurora's own folders (prereg/, reviews/,
novelty/ …: what Aurora wrote, the literature check's search results among them), the audit's own reports and the
ledger are never read as citations. Links are never followed (prj_safeio).
"""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

from . import prj_safeio

TEXT_EXT = {".bib", ".tex", ".md", ".txt", ".rst", ".markdown"}
SKIP_DIRS = frozenset({".git", ".venv", "venv", "node_modules", "__pycache__", ".cache", ".ipynb_checkpoints",
                       "prereg", "reviews", "discover", "longrun", "novelty"})     # the last five: prj_prereg.LOCKED
SKIP_NAME = re.compile(r"^(AUDIT_FONTI_.*|sources\.json)$")
FILE_MAX = 2_000_000          # a text file read at most this far
FILES_MAX = 3000              # text files read per audit
WALK_MAX = 100_000            # entries walked per audit
PLACES_MAX = 12               # places kept per source
CONTEXTS_MAX, CONTEXT_CHARS = 3, 500   # citing sentences kept per source (for the brick/context reading)
REFS_MAX = 600                # sources kept per audit

DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>{}\\|^`]+)", re.I)
ARXIV_NEW = r"\d{4}\.\d{4,5}"
ARXIV_OLD = r"[a-z][a-z.-]{1,20}(?:\.[A-Z]{2})?/\d{7}"
ARXIV_ID = re.compile(rf"^(?P<id>{ARXIV_NEW}|{ARXIV_OLD})(?:v(?P<v>\d+))?$")
ARXIV_PROSE = re.compile(rf"(?:\barXiv:\s*|arxiv\.org/(?:abs|pdf)/)(?P<id>{ARXIV_NEW}|{ARXIV_OLD})(?:v(?P<v>\d+))?",
                         re.I)
CITE = re.compile(r"\\(?:[A-Za-z]*cite[a-zA-Z]*|nocite)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}")
BIBITEM = re.compile(r"\\bibitem\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
TRAIL = ".,;:)]}>'\""


def clean_doi(s: str) -> str:
    """A DOI as written → its canonical form (lower case, no resolver prefix, no trailing punctuation); "" if none."""
    s = str(s or "").strip()
    s = re.sub(r"^(?:https?://)?(?:dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I)
    m = DOI.search(s)
    if not m:
        return ""
    d = m.group(1)
    while d and d[-1] in TRAIL:
        if d[-1] == ")" and d.count("(") >= d.count(")"):   # 10.1016/S0140-6736(97)11096-0 keeps its parenthesis
            break
        d = d[:-1]
    return d.lower()


def clean_arxiv(s: str) -> tuple[str, int | None]:
    """An arXiv id as written → (id without version, version or None); ("", None) if it is not one."""
    s = re.sub(r"^(?:arxiv:\s*)", "", str(s or "").strip(), flags=re.I)
    s = re.sub(r"^(?:https?://)?(?:www\.)?arxiv\.org/(?:abs|pdf)/", "", s, flags=re.I).removesuffix(".pdf")
    m = ARXIV_ID.match(s)
    if not m:
        return "", None
    return m.group("id"), int(m.group("v")) if m.group("v") else None


# ---- BibTeX --------------------------------------------------------------------------------------------------
def _balanced(text: str, i: int, close: str) -> int:
    """The index of the character closing the group opened just before i (nested braces skipped), or len(text)."""
    depth = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            if depth == 0:
                return i
            depth -= 1
        elif c == close and depth == 0:
            return i
        i += 1
    return len(text)


def _fields(body: str) -> dict:
    out, i = {}, 0
    while i < len(body):
        m = re.compile(r"\s*,?\s*([A-Za-z][\w:-]*)\s*=\s*").match(body, i)
        if not m:
            break
        name, i = m.group(1).lower(), m.end()
        if i < len(body) and body[i] in "{\"":
            close = "}" if body[i] == "{" else "\""
            j = _balanced(body, i + 1, close) if close == "}" else body.find("\"", i + 1)
            j = len(body) if j < 0 else j
            val, i = body[i + 1:j], j + 1
        else:
            m2 = re.compile(r"[^,]*").match(body, i)
            val, i = m2.group(0), m2.end()
        out[name] = " ".join(val.replace("{", "").replace("}", "").split())
    return out


def parse_bib(text: str) -> list[dict]:
    """The entries of a .bib text: {key, type, fields}; @comment, @string and @preamble left out."""
    out, pos = [], 0
    for m in re.finditer(r"@\s*([A-Za-z]+)\s*([{(])", text):
        if m.start() < pos:
            continue
        kind = m.group(1).lower()
        end = _balanced(text, m.end(), ")" if m.group(2) == "(" else "}")
        pos = end
        if kind in ("comment", "string", "preamble"):
            continue
        body = text[m.end():end]
        key, _, rest = body.partition(",")
        key = key.strip()
        if key:
            out.append({"key": key, "type": kind, "fields": _fields(rest), "line": text.count("\n", 0, m.start()) + 1})
    return out


def _bib_ids(f: dict) -> tuple[str, str, int | None]:
    doi = clean_doi(f.get("doi", "")) or clean_doi(f.get("url", "")) or clean_doi(f.get("note", ""))
    ax, v = "", None
    if f.get("eprint") and (f.get("archiveprefix", "").lower() in ("arxiv", "") or "arxiv" in f.get("eprinttype", "").lower()):
        ax, v = clean_arxiv(f["eprint"])
    for k in ("url", "note", "journal", "howpublished"):
        if not ax and (m := ARXIV_PROSE.search(f.get(k, ""))):
            ax, v = m.group("id"), int(m.group("v")) if m.group("v") else None
    if doi.startswith("10.48550/arxiv."):                   # arXiv's own DOI: the id it names
        ax = ax or clean_arxiv(doi.split("arxiv.", 1)[1])[0]
    return doi, ax, v


# ---- the project's files -------------------------------------------------------------------------------------
def _files(root: Path, paths: list[str] | None) -> list[str]:
    out = []
    for top in paths or ["."]:
        top = prj_safeio.norm(top, root)
        if top != "." and prj_safeio.is_file(root, top):
            entries = [(top, False, 0)]
        else:
            entries = prj_safeio.walk(root, top, skip=SKIP_DIRS, limit=WALK_MAX)
        for rel, is_dir, size in entries:
            p = PurePosixPath(rel)
            if is_dir or p.suffix.lower() not in TEXT_EXT or SKIP_NAME.match(p.name) or size > FILE_MAX:
                continue
            if set(p.parts) & SKIP_DIRS:
                continue
            out.append(rel)
            if len(out) >= FILES_MAX:
                return out
    return sorted(dict.fromkeys(out))


class _Refs:
    def __init__(self):
        self.by_key: dict[str, dict] = {}
        self.alias: dict[str, str] = {}               # "doi:…" / "arxiv:…" → the key of its source

    def get(self, key: str, **meta) -> dict:
        if key not in self.by_key:
            self.by_key[key] = {"key": key, "doi": "", "arxiv": "", "arxiv_version": None, "title": "", "year": "",
                                "venue": "", "type": "", "bib": "", "places": [], "cited": False, "contexts": []}
        r = self.by_key[key]
        for k, v in meta.items():
            if v and not r.get(k):
                r[k] = v
        for a in (f"doi:{r['doi']}" if r["doi"] else "", f"arxiv:{r['arxiv']}" if r["arxiv"] else ""):
            if a:
                self.alias.setdefault(a, key)
        return r

    def place(self, r: dict, where: str) -> None:
        if where not in r["places"] and len(r["places"]) < PLACES_MAX:
            r["places"].append(where)


def extract(root: Path, paths: list[str] | None = None) -> dict:
    """{"refs": [source, …], "files": n read, "bib_files": [...], "unresolved_cites": {key: [places]}, "truncated"}."""
    root = Path(root)
    refs, cites, bibitems = _Refs(), [], []
    files = _files(root, paths)
    bibs = []
    for rel in files:
        text = prj_safeio.read_small(root, rel, FILE_MAX)
        low = rel.lower()
        if low.endswith(".bib"):
            bibs.append(rel)
            for e in parse_bib(text):
                f = e["fields"]
                doi, ax, v = _bib_ids(f)
                r = refs.get(e["key"], doi=doi, arxiv=ax, title=f.get("title", "")[:300], year=f.get("year", "")[:8],
                             venue=(f.get("journal") or f.get("booktitle") or f.get("publisher") or "")[:200],
                             type=e["type"], bib=f"{rel}:{e['line']}")
                if v and not r["arxiv_version"]:
                    r["arxiv_version"] = v
            continue
        if low.endswith(".tex"):
            tlines = text.splitlines()
            for n, line in enumerate(tlines, 1):
                if line.lstrip().startswith("%"):
                    continue
                for m in CITE.finditer(line):
                    for k in m.group(1).split(","):
                        if (k := k.strip()) and k != "*":
                            cites.append((k, f"{rel}:{n}", _sentence(tlines, n - 1, m.start())))
            parts = BIBITEM.split(text)
            for i in range(1, len(parts) - 1, 2):
                bibitems.append((parts[i].strip(), parts[i + 1][:2000], rel))
        for n, line in enumerate(text.splitlines(), 1):
            for m in DOI.finditer(line):
                if (d := clean_doi(m.group(1))):
                    _prose(refs, f"doi:{d}", f"{rel}:{n}", doi=d)
            for m in ARXIV_PROSE.finditer(line):
                _prose(refs, f"arxiv:{m.group('id')}", f"{rel}:{n}", arxiv=m.group("id"),
                       arxiv_version=int(m.group("v")) if m.group("v") else None)
    for key, body, rel in bibitems:                   # \bibitem: a source of its own unless a bib entry has the key
        d = clean_doi(body)
        am = ARXIV_PROSE.search(body)
        refs.get(key, doi=d, arxiv=am.group("id") if am else "", title=_plain(body)[:200],
                 bib=f"{rel} (\\bibitem)")
    unresolved: dict[str, list[str]] = {}
    for key, where, sentence in cites:
        if key in refs.by_key:
            r = refs.by_key[key]
            r["cited"] = True
            refs.place(r, where)
            if sentence and sentence not in r["contexts"] and len(r["contexts"]) < CONTEXTS_MAX:
                r["contexts"].append(sentence)
        else:
            unresolved.setdefault(key, [])
            if len(unresolved[key]) < PLACES_MAX:
                unresolved[key].append(where)
    _merge_aliases(refs)
    out = list(refs.by_key.values())
    return {"refs": out[:REFS_MAX], "truncated": len(out) > REFS_MAX or len(files) >= FILES_MAX,
            "files": len(files), "bib_files": bibs, "unresolved_cites": unresolved}


def _sentence(lines: list[str], i: int, col: int) -> str:
    """The sentence of the project's own text around a \\cite (the line with its neighbours, cut at the full stops
    nearest the citation), for the brick/context reading (kno_sources_roles)."""
    before = " ".join(x.strip() for x in lines[max(0, i - 2):i] if not x.lstrip().startswith("%"))
    here = lines[i]
    after = " ".join(x.strip() for x in lines[i + 1:i + 3] if not x.lstrip().startswith("%"))
    left = f"{before} {here[:col]}"
    right = f"{here[col:]} {after}"
    cut = max(left.rfind(". "), left.rfind(".\n"))
    left = left[cut + 2:] if cut >= 0 else left
    stop = re.search(r"\.(\s|$)", right[right.find("}") + 1:] if "}" in right else right)
    right = right[:(right.find("}") + 1 if "}" in right else 0) + (stop.end() if stop else len(right))]
    return " ".join(f"{left}{right}".split())[:CONTEXT_CHARS]


def _plain(tex: str) -> str:
    """A \\bibitem's text without its TeX commands (for the report only)."""
    t = re.sub(r"\\(?:emph|textit|textbf|it|bf|em|newblock)\b\*?", "", tex.split("\n\n")[0])
    t = re.sub(r"\\[A-Za-z]+\*?", " ", t.replace("~", " ").replace("\\&", "&"))
    return " ".join(t.replace("{", "").replace("}", "").split())


def _prose(refs: _Refs, alias: str, where: str, **meta) -> None:
    key = refs.alias.get(alias, alias)
    r = refs.get(key, **meta) if key == alias else refs.by_key[key]
    refs.place(r, where)


def _merge_aliases(refs: _Refs) -> None:
    """A DOI or arXiv id met in prose before the bib entry holding it was read: its places go to the entry."""
    for key in list(refs.by_key):
        if not (key.startswith("doi:") or key.startswith("arxiv:")):
            continue
        r = refs.by_key[key]
        owner = next((k for k, x in refs.by_key.items() if k != key and not k.startswith(("doi:", "arxiv:"))
                      and ((r["doi"] and x["doi"] == r["doi"]) or (r["arxiv"] and x["arxiv"] == r["arxiv"]))), None)
        if owner:
            for p in r["places"]:
                refs.place(refs.by_key[owner], p)
            if r["arxiv_version"] and not refs.by_key[owner]["arxiv_version"]:
                refs.by_key[owner]["arxiv_version"] = r["arxiv_version"]
            del refs.by_key[key]
