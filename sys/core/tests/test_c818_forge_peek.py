# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C818 (audit 1 Dec): the forge's peek — whose paths a model picks, the cloud's too — reads the data places only,
and never a credential: sys/status/keys, the accounts' tokens, the certificate's private key."""
from aurora import agt_forge as F

SECRET = "invented-secret-line-0123456789"


def _plant(cfg):
    st = cfg.path("AURORA_STATUS_DIR")
    for rel in ("keys/firewall_key", "cloud_accounts/acct.json", "camera_keys.json"):
        (st / rel).parent.mkdir(parents=True, exist_ok=True)
        (st / rel).write_text(f"head\n{SECRET}\n")
    key = cfg.path("AURORA_TLS_KEY")
    key.parent.mkdir(parents=True, exist_ok=True)
    key.write_text("-----BEGIN " + f"PRIVATE KEY-----\n{SECRET}\n")     # split: publish's secret scan reads sources
    logs = cfg.path("AURORA_LOG_DIR") / "api"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "api.log").write_text("2026-12-03T10:00:00.000+01:00 INFO aurora.api an invented line\n" * 3)
    return st


def test_a_folder_of_aurora_s_state_shows_no_credential(cfg):
    _plant(cfg)
    out = F.peek(cfg, ["sys/status"])
    assert SECRET not in out


def test_a_credential_asked_by_name_is_not_allowed(cfg):
    st = _plant(cfg)
    rel = str(st.relative_to(cfg.root.resolve()) if st.is_absolute() else st)
    asked = [f"{rel}/keys/firewall_key", f"{rel}/cloud_accounts/acct.json", f"{rel}/camera_keys.json",
             str(cfg.path("AURORA_TLS_KEY").resolve().relative_to(cfg.root.resolve()))]
    out = F.peek(cfg, asked[:3]) + F.peek(cfg, asked[3:])
    assert SECRET not in out and out.count("(not allowed)") == 4


def test_the_certificate_s_key_is_no_data_place(cfg):
    assert "privkey" not in F.data_places(cfg) and "AURORA_TLS_KEY" not in F.data_places(cfg)


def test_outside_every_data_place_is_not_allowed(cfg):
    (cfg.root / "loose.txt").write_text("loose")
    assert "(not allowed)" in F.peek(cfg, ["loose.txt"]) and "loose\n" not in F.peek(cfg, ["loose.txt"])


def test_a_log_is_read_as_before(cfg):
    _plant(cfg)
    out = F.peek(cfg, ["sys/logs"])
    assert "api/api.log" in out and "an invented line" in out
