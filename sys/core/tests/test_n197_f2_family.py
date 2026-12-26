# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F2: a kid logs in with a PIN on a family device only; adults and teens never by PIN; the family device's cookie
is no session; wrong PINs locked per profile (invented people only)."""
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aurora import sys_family
from aurora.sys_users import Users

HERE = Path(__file__).resolve().parent
WINDOWS = {k: os.environ[k] for k in ("SYSTEMROOT",) if k in os.environ}


@pytest.fixture(scope="module")
def o(tmp_path_factory):
    from conftest import write_env
    root = tmp_path_factory.mktemp("n197f2")
    env = write_env(root, AURORA_USER_MODE="multi", AURORA_AUTH_MAX_FAILS="5")
    r = subprocess.run([sys.executable, str(HERE / "api_family.py"), str(root)], capture_output=True, text=True,
                       timeout=300, env={**WINDOWS, "PATH": "/usr/bin:/bin", "AURORA_ENV_FILE": str(env)})
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_only_the_admin_sets_a_pin_and_only_for_a_kid_or_preteen(o):
    assert o["pin_by_kid"] == 403 and o["pin_set"] == {"user": "pico", "has_pin": True, "sessions_ended": 0}
    assert o["pin_teen"] == 422 and o["pin_admin"] == 422 and o["pin_bad"] == 422
    assert o["family_by_kid"] == 403


def test_a_browser_that_is_no_family_device_sees_nothing(o):
    assert o["profiles_stranger"] == 401 and o["login_stranger"] == 401 and o["forged_cookie"] == 401
    assert o["family_cookie_alone_is_no_session"] == 401


def test_the_picker_lists_the_kid_only_and_the_pin_gives_their_session(o):
    assert o["family_add"] == 200 and o["profiles"] == ["lulu", "pico"] and o["login_list"] == 422
    assert o["teen_by_pin"] == 401 and o["admin_by_pin"] == 401
    assert o["kid_login"] == [200, "pico"] and o["kid_me"] == "pico" and o["kid_users_page"] == 403
    assert o["kid_device_kind"] == ["family"]


def test_wrong_pins_lock_the_profile_and_a_revoked_device_is_out(o):
    assert o["wrong"] == [401] * sys_family.PIN_FAILS and o["after_lock"] == 429
    assert o["revoke"] == 200 and o["profiles_after_revoke"] == 401 and o["pin_removed"] is False


def test_audit_26_dec_fixes(o):
    assert o["floor_admin"] == 422 and o["floor_teen"] == "kids" and o["body_list"] == 422     # C1120, C1122
    assert o["other_kid_after_lock"] == 200                                                     # C1124
    assert o["reset_caps"] == 2 and o["lulu_after_reset"] == 401          # C1121: her phone and her PIN session
    assert o["lulu_in"] == 200 and o["pin_off"] == 1 and o["lulu_after_pin_off"] == 401        # C1119
    assert o["pico_before_revoke"] == 200 and o["pico_after_revoke"] == 401                     # C1118
    assert o["names_kept_n0"] and o["names_full_login"] == 429                                 # C1129


def test_c1123_a_full_table_never_forgets_a_counting_profile():
    sys_family._pin_fails.clear()
    for i in range(2000):
        sys_family._pin_fails[f"n{i}"] = [1000.0]
    assert sys_family.pin_failed("new", 900, now=1001) == sys_family.PIN_FAILS
    assert "n0" in sys_family._pin_fails and sys_family.pin_locked("new", sys_family.PIN_FAILS, 900, now=1001)
    assert not sys_family.pin_locked("new", sys_family.PIN_FAILS, 900, now=5000)              # all stale: room again
    sys_family._pin_fails.clear()


def test_c1126_a_family_token_ends_unused_and_with_single_user(tmp_path, monkeypatch):
    class Cfg:
        base = None
        def path(self, k): return tmp_path
        def __getitem__(self, k): return {"AURORA_DEVICE_DAYS": 30}[k]
    f = sys_family.FamilyDevices(Cfg())
    token, rec = f.add("tablet", "parent")
    assert f.check(token)
    items = json.loads((tmp_path / "family_devices.json").read_text())
    items[0]["last_seen"] = items[0]["created"] = "2000-01-01T00:00:00"
    (tmp_path / "family_devices.json").write_text(json.dumps(items))
    assert f.check(token) is None
    assert f.clear() == 1 and f.list() == []


def test_c1128_a_second_migration_at_once_is_no_error(tmp_path):
    import sqlite3
    from aurora import sys_users
    con = sqlite3.connect(tmp_path / "u.db")
    con.executescript("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL); INSERT INTO meta VALUES ('schema','2');"
                      "CREATE TABLE users (id TEXT, name TEXT, role TEXT, password TEXT, totp TEXT, totp_on INT,"
                      " totp_last INT, created TEXT, birth TEXT, band_floor TEXT, pin TEXT NOT NULL DEFAULT '');")
    real = con.execute
    class Con:                                         # the other process added «pin» after our table_info
        def execute(self, sql, *a):
            if sql.startswith("PRAGMA table_info"):
                return [r for r in real(sql, *a) if r[1] != "pin"]
            return real(sql, *a)
    sys_users._migrate(Con())  # noqa
    assert real("SELECT value FROM meta WHERE key='schema'").fetchone() == (str(sys_users.SCHEMA),)


def test_the_store_side(tmp_path):
    u = Users(cfg=object(), path=tmp_path / "users.db")
    u.add("parent", "admin", "a long password")
    k = u.add("small", "user")
    with pytest.raises(ValueError):
        u.set_pin(k["id"], "1234")                                   # no birth date yet: not a minor
    today = dt.date.today()
    u.set_age(k["id"], today.replace(year=today.year - 6, day=1).isoformat())
    for bad in ("123", "1234567", "12 4", "١٢٣٤"):                   # Arabic-Indic digits are not ASCII digits
        with pytest.raises(ValueError):
            u.set_pin(k["id"], bad)
    u.set_pin(k["id"], "908172")
    assert u.check_pin("small", "908172")["name"] == "small" and u.check_pin("small", "908171") is None
    assert u.check_pin("nobody", "908172") is None and u.by_name("small")["has_pin"]
    u.set_age(k["id"], today.replace(year=today.year - 15, day=1).isoformat())
    assert u.check_pin("small", "908172") is None                    # a teen now: the PIN no longer logs in


def test_the_pin_lock_counts_per_profile_and_ends_with_its_window():
    sys_family._pin_fails.clear()
    for i in range(sys_family.PIN_FAILS):
        sys_family.pin_failed("a", 900, now=1000 + i)
    assert sys_family.pin_locked("a", sys_family.PIN_FAILS, 900, now=1010)
    assert not sys_family.pin_locked("b", sys_family.PIN_FAILS, 900, now=1010)
    assert not sys_family.pin_locked("a", sys_family.PIN_FAILS, 900, now=1000 + 900 + sys_family.PIN_FAILS)
    sys_family.pin_ok("a")
    assert not sys_family.pin_locked("a", sys_family.PIN_FAILS, 900, now=1010)


def test_family_devices_never_live_with_the_sessions(tmp_path):
    cfg = type("Cfg", (), {"path": lambda self, k: tmp_path, "__getitem__": lambda self, k: 400})()
    f = sys_family.FamilyDevices(cfg)
    token, rec = f.add("tablet", "parent")
    assert f.check(token)["id"] == rec["id"] and f.check("wrong") is None and "token_sha256" not in rec
    assert (tmp_path / "family_devices.json").exists() and not (tmp_path / "devices.json").exists()
    assert oct((tmp_path / "family_devices.json").stat().st_mode & 0o777) == "0o600" or os.name != "posix"
    assert f.revoke(rec["id"]) and f.check(token) is None


def test_n197_f3a_levels_and_the_parent_s_approvals(o):
    assert o["levels_over"] == 422 and o["levels_by_kid"] == 403 and o["levels_admin"] == 422
    assert o["levels_ok"]["own_items"] == 1 and o["levels_ok"]["messages"] == 0
    assert o["family_list"] == [["pico", True]] and o["kid_lists_family"] == 403
    assert o["kid_self_approve"] == 403                                   # a kid never approves their own
    assert o["parent_decides"] == {"id": o["parent_decides"]["id"], "status": "rejected", "user": "pico"}
    assert o["parent_on_adult"] == 404


def test_n197_f5c_parental_control(o):
    assert o["f5c_ov"] == [True, False, ["agent_runs", "days", "questions"], 7, True]
    assert o["f5c_kid_closes"] == 409 and o["f5c_kid_opens"] == 409 and o["f5c_kid_sees"] is True
    assert o["f5c_kid_rests"] == 403 and o["f5c_enter"] == 200
    assert o["f5c_inside"] == ["pico", True, 200] and o["f5c_leave"] is True
    assert o["f5c_by_kid"] == 403 and o["f5c_admin"] == 422 and o["f5c_bad"] == 422
    assert o["f5c_off"] is False and o["f5c_enter_off"] == 403 and o["f5c_kid_opens_off"] == 200
    assert o["f5c_on"] is True


def test_n197_f5a_the_parent_s_page(o):
    assert o["ov_people"] == ["lulu", "nova", "pico"] and o["ov_kid"] == 403 and o["risks_kid"] == 403
    assert o["ov_pico"]["minor"] and o["ov_pico"]["risks"] == 2
    assert o["risks"] == [[True, None], [False, "a made-up worry at school"]]       # newest first; decision 9
