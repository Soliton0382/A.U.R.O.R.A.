# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F3b: the pages, the printers, the web's safe search, the pictures, the songs by band — invented people only:
boss (the admin), pico (7), mira (11), nova (15)."""
import json

import pytest

from aurora import kno_web, plg_access, sys_age_gate as A, sys_context, sys_users_groups as G

from test_n197_f3a_limits import _as, family  # noqa: F401


# ---- pages and features ---------------------------------------------------------------------------------------------
def test_a_minor_s_pages_follow_the_band(cfg, family):
    for name in ("pico", "mira", "nova"):
        for f in ("social", "home", "consoles", "projects", "routines", "anonchat", "evidentia"):
            assert not G.may_use(cfg, name, f, "boss"), (name, f)
        assert G.may_use(cfg, name, "calendar", "boss") and G.may_use(cfg, name, "dj", "boss")
    family.set_levels(family.by_name("nova")["id"], {"messages": 2, "home": 2})
    assert G.may_use(cfg, "nova", "social", "boss") and G.may_use(cfg, "nova", "home", "boss")
    assert not G.may_use(cfg, "nova", "anonchat", "boss")                     # never: no trace for the parent
    assert G.may_use(cfg, "boss", "anonchat", "boss") and G.may_use(cfg, "boss", "social", "boss")


def test_a_minor_s_printer_is_refused_before_anything_is_sent(cfg, family, monkeypatch):
    from aurora import prt_actions, prt_net, prt_store
    monkeypatch.setattr(prt_store, "get", lambda c, u, pid: {"id": pid, "host": "192.0.2.7"})
    with pytest.raises(prt_net.Refused, match="age band"):
        prt_actions._driver(cfg, "mira", "p1")
    family.set_levels(family.by_name("nova")["id"], {"home": 2})
    sent = []
    monkeypatch.setattr(prt_net, "pinned", lambda rec: sent.append(rec) or (_ for _ in ()).throw(prt_net.Refused("x")))
    with pytest.raises(prt_net.Refused, match="^x$"):
        prt_actions._driver(cfg, "nova", "p1")                             # past the band: the usual checks
    assert sent


# ---- the web's safe search ------------------------------------------------------------------------------------------
def test_the_safe_search_of_each_band(cfg, family):
    assert [A.safesearch(cfg, n) for n in ("pico", "mira", "nova", "boss", None)] == ["strict", "strict", "moderate", "", ""]
    assert kno_web.DDGS_SAFE == {"strict": "on", "moderate": "moderate", "off": "off"}


def test_brave_gets_the_minor_s_safe_search_and_an_adult_s_query_is_unchanged(cfg, family, monkeypatch):
    seen = []

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"web": {"results": [{"title": "t", "url": "https://example.org/", "description": "d"}]}}
    monkeypatch.setattr(kno_web, "brave_key", lambda: "k")
    monkeypatch.setattr(kno_web.httpx, "get", lambda url, params, headers, timeout: seen.append(params) or R())
    monkeypatch.delenv("AURORA_PLUGIN", raising=False)
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda: cfg)
    for who, safe in (("pico", "strict"), ("mira", "strict"), ("nova", "moderate"), ("boss", None)):
        with sys_context.acting_as(who):
            assert kno_web.search("volcanoes", 3)
        assert seen[-1].get("safesearch") == safe, who
    assert kno_web.search("volcanoes", 3, safe="bogus") and seen[-1]["safesearch"] == "strict"


def test_ddgs_gets_it_too(cfg, family, monkeypatch):
    import sys
    import types
    got = []

    class D:
        def text(self, q, **kw):
            got.append(kw)
            return [{"title": "t", "href": "https://example.org/", "body": "b"}]
    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=D))
    monkeypatch.setattr(kno_web, "brave_key", lambda: "")
    assert kno_web.search("x", 2, safe="strict") and got[-1]["safesearch"] == "on"
    assert got[-1]["backend"] in kno_web.SAFE_ENGINES                         # never an engine that ignores it
    assert kno_web.search("x", 2, safe="") and "safesearch" not in got[-1] and got[-1]["backend"] == "auto"


def test_the_safe_engines_are_the_ones_that_read_safesearch():
    import inspect
    import importlib
    for backend in ",".join(kno_web.SAFE_ENGINES).split(","):
        src = inspect.getsource(importlib.import_module(f"ddgs.engines.{backend}"))
        assert "safesearch" in src and "safesearch: str,  # noqa: ARG002" not in src, backend


def test_the_door_sets_a_minor_s_safe_search_whatever_the_model_wrote(cfg, family, monkeypatch):
    d = cfg.path("AURORA_PLUGINS_DIR") / "web"
    d.mkdir(parents=True)
    (d / "plugin.json").write_text(json.dumps({"name": "web", "requires": [], "version": "1", "kind": "tool",
                                               "description": {"it": "x", "en": "x"}, "command": ["true"],
                                               "effects": {"search": "read"}}))
    plg_access.set_for_users(cfg, "web", True)
    from aurora.plg_host import PluginHost
    calls = []
    monkeypatch.setattr(PluginHost, "call", lambda self, p, t, a, run_id=None: calls.append(a) or
                        {"ok": True, "text": "", "seconds": 0})
    plg_access.UserPluginHost(_as(cfg, "pico")).call("web", "search", {"query": "x", "safesearch": "off"})
    plg_access.UserPluginHost(_as(cfg, "nova")).call("web", "search", {"query": "x"})
    assert [c.get("safesearch") for c in calls] == ["strict", "moderate"]


# ---- pictures and songs ---------------------------------------------------------------------------------------------
def test_a_minor_s_pictures_stay_here_and_a_kid_s_wear_the_kids_style(cfg, family):
    assert A.pictures_local(cfg, "pico") and A.pictures_local(cfg, "mira") and A.pictures_local(cfg, "nova")
    family.set_levels(family.by_name("nova")["id"], {"cloud": 1})
    assert not A.pictures_local(cfg, "nova") and not A.pictures_local(cfg, "boss")
    family.set_levels(family.by_name("mira")["id"], {"cloud": 1})
    assert A.pictures_local(cfg, "mira")                                     # a pre-teen: local even with cloud
    assert A.picture_prompt(cfg, "pico", "a red fox.").endswith(A.KIDS_STYLE)
    assert A.picture_prompt(cfg, "mira", "a red fox") == "a red fox"
    assert A.builtin_kind("create_picture") == "read"


def test_the_cloud_painter_is_never_asked_for_a_minor(cfg, family, monkeypatch):
    from aurora import mdl_image, mdl_media
    monkeypatch.setattr(mdl_media, "provider", lambda c, task: ("xai", "m"))
    monkeypatch.setattr(mdl_media, "picture", lambda *a, **k: pytest.fail("the cloud was asked"))
    with sys_context.acting_as("pico"):
        assert mdl_image._cloud(cfg, "image", "a fox", None, mdl_image.sys_log.get_logger("image")) is None


def test_a_kid_s_and_a_pre_teen_s_songs_are_instrumental(cfg, family):
    assert A.song_instrumental(cfg, "pico") and A.song_instrumental(cfg, "mira")
    assert not A.song_instrumental(cfg, "nova") and not A.song_instrumental(cfg, "boss")
