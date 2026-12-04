# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4b part (a): Aurora Desktop's side of the brake (design draft 2 §4, N1–N3; owner, 4 Dec: Meta+Alt+Esc
is the brake — Meta+Esc is KDE's System Monitor, C851, and the owner keeps system settings untouched — and «Ferma»
from the tray icon; the latch is re-armed only from the window, with the password).

- the global shortcut registered with KDE's KGlobalAccel (D-Bus); every 5 s a heartbeat to root on
  /run/aurora-desk/brake.sock saying whether the shortcut is registered NOW (read back from KGlobalAccel, not assumed):
  without a recent heartbeat, or with the shortcut not registered, root refuses every run on the real desktop;
- the brake (the shortcut or «Ferma»): root's latch pulled ({"op": "brake"}: root closes the brake's descriptor of
  every run and delivers nothing more) and the runner's unit killed whole by the owner's own service manager
  (systemd's KillUnit, SIGKILL to its cgroup) — root's verifier is caged without CAP_KILL and cannot do it itself;
- the re-arm: `aurora-root desk rearm` through pkexec, from the window (the same path as «Rendi fidata»).
Nothing here presses anything or reads the screen.

C854 review (N157 4b part b, on the virtual desktop's own KWin only): the calls' types checked against the interface
introspected there; C854's cause found there — a key sequence «(ai)» of one int where KWin reads four aborts the
whole compositor (libdbus «type invalid 0 not a basic type»), the empty component is harmless — so no call here ever
carries a QKeySequence (setShortcut's keys are a plain list of ints); never an empty component or name, a 1.5 s timeout, no D-Bus activation, one verifying call per
beat and none for QUIET_S after a failure, the shortcut registered again when KWin (org.kde.kglobalaccel's owner)
changes; C856: a subscription to the signal that did not take = no shortcut in the heartbeat."""
from __future__ import annotations

import json
import socket

BRAKE_SOCK = "/run/aurora-desk/brake.sock"
RUNNER_UNIT = "aurora-desk-runner.service"
BEAT_MS = 5000                                           # root's HEARTBEAT_S is 15: three beats
COMPONENT = "aurora-desk"
ACTION = [COMPONENT, "brake", "Aurora Desktop", "Ferma Aurora sul desktop"]
BRAKE_KEY = 0x10000000 | 0x08000000 | 0x01000000        # Qt::META | Qt::ALT | Qt::Key_Escape (C851: found free by the
                                                         # owner by hand, 4 Dec; Meta+Pause too)
SET_PRESENT, NO_AUTOLOADING = 0x2, 0x4                   # KGlobalAccel::SetShortcutFlag


def send(msg: dict, path: str = BRAKE_SOCK, timeout: float = 2.0) -> dict | None:
    """One line to root's brake socket; root's answer, or None when root is not there."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        s.connect(path)
        s.sendall(json.dumps(msg).encode() + b"\n")
        buf = b""
        while b"\n" not in buf and len(buf) < 4096:
            chunk = s.recv(512)
            if not chunk:
                break
            buf += chunk
        return json.loads(buf.split(b"\n", 1)[0]) if buf else None
    except (OSError, ValueError):
        return None
    finally:
        s.close()


KGA = ("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel")
CALL_MS = 1500                                           # C854: a slow KWin never holds the tray for long
QUIET_S = 30.0                                           # after a failed call: no call to KWin for this long


def _plain(s) -> bool:
    return isinstance(s, str) and bool(s.strip()) and "\0" not in s


def _check_action(action) -> None:
    """C854: never an empty component or name to KGlobalAccel (an empty component crashed the owner's KWin, or one of
    the calls beside it did): four non-empty strings, or no call at all."""
    if not (isinstance(action, list) and len(action) == 4 and all(_plain(x) for x in action)):
        raise ValueError("KGlobalAccel action id: four non-empty strings")


class SessionBus:
    """The few D-Bus calls the brake needs, through Gio (typed arguments; no main loop needed for these). Reviewed
    after C854 against the interface introspected on the virtual desktop's own bus (KWin 6.6, kglobalacceld 6.6):
    doRegister(as), setShortcut(as, ai, u) → ai, shortcut(as) → ai, getComponent(s) → o; systemd's KillUnit(s, s, i).
    Only these, each with a short timeout; nothing else of KGlobalAccel is ever called."""

    def __init__(self, bus=None):
        from gi.repository import Gio
        self.Gio = Gio
        self.bus = bus if bus is not None else Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def _call(self, dest, path, iface, method, sig, args, reply):
        from gi.repository import GLib
        v = self.bus.call_sync(dest, path, iface, method, GLib.Variant(sig, args) if sig else None,
                               GLib.VariantType.new(reply) if reply else None, self.Gio.DBusCallFlags.NO_AUTO_START,
                               CALL_MS, None)
        return v.unpack() if v is not None else None

    def register(self) -> list:
        _check_action(ACTION)
        self._call(*KGA, "doRegister", "(as)", (ACTION,), None)
        return list(self._call(*KGA, "setShortcut", "(asaiu)", (ACTION, [BRAKE_KEY], SET_PRESENT | NO_AUTOLOADING),
                               "(ai)")[0])

    def registered(self) -> bool:
        _check_action(ACTION)
        return BRAKE_KEY in self._call(*KGA, "shortcut", "(as)", (ACTION,), "(ai)")[0]

    def component_path(self) -> str:
        if not _plain(COMPONENT):
            raise ValueError("KGlobalAccel component: non-empty")
        return self._call(*KGA, "getComponent", "(s)", (COMPONENT,), "(o)")[0]

    def owner(self) -> str | None:
        """Who holds org.kde.kglobalaccel now (asked of the bus daemon, never of KWin): a new owner = KWin restarted,
        the shortcut to register again."""
        from gi.repository import GLib
        try:
            return self._call("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                              "GetNameOwner", "(s)", (KGA[0],), "(s)")[0]
        except GLib.Error:
            return None

    def kill_runner(self) -> None:
        self._call("org.freedesktop.systemd1", "/org/freedesktop/systemd1", "org.freedesktop.systemd1.Manager",
                   "KillUnit", "(ssi)", (RUNNER_UNIT, "all", 9), None)


class Brake:
    """The logic, without Qt: `beat()` every BEAT_MS, `pull(source)` from the shortcut or «Ferma».

    C854: at most one verifying call to KGlobalAccel per beat (none while it has no owner); after a failed call none
    for QUIET_S (the beat says «not registered» meanwhile); `wired` is set by the glue only when the signal's
    subscription was confirmed — a shortcut registered but not listened to is no brake."""

    def __init__(self, bus=None, sender=send, log=lambda text: None, clock=None):
        import time
        self.bus, self.send, self.log = bus, sender, log
        self.clock = clock or time.monotonic
        self.shortcut_keys: list = []
        self.wired = False
        self.quiet_until = 0.0
        self.owner: str | None = None

    def setup(self) -> bool:
        """Register the shortcut; True when KGlobalAccel gave it (the key may be taken by another program)."""
        try:
            self.owner = self.bus.owner() if self.bus is not None else None
            self.shortcut_keys = self.bus.register() if self.bus is not None and self.owner else []
        except Exception as e:                           # noqa: BLE001 — no KDE, no D-Bus: no shortcut, said
            self.log(f"freno: scorciatoia non registrata ({type(e).__name__})")
            self.shortcut_keys = []
            self.quiet_until = self.clock() + QUIET_S
        return BRAKE_KEY in self.shortcut_keys

    def registered(self) -> bool:
        if self.bus is None or not self.wired or self.clock() < self.quiet_until:
            return False
        try:
            now = self.bus.owner()
            if not now:
                return False                             # KWin gone: nobody to ask, no shortcut
            if now != self.owner:                        # KWin restarted: its registry forgot the action's presence
                self.log("freno: KWin riavviata, scorciatoia registrata di nuovo")
                return self.setup()                      # (the signal's match rule follows the name by itself)
            return bool(self.bus.registered())
        except Exception:                                # noqa: BLE001
            self.quiet_until = self.clock() + QUIET_S
            return False

    def beat(self) -> dict | None:
        return self.send({"op": "heartbeat", "shortcut": self.registered()})

    def pull(self, source: str) -> dict:
        """Both halves, each tried even when the other fails; what happened, said back."""
        out = {"root": None, "killed": False}
        for _ in range(3):                               # root's latch: a brake is never dropped quietly
            out["root"] = self.send({"op": "brake", "source": source})
            if out["root"] is not None:
                break
        try:
            if self.bus is not None:
                self.bus.kill_runner()
                out["killed"] = True
        except Exception as e:                           # noqa: BLE001 — the unit not loaded: nothing ran
            self.log(f"freno: l'esecutore non fermato da systemd ({type(e).__name__})")
        return out


def rearm_argv(outside: list[str], pkexec: str, aurora_root: str) -> list[str]:
    """The re-arm, as «Rendi fidata»: pkexec started by the session's manager (C833), the password the only gate."""
    return [*outside, pkexec, aurora_root, "desk", "rearm"]


def install_in_tray(tray, menu, sock: str = BRAKE_SOCK) -> Brake:
    """The Qt glue: «Ferma» and «Riarma il freno…» in the tray's menu, the shortcut's D-Bus signal, the heartbeat
    (`sock`: root's brake socket; another one only on the virtual desktop's bench)."""
    from PyQt6.QtCore import QObject, QProcess, QTimer, pyqtSlot
    from PyQt6.QtDBus import QDBusConnection, QDBusMessage
    from PyQt6.QtGui import QAction
    from desk.app import learned
    try:
        bus = SessionBus()
    except Exception:                                    # noqa: BLE001 — no session bus: heartbeat says no shortcut
        bus = None
    brake = Brake(bus, sender=lambda m: send(m, sock), log=tray.warn)

    def pull(source: str) -> None:
        out = brake.pull(source)
        tray.warn("Fermata. " + ("Root non consegna più niente finché non riarmi il freno."
                                 if out["root"] is not None else "⚠️ Root non ha risposto: il freno di root NON è tirato."))

    class Keys(QObject):
        @pyqtSlot(QDBusMessage)
        def pressed(self, msg):                          # (componentUnique, shortcutUnique, timestamp)
            args = msg.arguments()
            if len(args) >= 2 and args[0] == COMPONENT and args[1] == ACTION[1]:
                pull("keys")
    tray.brake_keys = Keys()
    if brake.setup() and bus is not None:
        try:                                             # C856: connect() says False rather than raising
            brake.wired = bool(QDBusConnection.sessionBus().connect(
                KGA[0], bus.component_path(), "org.kde.kglobalaccel.Component", "globalShortcutPressed",
                tray.brake_keys.pressed))
        except Exception:                                # noqa: BLE001 — the heartbeat then says no shortcut
            brake.wired = False
        if not brake.wired:
            tray.warn("freno: Meta+Alt+Esc non collegata: Aurora non agirà sul tuo desktop vero")
    else:
        tray.warn("Meta+Alt+Esc non è libera (o KDE non risponde): Aurora non agirà sul tuo desktop vero")

    def rearm() -> None:
        p = QProcess(tray.app)
        argv = rearm_argv(learned.OUTSIDE, learned.PKEXEC, learned.AURORA_ROOT)
        p.setProgram(argv[0])
        p.setArguments(argv[1:])
        p.finished.connect(lambda code, _s: tray.warn("Freno riarmato." if code == 0 else "Freno non riarmato."))
        tray.rearm_proc = p
        p.start()
    for text, slot in (("Ferma", lambda: pull("tray")), ("Riarma il freno…", rearm)):
        a = QAction(text, menu)
        a.triggered.connect(slot)
        menu.addAction(a)
    tray.brake_timer = QTimer(tray.app)
    tray.brake_timer.timeout.connect(brake.beat)
    tray.brake_timer.start(BEAT_MS)
    brake.beat()
    return brake
