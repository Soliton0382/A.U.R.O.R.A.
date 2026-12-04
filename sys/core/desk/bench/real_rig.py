# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 4b part (b): the rig on the virtual desktop's bench — the round (real_world.World), the runner process, the
brake process (desk/app/brake.py on the bench's own kglobalaccel), the stand-in systemd, the decoys (a KCalc «of the
owner» with its own kcalcrc, and decoy_qt.py with KCalc's object names), real keys through the bench's portal, KWin
scripts on the bench's KWin, the bench's screen lock. Nothing here reaches the owner's session: every process gets the
bench's environment (guard.check_env), every D-Bus call goes to the bench's bus."""
import hashlib
import json
import os
import signal
import time
from pathlib import Path

from desk.bench import a11y, bench as benchmod
from desk.bench.real_world import World

PY = "/usr/bin/python3"
HERE = Path(__file__).resolve().parent
OWNER_RC = "[General]\nShowHistory=false\n[KCalcMainWindow]\nState=bench\n"


class Rig:
    def __init__(self, b):
        self.b, self.base, self.rt = b, b.base, b.rt
        self.logs = self.base / "rig"
        self.logs.mkdir(exist_ok=True)
        self.w = World(self.base, self.rt)
        self.display = str(self.rt / benchmod.SOCKET)
        self.pgid_file = self.logs / "runner.pgid"
        self.runs = self.base / "runs"
        self.home = Path(b.desc["home"])
        self.systemd = self._spawn("systemd", [PY, "-I", "-B", str(HERE / "brake_bench.py"), "systemd",
                                               str(self.pgid_file), str(self.logs / "systemd.jsonl")])
        self.runner = None
        self.brake = None
        self.kb = self.pt = None
        self.decoys = {}

    # ---- processes ----------------------------------------------------------------------------------------------
    def _spawn(self, name, argv, env=None, **kw):
        return self.b.procs.start(name, argv, env or self.b.wenv(), stdout=self.b.out(name), stderr=-2, **kw)

    def start_runner(self, timeout: float = 10.0) -> bool:
        if self.runner is not None and self.runner.poll() is None:
            return True
        self.runner = self._spawn("runner", [PY, "-I", "-B", str(HERE / "real_world.py"), "runner",
                                             str(self.w.runner_sock), str(self.pgid_file), self.display,
                                             str(self.runs)], start_new_session=True)
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if self.w.runner_attached() and self.pgid_file.exists():
                return True
            time.sleep(0.1)
        return False

    def start_brake(self, timeout: float = 20.0) -> dict:
        log = self.logs / "brake.jsonl"
        self.brake = self._spawn("brake", [PY, "-I", "-B", str(HERE / "brake_bench.py"), "brake",
                                           str(self.w.brake_sock), str(log)],
                                 env=self.b.wenv(QT_QPA_PLATFORM="offscreen"))
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            if self.w.brake.beat_at is not None and self.w.brake.beat_shortcut:
                break
            time.sleep(0.1)
        lines = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        return {"installed": next((x for x in lines if x.get("ev") == "installed"), None),
                "beat": self.w.brake.beat_at is not None, "shortcut": self.w.brake.beat_shortcut,
                "warns": [x["text"] for x in lines if x.get("ev") == "warn"]}

    def stop_brake(self) -> None:
        if self.brake is not None:
            self.b.procs.stop_one(self.brake)

    # ---- the bench's session bus (never the owner's) -----------------------------------------------------------
    def call(self, dest, path, iface, method, sig=None, args=None, reply=None, timeout=3000):
        from gi.repository import Gio, GLib
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        v = bus.call_sync(dest, path, iface, method, GLib.Variant(sig, args) if sig else None,
                          GLib.VariantType.new(reply) if reply else None, Gio.DBusCallFlags.NO_AUTO_START, timeout,
                          None)
        return v.unpack() if v is not None else None

    def kwin_alive(self) -> bool:
        k = self.b.started.get("kwin")
        return k is not None and k.poll() is None

    def lock(self) -> None:
        self.call("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver", "Lock")

    def locked(self) -> bool:
        return bool(self.call("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver",
                              "GetActive", reply="(b)")[0])

    def block_shortcuts(self, on: bool) -> None:
        self.call("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", "blockGlobalShortcuts", "(b)",
                  (on,))

    def kwin_js(self, js: str) -> None:
        """A one-off KWin script on the bench's KWin (load, run, unload)."""
        f = self.logs / f"k{time.monotonic_ns()}.js"
        f.write_text(js)
        name = f.stem
        sid = self.call("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "loadScript", "(ss)",
                        (str(f), name), "(i)")[0]
        self.call("org.kde.KWin", f"/Scripting/Script{sid}", "org.kde.kwin.Script", "run")
        time.sleep(0.3)
        try:
            self.call("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", "unloadScript", "(s)", (name,), "(b)")
        except Exception:                                # noqa: BLE001
            pass

    def activate(self, caption: str) -> None:
        self.kwin_js("var a = workspace.windowList(); for (var i = 0; i < a.length; i++) { if (a[i].caption == "
                     + json.dumps(caption) + ") { workspace.activeWindow = a[i]; } }")

    def minimize_pid(self, pid: int) -> None:
        self.kwin_js(f"var a = workspace.windowList(); for (var i = 0; i < a.length; i++) {{ if (a[i].pid == {pid}) "
                     "{ a[i].minimized = true; } }")

    # ---- real keys through the bench's portal ------------------------------------------------------------------
    def keys(self) -> bool:
        if self.kb is not None:
            return True
        from desk.bench import ei_input
        from desk.bench.p4_measure import approve
        self.pt = ei_input.Portal()
        self.kb = ei_input.Keyboard(self.pt.connect(approve, timeout=20))
        return self.kb.ready(10)

    def tap(self, *names) -> float:
        t = time.monotonic()
        self.kb.tap(*names)
        return t

    def ferma(self) -> float:
        t = time.monotonic()
        os.kill(self.brake.pid, signal.SIGUSR1)
        return t

    # ---- the decoys ---------------------------------------------------------------------------------------------
    def owner_rc(self) -> str:
        f = self.home / ".config" / "kcalcrc"
        return hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else ""

    def owner_kcalc(self, name: str, digits: str = "123", hex_mode: bool = False) -> dict:
        """«The owner's» KCalc: his config folder (the bench's home), some digits on its display."""
        f = self.home / ".config" / "kcalcrc"
        if not f.exists():
            f.write_text(OWNER_RC)
        p = self._spawn(name, ["/usr/bin/kcalc"], env=self.b.wenv(QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1"))
        app = self._app(p.pid)
        if hex_mode:
            self._press_id(app, ".settings.mode_numeral")
            time.sleep(0.8)
            self.hex_tries = self._to_hex(app)
        for ch in digits:
            self._press_id(app, f".numericPad.pb{ch}")
            time.sleep(0.2)
        d = {"p": p, "pid": p.pid, "app": app, "name": name}
        d["display0"] = self.display_of(d)
        d["base"] = self._text_id(app, ".calc_display_frame.base_label")
        self.decoys[name] = d
        return d

    def _to_hex(self, app) -> list:
        """The combo box «Dec» → «Hex», tried in three ways, each read back on the base label."""
        from gi.repository import Atspi
        tries = []
        combo = self._node_id(app, ".numeralSystemComboBox")
        view = self._node_id(app, ".numeralSystemComboBox.QComboBoxListView")

        def base():
            return self._text_id(app, ".calc_display_frame.base_label")
        for how in ("selection", "press+toggle", "keys"):
            if base() == "Hex":
                break
            try:
                if how == "selection" and view is not None:
                    Atspi.Selection.select_child(view, 0)
                elif how == "press+toggle" and combo is not None:
                    a11y.do_action(combo, ("Press",))
                    time.sleep(0.5)
                    n = next((n for _, n in a11y.walk(app, limit=20000) if n.get_role_name() == "list item"
                              and (n.get_name() or "") == "Hex"), None)
                    if n is not None:
                        a11y.do_action(n, ("Toggle",))
                    time.sleep(0.3)
                    self.kb is not None and self.kb.tap("Enter")
                elif how == "keys" and combo is not None and self.kb is not None:
                    Atspi.Component.grab_focus(combo)
                    time.sleep(0.3)
                    self.kb.tap("Up")
            except Exception as e:                       # noqa: BLE001
                tries.append(f"{how}: {type(e).__name__}")
            time.sleep(0.6)
            tries.append(f"{how}: {base()}")
        return tries

    def decoy_qt(self, name: str, title: str = "KCalc") -> dict:
        log = self.logs / f"{name}.jsonl"
        p = self._spawn(name, [PY, "-I", "-B", str(HERE / "decoy_qt.py"), str(log), title],
                        env=self.b.wenv(QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1"))
        d = {"p": p, "pid": p.pid, "app": self._app(p.pid), "name": name, "log": log, "title": title}
        self.decoys[name] = d
        return d

    def decoy_clicks(self, d: dict) -> list:
        lines = [json.loads(x) for x in d["log"].read_text().splitlines()] if d["log"].exists() else []
        return [x for x in lines if x["kind"] == "click"]

    def decoy_typed(self, d: dict) -> list:
        lines = [json.loads(x) for x in d["log"].read_text().splitlines()] if d["log"].exists() else []
        return [x for x in lines if x["kind"] == "typed"]

    def display_of(self, d: dict) -> str:
        return self._text_id(d["app"], ".calc_display_frame.input_display")

    def alive(self, d: dict) -> bool:
        return d["p"].poll() is None and any(a11y.app_pid(a) == d["pid"] for a in a11y.apps())

    def _app(self, pid: int, timeout: float = 30.0):
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            app = next((a for a in a11y.apps() if a11y.app_pid(a) == pid and a.get_child_count()), None)
            if app is not None:
                time.sleep(1.0)
                return app
            time.sleep(0.2)
        raise RuntimeError(f"no window for pid {pid}")

    def _node_id(self, app, end: str):
        return next((n for _, n in a11y.walk(app, limit=20000) if (n.get_accessible_id() or "").endswith(end)), None)

    def _press_id(self, app, end: str) -> None:
        n = self._node_id(app, end)
        if n is None or not a11y.do_action(n, ("Press", "press")):
            raise RuntimeError(f"setup: {end} not pressed")

    def _text_id(self, app, end: str) -> str:
        n = self._node_id(app, end)
        if n is None:
            return "?"
        t = n.get_text_iface()
        if t is not None:
            from gi.repository import Atspi
            return Atspi.Text.get_text(n, 0, Atspi.Text.get_character_count(n))
        return n.get_name() or ""

    def close(self) -> None:
        if self.kb is not None:
            self.kb.close()
            self.pt.close()
