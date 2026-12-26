# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
# C1073: GET /v1/aurora/evidentia-nas answered 500 (NameError: Path not imported in api_evidentia),
# so the page's NAS panel never showed what root said last. It must answer {} when there is nothing yet.
from __future__ import annotations
import importlib

from aurora import sys_addons


def _api(cfg, monkeypatch):
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)   # api.core reads the config at import
    for name in ("oai", "runs"):                        # the app's own import order (svc_api)
        importlib.import_module(f"aurora.api.{name}")
    sys_addons.module("evidentia")
    return importlib.import_module("aurora_addon_evidentia.api_evidentia")


def test_c1073_the_nas_state_answers_without_a_state_file(cfg, monkeypatch):
    A = _api(cfg, monkeypatch)
    import aurora.api.core as core
    monkeypatch.setattr(core, "me", lambda: "nobody-invented")
    assert A.evidentia_nas_state() == {}               # no file for this user: empty, not a NameError


def test_c1078_the_case_export_reads_the_readers_own_archive(cfg, monkeypatch):
    """C1078 (audit 26 Dec): the PDF and summary export asked Evidentia with no user header, i.e. the owner's archive."""
    A = _api(cfg, monkeypatch)
    from aurora import sys_context
    import aurora.api.core as core
    import aurora_addon_evidentia.evd_chat as chat
    monkeypatch.setattr(core, "_admin", lambda: "admin-invented")
    seen = []

    class _Client:
        def __init__(self, *a, headers=None, **k):
            seen.append(dict(headers or {}))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, path):
            return type("R", (), {"text": "# case"})()
    monkeypatch.setattr(A.httpx, "Client", _Client)
    monkeypatch.setattr(chat, "_ask", lambda *a, **k: {"title": "Caso inventato"})
    tok = sys_context.CURRENT.set("bob-invented")
    try:
        assert A._case_markdown("0123456789ab") == ("Caso inventato", "# case")
    finally:
        sys_context.CURRENT.reset(tok)
    assert seen and seen[0].get("X-Evidentia-User") == "bob-invented"
