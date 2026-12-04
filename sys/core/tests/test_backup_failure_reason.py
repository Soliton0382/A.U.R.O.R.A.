# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The backup's last failed attempt, with its reason, on the card and in the health (owner, 4 Dec: «non si capisce che
quello che ha dato problemi è quello di aurora … sarebbe carino avere il motivo»)."""
import json
import time

import pytest

from aurora import sys_backup, sys_backup_util, sys_health


def _no_unit(monkeypatch, why=None):
    monkeypatch.setattr(sys_backup_util, "unit_failure", lambda unit="aurora-backup.service", after=None: why)


def _last(cfg, at):
    d = cfg.path("AURORA_STATUS_DIR") / "backup"
    d.mkdir(parents=True, exist_ok=True)
    (d / "last.json").write_text(json.dumps({"ok": True, "at": at, "files": 3, "bytes": 10}))


def test_the_codes_reason_is_kept_and_said(cfg, monkeypatch):
    _no_unit(monkeypatch, "esito exit-code, codice 1")
    _last(cfg, time.time() - 3600)
    sys_backup.record_failure(cfg, "PermissionError: [Errno 13] Permission denied: '/x/key.sec'")
    f = sys_backup_util.last_failure(cfg, after=time.time() - 3600)
    assert "Permission denied" in f["why"] and f["at"]          # the reason, not «exit code 1»


def test_a_later_good_copy_clears_the_failure(cfg, monkeypatch):
    _no_unit(monkeypatch)
    sys_backup.record_failure(cfg, "boom")
    _last(cfg, time.time() + 5)
    assert sys_backup_util.last_failure(cfg, after=time.time() + 5) is None


def test_the_units_note_does_not_replace_the_codes_reason(cfg, monkeypatch):
    _no_unit(monkeypatch)
    _last(cfg, time.time() - 3600)
    sys_backup.record_failure(cfg, "the real reason")
    sys_backup.record_failure(cfg, "esito exit-code, codice 1", keep_newer=True)
    assert sys_backup_util.recorded_failure(cfg)["why"] == "the real reason"
    sys_backup.record_failure(cfg, "newer real reason")              # a later run of the code: replaces it
    assert sys_backup_util.recorded_failure(cfg)["why"] == "newer real reason"


def test_a_failure_before_the_code_ran_comes_from_the_unit(cfg, monkeypatch):
    _no_unit(monkeypatch, "la cartella del backup (NAS) non era raggiungibile")
    _last(cfg, time.time() - 3600)
    assert "NAS" in sys_backup_util.last_failure(cfg, after=time.time() - 3600)["why"]


def test_the_record_never_breaks_the_report(cfg, monkeypatch):
    (cfg.root / "a-file").write_text("not a folder")
    monkeypatch.setattr(sys_backup_util, "_fail_file", lambda c: cfg.root / "a-file" / "backup" / "failed.json")
    sys_backup.record_failure(cfg, "x")                              # an unwritable place: silent, the toast goes on


def test_the_health_names_aurora_and_gives_the_reason(cfg, monkeypatch):
    _no_unit(monkeypatch)
    monkeypatch.setattr(sys_backup, "status", lambda c=None: {
        "configured": True, "problem": "", "snapshots": ["a"], "dest": "/d",
        "last": {"at": time.time() - 31 * 3600, "files": 1, "bytes": 1},
        "failure": {"at": time.time() - 3600, "why": "PermissionError: key.sec"}})
    items = sys_health.check(cfg)["items"]
    line = next(i for i in items if i["name"] == "backup aurora")
    assert line["level"] == "warn" and "key.sec" in line["text"]
    assert not any(i["name"] == "backup" for i in items)             # never a bare «backup» beside Evidentia's


# ---- C853: Evidentia's own «Esegui ora» --------------------------------------------------------------------------

def _evd_api(cfg, monkeypatch, states, start_rc=0):
    import importlib
    import subprocess
    import sys

    from aurora import sys_addons, sys_config
    monkeypatch.setattr(sys_config, "_cached", cfg)                   # the API's modules read the test's config
    for m in [m for m in sys.modules if m.startswith("aurora.api")]:
        monkeypatch.delitem(sys.modules, m)
    for name in ("oai", "runs"):
        importlib.import_module(f"aurora.api.{name}")
    api = importlib.import_module("aurora.api.backup")
    monkeypatch.setattr(sys_addons, "installed", lambda *a, **k: ["evidentia"])
    started = []

    def run(cmd, *a, **k):
        if cmd[:2] == ["systemctl", "show"]:
            return subprocess.CompletedProcess(cmd, 0, stdout=states.get(cmd[-1], "inactive") + "\n", stderr="")
        started.append(cmd[-1])
        return subprocess.CompletedProcess(cmd, start_rc, stdout="", stderr="denied")
    monkeypatch.setattr(api.subprocess, "run", run)
    return api, started


def test_evidentia_starts_alone_and_only_its_unit(cfg, monkeypatch):
    api, started = _evd_api(cfg, monkeypatch, {})
    assert api.backup_evidentia_now() == {"started": True}
    assert started == ["evidentia-backup.service"]                   # never Aurora's


@pytest.mark.parametrize("busy", ["aurora-backup.service", "evidentia-backup.service"])
def test_evidentia_waits_while_a_backup_runs(cfg, monkeypatch, busy):
    from fastapi import HTTPException
    api, started = _evd_api(cfg, monkeypatch, {busy: "activating"})
    with pytest.raises(HTTPException) as e:
        api.backup_evidentia_now()
    assert e.value.status_code == 409 and started == []


def test_evidentia_without_the_rule_says_the_signature(cfg, monkeypatch):
    from fastapi import HTTPException
    api, _ = _evd_api(cfg, monkeypatch, {}, start_rc=1)
    with pytest.raises(HTTPException) as e:
        api.backup_evidentia_now()
    assert "sign" in e.value.detail


def test_the_polkit_rule_lets_the_service_start_evidentias_backup():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "script" / "sys_install_services.py").read_text()
    assert '"evidentia-backup.service"})' in src                    # the rule only: install.sh never copies it
