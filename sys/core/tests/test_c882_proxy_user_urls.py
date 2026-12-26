# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C882 (N176 M8): a forged plugin's own URL setting, scoped to a user, reached loopback and the LAN through the proxy
for a user who is not the admin. Now net_pinned's rule (C816): the admin's addresses as before; another user's the
internet only, the house only when the admin set the same host and port, this machine never. Invented names; the
resolver is a fake one."""
import socket

import pytest

from aurora import plg_netproxy

ADDRS = {"ha.lan": "192.168.1.40", "me.local": "127.0.0.1", "feed.example.org": "93.184.216.34",
         "rebind.example.org": "10.0.0.7"}


@pytest.fixture
def resolver(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda h, p=None, **k: [(0, 0, 0, "", (ADDRS.get(h, "198.51.100.99"), p or 0))])


def test_the_admins_own_addresses_go_as_before(cfg, resolver):
    owner = {("ha.lan", 8123): "own", ("me.local", 8124): "own"}
    assert plg_netproxy.decide("ha.lan", 8123, owner, [], cfg) == ("192.168.1.40", "")
    assert plg_netproxy.decide("me.local", 8124, owner, [], cfg) == ("127.0.0.1", "")


def test_another_users_address_reaches_the_internet_only(cfg, resolver):
    owner = {("ha.lan", 8123): "public", ("me.local", 8124): "public", ("feed.example.org", 443): "public",
             ("rebind.example.org", 443): "public"}
    assert plg_netproxy.decide("feed.example.org", 443, owner, [], cfg) == ("93.184.216.34", "")
    assert "local network" in plg_netproxy.decide("ha.lan", 8123, owner, [], cfg)[1]
    assert "this machine" in plg_netproxy.decide("me.local", 8124, owner, [], cfg)[1]
    assert "local network" in plg_netproxy.decide("rebind.example.org", 443, owner, [], cfg)[1]


def test_the_admins_same_address_reaches_the_house_but_never_this_machine(cfg, resolver):
    owner = {("ha.lan", 8123): "house", ("me.local", 8124): "house"}
    assert plg_netproxy.decide("ha.lan", 8123, owner, [], cfg) == ("192.168.1.40", "")
    assert "this machine" in plg_netproxy.decide("me.local", 8124, owner, [], cfg)[1]


def test_the_rules_follow_the_user(cfg, monkeypatch):
    from aurora import plg_host, sys_user_config
    m = {"name": "probe", "forged": {"request": "r"}}
    monkeypatch.setitem(cfg.raw, "AURORA_PROBE_URL", "http://ha.lan:8123")
    monkeypatch.setitem(cfg.raw, "AURORA_PROBE_FEED", "http://me.local:8124")
    monkeypatch.setattr(plg_host, "_plugin_user", lambda c: "")
    assert plg_netproxy.owner_rules("probe", cfg, m) == {("ha.lan", 8123): "own", ("me.local", 8124): "own"}

    class Admin:                                     # the admin set the same Home Assistant, not the other address
        raw = {"AURORA_PROBE_URL": "http://ha.lan:8123"}
    monkeypatch.setattr(plg_host, "_plugin_user", lambda c: "bruno")
    monkeypatch.setattr(sys_user_config, "for_user", lambda base, name: Admin())
    monkeypatch.setattr("aurora.sys_users.Users.admin_name", lambda self: "anna")
    assert plg_netproxy.owner_rules("probe", cfg, m) == {("ha.lan", 8123): "house", ("me.local", 8124): "public"}


def test_c1088_an_unreadable_users_store_never_makes_a_user_the_admin(cfg, monkeypatch):
    """C1088 (audit 26 Dec): the users' store failing, a named user became «no user» — the admin's Evidentia archive."""
    from types import SimpleNamespace
    from aurora import plg_host, sys_users

    class Broken:
        def __init__(self, *a, **k):
            raise OSError("no database")
    monkeypatch.setattr(sys_users, "Users", Broken)
    assert plg_host._plugin_user(SimpleNamespace(user="bruno", base=cfg)) == "bruno"
