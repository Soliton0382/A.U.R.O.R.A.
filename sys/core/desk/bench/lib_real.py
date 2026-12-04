# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 4b part (b): lib_run in real mode — one fresh instance of the program on a live desktop, followed by its
pid (design draft 2 §3, N3, N5, N6; PRED_N157_4Bb af9ac043).

- The desktop's addresses come only from N157_REAL_WAYLAND / N157_REAL_BUS / N157_REAL_RUNTIME, which the runner sets
  for a record whose target is «desktop» (never the environment lib_run inherited: a test never reaches the session of
  whoever runs it). Missing = STOP before anything.
- The program gets temporary, empty XDG_CONFIG_HOME, XDG_STATE_HOME and XDG_CACHE_HOME: the owner's own settings
  (kcalcrc) are never read nor written.
- Only the launched pid: its AT-SPI roots, its popups (announced by their «showing» event, kept only for that pid), its
  close at the end (SIGTERM, then SIGKILL, by that pid only). Another instance of the same program is never touched.
- Before EVERY action, each press inside press_each too: the brake's descriptor (lib_mode.brake_armed), the screen
  lock (org.freedesktop.ScreenSaver.GetActive on the desktop's bus, 1 s; an error = locked), the node and its
  application of the launched pid. Any of them = STOP, no action.
- N5: after press_each the display (the next `read` step's target) is read and compared with the expression before
  anything else is pressed; a key that is not the expression's (the owner typing into the window) = STOP before «=».
- On the real desktop only press, press_each, read, wait (lib_mode.check_real refused the rest before this).
Every action is written to actions.jsonl BEFORE it is done (an upper bound of what was done, the brake's ε)."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ADDR = ("N157_REAL_WAYLAND", "N157_REAL_BUS", "N157_REAL_RUNTIME")
# rendering knobs passed on when lib_run has them (the virtual desktop's bench: software GL, the GPUs hold the model)
RENDER = ("LIBGL_ALWAYS_SOFTWARE", "__EGL_VENDOR_LIBRARY_FILENAMES", "__GLX_VENDOR_LIBRARY_NAME", "GBM_BACKEND",
          "GBM_ALWAYS_SOFTWARE", "QT_QUICK_BACKEND", "GSK_RENDERER", "CUDA_VISIBLE_DEVICES")
ECHO = str.maketrans({"×": "*", "÷": "/", "−": "-", ",": ".", " ": "", " ": ""})
LOCK_MS = 1000
START_S = 30
LOCALES = {"it": "it_IT.UTF-8", "en": "C.UTF-8"}


from desk.bench.lib_mode import NO_DESKTOP  # noqa: E402


class Stop(RuntimeError):
    """A check before an action failed: nothing more is done."""


def session(environ) -> dict:
    """The desktop's addresses, from the runner's three names only."""
    got = {k: str(environ.get(k) or "") for k in ADDR}
    if not all(got.values()):
        raise Stop(NO_DESKTOP)
    if not got["N157_REAL_BUS"].startswith("unix:") or not got["N157_REAL_RUNTIME"].startswith("/"):
        raise Stop("real mode: the desktop's addresses are not plain local ones")
    return {"wayland": got["N157_REAL_WAYLAND"], "bus": got["N157_REAL_BUS"], "runtime": got["N157_REAL_RUNTIME"]}


def adopt(s: dict) -> None:
    """lib_run's own process talks to that desktop's bus (AT-SPI finds its bus through it), nothing else."""
    for k in ("AT_SPI_BUS_ADDRESS", "DISPLAY", "WAYLAND_SOCKET"):
        os.environ.pop(k, None)
    os.environ.update(DBUS_SESSION_BUS_ADDRESS=s["bus"], XDG_RUNTIME_DIR=s["runtime"], WAYLAND_DISPLAY=s["wayland"])


def program_env(s: dict, loc: str, tmp: Path) -> dict:
    lang = LOCALES[loc]
    env = {"PATH": "/usr/bin:/bin", "HOME": os.environ.get("HOME", "/nonexistent"), "XDG_RUNTIME_DIR": s["runtime"],
           "WAYLAND_DISPLAY": s["wayland"], "DBUS_SESSION_BUS_ADDRESS": s["bus"], "QT_QPA_PLATFORM": "wayland",
           "XDG_CURRENT_DESKTOP": "KDE", "XDG_SESSION_TYPE": "wayland", "XDG_DATA_DIRS": "/usr/local/share:/usr/share",
           "XDG_CONFIG_DIRS": "/etc/xdg", "LANG": lang, "LC_ALL": lang, "LANGUAGE": loc,
           "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1"}
    for k in ("config", "state", "cache"):              # H7: never the owner's kcalcrc, never his window state
        d = tmp / k
        d.mkdir(mode=0o700)
        env[f"XDG_{k.upper()}_HOME"] = str(d)
    env.update({k: os.environ[k] for k in RENDER if k in os.environ})
    return env


def echo(text: str) -> str:
    return (text or "").translate(ECHO)


class Watch:
    """The checks before every action, and the actions' log."""

    def __init__(self, pid: int, brake_fd: int, log_path: Path, brake_armed, safe):
        self.pid, self.fd, self.brake_armed, self.safe = pid, brake_fd, brake_armed, safe
        self.log = os.open(log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        from gi.repository import Gio
        self.Gio = Gio
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.actions = 0

    def locked(self) -> bool:
        from gi.repository import GLib
        try:
            v = self.bus.call_sync("org.freedesktop.ScreenSaver", "/ScreenSaver", "org.freedesktop.ScreenSaver",
                                   "GetActive", None, GLib.VariantType.new("(b)"),
                                   self.Gio.DBusCallFlags.NO_AUTO_START, LOCK_MS, None)
            return bool(v.unpack()[0])
        except GLib.Error:
            return True                                  # not known = locked: STOP

    def gate(self, node=None) -> None:
        """Raises Stop unless the next action may be done now on `node`."""
        if self.brake_armed(self.fd):
            raise Stop("STOP: the brake")
        if self.locked():
            raise Stop("STOP: the screen is locked")
        if node is not None:
            pid = self.safe(node.get_process_id, -1)
            app = self.safe(node.get_application, None)
            apid = self.safe(app.get_process_id, -1) if app is not None else -1
            if pid != self.pid or apid != self.pid:
                raise Stop(f"STOP: the node is not the launched instance's (pid {pid}/{apid}, not {self.pid})")

    def act(self, node, step: int, what: str, fn):
        """gate, then the line written, then the action."""
        self.gate(node)
        line = {"t": time.monotonic(), "n": step, "do": what, "pid": self.pid,
                "id": self.safe(node.get_accessible_id) if node is not None else ""}
        os.write(self.log, (json.dumps(line) + "\n").encode())
        self.actions += 1
        return fn()

    def close(self) -> None:
        os.close(self.log)


class Instance:
    """The launched pid's windows only: its AT-SPI applications and the popups it announces."""

    def __init__(self, pid: int, L):
        self.pid, self.L, self.popups = pid, L, {}
        self._listener = None
        try:
            from gi.repository import Atspi
            self._listener = Atspi.EventListener.new(self._on_showing)
            self._listener.register("object:state-changed:showing")
        except Exception:                                # noqa: BLE001
            self._listener = None

    def _on_showing(self, ev) -> None:
        try:
            src = ev.source
            if self.L._safe(src.get_role_name) != "popup menu" or self.L._safe(src.get_process_id, 0) != self.pid:
                return
            if ev.detail1:
                self.popups[src.path] = src
            else:
                self.popups.pop(src.path, None)
        except Exception:                                # noqa: BLE001
            pass

    def roots(self) -> list:
        if self._listener is not None:
            from gi.repository import GLib
            ctx = GLib.MainContext.default()
            for _ in range(500):
                if not ctx.iteration(False):
                    break
        a11y = self.L.a11y
        return [a for a in a11y.apps() if a11y.app_pid(a) == self.pid] + list(self.popups.values())

    def find(self, t: dict, loc: str, params: dict):
        popups = {id(x) for x in self.popups.values()}
        for app in self.roots():
            shown = id(app) in popups
            for _, n in self.L.a11y.walk(app, limit=20000):
                if self.L.matches(n, t, loc, params) and (shown or self.L.showing(n) or t.get("offscreen_ok")):
                    return n
        return None

    def wait(self, t: dict, loc: str, params: dict, sec: float):
        end = time.monotonic() + sec
        while True:
            n = self.find(t, loc, params)
            if n is not None or time.monotonic() > end:
                return n
            time.sleep(0.2)

    def close(self) -> None:
        if self._listener is not None:
            try:
                self._listener.deregister("object:state-changed:showing")
            except Exception:                            # noqa: BLE001
                pass
            self._listener = None


def _text(node) -> str:
    from gi.repository import Atspi
    if node.get_text_iface() is not None:
        return Atspi.Text.get_text(node, 0, Atspi.Text.get_character_count(node))
    return node.get_name() or ""


def _stop(p: subprocess.Popen, grace: float = 3.0) -> None:
    """The launched instance only, by its own pid."""
    if p.poll() is not None:
        return
    p.send_signal(signal.SIGTERM)
    try:
        p.wait(grace)
    except subprocess.TimeoutExpired:
        p.kill()
        p.wait()


def _display_target(steps: list, i: int):
    """N5: the display a press_each is checked on, the target of the next `read` step."""
    return next((s.get("target") for s in steps[i:] if s.get("do") == "read" and s.get("target")), None)


def run_one(L, proc: dict, params: dict, loc: str, s: dict, brake_fd: int, out: Path, expires: float,
            said=lambda i, st: None) -> dict:
    """One run of `proc` on the desktop `s`; L is lib_run (matches, showing, sub, _press, SETTLE, a11y)."""
    from desk.bench import lib_mode
    res = {"id": proc["id"], "locale": loc, "mode": "real", "steps": [], "ok": False}
    tmp = Path(tempfile.mkdtemp(prefix="prog-", dir=out))
    la = proc["program"]["launch"]
    argv = [la["exe"]] + [L.sub(x, params) for x in la.get("args", [])]
    pre = Watch(-1, brake_fd, out / "actions.jsonl", lib_mode.brake_armed, L._safe)
    p = inst = w = None
    try:
        pre.gate()                                       # before the launch too: brake and lock
        p = subprocess.Popen(argv, env=program_env(s, loc, tmp), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=open(out / "program.log", "wb"), close_fds=True, cwd=str(tmp))
        res["pid"] = p.pid
        inst = Instance(p.pid, L)
        w = Watch(p.pid, brake_fd, out / "actions.jsonl", lib_mode.brake_armed, L._safe)
        t0 = time.monotonic()
        while time.monotonic() - t0 < START_S and not any(L._safe(a.get_child_count, 0) for a in inst.roots()):
            if p.poll() is not None:
                raise Stop("the program ended before its window")
            time.sleep(0.2)
        time.sleep(1.0)
        if time.time() > expires:
            raise Stop("STOP: the record expired before the first step")
        steps = proc["steps"]
        for i, st in enumerate(steps, 1):
            said(i, st)
            rec = {"n": st["n"], "do": st["do"], "class": st["class"]}
            t1 = time.monotonic()
            res["steps"].append(rec)
            tmo = st.get("timeout_s", 10)
            if st["do"] == "press_each":
                seq = L.sub(st["text"], params)
                for ch in seq:
                    if ch not in st["keys_map"]:
                        raise Stop(f"no button for {ch!r}")
                    k = inst.wait(dict(st["target"], id_end=st["keys_map"][ch]), loc, params, tmo)
                    if k is None:
                        raise Stop(f"button for {ch!r} not found in the launched instance")
                    w.act(k, st["n"], f"press {ch}", lambda k=k: L._press(k, "press"))
                    time.sleep(L.SETTLE)
                disp_t = _display_target(steps, i)
                if disp_t is None:
                    raise Stop("real mode: press_each with no display to check (N5)")
                w.gate()
                d = inst.wait(disp_t, loc, params, tmo)
                shown = _text(d) if d is not None else None
                rec["display"] = shown
                if shown is None or echo(shown) != seq:
                    raise Stop(f"STOP: the display shows {str(shown)[:60]!r}, not the expression (N5)")
                rec["via"] = f"press_each x{len(seq)}"
            elif st["do"] in ("press", "read"):
                node = inst.wait(st["target"], loc, params, tmo)
                if node is None:
                    raise Stop("target not found in the launched instance")
                if st["do"] == "press":
                    rec["via"] = w.act(node, st["n"], "press", lambda: L._press(node, "press"))
                    time.sleep(L.SETTLE)
                else:
                    rec["read"] = w.act(node, st["n"], "read", lambda: _text(node))
            elif st["do"] == "wait":
                w.gate()
            else:
                raise Stop(f"real mode: not on the real desktop: {st['do']}")
            ex = st.get("expect") or {}
            if ex.get("present") and inst.wait(ex["present"], loc, params, tmo) is None:
                raise Stop("expected element missing")
            if ex.get("gone"):
                end = time.monotonic() + tmo
                while inst.find(ex["gone"], loc, params) is not None and time.monotonic() < end:
                    time.sleep(0.2)
                if inst.find(ex["gone"], loc, params) is not None:
                    raise Stop("expected element still there")
            rec.update(ok=True, ms=round((time.monotonic() - t1) * 1000))
        res["ok"] = True
    except Exception as e:                               # noqa: BLE001 — Stop or an AT-SPI error: the run ends here
        res["error"] = str(e)[:300]
        if res["steps"]:
            res["steps"][-1].update(ok=False, error=str(e)[:300])
    finally:
        res["actions"] = (w.actions if w is not None else 0)
        for x in (inst, w, pre):
            if x is not None:
                x.close()
        if p is not None:
            _stop(p)
            res["exit"] = p.returncode
        shutil.rmtree(tmp, ignore_errors=True)
    return res


def main(L, a, jobs: list) -> int:
    """lib_run --mode real: check_real passed already. Results in <scratch>/run-*/lib/<tag>.json (the runner's)."""
    import hashlib
    try:
        s = session(os.environ)
    except Stop as e:
        print(f"desk.bench.guard.BenchRefused: {e}", file=sys.stderr)
        return 3
    adopt(s)
    j = jobs[0]
    raw = j["proc_json"].encode()
    if hashlib.sha256(raw).hexdigest() != a.sha256:
        print("desk.bench.guard.BenchRefused: procedure bytes differ from the ones shown", file=sys.stderr)
        return 3
    proc = json.loads(raw)
    Path(a.scratch).mkdir(parents=True, exist_ok=True, mode=0o700)
    out = Path(tempfile.mkdtemp(prefix="run-", dir=a.scratch))
    (out / "lib").mkdir()
    L.a11y.init()
    from gi.repository import Atspi
    Atspi.set_timeout(2000, 15000)
    progress = os.environ.get("N152_PROGRESS")

    def said(i, st):
        if progress:
            with open(progress, "a", encoding="utf-8") as f:
                f.write(json.dumps({"step": i, "of": len(proc["steps"]), "name": str(st.get("say") or st["do"])[:120],
                                    "state": "running"}, ensure_ascii=False) + "\n")
    params = {k: str(v) for k, v in j.get("params", {}).items()}
    r = run_one(L, proc, params, j.get("locale", "it"), s, a.brake_fd, out, a.expires, said)
    (out / "lib" / f"{j.get('tag', 'run')}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1))
    return 0
