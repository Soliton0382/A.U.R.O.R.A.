# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4b part (a): Aurora Desktop's side of the brake (desk/app/brake.py) on a fake bus and a fake root — the
heartbeat says what KGlobalAccel answers now, the brake pulls root's latch and kills the runner's unit even when one
half fails, the brake key taken by another program means no shortcut. Nothing here talks to a real session."""
import json
import os
import socket
import threading

from desk import runner_hub as H
from desk.app import brake as B


class Bus:
    def __init__(self, given=(B.BRAKE_KEY,), now=True, kill_fails=False):
        self.given, self.now, self.kill_fails, self.killed = list(given), now, kill_fails, 0
        self.who, self.registers, self.reads = ":1.7", 0, 0

    def owner(self):
        return self.who

    def register(self):
        self.registers += 1
        return self.given

    def registered(self):
        self.reads += 1
        if self.now is None:
            raise RuntimeError("KWin did not answer")
        return self.now

    def kill_runner(self):
        if self.kill_fails:
            raise RuntimeError("unit not loaded")
        self.killed += 1


def test_the_heartbeat_says_whether_the_shortcut_is_registered_now():
    sent = []
    b = B.Brake(Bus(now=True), sender=lambda m: sent.append(m) or {"status": "ok"})
    assert b.setup()
    b.wired = True                                                 # the glue confirmed the signal's subscription
    b.beat()
    b.bus.now = False
    b.beat()
    assert sent == [{"op": "heartbeat", "shortcut": True}, {"op": "heartbeat", "shortcut": False}]
    assert B.Brake(None, sender=sent.append).registered() is False


def test_meta_esc_taken_by_another_program_is_no_shortcut():
    assert B.Brake(Bus(given=[])).setup() is False                 # KGlobalAccel gives nothing back


def test_the_brake_pulls_root_and_kills_the_unit_each_even_if_the_other_fails():
    sent = []
    bus = Bus()
    out = B.Brake(bus, sender=lambda m: sent.append(m) or {"status": "ok"}).pull("keys")
    assert out == {"root": {"status": "ok"}, "killed": True} and bus.killed == 1
    tries = []
    out = B.Brake(Bus(kill_fails=True), sender=lambda m: tries.append(m)).pull("tray")
    assert out == {"root": None, "killed": False} and len(tries) == 3      # root retried, never dropped quietly
    assert all(t == {"op": "brake", "source": "tray"} for t in tries)


def test_send_talks_to_root_s_brake_socket(tmp_path):
    path = str(tmp_path / "brake.sock")
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    srv.bind(path)
    srv.listen(1)
    root = H.Brake(os.getuid(), tmp_path)

    def serve():
        c, _ = srv.accept()
        root.handle(c)
    t = threading.Thread(target=serve)
    t.start()
    assert B.send({"op": "brake", "source": "keys"}, path) == {"status": "ok", "latched": True}
    t.join()
    srv.close()
    assert json.loads((tmp_path / "brake.json").read_text())["latched"] is True
    assert B.send({"op": "status"}, str(tmp_path / "none.sock")) is None


def test_the_rearm_goes_through_pkexec_and_the_tray_has_both_entries():
    from pathlib import Path
    assert B.rearm_argv(["/usr/bin/systemd-run", "--user"], "/usr/bin/pkexec", "/usr/local/sbin/aurora-root")[-4:] == \
        ["/usr/bin/pkexec", "/usr/local/sbin/aurora-root", "desk", "rearm"]
    src = Path(B.__file__).read_text(encoding="utf-8")
    assert '("Ferma", lambda: pull("tray")), ("Riarma il freno…", rearm)' in src
    assert "self.brake = brake.install_in_tray(self, menu)" in (Path(B.__file__).parent / "tray.py").read_text()


# ---- C854 review / C856 (N157 4b part b): defensive calls to KDE's KGlobalAccel ----------------------------------------
def test_c856_registered_but_not_listened_to_is_no_brake():
    b = B.Brake(Bus(now=True))
    assert b.setup() and b.registered() is False                   # wired only when connect() said True
    b.wired = True
    assert b.registered() is True


def test_c854_after_a_failed_call_kwin_is_left_alone_for_quiet_s():
    t = [100.0]
    bus = Bus(now=None)
    b = B.Brake(bus, clock=lambda: t[0])
    b.setup()
    b.wired = True
    assert b.registered() is False and bus.reads == 1
    for _ in range(5):                                             # five beats inside QUIET_S: no call at all
        t[0] += B.BEAT_MS / 1000
        assert b.registered() is False
    assert bus.reads == 1
    bus.now = True
    t[0] += B.QUIET_S
    assert b.registered() is True and bus.reads == 2               # one verifying call per beat, no more


def test_c854_kwin_restarted_means_registered_again_and_gone_means_no_call():
    bus = Bus(now=True)
    b = B.Brake(bus)
    b.setup()
    b.wired = True
    assert bus.registers == 1
    bus.who = None                                                 # org.kde.kglobalaccel has no owner
    assert b.registered() is False and bus.reads == 0 and bus.registers == 1
    bus.who = ":1.99"                                              # KWin came back: a new owner
    assert b.registered() is True and bus.registers == 2 and b.owner == ":1.99"


GIO_CHECK = r"""
import sys
sys.path.insert(0, sys.argv[1])
from gi.repository import Gio as RealGio, GLib
from desk.app import brake as B


class Gio:
    # a stand-in for Gio's connection: what brake.SessionBus sends, typed
    def __init__(self):
        self.calls = []

    def call_sync(self, dest, path, iface, method, params, reply, flags, timeout, cancel):
        self.calls.append((dest, method, params.get_type_string() if params else None,
                           params.unpack() if params else None, int(flags), timeout))
        out = {"setShortcut": GLib.Variant("(ai)", ([B.BRAKE_KEY],)), "shortcut": GLib.Variant("(ai)", ([B.BRAKE_KEY],)),
               "getComponent": GLib.Variant("(o)", ("/component/aurora_desk",)),
               "GetNameOwner": GLib.Variant("(s)", (":1.5",))}
        return out.get(method)


g = Gio()
sb = B.SessionBus(bus=g)
assert sb.register() == [B.BRAKE_KEY] and sb.registered() and sb.component_path() == "/component/aurora_desk"
assert sb.owner() == ":1.5"
sb.kill_runner()
sigs = [(c[1], c[2]) for c in g.calls]
assert sigs == [("doRegister", "(as)"), ("setShortcut", "(asaiu)"), ("shortcut", "(as)"), ("getComponent", "(s)"),
                ("GetNameOwner", "(s)"), ("KillUnit", "(ssi)")], sigs
assert g.calls[1][3] == (B.ACTION, [B.BRAKE_KEY], 0x6) and g.calls[3][3] == ("aurora-desk",)
assert g.calls[5][3] == ("aurora-desk-runner.service", "all", 9)
assert all(c[5] == B.CALL_MS <= 1500 for c in g.calls)
assert all(c[4] & int(RealGio.DBusCallFlags.NO_AUTO_START) for c in g.calls)    # never starts a KDE 5 kglobalaccel
B.ACTION[0] = ""
B.COMPONENT = " "
n = len(g.calls)
for f in (sb.register, sb.registered, sb.component_path):
    try:
        f()
        raise SystemExit(f"{f.__name__}: an empty component was sent")
    except ValueError:
        pass
assert len(g.calls) == n                                                       # refused before any call
print("ok")
"""


def test_c854_the_calls_their_types_flags_and_timeouts_and_never_an_empty_component():
    import subprocess
    from pathlib import Path
    import pytest
    if subprocess.run(["/usr/bin/python3", "-I", "-c", "from gi.repository import Gio"],
                      capture_output=True).returncode != 0:
        pytest.skip("the system's Python with gi, as Aurora Desktop has")
    core = str(Path(B.__file__).resolve().parents[2])
    p = subprocess.run(["/usr/bin/python3", "-I", "-B", "-c", GIO_CHECK, core], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin"}, timeout=60)
    assert p.returncode == 0 and p.stdout.strip() == "ok", p.stderr[-800:]
