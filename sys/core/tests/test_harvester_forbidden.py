# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C825: a search API that answered 403 to every call was asked every 3 s for each domain. Three refusals in a row
pause the host; an answer in between starts the count again; other hosts go on. Invented hosts, a mock transport."""
import importlib
import sys
from pathlib import Path

import httpx
import pytest


@pytest.fixture
def svc(cfg, monkeypatch):
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda: cfg)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "script"))
    monkeypatch.delitem(sys.modules, "svc_harvester", raising=False)
    mod = importlib.import_module("svc_harvester")
    monkeypatch.delitem(sys.modules, "svc_harvester")
    return mod


def _harvester(svc, answers, hits):
    def reply(request):
        hits.append(request.url.host)
        return httpx.Response(answers[request.url.host].pop(0))
    h = svc.Harvester.__new__(svc.Harvester)
    h.web, h._tls, h._last, h._cool = httpx.Client(transport=httpx.MockTransport(reply)), {}, {}, {}
    return h


def test_three_refusals_in_a_row_pause_the_host_and_only_it(svc, monkeypatch):
    monkeypatch.setitem(svc.cfg.values, "AURORA_ARXIV_DELAY_S", 0)
    monkeypatch.setitem(svc.cfg.values, "AURORA_HARVEST_DELAY_S", 0)
    hits = []
    h = _harvester(svc, {"api.example.org": [403, 403, 403], "other.example.org": [200]}, hits)
    for _ in range(3):
        with pytest.raises(httpx.HTTPStatusError):
            h._get("https://api.example.org/q")
    with pytest.raises(httpx.HTTPError, match="403.*paused"):
        h._get("https://api.example.org/q")                    # paused: no request at all
    assert hits.count("api.example.org") == 3
    assert h._cool["api.example.org"] - svc.time.time() > 5 * 3600
    assert h._get("https://other.example.org/x").status_code == 200


def test_an_answer_in_between_starts_the_count_again(svc, monkeypatch):
    monkeypatch.setitem(svc.cfg.values, "AURORA_HARVEST_DELAY_S", 0)
    hits = []
    h = _harvester(svc, {"api.example.org": [403, 403, 200, 403, 403]}, hits)
    for code in (403, 403, 200, 403, 403):
        if code == 200:
            assert h._get("https://api.example.org/q").status_code == 200
        else:
            with pytest.raises(httpx.HTTPStatusError):
                h._get("https://api.example.org/q")
    assert "api.example.org" not in h._cool and len(hits) == 5


def test_a_paused_host_is_not_a_new_warning_at_every_round(svc, monkeypatch):
    said, hits = [], []
    monkeypatch.setattr(svc.log, "warning", lambda m, *a: said.append("warning"))
    monkeypatch.setattr(svc.log, "info", lambda m, *a: said.append("info"))
    monkeypatch.setattr(svc.kno_sources, "specs", lambda cfg, d: [(0, {"source": "x"})])
    monkeypatch.setattr(svc.kno_sources, "load_state", lambda *a: {})
    monkeypatch.setattr(svc.kno_sources, "save_state", lambda *a: None)
    monkeypatch.setitem(svc.kno_sources.SOURCES, "x", lambda get, *a: get("https://api.example.org/q"))
    h = _harvester(svc, {"api.example.org": []}, hits)
    h._cool["api.example.org"] = svc.time.time() + 600
    h.seen = set()
    h.domain("medicine", "round")
    assert hits == [] and said == ["info"]
