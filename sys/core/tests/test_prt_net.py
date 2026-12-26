# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1091 (audit 26 Dec): prt_net, the printers' addresses."""



def test_c1091_this_machines_own_address_is_not_a_printer(monkeypatch):
    """C1091 (audit 26 Dec): Aurora's own services listening on the LAN address passed as «a device on the network»."""
    import ipaddress
    from aurora import prt_net
    me = ipaddress.ip_address("192.168.77.10")
    monkeypatch.setattr(prt_net, "own_addresses", lambda: frozenset({me}))
    assert not prt_net.private(me)
    assert prt_net.private(ipaddress.ip_address("192.168.77.11"))
