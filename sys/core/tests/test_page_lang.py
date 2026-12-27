# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The page's language for the server's sentences (owner, 28 Dec: the firewall page in English with sentences in
Italian): X-Aurora-Lang kept for the request by sys_context.PageLang, read first by sys_lang.reader — for the request's
own user only; a value that is not a language code ignored."""
import asyncio

from aurora import sys_context, sys_lang


def run(header: bytes | None, user="alice", cfg=None, page_user="same"):
    seen = {}

    async def app(scope, receive, send):
        token = sys_context.CURRENT.set(user)
        drew = sys_context.PAGE_USER.set(user if page_user == "same" else page_user)   # what auth sets
        try:
            seen["lang"] = sys_lang.reader(cfg)
            seen["page"] = sys_context.page_lang()
        finally:
            sys_context.PAGE_USER.reset(drew)
            sys_context.CURRENT.reset(token)

    headers = [(b"x-aurora-lang", header)] if header is not None else []
    asyncio.run(sys_context.PageLang(app)({"type": "http", "headers": headers}, None, None))
    return seen


def test_the_page_s_language_wins_for_its_own_reader():
    assert run(b"en_US") == {"lang": "en", "page": "en_US"}
    assert run(b"it_IT") == {"lang": "it", "page": "it_IT"}
    assert run(b"de_DE")["lang"] == "en"                  # any other language reads the English sentences


def test_not_a_language_code_is_ignored_and_another_user_keeps_their_own():
    assert run(b"en; drop")["page"] == ""
    other = type("C", (), {"user": "bob", "base": None, "__getitem__": lambda s, k: "it_IT"})()
    assert run(b"en_US", user="alice", cfg=other)["page"] == "en_US"
    assert run(b"en_US", user="alice", cfg=other)["lang"] == "it"   # bob's own default, not alice's page
    assert sys_context.page_lang() == ""                  # nothing left behind after the request


def test_a_person_told_something_reads_their_own_language_not_the_sender_s_page():
    # C1163: alice's page in English shares an appointment; the route tells bob with acting_as(bob): reader() with no
    # cfg must not take alice's page language (no configuration here: the default "it")
    assert run(b"en_US", user="bob", page_user="alice") == {"lang": "it", "page": ""}
    assert run(b"en_US", user=None, page_user=None)["page"] == ""   # a failed login: nobody drew a page
