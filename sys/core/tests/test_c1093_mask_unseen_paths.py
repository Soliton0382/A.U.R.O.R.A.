# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1093 (audit 26 Dec): the paths that mask by themselves (a project's CLI turn and its tools' answers, the cloud
voice and pictures, the web's queries) sent a text the local model could not look at; MaskedLLM refuses it (C746)."""
import pytest


def _blind(monkeypatch, until=10**9):
    from aurora import mdl_router, sec_mask_spot
    calls = {"n": 0}

    def spot(cfg, text):
        calls["n"] += 1
        return [], calls["n"] > until
    monkeypatch.setattr(sec_mask_spot, "spot", spot)
    monkeypatch.setattr(mdl_router, "MASK_WAIT_S", 0.0)
    monkeypatch.setattr(mdl_router, "MASK_STEP_S", 0.0)
    return calls


def test_c1093_an_unseen_text_never_leaves_by_the_web_or_the_media(cfg, monkeypatch):
    from aurora import kno_web, mdl_media, mdl_router
    _blind(monkeypatch)
    with pytest.raises(mdl_router.MaskUnseen):
        kno_web.clean(cfg, "ricetta della torta di mele")
    with pytest.raises(mdl_router.MaskUnseen):
        mdl_media._masked(cfg, "una voce", "tts", "x", "m", 0)


def test_c1093_a_run_s_mask_keeps_its_placeholders_and_is_asked_again(cfg, monkeypatch):
    from aurora import mdl_router, sec_mask
    calls = _blind(monkeypatch, until=1)
    monkeypatch.setattr(mdl_router, "MASK_WAIT_S", 5.0)
    p = sec_mask.Pseudonymizer(cfg)
    p.unseen = True                                     # an earlier text of the run, unseen then
    out = sec_mask.checked_on(p, lambda q: q.mask("mail a anna.verdi@example.org"))
    assert "anna.verdi@example.org" not in out and calls["n"] == 2 and p.unseen is False


def test_c1094_a_credential_never_comes_back_from_the_cloud(cfg):
    """C1094 (audit 26 Dec): a placeholder of a secret written by the model in a tool's argument came back real."""
    from aurora import sec_mask
    p = sec_mask.Pseudonymizer(cfg)
    p.to_val.update({"[SECRET_1]": "sk-real-key", "[EMAIL_1]": "anna@example.org", "[CRED_1]": "u:pw"})
    p.to_ph.update({v: k for k, v in p.to_val.items()})
    out = p.unmask("fetch https://x.example/?k=[SECRET_1]&c=CRED_1 then mail [EMAIL_1]")
    assert "sk-real-key" not in out and "u:pw" not in out and "anna@example.org" in out
