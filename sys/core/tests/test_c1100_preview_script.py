# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1100 (audit 26 Dec): a project's preview file is Aurora's origin to the browser: loaded as a script by Aurora's
own page it passed «script-src 'self'». Refused when same-origin asks for a script, a worker or a style."""
import importlib

import pytest


class _Req:
    def __init__(self, **h):
        self.headers = {k.replace("_", "-"): v for k, v in h.items()}


def test_c1100_a_same_origin_script_load_is_refused(cfg, monkeypatch):
    from fastapi import HTTPException
    from aurora import prj_browse, sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    for name in ("oai", "runs"):
        importlib.import_module(f"aurora.api.{name}")
    P = importlib.import_module("aurora.api.projects")
    monkeypatch.setattr(prj_browse, "preview_file", lambda c, t, p: (b"alert(1)", "text/javascript"))
    with pytest.raises(HTTPException) as e:
        P.preview(_Req(sec_fetch_site="same-origin", sec_fetch_dest="script"), "tok", "a.js")
    assert e.value.status_code == 403
    ok = P.preview(_Req(sec_fetch_site="cross-site", sec_fetch_dest="script"), "tok", "a.js")   # the sandboxed page
    assert ok.body == b"alert(1)"
    assert P.preview(_Req(), "tok", "a.js").body == b"alert(1)"
