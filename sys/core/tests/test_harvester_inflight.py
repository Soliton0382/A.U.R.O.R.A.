# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C821: a request in flight beats for the harvester (Europe PMC kept one for ten minutes, the health page went yellow),
never past the longest it may last. A local server that answers slowly; nothing leaves the machine."""
import importlib
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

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


def test_busy_only_while_a_request_lasts_and_never_past_its_limit(svc, monkeypatch):
    f = svc._InFlight()
    assert not f.busy()
    n = f.enter(60)
    assert f.busy()
    f.leave(n)
    assert not f.busy()
    now = [1000.0]
    monkeypatch.setattr(svc.time, "time", lambda: now[0])
    f.enter(900)                                         # never left: stuck
    now[0] += 899
    assert f.busy()
    now[0] += 2
    assert not f.busy()                                  # past its longest: no more beats, the page goes yellow


def test_a_slow_answer_counts_as_in_flight(svc):
    class Slow(BaseHTTPRequestHandler):
        def do_GET(self):
            time.sleep(0.6)
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    seen = []
    c = svc.Client(timeout=5, max_s=30)
    t = threading.Thread(target=lambda: seen.append(c.get(f"http://127.0.0.1:{srv.server_port}/").text))
    t.start()
    time.sleep(0.3)
    assert svc.IN_FLIGHT.busy()                          # while the server is thinking
    t.join()
    assert seen == ["ok"] and not svc.IN_FLIGHT.busy()
    srv.shutdown()


def test_the_beat_thread_beats_only_when_busy(svc, monkeypatch):
    f = svc._InFlight()
    beats = []
    monkeypatch.setattr(svc.time, "sleep", lambda s: (beats.append("tick"), setattr(svc, "_stop", len(beats) >= 4)))
    n = f.enter(600)
    calls = []
    f.run(lambda: calls.append(1))
    assert len(calls) == 4
    f.leave(n)
    monkeypatch.setattr(svc, "_stop", False)
    beats.clear()
    calls.clear()
    f.run(lambda: calls.append(1))
    assert calls == []


def test_web_sources_wait_120_s_without_a_byte(svc):
    assert svc.WEB_TIMEOUT.read == 120 and svc.WEB_TIMEOUT.connect == 30
