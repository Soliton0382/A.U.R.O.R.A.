# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1109 (audit 26 Dec): a feature closed to a user still had doors — the anonymous chat through «ask» with
anonymous:true and /chat/anon, the health values, the dreams inside /reflections."""
import importlib

import pytest


def test_c1109_the_paths_belong_to_their_features():
    from aurora import sys_users_groups as G
    assert G.of_path("/v1/aurora/health/values") == "care"
    assert G.of_path("/v1/aurora/health/values/abc") == "care"
    assert G.of_path("/v1/aurora/health") is None               # the system's health stays everyone's
    assert G.of_path("/v1/aurora/chat/anon") == "anonchat"


def test_c1109_ask_anonymous_is_refused_when_closed(cfg, monkeypatch):
    import asyncio
    from fastapi import HTTPException
    from aurora import sys_config, sys_users_groups
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    for name in ("oai", "runs"):
        importlib.import_module(f"aurora.api.{name}")
    R = importlib.import_module("aurora.api.runs")
    monkeypatch.setattr(sys_users_groups, "may_use_now", lambda c, f: f != "anonchat")

    class Req:
        async def json(self):
            return {"question": "ciao", "anonymous": True}
    with pytest.raises(HTTPException) as e:
        asyncio.run(R.ask(Req()))
    assert e.value.status_code == 403
