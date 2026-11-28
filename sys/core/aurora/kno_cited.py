# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📰→📄 The paper behind a news page (N154 phase 2; R1, 28 Nov: the routines' results cite news pages, not papers — 0
of 45 cited an arXiv id or a DOI). The harvester opens each page a reading cites and imports the open papers it names.

from_page()  the page fetched through net_public (never this machine, never the LAN; redirects checked; 2 MB at most),
             its arXiv ids and DOIs: the citation meta tags when it has them, else the first DOI of its links and
             text (M363: a journal's page lists its references after the study — 24 DOIs on 7 pages); capped
             (C776: the text is the internet's).
open_doi()   a DOI is imported when Europe PMC holds its full text in open access (its licence kept), else through
             its arXiv version when OpenAlex knows one (M363: 6 of 23 news papers, against 1 open at Europe PMC);
             an arXiv DOI is its arXiv id; any other DOI is said «not open», never fetched from its publisher.
"""
from __future__ import annotations

import html
import re

from . import kno_reading as R

MAX_PAGE = 2 * 1024 * 1024
MAX_FROM_PAGE = 2                    # a news page is about one paper, rarely two: the rest are references
OPENALEX = "https://api.openalex.org/works/doi:"
META = re.compile(r"""<meta\s[^>]*?(?:name|property)\s*=\s*["'](citation_doi|citation_arxiv_id|dc\.identifier|prism\.doi)["'][^>]*>""", re.I)
CONTENT = re.compile(r"""content\s*=\s*["']([^"']{4,250})["']""", re.I)
UA = "Aurora-harvester/1.0 (open papers cited by news pages)"


def ids_in(page: str) -> dict:
    """{"arxiv", "doi"} named by a page: its citation meta tags first, then its links and text, each once."""
    page = page[:MAX_PAGE]
    arxiv, doi = [], []
    for m in META.finditer(page):
        c = CONTENT.search(m.group(0))
        if not c:
            continue
        v = html.unescape(c.group(1)).strip()
        if m.group(1).lower() == "citation_arxiv_id":
            a = re.fullmatch(r"(?:arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?", v, re.I)
            if a and a.group(1) not in arxiv:
                arxiv.append(a.group(1))
            continue
        v = re.sub(r"(?i)^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", v)
        if re.fullmatch(R.DOI.pattern, v) and v not in doi:
            doi.append(v)
    meta_doi = bool(doi)
    text = html.unescape(page)
    for i in range(0, len(text), R.MAX_TEXT):            # found() reads 20 000 characters: the page in pieces
        f = R.found(text[i:i + R.MAX_TEXT])
        arxiv += [a for a in f["arxiv"] if a not in arxiv]
        if not meta_doi:                                 # the study's own DOI is the first; the others references
            doi += [d for d in f["doi"] if d not in doi][:1 if not doi else 0]
    out_a, out_d = [], []
    for d in doi:                                        # an arXiv DOI is its arXiv id
        a = re.fullmatch(r"10\.48550/arxiv\.(\d{4}\.\d{4,5})(?:v\d+)?", d, re.I)
        if a:
            if a.group(1) not in arxiv:
                arxiv.append(a.group(1))
        elif len(d) <= R.MAX_DOI:
            out_d.append(d)
    from . import kno_harvest
    out_a = [a for a in arxiv if kno_harvest.possible(a)]
    return {"arxiv": out_a[:MAX_FROM_PAGE], "doi": out_d[:MAX_FROM_PAGE]}


def from_page(url: str, request=None) -> dict:
    """The page's arXiv ids and DOIs; net_public.Refused for an address it may not reach, httpx errors as they come."""
    from . import net_public
    request = request or net_public.request
    r = request("GET", url, max_bytes=MAX_PAGE, timeout=30, headers={"User-Agent": UA, "Accept": "text/html"})
    r.raise_for_status()
    if "html" not in r.headers.get("content-type", "text/html").lower():
        return {"arxiv": [], "doi": []}
    return ids_in(r.text)


def open_doi(get, doi: str) -> dict | None:
    """{"pmcid", "title", "licence"} when Europe PMC has the DOI's full text in open access, {"arxiv", "title"} when
    OpenAlex knows its arXiv version, else None."""
    from . import kno_sources
    r = get(f"{kno_sources.EPMC}/search", query=f'DOI:"{doi}" AND OPEN_ACCESS:y AND HAS_FT:y', resultType="core",
            format="json", pageSize=1).json()
    for h in r.get("resultList", {}).get("result", []):
        if h.get("pmcid") and str(h.get("doi", "")).lower() == doi.lower():
            return {"pmcid": h["pmcid"], "title": h.get("title") or doi, "licence": h.get("license") or "open access"}
    try:
        w = get(OPENALEX + doi).json()
    except Exception:                                    # noqa: BLE001 — no work known (404) or no answer: not open
        return None
    for loc in w.get("locations") or []:
        m = re.search(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})", str(loc.get("landing_page_url") or "") + " " +
                      str(loc.get("pdf_url") or ""))
        if m:
            return {"arxiv": m.group(1), "title": str(w.get("title") or doi)[:300]}
    return None
