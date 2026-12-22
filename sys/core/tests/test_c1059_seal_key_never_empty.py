# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1059: the clean install on the test machine (22 Dec) sealed the plugins from a process without Aurora's key; the
first user's key file was opened, the wrap refused («sealed for her services»), and an empty plugins.key stayed —
every later use said «not a 32-byte key», with the key or without, and that user's plugins never ran again."""
import pytest

from aurora import sys_keyring, sys_seal


def _locked(*a, **k):
    raise sys_keyring.Locked("Aurora's key is sealed for her services: this process is not one of them")


def test_a_refused_wrap_leaves_no_key_file(cfg, monkeypatch):
    monkeypatch.setattr(sys_keyring, "wrap", _locked)
    with pytest.raises(sys_keyring.Locked):
        sys_seal._key(cfg, cfg.user, "plugins")
    f = sys_seal.key_file(cfg, cfg.user, "plugins")
    assert not f.exists()
    assert not list(f.parent.glob("plugins.key*"))       # nor its half-written companion


def test_an_empty_key_left_by_an_old_failure_is_made_again(cfg):
    f = sys_seal.key_file(cfg, cfg.user, "plugins")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(b"")
    k = sys_seal._key(cfg, cfg.user, "plugins")
    assert len(k) == 32 and f.stat().st_size > 0
    assert sys_seal._key(cfg, cfg.user, "plugins") == k   # and kept from then on
    blob = sys_seal.seal(cfg, b"an invented note", "n.txt", cfg.user, "plugins")
    assert sys_seal.unseal(cfg, blob, "n.txt", cfg.user, "plugins") == b"an invented note"
