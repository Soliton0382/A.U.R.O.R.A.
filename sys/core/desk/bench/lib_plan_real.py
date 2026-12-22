# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""lib_plan's pieces for the owner's own desktop and the review's checks (18 Dec, docs/local/
autopilota_desktop_reale_review.md), split from lib_plan mechanically (files under ~500 lines): the desktop stand-in
for the bench, the app's empty settings, typing only into empty fields, the per-action gate, the window on top."""
import os
from pathlib import Path


REAL_NAMES = ("N157_REAL_WAYLAND", "N157_REAL_BUS", "N157_REAL_RUNTIME")


class _Desktop:
    """The owner's own desktop in place of the bench (target «desktop», owner 18 Dec). Its addresses only from the
    runner's N157_REAL_* (as lib_real: never what was inherited); nothing to bring up or down; the app this session
    started is closed at the end by its own pid only (SIGTERM), never another instance."""

    def __init__(self, work: Path, environ=None):
        environ = os.environ if environ is None else environ
        missing = [k for k in REAL_NAMES if not environ.get(k)]
        if missing:
            raise RuntimeError(f"the real desktop's addresses are missing: {', '.join(missing)}")
        self.work, self.desc = work, {"home": environ.get("HOME", "/nonexistent")}
        self.base = {"PATH": "/usr/bin:/bin", "HOME": self.desc["home"], "XDG_RUNTIME_DIR": environ["N157_REAL_RUNTIME"],
                     "WAYLAND_DISPLAY": environ["N157_REAL_WAYLAND"],
                     "DBUS_SESSION_BUS_ADDRESS": environ["N157_REAL_BUS"], "QT_QPA_PLATFORM": "wayland",
                     "XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland",
                     "XDG_DATA_DIRS": "/usr/local/share:/usr/share", "XDG_CONFIG_DIRS": "/etc/xdg"}
        os.environ.update({k: self.base[k] for k in ("XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "DBUS_SESSION_BUS_ADDRESS")})
        self.procs = self
        self.pid = None

    def up(self):
        return {}

    def down(self):
        if self.pid:
            try:
                os.kill(self.pid, 15)
            except OSError:
                pass

    def wenv(self, **extra) -> dict:
        return dict(self.base, **extra)

    def out(self, name: str):
        return open(self.work / f"{name}.log", "ab")

    def start(self, name, argv, env, stdout=None, stderr=None, cwd=None):
        import subprocess
        return subprocess.Popen(argv, env=env, stdout=stdout, stderr=stderr, cwd=cwd, close_fds=True)

    def stop_one(self, p) -> None:
        try:
            p.terminate()
        except OSError:
            pass


def app_env(env: dict, work: Path, real: bool, home: str) -> tuple[dict, str]:
    """Review 18 Dec #8: on a real desktop the app starts with empty, temporary XDG config/data/state/cache (as lib_real,
    H7): the owner's settings, recent files and sessions are never read into a table nor written; cwd there too.
    The bench's HOME is already a fresh one: unchanged."""
    if not real:
        return env, home
    base = work / "app-home"
    base.mkdir(mode=0o700, exist_ok=False)
    env = dict(env)
    for k in ("config", "data", "state", "cache"):
        d = base / k
        d.mkdir(mode=0o700)
        env[f"XDG_{k.upper()}_HOME"] = str(d)
    return env, str(base)


def empty_only(act, value):
    """Review 18 Dec #8: on a real desktop «type» only into an empty field (set_text_contents replaces it all)."""
    def guarded(cmd, node) -> None:
        if cmd.verb == "type" and (value(node) or ""):
            raise RuntimeError("the field is not empty: on the real desktop Aurora writes only into empty fields")
        act(cmd, node)
    return guarded


class Gate:
    """Review 18 Dec #5: asked before every action and again right before a click. The brake: root's descriptor
    closed (lib_mode.brake_armed, the same read as lib_real); the screen lock on a real desktop: locked or not known =
    stop (as lib_real). Returns why, or "" to go on."""

    def __init__(self, brake_fd: int = -1, lock: bool = False, locked=None):
        self.fd, self.lock, self._locked = brake_fd, lock, locked

    def locked(self) -> bool:
        if self._locked is not None:
            return bool(self._locked())
        try:
            from gi.repository import Gio, GLib
            bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            v = bus.call_sync("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver", "GetActive",
                              None, GLib.VariantType.new("(b)"), Gio.DBusCallFlags.NO_AUTO_START, 1000, None)
            return bool(v.unpack()[0])
        except Exception:                               # noqa: BLE001 — not known = locked
            return True

    def __call__(self) -> str:
        if self.fd >= 0:
            from desk.bench.lib_mode import brake_armed
            if brake_armed(self.fd):
                return "the brake"
        if self.lock and self.locked():
            return "the screen is locked (or its state is not known)"
        return ""


def _on_top_at(got: dict | None, x: float, y: float, pid: int) -> str | None:
    """None when, in KWin's stacking order (bottom to top), the topmost shown window holding (x, y) is the app's and
    it is the active one; else why not (review 18 Dec #4: a window raised over the target, focus stolen)."""
    wins = (got or {}).get("windows")
    if not isinstance(wins, list):
        return "KWin's window list not read"
    for w in reversed(wins):
        if w.get("minimized") or w.get("hidden") or w.get("onCurrent") is False:
            continue
        fx, fy, fw, fh = (w.get("frame") or [0, 0, 0, 0])[:4]
        if fx <= x < fx + fw and fy <= y < fy + fh:
            if w.get("pid") != pid:
                return f"another window is over the target: «{str(w.get('caption', ''))[:60]}»"
            if not w.get("active"):
                return "the app's window is not the active one"
            return None
    return "no window under the target"
