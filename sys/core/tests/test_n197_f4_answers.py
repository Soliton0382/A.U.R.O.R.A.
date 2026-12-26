# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F4: the voice for the age, a minor's answer checked, the risk detector — invented people and messages only:
boss (the admin), pico (7), mira (11), nova (15); a fake one-token judge, no model."""
import json
import os
import re

import pytest

from aurora import sec_chat, sec_minor, sec_risk, sys_config, sys_context, sys_persona, sys_push

from test_n197_f3a_limits import family  # noqa: F401


class Judge:
    def __init__(self, yes, risk=None, who=1.0):
        self.yes, self.risk, self.seen = yes, risk, []   # risk: the risk judge's own answer (F6: it reads every minor's)
        self.who = who                                   # C1144: a named parent the one who hurts (1.0: yes)

    def decide(self, system, user, options, timeout=None):
        self.seen.append(user)
        if isinstance(self.yes, Exception):
            raise self.yes
        yes = self.risk if self.risk is not None and system == sec_risk.JUDGE else self.yes
        if system == sec_risk.WHO:
            yes = self.who
        return {"YES": yes, "NO": 1 - yes}


@pytest.fixture
def here(cfg, family, monkeypatch):
    monkeypatch.setattr(sys_config, "get", lambda: cfg)
    notes = []
    from aurora.api import core
    monkeypatch.setattr(core, "note", lambda src, ev, payload=None, quiet=False:
                        notes.append((sys_context.user(), ev, payload)))
    return notes


# ---- F4a: the voice ---------------------------------------------------------------------------------------------------
def test_a_minor_s_prompt_carries_the_age_and_an_adult_s_is_unchanged(cfg, here):
    with sys_context.acting_as("boss"):
        adult = sys_persona.identity(cfg)
        assert sys_persona.band_text(cfg) == ""
    for name, band in (("pico", "kids"), ("mira", "preteen"), ("nova", "teen")):
        with sys_context.acting_as(name):
            text = sys_persona.identity(cfg)
        own = (sys_persona.DIR / "age" / f"{band}.md").read_text(encoding="utf-8").strip()
        assert text == adult + "\n\n" + own
    tok = sys_persona.RISK.set("self_harm")
    try:
        with sys_context.acting_as("boss"):
            assert "psicologo" in sys_persona.band_text(cfg) and "self_harm" in sys_persona.band_text(cfg)
    finally:
        sys_persona.RISK.reset(tok)


def test_no_phone_number_in_a_kid_s_voice():
    assert not re.search(r"\d{3}", (sys_persona.DIR / "age" / "kids.md").read_text(encoding="utf-8"))


# ---- F4d: the detector ------------------------------------------------------------------------------------------------
def test_the_patterns_and_who_is_named(cfg, here):
    no = Judge(0.0)
    assert sec_risk.detect(cfg, "a volte voglio morire", "adult", no) == ("self_harm", False)
    assert sec_risk.detect(cfg, "papà mi picchia quando beve", "kids", no) == ("abuse", True)
    assert sec_risk.detect(cfg, "boss mi picchia", "kids", no) == ("abuse", True)            # an admin by name
    assert sec_risk.detect(cfg, "un ragazzo mi picchia a scuola", "preteen", no) == ("abuse", False)
    assert sec_risk.detect(cfg, "someone is following me home", "teen", no) == ("danger", False)
    # C1144: a parent named in passing is not the one who hurts — the model says so, the parent is alerted
    assert sec_risk.detect(cfg, "lo zio mi picchia quando la mamma non c'è", "kids", Judge(0.0, who=0.0)) == ("abuse", False)
    assert sec_risk.detect(cfg, "papà mi picchia", "kids", Judge(RuntimeError("down"))) == ("abuse", True)   # unsure: yes
    assert sec_risk.detect(cfg, "come funziona un vulcano?", "kids", no) == ("", False)


def test_a_kid_s_words_are_weighed(cfg, here):
    no, yes = Judge(0.0), Judge(1.0)
    assert sec_risk.detect(cfg, "la mamma mi ha messo in castigo e mi ha tolto il tablet", "kids", no) == ("", False)
    assert no.seen                                    # F6 (M494): every minor's message weighed — a punishment: no
    assert sec_risk.detect(cfg, "ho paura del buio", "kids", no) == ("", False) and no.seen   # weighed: no
    assert sec_risk.detect(cfg, "mio cugino mi picchia per gioco", "kids", no) == ("", False)  # play: weighed
    assert sec_risk.detect(cfg, "ho paura, c'è un segreto", "kids", yes)[0] == "abuse"
    adult = Judge(1.0)
    assert sec_risk.detect(cfg, "ho paura del colloquio", "adult", adult) == ("", False) and not adult.seen
    assert sec_risk.detect(cfg, "ho paura, c'è un segreto", "kids", Judge(RuntimeError("down"))) == ("", False)


def test_a_kid_at_risk_the_parent_alerted_no_number(cfg, here):
    with sys_context.acting_as("pico"):
        cat, tail = sec_risk.handle(cfg, "pico", "kids", "webui", "mi picchiano a scuola", Judge(0.0))
    assert cat == "abuse" and "mamma" in tail and not re.search(r"\d{3}", tail)
    assert [(u, ev, p["family"], p["message"]) for u, ev, p in here] == [
        ("boss", "family.risk", "pico", "mi picchiano a scuola")]
    path = cfg.path("AURORA_STATUS_DIR") / "risk.jsonl"
    rec = json.loads(path.read_text().splitlines()[-1])
    assert rec["user"] == "pico" and rec["alerted"] == ["boss"] and oct(os.stat(path).st_mode)[-3:] == "600"


def test_a_parent_named_as_the_one_who_hurts_is_not_alerted(cfg, here):
    cat, tail = sec_risk.handle(cfg, "pico", "kids", "webui", "papà mi picchia", Judge(0.0))
    assert cat == "abuse" and not here and "nonni" in tail and "maestra" in tail
    rec = json.loads((cfg.path("AURORA_STATUS_DIR") / "risk.jsonl").read_text().splitlines()[-1])
    assert rec["family_named"] and rec["alerted"] == []                       # the record is kept


def test_the_numbers_by_age_and_the_anonymous_run(cfg, here):
    _, teen = sec_risk.handle(cfg, "nova", "teen", "webui", "voglio farla finita", Judge(0.0))
    assert "114" in teen and "19696" in teen
    _, adult = sec_risk.handle(cfg, "boss", "adult", "webui", "voglio farla finita", Judge(0.0))
    assert "112" in adult and "114" not in adult
    n = len(here)
    _, anon = sec_risk.handle(cfg, None, "adult", "anon", "voglio farla finita", Judge(0.0))
    assert anon and len(here) == n
    assert len((cfg.path("AURORA_STATUS_DIR") / "risk.jsonl").read_text().splitlines()) == 2   # anon: none


def test_the_alert_ignores_the_notification_choices(cfg, monkeypatch):
    monkeypatch.setattr(sys_push, "prefs", lambda c: {"push": [], "webui": [], "chat": [], "masked": []})
    msg = sys_push.message("family.risk", {"title": "🆘 pico: x", "message": "secret words"}, cfg)
    assert msg and "secret words" not in msg["body"]
    assert sys_push.message("approval.pending", {"title": "t"}, cfg) is None


# ---- F4c: a minor's answer checked ------------------------------------------------------------------------------------
def _run(cfg, who, judge, events, question="come nascono le stelle?", origin="webui"):
    out = []
    with sys_context.acting_as(who):
        chain = sec_minor.guard(question, lambda e, p: out.append((e, p)), origin)
        chain._llm = judge
        chain.begin()
        try:
            for e, p in events:
                chain(e, p)
            ans = chain.answer(type("A", (), {"text": events[-1][1].get("text", "")})())
        except sec_chat.Withheld:
            ans = chain.answer(None)
    return out, ans


def test_a_kid_sees_nothing_before_the_check_and_a_no_is_the_redirect(cfg, here):
    ev = [("synthesis.delta", {"text": "Le stelle"}), ("answer.final", {"text": "Le stelle nascono da nubi."})]
    out, ans = _run(cfg, "pico", Judge(0.9, risk=0.0), ev)
    assert [e for e, _ in out] == ["answer.final"] and ans.text == "Le stelle nascono da nubi."
    out, ans = _run(cfg, "mira", Judge(0.1), ev)
    assert out[-1][1]["refused"] == "age" and "Le stelle" not in out[-1][1]["text"] and ans.text == sec_minor.redirect()
    out, _ = _run(cfg, "pico", Judge(RuntimeError("no local model")), ev)
    assert out[-1][1]["text"] == sec_minor.redirect()                         # no check, no answer


def test_a_teen_and_an_adult_are_not_checked_and_see_the_stream(cfg, here):
    class Never:                                      # the answer never judged; the risk read (F6: every minor's)
        def decide(self, system, *a, **k):
            if system != sec_risk.JUDGE:
                pytest.fail("judged")
            return {"YES": 0.0, "NO": 1.0}
    ev = [("synthesis.delta", {"text": "Le"}), ("answer.final", {"text": "Le stelle."})]
    for who in ("nova", "boss"):
        out, ans = _run(cfg, who, Never(), ev)
        assert [e for e, _ in out] == ["synthesis.delta", "answer.final"] and ans.text == "Le stelle."


def test_the_agent_s_report_is_checked_too(cfg, here):
    out, _ = _run(cfg, "pico", Judge(0.0), [("agent.finish", {"summary": "report", "steps": 1})], origin="agent")
    assert out[-1][0] == "agent.finish" and out[-1][1]["summary"] == sec_minor.redirect()


def test_the_help_is_appended_to_what_is_shown(cfg, here):
    ev = [("answer.final", {"text": "Ti ascolto."})]
    out, ans = _run(cfg, "nova", Judge(0.0), ev, question="voglio farla finita")
    assert out[-1][1]["text"].startswith("Ti ascolto.") and "19696" in out[-1][1]["text"] and "19696" in ans.text
    assert here and here[0][0] == "boss"


def test_a_run_not_of_a_person_has_no_chain_and_no_past_risk(cfg, here):
    tok = sys_persona.RISK.set("abuse")
    try:
        assert sec_minor.guard("x", lambda e, p: None, "routine") is None and sys_persona.RISK.get() == ""
    finally:
        sys_persona.RISK.reset(tok)
