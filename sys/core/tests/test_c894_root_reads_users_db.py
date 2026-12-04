# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C894 (N176 L12): root's NAS mount takes the admin's name the API handed over with the request; when there is none it
reads the users' store in SQLite's defensive mode, with the schema untrusted, and only from a real table — a view
named «users» planted by the services' account is not read. Temporary databases only."""
import importlib.util
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _M():
    spec = importlib.util.spec_from_file_location("sys_nas_mount", ROOT / "script" / "sys_nas_mount.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _db(cfg, view: bool = False) -> None:
    f = cfg.path("AURORA_STATUS_DIR") / "users.db"
    f.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(f)
    if view:
        con.execute("CREATE TABLE people (name TEXT, role TEXT, created REAL)")
        con.execute("INSERT INTO people VALUES ('planted', 'admin', 1)")
        con.execute("CREATE VIEW users AS SELECT name, role, created FROM people")
    else:
        con.execute("CREATE TABLE users (name TEXT, role TEXT, created REAL)")
        con.execute("INSERT INTO users VALUES ('boss', 'admin', 1)")
    con.commit()
    con.close()


def test_the_handed_name_is_preferred(cfg):
    _db(cfg)
    assert _M().admin_name(cfg, {"admin": "anna"}) == "anna"


def test_a_view_named_users_is_not_read(cfg):
    _db(cfg, view=True)
    assert _M().admin_name(cfg) == ""


def test_a_plain_table_is_read(cfg):
    _db(cfg)
    assert _M().admin_name(cfg) == "boss"
