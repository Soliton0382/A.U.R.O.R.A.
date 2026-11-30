# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The Facebook plugin's list_posts: the whole text and the external links of each post, from the text and the
attachments, Facebook's redirects unwrapped (1 Dec: a routine checking the links got only 200 characters, and the
forge offered a second Facebook plugin with its own token for it). Invented posts, no network."""
import importlib.util
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "facebook"


def _mod(monkeypatch, posts):
    monkeypatch.setenv("AURORA_FACEBOOK_PAGE_ID", "123")
    monkeypatch.setenv("AURORA_FACEBOOK_PAGE_TOKEN", "invented")
    spec = importlib.util.spec_from_file_location("plugin_facebook_posts", PLUGIN / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    seen = {}
    def call(method, path, need="", json_body=None, **params):
        seen.update(params)
        return {"data": posts}
    monkeypatch.setattr(mod, "_call", call)
    return mod, seen


def test_list_posts_gives_the_whole_text_and_every_external_link(monkeypatch):
    long = "Ricetta del giorno. " + "x" * 300 + " leggi su https://esempio.it/ricetta, poi https://www.facebook.com/altro"
    post = {"created_time": "2026-11-30T10:00:00+0000", "message": long, "permalink_url": "https://facebook.com/p/1",
            "attachments": {"data": [{"url": "https://l.facebook.com/l.php?u=https%3A%2F%2Fnegozio.example%2Fa&h=AT0",
                                      "subattachments": {"data": [{"unshimmed_url": "https://foto.example/b"}]}}]}}
    mod, seen = _mod(monkeypatch, [post, {"created_time": "2026-11-29T10:00:00+0000", "message": "senza link"}])
    out = mod.list_posts(5)
    assert long in out                                                   # not cut at 200 any more
    assert "links: https://esempio.it/ricetta https://negozio.example/a https://foto.example/b" in out
    assert "attachments" in seen["fields"] and out.count("links:") == 1


def test_a_very_long_post_is_kept_to_its_first_5000_characters_said_so(monkeypatch):
    mod, _ = _mod(monkeypatch, [{"created_time": "t", "message": "a" * 6000}])
    out = mod.list_posts()
    assert "a" * 5000 in out and "a" * 5001 not in out and "(+1000 characters)" in out
