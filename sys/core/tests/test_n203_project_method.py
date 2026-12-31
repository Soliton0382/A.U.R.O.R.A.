# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N203: a project's profile and verification method chosen when it is made, applied by Aurora herself — the method
in the instructions of every run bound to the project, predictions frozen first and a reviewer's verdict before a
plan step is «done» enforced in code; «track it in the atlas» writes the project's row in atlante/tracciati.md.
Invented projects in tmp_path; no model, no CLI, no cage."""
import asyncio
import importlib
from types import SimpleNamespace

import pytest

from aurora import prj_atlas, prj_method as M, prj_plan, prj_policy, prj_prereg


def _agent(cfg, bound=""):
    return SimpleNamespace(cfg=cfg, bound_project=bound, named_projects=set(), projects=set())


# ---- the policy: defaults, saved and loaded ---------------------------------------------------------------------
def test_the_default_is_the_way_before(cfg):
    assert M.load(cfg, "prova") == {"profile": "free", "method": {"rules": [], "extra": ""}, "atlas": False}
    assert M.parse({}) == {"profile": "free", "method": {"rules": [], "extra": ""}, "atlas": False}
    assert M.text(cfg, "prova") == "" and M.for_agent(_agent(cfg, "prova")) == ""
    assert prj_policy.load(cfg, "prova") == prj_policy.DEFAULT                  # the old keys unchanged
    assert M.load(cfg, "../x")["profile"] == "free"


def test_research_gets_the_owners_method_and_the_atlas_by_default(cfg):
    spec = M.parse({"profile": "research"})
    assert spec["method"]["rules"] == ["frozen", "thresholds", "literature", "source_audit", "reviewer",
                                       "retractions", "not_measured", "measured_only"] and spec["atlas"] is True
    assert M.parse({"profile": "software"})["method"]["rules"] == ["tests_first", "diff_review", "retractions",
                                                                    "not_measured"]
    assert M.parse({"profile": "software"})["atlas"] is False
    assert M.parse({"profile": "research", "atlas": "no"})["atlas"] is False     # the form's choice wins
    for p in M.PROFILES:                                                           # every preset names known rules
        assert set(M.PRESETS[p]) <= set(M.RULES)


def test_saved_and_loaded_beside_the_policy_and_neither_erases_the_other(cfg):
    prj_policy.save(cfg, "fisica", {"models": "local", "publish": False})
    got = M.save(cfg, "fisica", {"profile": "research", "method": {"rules": ["reviewer", "frozen"], "extra": " mie "}})
    assert got == {"profile": "research", "method": {"rules": ["reviewer", "frozen"], "extra": "mie"}, "atlas": True}
    assert prj_policy.load(cfg, "fisica") == {"models": "local", "publish": False, "riservato": False}
    prj_policy.save(cfg, "fisica", {"models": "cloud"})                            # the page's policy save
    assert M.load(cfg, "fisica")["method"]["rules"] == ["reviewer", "frozen"]
    assert M.save(cfg, "fisica", {"atlas": False}) == {**got, "atlas": False}      # only what it names changes
    assert M.save(cfg, "fisica", {"profile": "writing"})["method"]["rules"] == ["sources", "reviewer"]   # its preset


@pytest.mark.parametrize("body", [{"profile": "magia"}, {"profile": "research", "method": {"rules": ["fede"]}},
                                  {"method": "tutto"}, {"method": {"rules": "frozen"}}, {"atlas": "forse"},
                                  {"method": {"rules": [], "extra": "x" * 2001}}, {"method": {"extra": 3}}])
def test_a_wrong_field_is_refused(body):
    with pytest.raises(ValueError):
        M.parse(body)


# ---- applied by Aurora: the instructions, the freezing, the reviewer ----------------------------------------------
def test_the_method_is_in_the_instructions_of_a_bound_run_only(cfg):
    M.save(cfg, "fisica", {"profile": "research", "method": {"rules": M.PRESETS["research"], "extra": "usa Lean"}})
    text = M.for_agent(_agent(cfg, "fisica"))
    assert "verification method of the project fisica" in text and "usa Lean" in text
    for r in M.PRESETS["research"]:
        assert M.RULES[r] in text
    assert M.for_agent(_agent(cfg, "")) == ""                                     # a run of no project
    assert M.for_agent(_agent(cfg, "altro")) == ""                                # a project with no method
    named = _agent(cfg)
    named.named_projects = {"fisica"}                                              # a goal that names it
    assert M.RULES["reviewer"] in M.for_agent(named)
    assert M.rule(cfg, "fisica") == M.text(cfg, "fisica")                         # the conductor's (prj_act._work)


def test_the_agent_loop_puts_it_in_the_system_prompt(cfg):
    from aurora import agt_loop
    M.save(cfg, "fisica", {"profile": "research"})

    def fake(bound):
        a = _agent(cfg, bound)
        a._system = lambda specs, short=False: "SYS"
        a._waiting = lambda: ""
        a._ctx = lambda: 10 ** 6
        a._tokens = lambda msgs: 10
        return a
    assert M.RULES["frozen"] in agt_loop.Agent._prompt(fake("fisica"), [], lambda *a: None)
    assert agt_loop.Agent._prompt(fake(""), [], lambda *a: None) == "SYS"


def test_frozen_predictions_first_for_this_project_only(cfg):
    cfg.values["AURORA_PREREG_MODE"] = "warn"
    M.save(cfg, "fisica", {"profile": "research"})
    M.save(cfg, "codice", {"profile": "software"})
    assert "method" in prj_prereg.strict_refusal(cfg, "fisica", set())
    assert prj_prereg.strict_refusal(cfg, "fisica", {"fisica"}) == ""             # frozen in this run
    assert prj_prereg.strict_refusal(cfg, "codice", set()) == ""
    cfg.values["AURORA_PREREG_MODE"] = "off"                                      # no freezing tools: never a wait
    assert prj_prereg.strict_refusal(cfg, "fisica", set()) == ""


def _plan(cfg, level=2):
    cfg.values["AURORA_PROJECT_AUTONOMY"] = level
    plan = prj_plan.create(cfg, "fisica", "un teorema", [{"title": "Lemma", "test": "true"},
                                                          {"title": "Teorema", "test": "true"}])
    plan["active"] = True
    return prj_plan.save(cfg, "fisica", plan)


def test_a_step_is_done_only_with_a_reviewer_verdict(cfg):
    _plan(cfg)
    ok = {"exit": 0, "output": "passed"}
    major = {"status": "done", "verdict": "VERDICT: MAJOR REVISION", "file": "reviews/REV_001.md"}
    out = prj_plan.record(cfg, "fisica", 0, ok, "r1", "fatto", major)
    s = out["plan"]["steps"][0]
    assert s["status"] == "open" and s["tries"] == 1 and "MAJOR" in s["runs"][-1]["tail"]
    assert s["runs"][-1]["review"]["file"] == "reviews/REV_001.md"
    out = prj_plan.record(cfg, "fisica", 0, ok, "r2", "fatto", {"status": "skipped", "summary": "off"})
    assert out["event"] == "project.review" and out["plan"]["waiting"] and out["plan"]["steps"][0]["status"] == "open"
    plan = out["plan"]
    plan["waiting"] = False
    prj_plan.save(cfg, "fisica", plan)
    out = prj_plan.record(cfg, "fisica", 0, ok, "r3", "fatto", {"status": "done", "verdict": "VERDICT: MINOR REVISION"})
    assert out["event"] == "project.step" and out["plan"]["steps"][0]["status"] == "done"
    out = prj_plan.record(cfg, "fisica", 1, ok, "r4", "", None)                  # no reviewer asked: as before
    assert out["event"] == "project.done"


def test_the_step_review_asks_the_referee_only_when_the_method_says(cfg, monkeypatch):
    from aurora import prj_referee
    seen = []
    monkeypatch.setattr(prj_referee, "phase", lambda *a, **k: seen.append(a[1]) or None)
    M.save(cfg, "codice", {"profile": "software"})
    assert M.step_review(cfg, "codice", "passo", 0.0, None) is None and seen == []
    M.save(cfg, "fisica", {"profile": "research"})
    assert M.step_review(cfg, "fisica", "passo", 0.0, None)["status"] == "skipped" and seen == ["fisica"]
    monkeypatch.setattr(prj_referee, "phase", lambda *a, **k: {"status": "done", "verdict": "VERDICT: ACCEPT",
                                                                "file": "reviews/REV_002.md", "summary": "ok"})
    r = M.step_review(cfg, "fisica", "passo", 0.0, None)
    assert M.verdict_ok(r["verdict"]) and not M.verdict_ok("VERDICT: REJECT") and not M.verdict_ok("")


# ---- the atlas ---------------------------------------------------------------------------------------------------
def test_the_atlas_row_is_added_updated_and_noted(cfg):
    base = cfg.path("AURORA_PROJECTS_DIR")
    assert prj_atlas.track(cfg, "fisica", "un teorema", "research") == {"tracked": False,
                                                                           "why": "no atlas project (atlante)"}
    atlas = base / "atlante"
    atlas.mkdir(parents=True)
    (atlas / "README.md").write_text("# Atlante\nriga del proprietario\n", encoding="utf-8")
    out = prj_atlas.track(cfg, "fisica", "un teorema | con pipe", "research", today="2027-01-01")
    assert out == {"tracked": True, "file": "atlante/tracciati.md", "new": True}
    text = (atlas / "tracciati.md").read_text(encoding="utf-8")
    assert "| fisica | research | un teorema \\| con pipe | 2027-01-01 | — | `fisica/` |" in text
    assert (atlas / "README.md").read_text(encoding="utf-8") == "# Atlante\nriga del proprietario\n"   # untouched
    # the owner's words around the markers stay; a second track updates the row, never a second one
    (atlas / "tracciati.md").write_text("nota mia\n\n" + text + "\nin fondo\n", encoding="utf-8")
    M.save(cfg, "fisica", {"profile": "research"})                                 # atlas on by the preset
    assert prj_atlas.note_result(cfg, "fisica", "step 1 done: Lemma — VERDICT: ACCEPT", today="2027-01-02")
    assert prj_atlas.track(cfg, "fisica", "un teorema", "research", today="2027-01-03")["new"] is False
    text = (atlas / "tracciati.md").read_text(encoding="utf-8")
    assert text.count("| fisica |") == 1 and text.startswith("nota mia") and "in fondo" in text
    assert "2027-01-02: step 1 done: Lemma — VERDICT: ACCEPT" in text and "| 2027-01-01 |" in text
    # a reserved project: a neutral row, and no result written
    prj_policy.save(cfg, "brevetto", {"riservato": True})
    M.save(cfg, "brevetto", {"profile": "engineering", "atlas": True})
    prj_atlas.track(cfg, "brevetto", "la bobina segreta", "engineering", reserved=True)
    assert not prj_atlas.note_result(cfg, "brevetto", "misura segreta")
    text = (atlas / "tracciati.md").read_text(encoding="utf-8")
    assert "segreta" not in text and "| brevetto |" in text
    assert not prj_atlas.note_result(cfg, "codice", "x")                          # not tracked
    assert prj_atlas.track(cfg, "atlante", "", "free")["tracked"] is False         # never itself


# ---- the API: validated before the project is made -------------------------------------------------------------------
class _Req:
    def __init__(self, body):
        self._body, self.headers = body, {}

    async def json(self):
        return self._body


def _api(cfg, monkeypatch, made):
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    for name in ("oai", "runs"):
        importlib.import_module(f"aurora.api.{name}")
    P = importlib.import_module("aurora.api.projects")
    Mx = importlib.import_module("aurora.api.projects_method")

    class Host:
        def call(self, plugin, tool, args):
            made.append(args["name"])
            (cfg.path("AURORA_PROJECTS_DIR") / args["name"]).mkdir(parents=True, exist_ok=True)
            return {"ok": True, "text": "made"}
    for mod in (P, Mx):
        monkeypatch.setattr(mod, "cfg", cfg)
        monkeypatch.setattr(mod, "plugin_host", lambda: Host())
    return P, Mx


def test_the_api_refuses_a_wrong_body_before_making_anything(cfg, monkeypatch):
    from fastapi import HTTPException
    made = []
    P, _ = _api(cfg, monkeypatch, made)
    with pytest.raises(HTTPException) as e:
        asyncio.run(P.project_new(_Req({"name": "fisica", "description": "x", "profile": "magia"})))
    assert e.value.status_code == 400 and made == []


def test_the_api_makes_the_project_with_its_method_and_atlas_row(cfg, monkeypatch):
    made = []
    P, Mx = _api(cfg, monkeypatch, made)
    out = asyncio.run(P.project_new(_Req({"name": "fisica", "description": "un teorema", "profile": "research"})))
    assert made == ["fisica", "atlante"]                                           # the atlas made when missing
    assert out["method"]["profile"] == "research" and out["atlas"]["tracked"] is True
    assert out["policy"] == {"models": "cloud", "publish": True, "riservato": False}      # the form's policy kept
    assert "| fisica | research | un teorema |" in (cfg.path("AURORA_PROJECTS_DIR") / "atlante" /
                                                    "tracciati.md").read_text(encoding="utf-8")
    out = asyncio.run(P.project_new(_Req({"name": "codice", "description": "un parser", "profile": "software"})))
    assert made[-1] == "codice" and "atlas" not in out and out["method"]["atlas"] is False
    plain = asyncio.run(P.project_new(_Req({"name": "vecchio", "description": "come prima"})))   # an older page
    assert plain["method"] == {"profile": "free", "method": {"rules": [], "extra": ""}, "atlas": False}
    assert Mx.methods()["presets"]["research"] == M.PRESETS["research"]
    got = asyncio.run(Mx.method_set("codice", _Req({"atlas": True})))
    assert got["atlas"] is True and got["tracked"]["tracked"] is True
