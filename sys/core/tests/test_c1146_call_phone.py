# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1146 (security audit 27 Dec): a phone command said in a voice call goes to the app at once only for whom the band
and the hours let act alone; anyone else's goes the normal way (start_run: the band's gate, «time to rest»).
Invented family (boss the admin, pico 7, mira 11, nova 15)."""
import asyncio
import json
import logging

import pytest

from aurora import sys_age_time as T, sys_assist, sys_call as C, sys_config, sys_context

from test_n197_f3a_limits import family  # noqa: F401


class WS:
    def __init__(self):
        self.sent, self.voice = [], None

    async def send_text(self, t):
        self.sent.append(json.loads(t))
        j = self.sent[-1]
        if j["type"] == "phone":
            self.voice.phone[j["action"]["id"]].set_result("ok")


class Voice:
    def __init__(self):
        self.phone, self.said = {}, []

    async def say(self, text, turn=None):
        self.said.append(text)


def _say(user, text="Apri YouTube."):
    """phone_now as `user` → (done, what the app was sent)."""
    async def run():
        ws, v = WS(), Voice()
        ws.voice = v
        return await C.phone_now(ws, v, text, "it", 0, logging.getLogger("t")), ws.sent
    with sys_context.acting_as(user):
        return asyncio.run(run())


@pytest.fixture
def home(cfg, family, monkeypatch):
    monkeypatch.setattr(sys_config, "get", lambda: cfg)
    monkeypatch.setattr(T, "_minutes", None)
    return family


def test_only_who_may_send_messages_alone_reaches_the_phone_at_once(home):
    assert _say("boss")[0] and _say("boss")[1][0]["action"]["app"] == "YouTube"       # the admin: as before
    for kid in ("pico", "mira", "nova"):                                               # default levels: messages 0
        done, sent = _say(kid)
        assert not done and sent == [], kid                                            # nothing sent to the phone
    home.set_levels(home.by_name("nova")["id"], {"messages": 1})                      # the parent decides: no fast path
    assert _say("nova") == (False, [])
    home.set_levels(home.by_name("nova")["id"], {"messages": 2})                      # alone: as an adult
    assert _say("nova")[0]


def test_out_of_hours_the_phone_waits_even_at_level_two(cfg, home, monkeypatch):
    home.set_levels(home.by_name("nova")["id"], {"messages": 2})
    monkeypatch.setattr(T, "quiet", lambda rules, now: bool(rules.get("quiet")))       # a fixed clock: always quiet
    T.set_rules(cfg, home.by_name("nova"), {"quiet": "00:00-23:59", "school": "", "minutes": 0})
    assert _say("nova") == (False, [])


def test_the_parent_inside_is_the_admin_and_a_broken_store_is_never_free(home, monkeypatch):
    tok = sys_assist.INSIDE.set({"user": "pico", "by": "boss", "parental": True})
    try:
        assert _say("pico")[0]                                                         # C1142: the parent's words
    finally:
        sys_assist.INSIDE.reset(tok)
    from aurora import sys_age_gate
    monkeypatch.setattr(sys_age_gate, "level", lambda *a: (_ for _ in ()).throw(OSError("users.db")))
    assert _say("boss") == (False, [])
