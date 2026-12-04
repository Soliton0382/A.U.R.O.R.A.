# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C893 (N176 L10): a firewall quarantine plan never isolates an address of AURORA_DEFENCE_PROTECTED (the owner's own
devices: his phone, the NAS) — the automatic blocks already spared them, the quarantine did not. Plans only: nothing
reaches a firewall."""
import pytest

from aurora import sec_fwwrite


def _cfg(cfg):
    cfg.values.update(AURORA_FIREWALL_API_KIND="sophos", AURORA_FIREWALL_API_URL="https://192.0.2.1:4444",
                      AURORA_QUARANTINE_GROUP="Aurora-Quarantine", AURORA_DEFENCE_PROTECTED="10.9.8.0/29, 10.9.9.9")
    return cfg


def test_a_protected_address_is_never_quarantined(cfg):
    for ip in ("10.9.8.3", "10.9.9.9"):
        with pytest.raises(sec_fwwrite.WriteError, match="AURORA_DEFENCE_PROTECTED"):
            sec_fwwrite.plan_quarantine(_cfg(cfg), ip, "test", conf={})


def test_an_ordinary_device_is_planned(cfg):
    p = sec_fwwrite.plan_quarantine(_cfg(cfg), "10.9.8.20", "test", conf={})
    assert p["kind"] == "quarantine" and any("10.9.8.20" in s["name"] for s in p["steps"])
