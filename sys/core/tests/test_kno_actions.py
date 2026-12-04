# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part B (PRED_N179_B 8ee13660): a manual read one section at a time and anchored, the actions' memory and its
search. A fake model, a fake encoder (word buckets) and a fake reranker (shared words); invented programs and tasks."""
import json
import types
from pathlib import Path

import numpy as np
import pytest

from aurora import desk_catalog, kno_actions, kno_manual_extract as X
from aurora.kno_manuals import Section


class Enc:
    dim = 64

    def _v(self, t):
        v = np.zeros(self.dim, dtype=np.float32)
        for w in t.lower().replace(".", " ").replace(":", " ").split():
            v[hash(w) % self.dim] += 1
        return v / (np.linalg.norm(v) or 1)

    def encode_documents(self, texts):
        return np.stack([self._v(t) for t in texts]).astype(np.float16) if texts else np.zeros((0, self.dim))

    def encode_queries(self, texts):
        return self.encode_documents(texts)


class Rer:
    def score(self, pairs):
        out = []
        for q, d in pairs:
            qs, ds = set(q.lower().split()), set(d.lower().replace(".", " ").replace(":", " ").split())
            out.append(len(qs & ds) / max(1, len(qs)))
        return np.array(out)


@pytest.fixture(autouse=True)
def _quiet_log(monkeypatch):
    import logging
    from aurora import sys_log
    monkeypatch.setattr(sys_log, "get_logger", lambda name: logging.getLogger(f"test.{name}"))


@pytest.fixture
def cfg(tmp_path):
    c = types.SimpleNamespace(path=lambda k: tmp_path / "status")
    return c


SEC = Section("Contare", ["Manuale", "Uso", "Contare"], "contare",
              "Per contare i baci premi Ctrl+K oppure scegli Strumenti › Conta. Per azzerare premi Azzera.")


class Model:
    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def complete(self, system, user, max_tokens, think=False):
        self.asked.append(user)
        return types.SimpleNamespace(answer=self.answer)


def test_a4_a_section_s_answer_is_anchored_and_an_invented_step_never_kept():
    m = Model(json.dumps({"tasks": [{"task": "contare i baci", "how": ["premi Ctrl+K"]},
                                    {"task": "moltiplicare", "how": ["premi Ctrl+M"]}],
                          "shortcuts": [{"keys": "Ctrl+K", "does": "conta"}]}))
    r = X.section(m, "contabaci", SEC)
    assert [t["task"] for t in r["tasks"]] == ["contare i baci"] and len(r["dropped"]) == 1
    assert "Strumenti › Conta" in m.asked[0] and "contabaci" in m.asked[0]


def test_a_card_reads_only_the_sections_of_use_and_counts_what_it_dropped():
    m = Model("not json at all")
    credits = Section("Riconoscimenti", ["M", "Riconoscimenti"], "credits", "Scritto da Ada.", use=False)
    card = X.manual(m, "contabaci", [SEC, credits], workers=3)
    assert card["asked"] == 1 and card["dropped"] == 1 and card["sections"] == [] and len(m.asked) == 1


def test_u6_local_never_reaches_a_cloud_model(monkeypatch):
    from aurora import mdl_router
    monkeypatch.setattr(mdl_router, "cloud_client", lambda *a, **k: pytest.fail("a cloud model was asked"))
    local = object()
    monkeypatch.setattr(mdl_router, "private_model", lambda llm, cfg=None: llm)
    assert X.model_for("local", local, cfg=object()) is local
    monkeypatch.setattr(mdl_router, "private_model", lambda llm, cfg=None: None)       # a cloud-only machine
    with pytest.raises(X.Refused, match="not sent to the cloud"):
        X.model_for("local", local, cfg=object())
    with pytest.raises(X.Refused):
        X.model_for("somewhere", local, cfg=object())


def _card():
    return {"program": "contabaci", "sections": [
        {"section": "Manuale › Uso › Contare", "tasks": [{"task": "contare i baci", "how": ["premi Ctrl+K"]}],
         "shortcuts": [{"keys": "Ctrl+Z", "does": "annulla l'ultimo bacio"}]},
        {"section": "Manuale › Uso › Azzerare", "tasks": [{"task": "azzerare il conto", "how": ["premi Azzera"]}],
         "shortcuts": []}]}


PROC = {"id": "gen:linux/contabaci/conta", "os": "linux", "title": {"it": "contare i baci ad alta voce"},
        "program": {"name": "contabaci"}, "params": {"quanti": {"kind": "text"}}}


def test_a3_levels_said_apart_and_a2_nothing_known_said(cfg):
    n = kno_actions.save(kno_actions.from_card(_card()) + kno_actions.from_procedures([PROC]), Enc(), cfg)
    assert n == 4
    hits = kno_actions.search("azzerare il conto dei baci", Enc(), Rer(), cfg)
    assert hits[0]["level"] == "manuale" and hits[0]["section"] == "Manuale › Uso › Azzerare"
    said = kno_actions.answer(hits, [0])
    assert "FROM THE MANUAL of contabaci «Manuale › Uso › Azzerare»" in said
    hits = kno_actions.search("contare i baci ad alta voce", Enc(), Rer(), cfg)
    assert hits[0]["level"] == "procedura" and "desk_run" in kno_actions.answer(hits, [0])
    some = kno_actions.search("prenotare un volo", Enc(), Rer(), cfg)
    assert kno_actions.answer(some, []).startswith("NOT KNOWN")            # B3: the judge kept none
    assert kno_actions.answer(some, None).startswith("NOT CHECKED")        # no judge: the closest, said unchecked
    assert kno_actions.answer([], None).startswith("NOT KNOWN")


def test_a_program_not_installed_is_left_out_and_the_same_text_kept_once(cfg):
    kno_actions.save(kno_actions.from_card(_card()) * 2, Enc(), cfg)
    assert len(kno_actions.load(cfg)[0]) == 3
    assert kno_actions.search("azzerare il conto", Enc(), Rer(), cfg, installed=lambda p: p != "contabaci") == []


def test_rebuild_reads_every_card_and_the_procedures(cfg):
    d = kno_actions.cards_dir(cfg) / "linux"
    d.mkdir(parents=True)
    (d / "contabaci.json").write_text(json.dumps(_card()), encoding="utf-8")
    (d / "rotto.json").write_text("{", encoding="utf-8")
    assert kno_actions.rebuild(Enc(), [PROC], cfg) == 4


def test_the_chat_tool_searches_by_meaning_with_query(monkeypatch):
    seen = {}
    monkeypatch.setattr(desk_catalog, "search", lambda q, cfg=None, model=None: seen.setdefault("q", q) and "found")
    assert desk_catalog.agent_call(types.SimpleNamespace(cfg=None), {"query": "fare uno screenshot"}) == "found"
    assert seen["q"] == "fare uno screenshot"
    assert "query" in desk_catalog.TOOL["input_schema"]["properties"]


def test_the_manuals_page_is_the_admin_s():
    src = (Path(__file__).resolve().parents[1] / "aurora" / "api" / "manuals.py").read_text(encoding="utf-8")
    assert src.count("@router.") == src.count("dependencies=[Depends(admin_only)]") == 9     # part D: commands
    js = (Path(__file__).resolve().parents[1] / "webui" / "js" / "modules.js").read_text(encoding="utf-8")
    assert '"phoneapp", "manuals"]' in js


def test_a_part_s_handbook_counts_when_its_program_is_here(monkeypatch):
    import shutil
    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/" + n if n in ("kate", "plasmashell") else None)
    assert kno_actions.installed_here("katepart") and kno_actions.installed_here("fundamentals")
    assert not kno_actions.installed_here("kwordquiz")


def test_b2_each_action_says_its_program_s_role_from_its_launcher(tmp_path):
    (tmp_path / "org.esempio.contabaci.desktop").write_text(
        "[Desktop Entry]\nName=Contabaci\nGenericName=Kiss Counter\nGenericName[it]=Contatore di baci\n"
        "[Desktop Action nuovo]\nGenericName[it]=sbagliato\n", encoding="utf-8")
    assert kno_actions.role("contabaci", apps=tmp_path) == "contatore di baci"
    assert kno_actions.role("fundamentals", apps=tmp_path) == "comune a tutti i programmi KDE"
    assert kno_actions.role("sconosciuto", apps=tmp_path) == ""
    sols = kno_actions.from_cards([("linux", _card())], roles=lambda p: "contatore di baci")
    assert sols[0].text.startswith("contabaci — contatore di baci: contare i baci")


def test_b2_the_same_action_in_two_programs_is_one_soliton_naming_both(cfg):
    other = {"program": "contabaci2", "sections": [
        {"section": "Guida › Annullare", "tasks": [{"task": "Contare i baci", "how": ["premi  Ctrl+K"]}],
         "shortcuts": [{"keys": "Ctrl+Z", "does": "annulla l'ultimo bacio"},
                       {"keys": "Ctrl+Z", "does": "annulla l'ultima carezza"}]}]}
    sols = kno_actions.from_cards([("linux", _card()), ("linux", other)], roles=lambda p: "")
    assert len(sols) == 4                     # contare + annulla merged; azzerare; the other Ctrl+Z kept apart
    both = [s for s in sols if s.extra["programs"] == ["contabaci", "contabaci2"]]
    assert len(both) == 2 and both[0].extra["where"][1] == ["contabaci2", "Guida › Annullare"]
    kno_actions.save(sols, Enc(), cfg)
    hits = kno_actions.search("contare i baci", Enc(), Rer(), cfg, installed=lambda p: p == "contabaci2")
    assert hits and hits[0]["programs"] == ["contabaci", "contabaci2"]
    assert "contabaci «Manuale › Uso › Contare»; contabaci2 «Guida › Annullare»" in kno_actions.answer(hits, [0])


class Says:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def complete(self, system, user, max_tokens, think=False):
        self.asked.append(user)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return types.SimpleNamespace(answer=a)


def test_b3_requests_are_written_per_item_and_only_used_to_find_the_action(cfg):
    from aurora import kno_action_words as W
    card = _card()
    m = Says(json.dumps({"asks": [["conta i miei baci", "quanti baci"], ["torna indietro di un bacio"]]}),
             "not json")
    got = W.card_asks(m, card, "contatore di baci")
    assert got == {"sections": 1, "items": 2} and "contatore di baci" in m.asked[0]
    t = card["sections"][0]["tasks"][0]
    assert t["asks"] == ["conta i miei baci", "quanti baci"] and t["how"] == ["premi Ctrl+K"]
    assert "asks" not in card["sections"][1]["tasks"][0]                  # a wrong answer leaves it as it was
    sols = kno_actions.from_cards([("linux", card)], roles=lambda p: "")
    first = [x for x in sols if x.title == "contare i baci"][0]
    assert "si chiede: conta i miei baci | quanti baci" in first.text and first.extra["how"] == ["premi Ctrl+K"]


def test_b3_the_judge_keeps_what_fits_none_is_not_known_and_a_silent_judge_is_said():
    from aurora import kno_action_words as W
    hits = [{"program": "contabaci", "text": "contabaci: contare i baci", "level": "manuale", "section": "S"},
            {"program": "contabaci", "text": "contabaci: azzerare", "level": "manuale", "section": "S"}]
    assert W.judge(Says('{"none": false, "fit": [{"n": 2, "same": true}, {"n": 9, "same": true}, {"n": 1, "same": false}]}'),
                   "azzera", hits) == [1]
    assert W.judge(Says('{"none": true, "fit": [{"n": 1, "same": true}]}'), "prenota un volo", hits) == []   # none first
    three = hits + [dict(hits[0], text="contabaci: contare tre volte")]
    assert W.judge(Says('{"none": false, "fit": [{"n": 3, "same": true}, {"n": 1, "same": true}, {"n": 2, "same": true}]}'),
                   "conta", three) == [2, 0]                                   # at most 2, in the judge's order
    assert W.judge(Says('{"fit": [2]}'), "azzera", hits) == []                 # a bare number has no «same»: not kept
    assert W.judge(Says("boh"), "azzera", hits) is None
    assert W.judge(Says(RuntimeError("down")), "azzera", hits) is None
    assert W.judge(Says(), "x", []) == []


def test_b3_the_chat_tool_asks_the_agent_s_own_model_to_judge(monkeypatch):
    from aurora import kno_action_words as W
    from aurora import mdl_remote
    hits = [{"program": "contabaci", "text": "contabaci: azzerare", "level": "manuale", "section": "S"}]
    monkeypatch.setattr(mdl_remote, "RemoteEmbedder", lambda cfg: None)
    monkeypatch.setattr(mdl_remote, "RemoteReranker", lambda cfg: None)
    monkeypatch.setattr(kno_actions, "search", lambda *a, **k: hits)
    model = Says('{"none": true, "fit": []}')
    agent = types.SimpleNamespace(cfg=object(), _model=lambda: model)
    monkeypatch.setattr(desk_catalog.sys_context, "anonymous_now", lambda: False)
    assert desk_catalog.agent_call(agent, {"query": "prenota un volo"}).startswith("NOT KNOWN")
    assert "prenota un volo" in model.asked[0] and W.JUDGE.split("«")[0] in model.asked[0]


def test_b5_first_the_manual_then_its_actions_the_fundamentals_and_procedures_always(cfg):
    from aurora import kno_action_route as R
    contare = {"program": "contabaci", "sections": [{"section": "M › Contare", "tasks": [
        {"task": "contare i baci", "how": ["premi Ctrl+K"], "asks": ["quanti baci ho dato"]}], "shortcuts": []}]}
    pesare = {"program": "pesabaci", "sections": [{"section": "M › Pesare", "tasks": [
        {"task": "contare i grammi dei baci", "how": ["premi Ctrl+G"]}], "shortcuts": []}]}
    base = {"program": "fundamentals", "sections": [{"section": "F › Annullare", "tasks": [
        {"task": "annullare i baci", "how": ["Ctrl+Z"]}], "shortcuts": []}]}
    d = kno_actions.cards_dir(cfg) / "linux"
    d.mkdir(parents=True)
    for c in (contare, pesare, base):
        (d / f"{c['program']}.json").write_text(json.dumps(c), encoding="utf-8")
    kno_actions.rebuild(Enc(), [PROC], cfg)
    txt = R.program_text("contabaci", contare, role=lambda p: "contatore", about=lambda p: "conta i baci")
    assert txt.startswith("contabaci — contatore — conta i baci. Si chiede: quanti baci ho dato. Sezioni: Contare")
    picked = R.route("quanti baci ho dato", Rer(), cfg, pick=1)
    assert picked == ["contabaci", "fundamentals"]
    hits, _ = R.search("contare i baci", Enc(), Rer(), cfg)
    progs = {p for h in hits for p in h.get("programs") or [h["program"]]}
    assert "pesabaci" not in progs and "contabaci" in progs
    assert R.route("x", Rer(), types.SimpleNamespace(path=lambda k: cfg.path(k) / "nowhere")) is None   # flat then


def test_b8_the_second_reading_adds_only_missing_anchored_tasks_and_asks_only_for_them():
    from aurora import kno_action_words as W
    from aurora import kno_manual_more as M
    card = _card()
    card["sections"][0]["sid"] = "contare"
    card["sections"][0]["tasks"][0]["asks"] = ["già scritta"]
    m = Says(json.dumps({"tasks": [{"task": "contare i baci", "how": ["premi Ctrl+K"]},          # already had
                                   {"task": "contare per due", "how": ["Strumenti › Conta"]},     # new, anchored
                                   {"task": "volare", "how": ["premi Ctrl+V"]}],                  # invented step
                         "shortcuts": [{"keys": "Ctrl+K", "does": "conta"}]}))
    got = M.card_more(m, card, [SEC])
    assert got["tasks"] == 1 and got["shortcuts"] == 1 and got["dropped"] == 1
    tasks = card["sections"][0]["tasks"]
    assert [t["task"] for t in tasks] == ["contare i baci", "contare per due"] and tasks[1]["second"] is True
    assert "- contare i baci" in m.asked[0]
    a = Says(json.dumps({"asks": [["raddoppia il conto"], ["conta forte"], ["annulla un bacio"]]}))
    W.section_asks(a, "contabaci", "", card["sections"][0])
    assert tasks[0]["asks"] == ["già scritta"] and tasks[1]["asks"] == ["raddoppia il conto"]
    assert "contare i baci:" not in a.asked[0]                                 # requests for the new ones only
