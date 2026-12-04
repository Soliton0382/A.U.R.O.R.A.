# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C887 (N176 L9): what a LAN device answers the printer driver is bounded — the upload's reply read to 64 KiB, the
discovery's answer taken only from the printer's own address and its serial (it goes into MQTT topics) of the store's
letters, the merged state capped. Only 127.0.0.x here, never a real printer."""
import http.server
import json
import socket
import threading
import time

import pytest

from aurora import prt_lanmqtt, prt_upload


def _udp_printer(replies):
    """A discovery answerer on 127.0.0.1: for each request, `replies` [(from_address, body)] in order."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.bind(("127.0.0.1", 0))

    def serve():
        try:
            _, client = srv.recvfrom(65536)
        except OSError:
            return
        for src, body in replies:
            s = srv if src == "127.0.0.1" else socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            if s is not srv:
                s.bind((src, 0))
            s.sendto(json.dumps(body).encode(), client)
            if s is not srv:
                s.close()
            time.sleep(0.1)
    threading.Thread(target=serve, daemon=True).start()
    return srv


def _loopback_alias_works() -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.bind(("127.0.0.2", 0))
        return True
    except OSError:
        return False
    finally:
        s.close()


@pytest.mark.skipif(not _loopback_alias_works(), reason="127.0.0.2 on the loopback (Linux)")
def test_a_discovery_answer_from_another_device_is_ignored():
    srv = _udp_printer([("127.0.0.2", {"result": {"sn": "EVIL0001", "lan_status": 1}}),
                        ("127.0.0.1", {"result": {"sn": "GOOD0001", "lan_status": 1}})])
    try:
        d = prt_lanmqtt.LanMqtt("127.0.0.1", "", "4242", {"discovery": srv.getsockname()[1]})
        assert (d.discover(timeout=2.0) or {}).get("sn") == "GOOD0001"
    finally:
        srv.close()


def test_a_serial_that_is_not_letters_and_digits_never_reaches_a_topic():
    srv = _udp_printer([("127.0.0.1", {"result": {"sn": "x/#/+", "lan_status": 1}})])
    try:
        d = prt_lanmqtt.LanMqtt("127.0.0.1", "", "4242", {"discovery": srv.getsockname()[1]})
        found = d.discover(timeout=2.0)
        assert found is not None and "sn" not in found and found.get("lan_status") == 1
    finally:
        srv.close()


def test_the_merged_state_is_capped():
    d = prt_lanmqtt.LanMqtt("127.0.0.1", "SN1", "4242", {})
    asked = []
    d._refetch = lambda: asked.append(1)
    d._full = {"machine_status": {"status": 1}}
    for i in range(6):
        d._delta({f"k{i}": "x" * 60000})
    assert d._full is None or len(json.dumps(d._full)) <= prt_lanmqtt.STATE_CAP
    deadline = time.time() + 2
    while not asked and time.time() < deadline:
        time.sleep(0.02)
    assert asked                                                       # asked whole again


class _Long(http.server.BaseHTTPRequestHandler):
    def do_PUT(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        body = b"{" + b" " * (1 << 20) + b"}"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def test_the_upload_reads_a_bounded_answer(tmp_path):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Long)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    f = tmp_path / "a.gcode"
    f.write_bytes(b"G28\n")
    try:
        with pytest.raises(prt_upload.Restart, match="too long"):
            prt_upload.send("127.0.0.1", srv.server_address[1], "4242", f, "a.gcode", timeout=10)
    finally:
        srv.shutdown()
        srv.server_close()
