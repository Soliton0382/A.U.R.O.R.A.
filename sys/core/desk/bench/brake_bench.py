# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 4b part (b): the brake on the virtual desktop's bench (C854: never on the owner's session).

    brake_bench.py brake SOCK LOG          Aurora Desktop's brake (desk/app/brake.py install_in_tray, unchanged) on
                                           the bench's session bus: the shortcut on the bench's own KWin/kglobalaccel,
                                           the heartbeat to the bench's root (SOCK); SIGUSR1 = «Ferma» clicked
    brake_bench.py systemd PGID_FILE LOG   a stand-in for the owner's service manager on the bench bus: KillUnit of
                                           the runner's unit kills the process group named in PGID_FILE (the unit's
                                           cgroup on the real session)
Both run inside the bench (guard.check_env first); the Qt part with QT_QPA_PLATFORM=offscreen (no tray host there)."""
import json
import os
import signal
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from desk.bench import guard  # noqa: E402

SYSTEMD_XML = """<node><interface name="org.freedesktop.systemd1.Manager"><method name="KillUnit">
<arg type="s" name="name" direction="in"/><arg type="s" name="whom" direction="in"/>
<arg type="i" name="signal" direction="in"/></method></interface></node>"""


def _logger(path):
    f = open(path, "a", buffering=1, encoding="utf-8")
    return lambda **kw: f.write(json.dumps({"t": time.monotonic(), **kw}, ensure_ascii=False) + "\n")


def systemd(pgid_file: str, log_path: str) -> int:
    from gi.repository import Gio, GLib
    log = _logger(log_path)
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def on_call(_c, _sender, _path, _iface, method, params, inv):
        name, whom, sig = params.unpack()
        killed = None
        if method == "KillUnit" and name == "aurora-desk-runner.service":
            try:
                pg = int(Path(pgid_file).read_text().strip())
                os.killpg(pg, sig)
                killed = pg
            except (OSError, ValueError) as e:
                killed = f"no: {type(e).__name__}"
        log(ev="KillUnit", name=name, whom=whom, signal=sig, killed=killed)
        inv.return_value(None)
    node = Gio.DBusNodeInfo.new_for_xml(SYSTEMD_XML)
    bus.register_object("/org/freedesktop/systemd1", node.interfaces[0], on_call, None, None)
    Gio.bus_own_name_on_connection(bus, "org.freedesktop.systemd1", Gio.BusNameOwnerFlags.NONE, None, None)
    log(ev="up")
    GLib.MainLoop().run()
    return 0


def brake(sock: str, log_path: str) -> int:
    from PyQt6.QtCore import QTimer
    from PyQt6.QtWidgets import QApplication, QMenu
    from desk.app import brake as B
    log = _logger(log_path)
    app = QApplication(sys.argv[:1])

    class Tray:
        def __init__(self):
            self.app = app

        def warn(self, text):
            log(ev="warn", text=text)
    tray, menu = Tray(), QMenu()
    br = B.install_in_tray(tray, menu, sock=sock)
    log(ev="installed", keys=br.shortcut_keys, wired=br.wired, owner=br.owner)
    ferma = next(a for a in menu.actions() if a.text() == "Ferma")
    pending = []
    signal.signal(signal.SIGUSR1, lambda *_: pending.append(time.monotonic()))

    def tick():
        while pending:
            log(ev="ferma", asked=pending.pop(0))
            ferma.trigger()                              # the same slot as a click on «Ferma» in the tray's menu
    t = QTimer()
    t.timeout.connect(tick)
    t.start(20)
    return app.exec()


if __name__ == "__main__":
    guard.check_env(dict(os.environ))
    if sys.argv[1] == "systemd":
        sys.exit(systemd(sys.argv[2], sys.argv[3]))
    sys.exit(brake(sys.argv[2], sys.argv[3]))
