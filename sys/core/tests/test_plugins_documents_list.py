# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The Documents plugin's list: each document with its date and a «last N hours» filter (30 Nov: a routine asked for
the documents of the last 24 hours and the forge offered a second plugin for it). Invented files in a temp folder."""
import importlib.util
import os
import sys
import time
from pathlib import Path

PLUGIN = Path(__file__).resolve().parents[2] / "plugins" / "documents"


def test_list_documents_dates_each_file_and_keeps_the_last_hours(cfg, monkeypatch, tmp_path):
    from aurora import sys_config
    docs = tmp_path / "docs"
    (docs / "report").mkdir(parents=True)
    old, new = docs / "vecchio.pdf", docs / "report" / "nuovo.odt"
    old.write_bytes(b"%PDF-1.4\n")
    new.write_bytes(b"PK")
    two_days = time.time() - 48 * 3600
    os.utime(old, (two_days, two_days))
    cfg.values["AURORA_DOCUMENTS_DIR"] = str(docs)
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    monkeypatch.syspath_prepend(str(PLUGIN))
    spec = importlib.util.spec_from_file_location("plugin_documents_list", PLUGIN / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    all_ = mod.list_documents()
    assert "2 documents in all" in all_ and time.strftime("%Y-%m-%d", time.localtime(two_days)) in all_
    last = mod.list_documents(hours=24)
    assert "1 documents in all written in the last 24 hours" in last and "nuovo.odt" in last and "vecchio" not in last
    assert mod.list_documents(hours=1, contains="vecchio").startswith("no documents with «vecchio» written in the last 1")
    sys.modules.pop("my_pdfs", None)
