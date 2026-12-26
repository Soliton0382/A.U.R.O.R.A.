# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F1: the age bands from a birth date, the admin's younger floor, the store's schema 2 (invented people only)."""
import datetime as dt
import json
import sqlite3
from pathlib import Path

import pytest

from aurora import sys_age
from aurora.sys_users import SCHEMA, Users

TODAY = dt.date(2027, 3, 15)


@pytest.mark.parametrize("birth,band", [("2018-03-15", "kids"), ("2017-03-16", "kids"), ("2017-03-15", "preteen"),
                                        ("2013-03-16", "preteen"), ("2013-03-15", "teen"), ("2009-03-16", "teen"),
                                        ("2009-03-15", "adult"), ("1970-01-01", "adult"), ("", "adult")])
def test_the_band_moves_on_at_the_birthday(birth, band):
    assert sys_age.band(birth, "", TODAY) == band


def test_born_on_29_february():
    assert sys_age.age(dt.date(2016, 2, 29), dt.date(2027, 2, 28)) == 10
    assert sys_age.age(dt.date(2016, 2, 29), dt.date(2026, 2, 28)) == 9
    assert sys_age.age(dt.date(2016, 2, 29), dt.date(2026, 3, 1)) == 10
    assert sys_age.next_change("2008-02-29", "", dt.date(2026, 1, 1)) == "2026-03-01"


def test_a_floor_only_keeps_younger_and_ends_when_the_age_catches_up():
    assert sys_age.band("2012-01-01", "preteen", TODAY) == "preteen"          # a teen of 15 kept a pre-teen
    assert sys_age.band("2016-01-01", "teen", TODAY) == "preteen"             # an older floor never moves up early
    assert sys_age.band("2000-01-01", "kids", TODAY) == "kids"                # an adult kept a kid: the admin's word
    d = sys_age.describe({"birth": "2012-01-01", "band_floor": "preteen"}, TODAY)
    assert d["kept_younger"] and d["next_change"] == "" and d["minor"]
    d = sys_age.describe({"birth": "2015-06-01", "band_floor": ""}, TODAY)
    assert d["band"] == "preteen" and d["next_change"] == "2029-06-01" and not d["kept_younger"]


@pytest.mark.parametrize("birth,floor,admin", [("2030-01-01", "", False), ("1899-12-31", "", False),
                                               ("15/03/2015", "", False), ("20150315", "", False),
                                               ("2015-03-15", "teen", False), ("2015-03-15", "adult", False),
                                               ("", "kids", False), ("2015-03-15", "baby", False),
                                               ("2012-01-01", "", True)])
def test_what_the_admin_enters_is_checked(birth, floor, admin):
    with pytest.raises(ValueError):
        sys_age.check(birth, floor, admin=admin, today=TODAY)


def test_check_accepts_and_normalises():
    assert sys_age.check(" 2015-03-15 ", "kids", today=TODAY) == ("2015-03-15", "kids")
    assert sys_age.check("", "", admin=True, today=TODAY) == ("", "")
    assert sys_age.check("1980-05-05", "", admin=True, today=TODAY) == ("1980-05-05", "")


def test_policy_has_every_band_and_the_same_keys():
    assert set(sys_age.POLICY) == set(sys_age.BANDS)
    keys = set(sys_age.POLICY["adult"])
    assert all(set(p) == keys for p in sys_age.POLICY.values())
    for minor in ("kids", "preteen", "teen"):                                  # never, whatever the admin says
        assert sys_age.POLICY[minor]["forge_settings_plugins"] is False
    for young in ("kids", "preteen"):
        p = sys_age.POLICY[young]
        assert not any(p[k] for k in ("social_post", "messages_send", "purchases", "home_devices", "desktop_agent",
                                      "printers", "real_people_pictures"))
    assert sys_age.POLICY["kids"]["cloud"] == "never"


def test_the_store_keeps_birth_and_floor(tmp_path):
    u = Users(cfg=object(), path=tmp_path / "users.db")
    a = u.add("parent", "admin", "a long password")
    k = u.add("small", "user")
    assert k["birth"] == "" and k["band_floor"] == ""
    born = dt.date.today().replace(year=dt.date.today().year - 7, day=1).isoformat()
    rec = u.set_age(k["id"], born, "")
    assert rec["birth"] == born and sys_age.band(rec["birth"], rec["band_floor"]) == "kids"
    with pytest.raises(ValueError):
        u.set_age(a["id"], born)                                                # the admin is always an adult
    with pytest.raises(ValueError):
        u.set_age("nobody", "2000-01-01")


def test_schema_1_is_migrated_in_place(tmp_path):
    f = tmp_path / "users.db"
    con = sqlite3.connect(f)                                    # the store as schema 1 left it
    con.executescript("""
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE users (id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE,
            role TEXT NOT NULL CHECK (role IN ('admin', 'user')), password TEXT NOT NULL,
            totp TEXT NOT NULL DEFAULT '', totp_on INTEGER NOT NULL DEFAULT 0, totp_last INTEGER NOT NULL DEFAULT 0,
            created TEXT NOT NULL);
        INSERT INTO meta VALUES ('schema', '1');
        INSERT INTO users (id, name, role, password, created) VALUES ('a1', 'parent', 'admin', '', '2026-01-01T00:00:00');
    """)
    con.commit()
    con.close()
    u = Users(cfg=object(), path=f)
    assert [x["name"] for x in u.list()] == ["parent"] and u.list()[0]["birth"] == ""
    con = sqlite3.connect(f)
    assert con.execute("SELECT value FROM meta WHERE key='schema'").fetchone() == (str(SCHEMA),)
    assert {"birth", "band_floor"} <= {r[1] for r in con.execute("PRAGMA table_info(users)")}
    con.close()
    u.list()                                                    # a second open: nothing added twice


def test_the_install_kind_setting():
    schema = json.loads((Path(__file__).resolve().parents[1] / "config" / "settings_schema.json").read_text())
    s = next(x for x in schema["settings"] if x["key"] == "AURORA_INSTALL_KIND")
    assert s["choices"] == ["family", "school", "company"] and s["recommended"] == "family"
    assert s["category"] == "users" and s["it"] and s["en"]
