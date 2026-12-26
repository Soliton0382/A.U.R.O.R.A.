# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1095 (audit 26 Dec): the «what is masked» page gave every user the installation's automatic list — the owner's
name, domain, place, the other people's names. A user gets the count only."""
import importlib


def test_c1095_a_user_sees_how_many_automatic_words_not_which(cfg, monkeypatch):
    from aurora import sec_mask, sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    for name in ("oai", "runs"):
        importlib.import_module(f"aurora.api.{name}")
    A = importlib.import_module("aurora.api.accounts")
    real = sec_mask.Pseudonymizer.__init__

    def init(self, c):
        real(self, c)
        self.private = ["Ottavio Brambilla", "casa-brambilla.example"]
    monkeypatch.setattr(sec_mask.Pseudonymizer, "__init__", init)
    monkeypatch.setattr(A, "_admin", lambda: "boss")
    monkeypatch.setattr(A, "me", lambda: "guest")
    out = A.mask_words()
    assert out["automatic"] == [] and out["automatic_n"] == 2
    monkeypatch.setattr(A, "me", lambda: "boss")
    assert "Ottavio Brambilla" in A.mask_words()["automatic"]
