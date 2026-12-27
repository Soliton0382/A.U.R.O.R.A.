# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Whose work this is: the user of the request being served (multi-user, U3), carried by a context variable.

The API's authentication sets it; `sys_config.get()` then answers with that user's configuration (their settings,
their folders), so every module, also one that does not receive a configuration, works for the right user; the
trace records it, so a purge can remove a user's lines. A thread started for a request carries it with `start`.
Background work (aurora-rem, the harvester) has none: it is the admin's.
"""
from __future__ import annotations

import contextvars
import re
import threading

CURRENT: contextvars.ContextVar[str | None] = contextvars.ContextVar("aurora_user", default=None)
ANON: contextvars.ContextVar[bool] = contextvars.ContextVar("aurora_anonymous", default=False)
PAGE_LANG: contextvars.ContextVar[str] = contextvars.ContextVar("aurora_page_lang", default="")
# C1163: who drew the page (auth sets it): its language is theirs, not that of a person told something by them
PAGE_USER: contextvars.ContextVar[str | None] = contextvars.ContextVar("aurora_page_user", default=None)
_LANG_RX = re.compile(r"[a-z]{2}(?:_[A-Z]{2})?")


def user() -> str | None:
    return CURRENT.get()


def start(target, *args, name: str | None = None) -> threading.Thread:
    """A daemon thread that keeps the user (and every context variable) of the code that starts it."""
    ctx = contextvars.copy_context()
    t = threading.Thread(target=ctx.run, args=(target, *args), name=name, daemon=True)
    t.start()
    return t


class acting_as:
    """`with acting_as(name):` — work done for `name` (a routine of theirs, their nightly dreams)."""

    def __init__(self, name: str | None):
        self.name, self._token = name, None

    def __enter__(self):
        self._token = CURRENT.set(self.name)
        return self

    def __exit__(self, *exc):
        CURRENT.reset(self._token)
        return False


def anonymous_now() -> bool:
    """This work is an anonymous chat's (sys_anon): nothing of it written to the traces."""
    return ANON.get()


class anonymous:
    """`with anonymous():` — the work started inside (its threads too, by `start`) leaves no trace on disk."""

    def __enter__(self):
        self._token = ANON.set(True)
        return self

    def __exit__(self, *exc):
        ANON.reset(self._token)
        return False


def signed_in(who: str | None) -> None:
    """The request's user, and the person who drew its page (auth): the same at sign-in, apart under acting_as."""
    CURRENT.set(who)
    PAGE_USER.set(who)


def page_lang() -> str:
    """The language the page that made this request is drawn in ("" for a client that does not say) — only while
    the request acts as the person who drew it (C1163: acting_as(another) reads that person's own language)."""
    who = CURRENT.get()
    return PAGE_LANG.get() if who is not None and who == PAGE_USER.get() else ""


class PageLang:
    """ASGI: the page's language (header X-Aurora-Lang, sent by webui/js/api.js) kept for the request — the server's
    sentences in the language the reader sees, not only the one saved in their profile (a page in English with
    sentences in Italian: the owner, 28 Dec, on the firewall page)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        raw = dict(scope.get("headers") or []).get(b"x-aurora-lang", b"").decode("latin-1")[:12]
        token = PAGE_LANG.set(raw if _LANG_RX.fullmatch(raw) else "")
        try:
            return await self.app(scope, receive, send)
        finally:
            PAGE_LANG.reset(token)
