# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N154 phase 2: the paper behind a news page — its arXiv ids and DOIs read from the page (meta tags, links, text),
an arXiv DOI as its arXiv id, a page of this machine or the LAN refused, a DOI imported only when Europe PMC holds it
open; the harvester's batch opens the pages and adds what they name. Invented pages, no network."""
import importlib
import sys
from pathlib import Path

import httpx
import pytest

from aurora import kno_cited, net_public

PAGE = """<html><head><meta name="citation_doi" content="10.1038/s41586-026-01234-5">
<meta property="og:title" content="Un nuovo materiale"></head><body>
<p>Lo studio, <a href="https://doi.org/10.1103/PhysRevLett.136.010101">pubblicato</a>, segue il preprint
<a href="https://arxiv.org/abs/2610.04321v2">arXiv</a> e <a href="https://doi.org/10.48550/arXiv.2609.07777">un altro</a>.
</p></body></html>"""


def test_a_page_s_study_its_meta_doi_or_else_its_first_an_arxiv_doi_as_its_id():
    got = kno_cited.ids_in(PAGE)
    assert got["doi"] == ["10.1038/s41586-026-01234-5"]                  # the meta tag: the text's DOI is a reference
    assert got["arxiv"] == ["2610.04321", "2609.07777"]
    refs = "".join(f'<a href="https://doi.org/10.1000/x{i}">x</a>' for i in range(30))
    assert kno_cited.ids_in(refs)["doi"] == ["10.1000/x0"]              # M363: the first is the study, the rest references


def test_a_doi_late_in_a_long_page_is_still_found():
    page = "<p>" + "parole " * 6000 + '</p><a href="https://doi.org/10.1126/science.adz1234">lo studio</a>'
    assert kno_cited.ids_in(page)["doi"] == ["10.1126/science.adz1234"]


def test_a_page_of_this_machine_or_the_lan_is_never_opened():
    for url in ("http://127.0.0.1:9700/v1/aurora/settings", "http://192.168.1.10/", "file:///etc/passwd"):
        with pytest.raises(net_public.Refused):
            kno_cited.from_page(url)


def test_from_page_reads_html_only():
    def fake(method, url, **kw):
        ct = "application/pdf" if url.endswith(".pdf") else "text/html; charset=utf-8"
        return httpx.Response(200, headers={"content-type": ct}, text=PAGE, request=httpx.Request(method, url))
    assert kno_cited.from_page("https://news.example/a", request=fake)["arxiv"] == ["2610.04321", "2609.07777"]
    assert kno_cited.from_page("https://news.example/a.pdf", request=fake) == {"arxiv": [], "doi": []}


def test_a_doi_is_open_only_when_europe_pmc_has_its_full_text():
    class R:
        def __init__(self, hits):
            self.hits = hits

        def json(self):
            return {"resultList": {"result": self.hits}}
    asked = []
    def get(url, **params):
        asked.append(params["query"])
        if "10.1/open" in params["query"]:
            return R([{"pmcid": "PMC1", "doi": "10.1/OPEN", "title": "T", "license": "cc by"}])
        return R([{"pmcid": "PMC2", "doi": "10.1/other"}])            # another paper's hit: not this DOI
    assert kno_cited.open_doi(get, "10.1/open") == {"pmcid": "PMC1", "title": "T", "licence": "cc by"}
    assert kno_cited.open_doi(get, "10.1/closed") is None              # get() gave no OpenAlex work: not open
    assert all("OPEN_ACCESS:y AND HAS_FT:y" in q for q in asked)


def test_a_closed_doi_comes_through_its_arxiv_version():
    class J:
        def __init__(self, d):
            self.d = d

        def json(self):
            return self.d
    def get(url, **params):
        if url.startswith(kno_cited.OPENALEX):
            if url.endswith("10.1/preprint"):
                return J({"title": "Un preprint", "locations": [{"landing_page_url": "https://doi.org/10.1/preprint"},
                                                                {"landing_page_url": "https://arxiv.org/abs/2608.01111v3"}]})
            raise httpx.HTTPStatusError("404", request=httpx.Request("GET", url), response=httpx.Response(404))
        return J({"resultList": {"result": []}})
    assert kno_cited.open_doi(get, "10.1/preprint") == {"arxiv": "2608.01111", "title": "Un preprint"}
    assert kno_cited.open_doi(get, "10.1/unknown") is None


def test_the_batch_opens_a_page_and_imports_what_it_names(cfg, monkeypatch):
    from aurora import kno_harvest, kno_sources, sys_config
    monkeypatch.setattr(sys_config, "get", lambda: cfg)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "script"))
    monkeypatch.delitem(sys.modules, "svc_harvester", raising=False)
    svc = importlib.import_module("svc_harvester")
    monkeypatch.delitem(sys.modules, "svc_harvester")
    monkeypatch.setattr(svc.kno_cited, "from_page", lambda url: {"arxiv": ["2610.04321"], "doi": ["10.1/open", "10.1/closed", "10.1/preprint"]})
    monkeypatch.setattr(svc.kno_cited, "open_doi", lambda get, d: {"pmcid": "PMC1", "title": "T", "licence": "cc by"} if d == "10.1/open"
                        else {"arxiv": "2608.01111", "title": "P"} if d == "10.1/preprint" else None)
    monkeypatch.setattr(svc.kno_sources, "jats_text", lambda b: ("Titolo", "testo " * 200))
    monkeypatch.setattr(svc.kno_domain, "choose", lambda llm, t, x, fb: "physics")
    monkeypatch.setattr(svc, "parse_atom", lambda xml: [])                 # arXiv answers nothing in this test
    h = svc.Harvester.__new__(svc.Harvester)
    h.seen, taken = set(), []
    h._get = lambda url, **p: type("R", (), {"text": "", "content": b""})()
    h.tell = lambda *a, **k: None
    h.reader = lambda: None
    h.take = lambda doc: taken.append(doc) or 7
    h.batch(["page:https://news.example/a"], "c1")
    items = {i["id"]: i for i in kno_harvest.status(cfg)["batch"]["items"]}
    assert items["page:https://news.example/a"]["state"] == "read: 1 arXiv, 3 DOI"
    assert items["doi:10.1/preprint"]["state"] == "not found on arXiv" and items["doi:10.1/preprint"]["arxiv"] == "2608.01111"
    assert items["2610.04321"]["state"] == "not found on arXiv"
    assert items["doi:10.1/open"]["state"] == "done" and items["doi:10.1/closed"]["state"] == "not open"
    assert [(d.key, d.licence, d.origin, d.domain) for d in taken] == [("PMC1", "cc by", "europepmc:PMC1", "physics")]
    assert isinstance(taken[0], kno_sources.Doc)
