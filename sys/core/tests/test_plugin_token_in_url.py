# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C820: a plugin that puts a token in a request's URL (Graph's access_token, a key= parameter) must keep httpx's
INFO lines out of its log: they print the whole URL, and the facebook plugin's log held its page token 532 times."""
import re
from pathlib import Path

import pytest

PLUGINS = Path(__file__).resolve().parents[2] / "plugins"
IN_URL = re.compile(r"params\s*=\s*\{[^}]*[\"'](access_token|api_key|apikey|key|token|client_secret)[\"']\s*:", re.S)
QUIET = re.compile(r"getLogger\(\s*[\"']httpx[\"']\s*\)\.setLevel\(\s*logging\.(WARNING|ERROR|CRITICAL)\s*\)")


def _servers():
    return sorted(p for p in PLUGINS.glob("*/server.py"))


@pytest.mark.parametrize("server", _servers(), ids=lambda p: p.parent.name)
def test_a_token_in_the_url_never_reaches_the_log(server):
    text = server.read_text(encoding="utf-8")
    if IN_URL.search(text) and "httpx" in text:
        assert QUIET.search(text), f"{server.parent.name}: a token in the URL and httpx's INFO lines on"


def test_the_rule_sees_the_two_it_was_made_for():
    hits = {p.parent.name for p in _servers() if IN_URL.search(p.read_text(encoding="utf-8"))}
    assert {"facebook", "instagram"} <= hits
