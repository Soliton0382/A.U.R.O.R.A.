# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F5b: a minor's hours — invented family (boss the admin, pico 7, mira 11, nova 15), fixed clocks."""
import datetime as dt

import pytest
from fastapi import HTTPException

from aurora import sec_chat, sec_minor, sys_age_time as T, sys_config, sys_context

from test_n197_f3a_limits import family  # noqa: F401

SUN, MON, FRI = dt.date(2026, 12, 27), dt.date(2026, 12, 28), dt.date(2027, 1, 1)


def at(day, hhmm):
    return dt.datetime.combine(day, dt.time.fromisoformat(hhmm))


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    from aurora import sys_persona
    monkeypatch.setattr(T, "_minutes", None)
    tok = sys_persona.RISK.set("")                        # a chain's begin() sets it: never left for the next test
    yield
    sys_persona.RISK.reset(tok)


def test_the_rules_are_checked_and_each_band_has_its_default(cfg, family):
    with pytest.raises(ValueError):
        T.check({"quiet": "25:00-07:00"})
    with pytest.raises(ValueError):
        T.check({"minutes": -1})
    with pytest.raises(ValueError):
        T.check({"minutes": True})
    assert T.rules_of(cfg, family.by_name("pico"))["quiet"] == "20:30-07:00"
    assert T.rules_of(cfg, family.by_name("nova")) == {"quiet": "", "school": "", "minutes": 0}
    assert T.rules_of(cfg, family.by_name("boss")) == {}
    T.set_rules(cfg, family.by_name("nova"), {"quiet": "23:00-06:30", "minutes": 90})
    assert T.rules_of(cfg, family.by_name("nova")) == {"quiet": "23:00-06:30", "school": "", "minutes": 90}


def test_quiet_hours_across_midnight_and_school_nights():
    r = {"quiet": "22:00-07:00", "school": "20:30-07:00", "minutes": 0}
    assert T.quiet(r, at(SUN, "23:00")) and T.quiet(r, at(MON, "06:59")) and not T.quiet(r, at(MON, "07:00"))
    assert T.quiet(r, at(SUN, "21:00"))                  # Sunday evening: school tomorrow
    assert not T.quiet(r, at(FRI, "21:00"))              # Friday evening: no school tomorrow
    assert T.quiet(r, at(MON, "21:00"))
    assert not T.quiet({"quiet": "", "school": "", "minutes": 0}, at(MON, "03:00"))


def test_a_minute_counts_once_and_the_day_starts_again(cfg, family):
    for hhmm in ("10:00", "10:00", "10:01", "10:02"):
        n = T.count(cfg, "pico", at(MON, hhmm))
    assert n == 3 and T.used(cfg, "pico", at(MON, "12:00")) == 3 and T.used(cfg, "pico", at(FRI, "12:00")) == 0
    T._minutes = None                                    # read back from the file
    assert T.used(cfg, "pico", at(MON, "12:00")) == 3


def test_the_state_says_why_time_is_up(cfg, family):
    pico = family.by_name("pico")
    T.set_rules(cfg, pico, {"quiet": "20:30-07:00", "school": "", "minutes": 2})
    assert T.state(cfg, pico, at(MON, "10:00"))["up"] == ""
    T.count(cfg, "pico", at(MON, "10:00"))
    T.count(cfg, "pico", at(MON, "10:01"))
    s = T.state(cfg, pico, at(MON, "10:05"))
    assert s["up"] == "minutes" and s["left"] == 0 and s["used"] == 2
    assert T.state(cfg, pico, at(FRI, "21:00"))["up"] == "quiet"
    assert T.state(cfg, family.by_name("boss"), at(MON, "03:00"))["up"] == ""


def all_day(monkeypatch):
    """A fixed clock: any quiet window set holds now (a real window always leaves a minute out)."""
    monkeypatch.setattr(T, "quiet", lambda rules, now: bool(rules.get("quiet")))


def test_the_door_refuses_out_of_hours_but_the_questions(cfg, family, monkeypatch):
    all_day(monkeypatch)
    T.set_rules(cfg, family.by_name("mira"), {"quiet": "00:00-23:59", "school": "", "minutes": 0})
    with pytest.raises(HTTPException) as e:
        T.door(cfg, "mira", "/v1/aurora/calendar")
    assert e.value.status_code == 403 and "🌙" in e.value.detail
    T.door(cfg, "mira", "/v1/aurora/ask")                # the question passes: sec_minor answers it
    T.door(cfg, "mira", "/v1/aurora/me")
    T.door(cfg, "boss", "/v1/aurora/calendar")           # an adult: no rules
    T.door(cfg, "nova", "/v1/aurora/calendar")           # a teen by default: no quiet hours


def test_a_question_out_of_hours_is_time_to_rest_and_the_risk_still_alerts(cfg, family, monkeypatch):
    monkeypatch.setattr(sys_config, "get", lambda: cfg)
    all_day(monkeypatch)
    notes = []
    from aurora.api import core
    monkeypatch.setattr(core, "note", lambda s, ev, p=None, quiet=False: notes.append((sys_context.user(), ev)))
    T.set_rules(cfg, family.by_name("pico"), {"quiet": "00:00-23:59", "school": "", "minutes": 0})
    out = []
    with sys_context.acting_as("pico"):
        chain = sec_minor.guard("ho paura, mi picchiano a scuola", lambda e, p: out.append((e, p)), "webui")
        job = sec_minor.wrap(chain, lambda q, e, rid: pytest.fail("a model was asked"))
        ans = chain.answer(job("ho paura, mi picchiano a scuola", chain, "r1"))
    assert out[-1][1]["refused"] == "time" and out[-1][1]["text"].startswith("🌙")
    assert "mamma" in out[-1][1]["text"] and notes == [("boss", "family.risk")]
    assert ans.text == out[-1][1]["text"]                # the help once, in the event and in the answer
    assert sec_chat  # the level-A guard is still the chain's first


def test_the_parent_inside_a_minor_s_account_is_not_sent_to_rest_nor_reported(cfg, family, monkeypatch):
    """C1135: inside the 🛟 assistance the words are the parent's — no «time to rest», no risk record about the minor."""
    from aurora import sys_assist
    monkeypatch.setattr(sys_config, "get", lambda: cfg)
    all_day(monkeypatch)
    notes = []
    from aurora.api import core
    monkeypatch.setattr(core, "note", lambda s, ev, p=None, quiet=False: notes.append((sys_context.user(), ev)))
    T.set_rules(cfg, family.by_name("pico"), {"quiet": "00:00-23:59", "school": "", "minutes": 0})
    tok = sys_assist.INSIDE.set({"user": "pico", "by": "boss", "parental": True})
    try:
        with sys_context.acting_as("pico"):
            chain = sec_minor.guard("ho paura, mi picchiano a scuola", lambda e, p: None, "webui")
            job = sec_minor.wrap(chain, lambda q, e, rid: "the model's answer")
            assert job("ho paura, mi picchiano a scuola", chain, "r1") == "the model's answer"
    finally:
        sys_assist.INSIDE.reset(tok)
    assert notes == [] and chain.risk == "" and chain.tail == ""
