# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 phase A: the LAN-only MQTT driver (prt_lanmqtt) against the fake printer on 127.0.0.1 — discovery, the access
code, registration and the client limit, PING, the 6000 deltas, start/pause/resume/stop, the camera, and the phase-B
upload (whole, and after a 429: started again, never patched)."""
import hashlib
import time

import pytest

from aurora import prt_lanmqtt, prt_upload
from aurora.prt_driver import PrinterError, Unreachable
from fake_printer import FakePrinter

CODE = "4242"


@pytest.fixture
def fake():
    f = FakePrinter(code=CODE).start()
    yield f
    f.stop()


def drv(f, code=CODE, serial=""):
    return prt_lanmqtt.LanMqtt("127.0.0.1", serial, code, dict(f.ports))


def wait(cond, s=3.0):
    end = time.time() + s
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_discovery_gives_the_serial_and_the_flags(fake):
    d = drv(fake)
    found = d.discover()
    assert found["sn"] == fake.serial and found["lan_status"] == 1
    p = d.probe()
    assert p["reachable"] and p["how"] == "udp" and p["auth"] == "ok" and p["lan_only"] is True and p["code_on"] is True
    assert fake.registered == {}                                 # a check takes no registration


def test_status_after_registration(fake):
    d = drv(fake)
    try:
        s = d.status()
        assert s["state"] == "idle" and s["temps"]["nozzle"] == 24.5 and len(fake.registered) == 1
    finally:
        d.close()


def test_a_wrong_code_is_said_and_never_repeated(fake):
    d = drv(fake, code="9999")
    assert d.probe()["auth"] == "wrong"
    with pytest.raises(PrinterError) as e:
        d.status()
    assert "9999" not in str(e.value) and e.value.code == 1000


def test_the_serial_from_the_first_push_without_discovery():
    f = FakePrinter(code=CODE, discovery=False).start()
    try:
        d = drv(f)
        assert d.status()["state"] == "idle" and d.serial == f.serial
        d.close()
    finally:
        f.stop()


def test_the_fifth_client_is_refused(fake):
    ds = [drv(fake) for _ in range(5)]
    try:
        for d in ds[:4]:
            d.status()
        with pytest.raises(PrinterError, match="too many clients"):
            ds[4].status()
    finally:
        for d in ds:
            d.close()


def test_ping_keeps_the_session_and_silence_drops_it(monkeypatch):
    monkeypatch.setattr(prt_lanmqtt, "PING_S", 0.2)
    f = FakePrinter(code=CODE, ping_timeout=0.6).start()
    try:
        d = drv(f)
        d.status()
        time.sleep(2.0)
        assert len(f.registered) == 1 and not d._client.closed.is_set()
        monkeypatch.setattr(prt_lanmqtt, "PING_S", 60.0)            # the next sessions ping late: dropped
        d.close()
        e = drv(f)
        e.status()
        t0 = time.time()
        assert wait(lambda: e._client.closed.is_set(), 2.0) and time.time() - t0 <= 1.0
    finally:
        f.stop()


def test_idle_session_is_closed(monkeypatch, fake):
    monkeypatch.setattr(prt_lanmqtt, "PING_S", 0.1)
    monkeypatch.setattr(prt_lanmqtt, "IDLE_S", 0.3)
    d = drv(fake)
    d.status()
    assert wait(lambda: d._client.closed.is_set() and not fake.registered, 2.0)


def test_deltas_carry_a_print_to_its_end_without_asking_again(fake):
    d = drv(fake)
    try:
        d.status()
        d.start("benchy.gcode", [{"t": 0, "tray_id": 2}])
        assert fake.last_start["config"]["slot_map"] == [{"t": 0, "canvas_id": 0, "tray_id": 2}]
        assert wait(lambda: d.status()["state"] == "finished", 3.0)
        s = d.status()
        assert s["progress"] == 100 and s["layer"] == 251 and s["file"] == "benchy.gcode"
        assert fake.methods.count(1002) == 1
    finally:
        d.close()


def test_gaps_in_the_sequence_ask_the_full_state_again():
    f = FakePrinter(code=CODE, skip_every=2).start()
    try:
        d = drv(f)
        d.status()
        d.start("benchy.gcode")
        assert wait(lambda: d.refetches >= 1, 3.0) and f.methods.count(1002) >= 2
        d.close()
    finally:
        f.stop()


def test_pause_resume_stop(fake):
    fake.tick = 10.0                                             # the print stays where it is
    d = drv(fake)
    try:
        with pytest.raises(PrinterError) as e:
            d.pause()
        assert e.value.code == 1010
        d.start("benchy.gcode")
        assert wait(lambda: d.status()["state"] == "printing")
        d.pause()
        assert wait(lambda: d.status()["state"] == "paused")
        t0 = time.time()
        assert d.resume()["pending"] and time.time() - t0 < 0.1   # the fake answers after 0.5 s: not waited for
        assert wait(lambda: d.status()["state"] == "printing")
        with pytest.raises(PrinterError) as e:
            d.start("benchy.gcode")
        assert e.value.code == 1009
        d.stop()
        assert wait(lambda: d.status()["state"] == "idle")
    finally:
        d.close()


def test_a_file_not_on_the_printer_is_refused_before_sending(fake):
    d = drv(fake)
    try:
        with pytest.raises(PrinterError, match="not on the printer"):
            d.start("missing.gcode")
        assert 1020 not in fake.methods
        assert [f["name"] for f in d.files()] == ["benchy.gcode"]
    finally:
        d.close()


def test_camera_on_then_a_frame(fake):
    d = drv(fake)
    try:
        with pytest.raises(PrinterError):
            d.snapshot()                                         # off: the stream answers 503
        assert d.camera(True)["url"].endswith("/?action=stream")
        frame = d.snapshot()
        assert frame[:2] == b"\xff\xd8" and frame[-2:] == b"\xff\xd9"
    finally:
        d.close()


def test_the_light_on_and_off_shows_in_the_state(fake):
    """Owner, 20 Dec: the printer's light from Aurora — 1029 {"power"}, read back from led.status."""
    d = drv(fake)
    try:
        assert d.light(True) == {"on": True}
        assert fake.state["led"]["status"] == 1 and d.status()["light"] is True
        assert d.light(False) == {"on": False}
        assert fake.state["led"]["status"] == 0
    finally:
        d.close()
    assert prt_lanmqtt.normalise({})["light"] is None             # a firmware that does not say: unknown, not «off»


def test_nothing_listening_is_unreachable():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    d = prt_lanmqtt.LanMqtt("127.0.0.1", "SN1", CODE, {"mqtt": port, "discovery": port, "http": port, "camera": port})
    t0 = time.time()
    p = d.probe(2.0)
    assert not p["reachable"] and time.time() - t0 < 4.0
    with pytest.raises(Unreachable):
        d.status()


def _blob(tmp_path, size):
    f = tmp_path / "part.gcode"
    f.write_bytes(bytes((i * 7) % 251 for i in range(size)))
    return f


def test_upload_whole(fake, tmp_path):
    f = _blob(tmp_path, int(3.5 * 1024 * 1024))
    out = drv(fake).upload(f, "part.gcode")
    assert out["pieces"] == 4 and fake.stored["part.gcode"] == f.read_bytes()
    assert out["md5"] == hashlib.md5(f.read_bytes()).hexdigest() and "part.gcode" in fake.files


def test_upload_after_429_starts_again_never_patched(fake, tmp_path):
    f = _blob(tmp_path, int(3.5 * 1024 * 1024))
    fake.busy_upload, fake.busy_at = True, 2
    with pytest.raises(prt_upload.Restart, match="429"):
        drv(fake).upload(f, "part.gcode")
    assert fake.puts == 2 and "part.gcode" not in fake.stored
    assert drv(fake).upload(f, "part.gcode")["pieces"] == 4
    assert fake.puts == 6 and fake.stored["part.gcode"] == f.read_bytes()


def test_upload_wrong_code_and_wrong_names(fake, tmp_path):
    f = _blob(tmp_path, 1000)
    with pytest.raises(prt_upload.Restart, match="401"):
        drv(fake, code="0000").upload(f, "x.gcode")
    for bad in ("", "../x.gcode", ".hidden"):
        with pytest.raises(ValueError):
            drv(fake).upload(f, bad)


def test_c1067_a_stop_answered_late_is_sent_not_an_error():
    """The real printer answers stop after ANSWER_S (23 Dec): the print stops, Aurora must not say «no answer»."""
    f = FakePrinter(code=CODE, stop_delay=prt_lanmqtt.ANSWER_S + 1.0).start()
    d = drv(f)
    try:
        d.start("benchy.gcode")
        assert wait(lambda: d.status()["state"] == "printing")
        t0 = time.time()
        out = d.stop()
        assert out == {"accepted": True, "pending": True} and time.time() - t0 < prt_lanmqtt.ANSWER_S + 1.0
        assert wait(lambda: d.status()["state"] != "printing", 5.0)          # stopped all the same
        assert 1022 in f.methods
        with pytest.raises(PrinterError) as e:                                  # a refusal with a code still raises
            d.stop()
        assert e.value.code == 1010
    finally:
        d.close(); f.stop()
