# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180: the policy «user's printer» (prt_net) — exactly the private LAN address saved, never a public address, this
machine, link-local, or a name that now answers another address."""
import socket

import pytest

from aurora import net_pinned, prt_net


def _resolver(table: dict):
    def fake(host, port, type=0, **kw):
        if host not in table:
            raise socket.gaierror("no such name")
        return [(socket.AF_INET6 if ":" in a else socket.AF_INET, socket.SOCK_STREAM, 6, "", (a, port or 0))
                for a in table[host]]
    return fake


@pytest.mark.parametrize("addr", ["10.1.2.3", "172.16.0.9", "172.31.255.1", "192.168.1.50", "fd00::12", "fc12::1"])
def test_private_addresses_are_saved_as_they_are(addr):
    ip, host = prt_net.check_saved(addr)
    assert host == "" and ip == str(prt_net._ip(addr))
    assert prt_net.pinned({"address": ip, "host": ""}) == ip


@pytest.mark.parametrize("addr", ["8.8.8.8", "127.0.0.1", "::1", "169.254.10.1", "172.32.0.1", "100.64.0.1",
                                  "0.0.0.0", "224.0.0.1", "fe80::1", "2001:db8::1", "::ffff:8.8.8.8", "",
                                  "http://192.168.1.5", "192.168.1.5/24", "user@192.168.1.5"])
def test_everything_else_is_refused(addr):
    with pytest.raises(prt_net.Refused):
        prt_net.check_saved(addr)


def test_a_name_must_answer_only_private_addresses(monkeypatch):
    monkeypatch.setattr(net_pinned, "resolve", _resolver({"printer.lan": ["192.168.1.60"],
                                                          "mixed.lan": ["192.168.1.61", "8.8.4.4"],
                                                          "public.example": ["93.184.216.34"]}))
    assert prt_net.check_saved("Printer.lan.") == ("192.168.1.60", "printer.lan")
    for bad in ("mixed.lan", "public.example", "missing.lan"):
        with pytest.raises(prt_net.Refused):
            prt_net.check_saved(bad)


def test_a_name_that_now_points_elsewhere_is_refused_not_followed(monkeypatch):
    table = {"printer.lan": ["192.168.1.60"]}
    monkeypatch.setattr(net_pinned, "resolve", _resolver(table))
    rec = dict(zip(("address", "host"), prt_net.check_saved("printer.lan")))
    assert prt_net.pinned(rec) == "192.168.1.60"
    table["printer.lan"] = ["192.168.1.99"]                      # another private address: still refused
    with pytest.raises(prt_net.Refused):
        prt_net.pinned(rec)
    table["printer.lan"] = ["127.0.0.1"]                         # this machine (DNS rebinding)
    with pytest.raises(prt_net.Refused):
        prt_net.pinned(rec)


def test_a_record_edited_to_a_public_or_loopback_address_is_refused_at_call_time():
    for a in ("8.8.8.8", "127.0.0.1", "not an ip"):
        with pytest.raises(prt_net.Refused):
            prt_net.pinned({"address": a, "host": ""})


def test_loopback_is_allowed_only_when_a_test_says_so(monkeypatch):
    with pytest.raises(prt_net.Refused):
        prt_net.pinned({"address": "127.0.0.1"})
    monkeypatch.setattr(prt_net, "LOOPBACK_FOR_TESTS", True)
    assert prt_net.pinned({"address": "127.0.0.1"}) == "127.0.0.1"
    with pytest.raises(prt_net.Refused):                         # public still refused
        prt_net.pinned({"address": "8.8.8.8"})
