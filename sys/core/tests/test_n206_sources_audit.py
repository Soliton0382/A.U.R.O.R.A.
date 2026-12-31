# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N206: the source integrity audit, the network mocked — references read from .bib, \\cite, \\bibitem, DOIs and
arXiv ids; each index's case classified (retracted, withdrawn, correction, concern, hijacked venue, unknown DOI,
newer arXiv version, clean); the ledger seeded and never overwritten; «riservato» and offline give NOT CHECKED; the
brick/context reading on the local model, the cloud only for a text too long and never for a reserved project; the
agent's tool offered and guarded; the API; the N203 rule and its migration; the research project's publication gate.
Invented projects, invented DOIs (prefix 10.1000, the DOI handbook's example), no real call."""
import asyncio
import importlib
import inspect
import json
import os
import time
from types import SimpleNamespace

import pytest

from aurora import kno_sources_audit as A
from aurora import kno_sources_gate as G
from aurora import kno_sources_net as N
from aurora import kno_sources_refs as R
from aurora import kno_sources_roles as RO
from aurora import prj_method as M
from aurora import prj_policy

BIB = """@article{Ret, title={A retracted result}, author={A. Invented}, journal={J. Inv.}, year={2019},
  doi={10.1000/ret}}
@article{Cor, title = "A corrected result", year = 2020, doi = "https://doi.org/10.1000/COR"}
@article{Eoc, title={Concern}, doi={10.1000/eoc}}
@article{Hij, title={In a hijacked venue}, doi={10.1000/hij}}
@article{Ghost, title={Nobody knows it}, doi={10.1000/ghost}}
@article{Pop, title={Cosmology with torsion: an alternative}, doi={10.1000/pop}}
@misc{Ax, title={A preprint}, eprint={2101.00001v2}, archivePrefix={arXiv}}
@book{Book, title={A {Textbook} of invented physics}, publisher={Inv}, year={1970}}
@comment{ignored}
"""
TEX = r"""\section{Intro}
Our main bound uses the estimate of~\citep[Thm.~2]{Ret,Cor}. The background is reviewed in~\cite{Eoc}.
% \cite{Commented} is not a citation
We compare with \citet{Ax} and \cite{Missing}.
\begin{thebibliography}{9}
\bibitem{Old} A. Invented, \emph{An old note}, arXiv:hep-th/9901001v1.
\end{thebibliography}
"""


def _feed(entries):
    rows = "".join(f"""<entry><id>http://arxiv.org/abs/{i}v{v}</id><title>{i}</title><summary>{s}</summary>
<arxiv:comment>{c}</arxiv:comment></entry>""" for i, v, c, s in entries)
    return (f"""<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
{rows}</feed>""")


def _work(doi, updated_by=(), update_to=(), title="A paper", issn=(), author=""):
    return json.dumps({"message": {"DOI": doi, "type": "journal-article", "title": [title], "ISSN": list(issn),
                                   "author": [{"family": author}] if author else [],
                                   "updated-by": [{"DOI": d, "type": t, "source": s, "label": t,
                                                   "updated": {"date-parts": [[2021, 1, 1]]}} for d, t, s in updated_by],
                                   "update-to": [{"DOI": d, "type": t, "source": s} for d, t, s in update_to]}})


CROSSREF = {"10.1000/ret": _work("10.1000/ret", [("10.1000/ret.notice", "retraction", "retraction-watch")]),
            "10.1000/cor": _work("10.1000/cor", [("10.1000/cor.err", "correction", "publisher")]),
            "10.1000/eoc": _work("10.1000/eoc", [("10.1000/eoc.n", "expression_of_concern", "publisher")]),
            "10.1000/hij": _work("10.1000/hij"), "10.1000/clean": _work("10.1000/clean"),
            "10.1000/self": _work("10.1000/self", update_to=[("10.1000/self", "withdrawal", "publisher")]),
            # an erratum published as an ordinary article, never linked to the work (the real case of a torsion paper)
            "10.1000/pop": _work("10.1000/pop", title="Cosmology with torsion: An alternative to cosmic inflation",
                                 issn=["0000-0001"], author="Popławski")}
SEARCH = [{"DOI": "10.1000/pop.err", "author": [{"family": "Popławski"}],
           "title": ["Erratum to “Cosmology with torsion: An alternative to cosmic inflation” [J. Inv. 694 (2010) 181]"]},
          {"DOI": "10.1000/pop", "title": ["Cosmology with torsion: An alternative to cosmic inflation"]},
          {"DOI": "10.1000/stranger", "author": [{"family": "Other"}], "title": ["Erratum to “Inflation and axions”"]},
          {"DOI": "10.1000/other-author", "author": [{"family": "Someone"}],
           "title": ["Erratum: Cosmology with torsion, an alternative to cosmic inflation"]}]
OPENALEX = {"10.1000/ret": {"is_retracted": True}, "10.1000/hij": {"primary_location": {"source": {
    "display_name": "Journal of Invention", "is_suspected_hijacked": True}}}}


class Fake:
    """The indexes, as they answer (the shapes seen in their live answers), and every call kept."""

    def __init__(self, down=False):
        self.calls, self.down = [], down

    def __call__(self, url, params):
        self.calls.append((url, params))
        if self.down:
            raise ConnectionError("network unreachable")
        if url == N.CROSSREF.rstrip("/"):                                     # the erratum search
            hit = params.get("filter") == "issn:0000-0001" and "torsion" in params["query.bibliographic"]
            return 200, json.dumps({"message": {"items": SEARCH if hit else []}})
        if url.startswith(N.CROSSREF):
            doi = url[len(N.CROSSREF):].lower()
            if doi.endswith("/agency"):
                return 404, "Resource not found."
            return (200, CROSSREF[doi]) if doi in CROSSREF else (404, "Resource not found.")
        if url.startswith(N.OPENALEX):
            doi = url[len(N.OPENALEX):].lower()
            if doi == "10.1000/ghost":
                return 404, ""
            return 200, json.dumps({"is_retracted": False, "type": "article", "cited_by_count": 3, **OPENALEX.get(doi, {})})
        if url == N.ARXIV:
            known = {"2101.00001": ("2101.00001", 3, "12 pages", "We study."),
                     "hep-th/9901001": ("hep-th/9901001", 2, "Withdrawn", "This paper has been withdrawn."),
                     "2102.00002": ("2102.00002", 4, "", "We compute.")}
            return 200, _feed([known[i] for i in params["id_list"].split(",") if i in known])
        raise AssertionError(f"unexpected call {url}")


@pytest.fixture(autouse=True)
def _no_pause(monkeypatch):
    monkeypatch.setattr(N, "GAP", {h: 0.0 for h in N.GAP})


@pytest.fixture
def proj(cfg):
    p = cfg.path("AURORA_PROJECTS_DIR") / "fonti"
    (p / "docs").mkdir(parents=True)
    (p / "novelty").mkdir()
    (p / "refs.bib").write_text(BIB, encoding="utf-8")
    (p / "paper.tex").write_text(TEX, encoding="utf-8")
    (p / "notes.md").write_text("See doi:10.1000/clean. and https://arxiv.org/abs/2101.00001.\nAlso arXiv:2102.00002.\n",
                                encoding="utf-8")
    (p / "docs" / "sources.md").write_text("- https://doi.org/10.1000/ret\n- doi:10.1000/self\n", encoding="utf-8")
    (p / "novelty" / "001_x.json").write_text('{"url": "https://doi.org/10.1000/searchhit"}', encoding="utf-8")
    return p


def _by_key(r):
    return {x["key"]: x for x in r["sources"]}


# ---- the references ------------------------------------------------------------------------------------------
def test_references_from_bib_cite_bibitem_doi_and_arxiv(proj):
    ex = R.extract(proj)
    refs = {x["key"]: x for x in ex["refs"]}
    assert {"Ret", "Cor", "Eoc", "Hij", "Ghost", "Pop", "Ax", "Book", "Old", "doi:10.1000/clean",
            "doi:10.1000/self", "arxiv:2102.00002"} == set(refs)
    assert refs["Cor"]["doi"] == "10.1000/cor"                                  # resolver prefix off, lower case
    assert (refs["Ax"]["arxiv"], refs["Ax"]["arxiv_version"]) == ("2101.00001", 2)
    assert (refs["Old"]["arxiv"], refs["Old"]["arxiv_version"]) == ("hep-th/9901001", 1)
    assert refs["Ret"]["cited"] and "paper.tex:2" in refs["Ret"]["places"]
    assert "docs/sources.md:1" in refs["Ret"]["places"]                         # the sources list: the same source
    assert "notes.md:1" in refs["Ax"]["places"]                                 # an arXiv link in prose: the bib entry's
    assert "main bound uses the estimate" in refs["Ret"]["contexts"][0]
    assert ex["unresolved_cites"] == {"Missing": ["paper.tex:4"]}               # a commented \cite is none
    assert not any("searchhit" in x["doi"] for x in ex["refs"])                 # Aurora's novelty/ is not a citation
    assert R.clean_doi("(doi:10.1016/S0140-6736(97)11096-0).") == "10.1016/s0140-6736(97)11096-0"


# ---- the classes -------------------------------------------------------------------------------------------
def test_each_index_case_gets_its_class(cfg, proj):
    fake = Fake()
    r = A.audit(cfg, "fonti", get=fake)
    s = _by_key(r)
    assert s["Ret"]["class"] == "red" and {"cr_updated_by", "oa_retracted"} <= {x["code"] for x in s["Ret"]["reasons"]}
    assert s["Old"]["class"] == "red"                                            # arXiv's withdrawal notice
    assert s["doi:10.1000/self"]["class"] == "red"                               # a withdrawal on the work itself
    assert s["Cor"]["class"] == "orange" and s["Eoc"]["class"] == "orange"      # a human reads them
    assert s["Hij"]["class"] == "orange" and any(x["code"] == "oa_hijacked" for x in s["Hij"]["reasons"])
    assert s["Ghost"]["class"] == "orange" and any(x["code"] == "doi_unknown" for x in s["Ghost"]["reasons"])
    assert s["Ax"]["class"] == "orange" and any(x["code"] == "ax_replaced" for x in s["Ax"]["reasons"])
    assert s["doi:10.1000/clean"]["class"] == "yellow"                          # clean, cited only
    guess = [x for x in s["Pop"]["reasons"] if x["code"] == "cr_erratum_guess"]
    assert s["Pop"]["class"] == "orange" and [g["args"]["doi"] for g in guess] == ["10.1000/pop.err"]   # heuristic
    nov = s["arxiv:2102.00002"]                                                  # no version cited: which was read?
    assert nov["class"] == "yellow" and any(x["code"] == "ax_no_version" and x["args"]["latest"] == "4"
                                            for x in nov["reasons"])
    assert s["Book"]["class"] == "yellow" and any(x["code"] == "no_id" for x in s["Book"]["reasons"])
    assert r["counts"]["red"] == 3 and r["counts"]["not_checked"] == 0
    assert sum(1 for u, p in fake.calls if u == N.ARXIV) == 1                   # several ids in one arXiv call
    md = (proj / r["report"]).read_text(encoding="utf-8")
    assert md.startswith("# Verifica delle fonti") and "🔴" in md and "PubPeer non è interrogato" in md
    assert "possibile erratum non collegato nei metadati (euristica" in md
    assert json.loads((proj / r["json"]).read_text(encoding="utf-8"))["counts"] == r["counts"]
    t = A.text_of(r)
    assert t.startswith("SOURCE AUDIT") and "never build on a 🔴 source" in t and "Ret" in t


def test_only_identifiers_leave_with_a_generic_agent_and_answers_are_cached(cfg, proj):
    assert N.UA["User-Agent"] == "Aurora-source-audit/1.0" and "@" not in json.dumps(N.UA)
    fake = Fake()
    A.audit(cfg, "fonti", get=fake, write=False)
    assert all("main bound" not in json.dumps(c) for c in fake.calls)         # never the project's text
    n = len(fake.calls)
    A.audit(cfg, "fonti", get=fake, write=False)
    assert len(fake.calls) == n                                                 # the second time: the cache


# ---- the ledger --------------------------------------------------------------------------------------------
def test_the_ledger_is_seeded_and_human_edits_are_kept(cfg, proj):
    (proj / "calc").mkdir()
    (proj / "calc" / "clean.py").write_text("print(1)\n", encoding="utf-8")
    human = {"version": 1, "mine": "kept", "sources": {
        "doi:10.1000/clean": {"status": "rederived", "evidence": ["calc/clean.py"], "claims": ["Theorem 2"],
                              "note": "checked by hand"},
        "Book": {"status": "standard", "claims": []},
        "Hij": {"status": "reproduced", "evidence": ["calc/missing.py"]},
        "Gone": {"status": "cited", "claims": ["an old claim"]}}}
    (proj / "sources.json").write_text(json.dumps(human), encoding="utf-8")
    r = A.audit(cfg, "fonti", get=Fake())
    led = json.loads((proj / "sources.json").read_text(encoding="utf-8"))
    for k, v in human["sources"].items():
        assert led["sources"][k] == v                                          # never overwritten
    assert led["mine"] == "kept" and led["sources"]["Ret"]["status"] == "cited"   # new ones seeded «cited»
    s = _by_key(r)
    assert s["doi:10.1000/clean"]["class"] == "green" and s["doi:10.1000/clean"]["claims"] == ["Theorem 2"]
    assert s["Book"]["class"] == "green"
    assert s["Hij"]["class"] == "orange"                                        # a signal wins over the ledger
    assert r["ledger"]["absent"] == ["Gone"] and r["ledger"]["kept"] == 3


def test_a_status_without_evidence_stays_cited_and_a_broken_ledger_is_left_alone(cfg, proj):
    (proj / "sources.json").write_text('{"sources": {"doi:10.1000/clean": {"status": "reproduced"}}}', encoding="utf-8")
    s = _by_key(A.audit(cfg, "fonti", get=Fake(), write=False))
    assert s["doi:10.1000/clean"]["class"] == "yellow"
    assert any(x["code"] == "ledger_no_evidence" for x in s["doi:10.1000/clean"]["reasons"])
    (proj / "sources.json").write_text("{not json", encoding="utf-8")
    r = A.audit(cfg, "fonti", get=Fake())
    assert (proj / "sources.json").read_text(encoding="utf-8") == "{not json" and "not valid" in r["ledger"]["error"]


# ---- no network: riservato, offline ------------------------------------------------------------------------
def test_a_reserved_project_sends_nothing_and_says_not_checked(cfg, proj):
    prj_policy.save(cfg, "fonti", {"riservato": True})
    fake = Fake()
    A.audit(cfg, "fonti", get=Fake(), write=False)                              # nothing cached either way
    r = A.audit(cfg, "fonti", get=fake)
    assert fake.calls == [] and r["reserved"] is True
    s = _by_key(r)
    assert all(x["class"] == "not_checked" for k, x in s.items() if x["doi"] or x["arxiv"])
    assert s["Book"]["class"] == "yellow"                                       # no identifier: the ledger's class
    assert "riservato" in (proj / r["report"]).read_text(encoding="utf-8").lower()


def test_offline_every_source_is_not_checked_quickly(cfg, proj):
    fake = Fake(down=True)
    r = A.audit(cfg, "fonti", get=fake)
    s = _by_key(r)
    assert all(x["class"] == "not_checked" for x in s.values() if x["doi"] or x["arxiv"])
    assert len(fake.calls) <= N.FAILS_MAX * 4                                   # a host down is left after 2 failures
    assert set(r["network"]["failed"]) >= {"api.crossref.org", "export.arxiv.org"}
    assert "⚪" in A.text_of(r)


# ---- the brick/context reading: local first ----------------------------------------------------------------
class LLM:
    def __init__(self, tokens=None, fail=False):
        self.asked, self.tokens, self.fail = [], tokens, fail

    def count_tokens(self, text):
        return self.tokens(text) if self.tokens else len(text) // 4

    def complete(self, system, user, max_tokens):
        if self.fail:
            raise ConnectionError("down")
        self.asked.append(user)
        keys = [l[5:].strip() for l in user.splitlines() if l.startswith("KEY: ")]
        return SimpleNamespace(answer=json.dumps({k: "MATTONE" if k == "Ret" else "CONTESTO" for k in keys}))


def test_roles_on_the_local_model_with_the_cloud_only_for_a_text_too_long(proj):
    refs = R.extract(proj)["refs"]
    local, cloud = LLM(), LLM()
    info = RO.classify(refs, local, cloud, window=32768, allow_cloud=True)
    assert info["roles"]["Ret"] == "brick" and info["roles"]["Eoc"] == "context"
    assert info["local_calls"] == 1 and cloud.asked == [] and info["fallback"] == [] and info["measured"] == "tokenize"
    big = LLM(tokens=lambda t: 50_000 if "KEY: Ret" in t else len(t) // 4)     # Ret's sentences: too long alone
    info = RO.classify(refs, big, cloud, window=4000, allow_cloud=True)
    assert [f["key"] for f in info["fallback"]] == ["Ret"] and info["cloud_calls"] == 1 and info["roles"]["Ret"] == "brick"
    cloud2 = LLM()
    info = RO.classify(refs, big, cloud2, window=4000, allow_cloud=False, why_no_cloud="the project is «riservato»")
    assert cloud2.asked == [] and info["unread"][0]["key"] == "Ret" and "riservato" in info["unread"][0]["why"]
    info = RO.classify(refs, LLM(fail=True), None, window=32768)
    assert info["errors"] and info["roles"] == {}                              # the audit stands without it


def test_models_follow_the_project_policy(cfg, proj):
    from aurora import mdl_router
    pipe = SimpleNamespace(llm=LLM(), _for=lambda role: LLM())
    assert RO.models_for(cfg, "fonti", pipe)["allow_cloud"] is True
    prj_policy.save(cfg, "fonti", {"models": "local"})
    m = RO.models_for(cfg, "fonti", pipe)
    assert m["cloud"] is None and "local" in m["why_no_cloud"]
    prj_policy.save(cfg, "fonti", {"models": "cloud", "riservato": True})
    assert RO.models_for(cfg, "fonti", pipe)["cloud"] is None
    assert mdl_router.is_local(pipe.llm, pipe.llm)


def test_the_audit_carries_the_roles_and_says_how_they_were_read(cfg, proj):
    pipe = SimpleNamespace(llm=LLM(), _for=lambda role: (_ for _ in ()).throw(RuntimeError("no cloud")))
    r = A.audit(cfg, "fonti", get=Fake(), pipeline=pipe)
    assert _by_key(r)["Ret"]["role"] == "brick" and r["roles"]["local_calls"] == 1 and r["roles"]["cloud_calls"] == 0
    assert "🧱 mattone" in (proj / r["report"]).read_text(encoding="utf-8")
    assert "Lettura mattone/contesto: modello locale" in (proj / r["report"]).read_text(encoding="utf-8")


# ---- the agent's tool --------------------------------------------------------------------------------------
def _agent(cfg, bound="", projects=()):
    return SimpleNamespace(cfg=cfg, bound_project=bound, named_projects=set(), projects=set(projects), p=None,
                           local_only=False)


def test_the_tool_is_registered_offered_and_guarded(cfg, proj, monkeypatch):
    from aurora import agt_loop  # noqa: F401 — imported first, as the API does (agt_loop_call is its part)
    from aurora import agt_loop_call, prj_act, prj_referee
    assert A.NAME in {t["name"] for t in prj_act.TOOLS} and A.NAME in {t["name"] for t in prj_referee.TOOLS}
    assert A.offered(cfg, "a phase: freeze_predictions, then …")[0]["input_schema"]["required"] == ["project"]
    assert A.offered(cfg, "say hello") == []
    src = inspect.getsource(agt_loop_call)
    assert "kno_sources_audit.NAME, \"run_in_project\"" in src                   # under builtin_guard
    assert "REFUSED" in A.agent_call(_agent(cfg), {})                            # a project is required
    (cfg.path("AURORA_PROJECTS_DIR") / "altro").mkdir()
    assert "REFUSED" in A.agent_call(_agent(cfg, bound="altro"), {"project": "fonti"})   # bound elsewhere
    fake = Fake()
    monkeypatch.setattr(N.Net, "_http", lambda self, url, params: fake(url, params))
    prj_policy.save(cfg, "altro", {"riservato": True})
    out = A.agent_call(_agent(cfg, projects={"altro"}), {"project": "fonti"})   # the run touches a reserved one
    assert fake.calls == [] and "No query left the machine" in out
    out = A.agent_call(_agent(cfg), {"project": "fonti"})
    assert out.startswith("SOURCE AUDIT") and fake.calls


def test_the_conductors_referee_writes_no_report(cfg, proj, monkeypatch):
    from aurora import prj_act, sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    from aurora.api import core
    monkeypatch.setattr(core, "pipeline", lambda *a, **k: SimpleNamespace(llm=None, _for=lambda r: None))
    monkeypatch.setattr(N.Net, "_http", lambda self, url, params: Fake()(url, params))
    run = SimpleNamespace(cfg=cfg, project="fonti", readonly=True, user=None, goal="",
                          mask=SimpleNamespace(unmask=lambda s: s))
    monkeypatch.setattr(prj_act, "_prose", lambda run, text: text)
    out = prj_act._do(run, A.NAME, {})
    assert out.startswith("SOURCE AUDIT") and "no report written" in out
    assert not list((proj / "docs").glob("AUDIT_FONTI_*")) and not (proj / "sources.json").exists()


# ---- the API -----------------------------------------------------------------------------------------------
class _Req:
    def __init__(self, body):
        self._body = body

    async def json(self):
        return self._body

    async def body(self):
        return json.dumps(self._body).encode()


def test_the_api_runs_the_audit_and_reads_the_last_report(cfg, proj, monkeypatch):
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    for name in ("oai", "runs"):
        importlib.import_module(f"aurora.api.{name}")
    S = importlib.import_module("aurora.api.projects_sources")
    monkeypatch.setattr(S, "cfg", cfg)
    monkeypatch.setattr(S, "pipeline", lambda *a, **k: SimpleNamespace(llm=LLM(), _for=lambda r: LLM()))
    monkeypatch.setattr(N.Net, "_http", lambda self, url, params: Fake()(url, params))
    first = asyncio.run(S.audit_last("fonti"))
    assert first["last"] is None and first["gate"]["ok"] is True and first["gate"]["required"] is False
    out = asyncio.run(S.audit_run("fonti", _Req({})))
    assert out["summary"]["counts"]["red"] == 3 and out["report"].startswith("docs/AUDIT_FONTI_")
    assert {w["key"] for w in out["summary"]["weak"]} >= {"Ret", "Cor"}
    back = asyncio.run(S.audit_last("fonti"))
    assert back["last"]["counts"] == out["summary"]["counts"]
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        asyncio.run(S.audit_last("nessuno"))
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e:
        asyncio.run(S.audit_run("fonti", _Req({"paths": ["../fuori"]})))
    assert e.value.status_code == 400


# ---- N203: the method's rule, and the projects made before it ---------------------------------------------
def test_the_rule_is_in_the_research_preset_and_reaches_older_projects(cfg, proj):
    assert "source_audit" in M.PRESETS["research"] and "audit_sources" in M.RULES["source_audit"]
    assert "never build on a 🔴 source" in M.RULES["source_audit"]
    f = prj_policy._file(cfg, "fonti")                                          # a method saved before N206
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"profile": "research", "method": {"rules": ["frozen", "reviewer"], "extra": ""}}))
    assert M.load(cfg, "fonti")["method"]["rules"] == ["frozen", "reviewer", "source_audit"]
    assert "run audit_sources as soon as it cites" in M.text(cfg, "fonti")      # no audit yet: suggested
    M.save(cfg, "fonti", {"method": {"rules": ["frozen"]}})                     # the owner ticks it off
    assert M.load(cfg, "fonti")["method"]["rules"] == ["frozen"]                # and it stays off
    f.write_text(json.dumps({"profile": "software", "method": {"rules": ["tests_first"]}}))
    assert M.load(cfg, "fonti")["method"]["rules"] == ["tests_first"]           # other profiles untouched
    assert "source_audit" not in M.PRESETS["writing"] and "sources" in M.RULES  # the writing rule unchanged


# ---- the publication gate of a research project ------------------------------------------------------------
def test_a_research_package_needs_an_audit_of_the_current_references(cfg, proj, monkeypatch):
    from aurora import prj_package
    M.save(cfg, "fonti", {"profile": "research"})
    g = G.gate(cfg, "fonti")
    assert g["required"] and not g["ok"] and "no source audit" in g["why"]
    with pytest.raises(prj_package.PackageError) as e:
        prj_package.prepare(cfg, "fonti", "u", "publish", bundle=True)
    assert "source audit" in str(e.value)
    A.audit(cfg, "fonti", get=Fake())
    g = G.gate(cfg, "fonti")
    assert g["ok"] and "🔴 3" in g["warn"]                                      # warned, never refused for it
    (proj / "paper.tex").write_text(TEX + "\nMore prose, no new citation.\n", encoding="utf-8")
    assert G.gate(cfg, "fonti")["ok"]                                          # prose changed: still current
    (proj / "refs.bib").write_text(BIB + "@article{New, doi={10.1000/new}}\n", encoding="utf-8")
    g = G.gate(cfg, "fonti")
    assert not g["ok"] and "references changed" in g["why"]
    M.save(cfg, "fonti", {"profile": "software"})
    assert G.gate(cfg, "fonti")["ok"] and not G.gate(cfg, "fonti")["required"]   # other profiles: reported only


def test_the_gate_compares_by_date_for_a_report_without_fingerprint(cfg, proj):
    M.save(cfg, "fonti", {"profile": "research"})
    (proj / "docs" / "AUDIT_FONTI_2026-12-01.json").write_text(json.dumps({"counts": {}, "json":
                                                                "docs/AUDIT_FONTI_2026-12-01.json"}))
    old = time.time() - 3600
    os.utime(proj / "docs" / "AUDIT_FONTI_2026-12-01.json", (old, old))
    g = G.gate(cfg, "fonti")
    assert not g["ok"] and "bibliography changed" in g["why"]
