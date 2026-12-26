# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
# C1062: the morning note ran while aurora-models was down (an install restarting it) and left an ERROR with a
# traceback in a clean log. mdl_remote.ready says whether the encoder answers; the morning job waits when it does not.
from __future__ import annotations

from pathlib import Path

import httpx


class _R:
    def __init__(self, body):
        self.body = body

    def json(self):
        if isinstance(self.body, Exception):
            raise self.body
        return self.body


def test_c1062_ready_only_when_the_encoder_says_ok(cfg, monkeypatch):
    from aurora import mdl_remote
    answers = {"ok": _R({"status": "ok"}), "loading": _R({"status": "loading"}), "junk": _R(ValueError("not json"))}
    for name, r in answers.items():
        monkeypatch.setattr(mdl_remote.httpx, "get", lambda *a, _r=r, **k: _r)
        assert mdl_remote.ready(cfg) is (name == "ok"), name

    def refused(*a, **k):
        raise httpx.ConnectError("Connection refused")
    monkeypatch.setattr(mdl_remote.httpx, "get", refused)
    assert mdl_remote.ready(cfg) is False


def test_c1062_the_morning_job_asks_before_writing():
    src = (Path(__file__).resolve().parents[1] / "aurora" / "api" / "rem.py").read_text(encoding="utf-8")
    i = src.index('elif task == "morning"')
    block = src[i:i + 600]
    assert block.index("mdl_remote.ready(cfg)") < block.index("kno_morning.write(")
