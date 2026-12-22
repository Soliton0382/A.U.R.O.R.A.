# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 5: a free plan on the virtual desktop (the runner's side of plan_r / plan_record; design v2 F2, F10).

One plan session, inside the bench (dbus-run-session, the owner's uid, the window the runner draws):
  1. start the app root named (its executable, from the runner's signed open), find it on AT-SPI;
  2. read its table → WORK/table-0.json {exe, pid, frame, raw}: the runner hands it to root (table_put), root numbers it;
  3. wait for WORK/plan-0.json (written by the runner only after it checked root's plan_record) or OPEN_S;
  4. run the approved lines, each one F2's contract: the element found again by its FULL identity and box
     (element_table.find/stale), no new layer (menu, dialog) since the table was read, its class recomputed live and
     never above the approved one, version 1's policy again; waits ≤ 30 s in all, the whole run ≤ run_s;
     no replanning: the first doubt stops the plan AND the session;
  5. WORK/result-0.json {state, why, said}; the table read again becomes WORK/table-1.json, the next plan's (owner,
     18 Dec: plans in a row in one session), up to MAX_PLANS; WORK/end.json says how the session ended.

execute() is the contract alone (no AT-SPI: fake reads and actions in the tests); main() is the bench glue.

    python3 -I -B lib_plan.py --scratch DIR --work WORK --exe /usr/bin/kate [--open-s 180]
The brake is the runner's: it stops this process as soon as root closes its end (as for lib_run).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from desk import act_commands, act_risk, element_table, plan_summary  # noqa: E402

V1_WAIT_MS = act_risk.V1_MAX_WAIT_MS                      # 30 s of waiting in one plan, again here (F10)
RUN_S = 120
SETTLE = 0.25
OPEN_S = 180                                              # waiting for the next approved plan, at most
MAX_PLANS = 5                                             # plans in a row in one session
ELEMENT_VERBS = ("press", "focus", "type")


class Stop(Exception):
    """The first doubt: the plan stops here, nothing after it runs."""


def commands(lines) -> list[tuple[act_commands.Command, dict]]:
    """The record's canonical lines parsed again; each must parse and print back to itself (nothing lost or added)."""
    if not isinstance(lines, list) or not lines:
        raise Stop("no lines")
    out = []
    for ln in lines:
        if not isinstance(ln, dict) or not isinstance(ln.get("cmd"), str):
            raise Stop("a malformed line")
        c = act_commands.parse_line(ln["cmd"])
        if not isinstance(c, act_commands.Command) or plan_summary.canonical(c) != ln["cmd"]:
            raise Stop(f"a line that does not read back: {ln['cmd'][:60]}")
        if ln.get("class") not in act_risk.ORDER:
            raise Stop("a line with no class")
        out.append((c, ln))
    return out


class _One:
    """A table of one element (what act_risk.classify and v1_refusal ask: .get(n))."""

    def __init__(self, n: int, el: dict):
        self.n, self.el = n, el

    def get(self, n):
        return self.el if n == self.n else None


def execute(lines, table, read, act, *, run_s: float = RUN_S, clock=time.monotonic, sleep=time.sleep,
            tell=lambda m: None, braked=lambda: False) -> dict:
    """Run the approved lines on `table` (the runner's own copy, its digest equal to root's). read() → (raw, nodes) of
    the app now; act(cmd, node) does one press/focus/type. Returns {"state": "done"|"stopped", "why", "said"}."""
    said: list[str] = []
    try:
        cmds = commands(lines)
    except Stop as e:
        return {"state": "stopped", "why": str(e), "said": said}
    start, waited = clock(), 0
    layers0 = {el.get("layer") for el in table.elements.values() if el.get("layer")}
    try:
        for i, (cmd, ln) in enumerate(cmds, 1):
            if why := braked():
                raise Stop(why if isinstance(why, str) else "the brake")
            if clock() - start > run_s:
                raise Stop(f"longer than {run_s:g} s")
            tell({"step": i, "of": len(cmds), "name": ln["cmd"][:120], "state": "running"})
            if cmd.verb == "wait":
                waited += cmd.amount
                if waited > V1_WAIT_MS:
                    raise Stop(f"more than {V1_WAIT_MS // 1000} s of waiting")
                sleep(cmd.amount / 1000)
                continue
            if cmd.verb in ("say", "done"):
                said.append(cmd.text[:act_commands.MAX_SAY_CHARS])
                if cmd.verb == "done":
                    break
                continue
            if cmd.verb not in ELEMENT_VERBS:                    # key, scroll: not run in version 1
                raise Stop(f"«{cmd.verb}» is not run in version 1")
            old = table.get(cmd.element)
            if old is None or list(element_table.identity(old)) != ln.get("identity"):
                raise Stop(f"#{cmd.element}: not the element root approved")
            raw, nodes = read()
            if not isinstance(raw, list) or len(nodes) != len(raw):
                raise Stop("the app could not be read again")
            new = {e.get("layer") for e in raw if isinstance(e, dict) and e.get("layer")} - layers0
            if new:
                raise Stop(f"a new {', '.join(sorted(map(str, new)))} appeared: the plan was not made for it")
            hit = element_table.find(old, raw)
            if hit is None:                                      # say what changed: the one at its place, or by name
                near = [e for e in raw if isinstance(e, dict) and all(
                    isinstance(e.get(k), int) and abs(e[k] - old[k]) <= 4 for k in ("x", "y", "w", "h"))] or \
                       [e for e in raw if isinstance(e, dict) and element_table.identity(e)[:2] ==
                        element_table.identity(old)[:2]]
                why = element_table.stale(old, near[0]) if len(near) == 1 else ""
                raise Stop(f"#{cmd.element}: {why or 'the element is gone (or is not the only one alike)'}")
            if why := element_table.stale(old, hit):
                raise Stop(f"#{cmd.element}: {why}")
            live = _One(cmd.element, {**old, **{k: v for k, v in hit.items() if k != "value"}})
            cls, reason = act_risk.classify(cmd, live)
            if act_risk.ORDER.index(cls) > act_risk.ORDER.index(ln["class"]):
                raise Stop(f"#{cmd.element}: now «{cls}» ({reason}), approved «{ln['class']}»")
            if why := act_risk.v1_refusal(cmd, live):
                raise Stop(f"#{cmd.element}: {why}")
            node = next((nodes[k] for k, e in enumerate(raw) if e is hit), None)
            if node is None:
                raise Stop(f"#{cmd.element}: no node to act on")
            act(cmd, node)
            sleep(SETTLE)
    except Stop as e:
        return {"state": "stopped", "why": str(e)[:200], "said": said}
    except Exception as e:                                       # noqa: BLE001 — an action that failed stops too
        return {"state": "stopped", "why": f"{type(e).__name__}: {e}"[:200], "said": said}
    return {"state": "done", "said": said}


# ---- the bench glue (AT-SPI; live only on the virtual desktop) ------------------------------------------------------
def _act(cmd, node) -> None:
    from gi.repository import Atspi
    from desk.bench import lib_run
    if cmd.verb == "press":
        lib_run._press(node, "press")
    elif cmd.verb == "focus":
        Atspi.Component.grab_focus(node)
    elif cmd.verb == "type":                                     # no keys in version 1: the field's text set
        e = node.get_editable_text_iface()
        if e is None or not e.set_text_contents(cmd.text):
            raise RuntimeError("the field did not take the text")
        time.sleep(SETTLE)                                       # live try 18 Dec: Kate's editor answered «yes» and
        n = Atspi.Text.get_character_count(node)                 # kept nothing: read back, never trust the «yes»
        if Atspi.Text.get_text(node, 0, n) != cmd.text:
            raise RuntimeError("the field said yes but does not hold the text")


def on_window(raw: list, frame) -> list:
    """The elements whose centre is on the window, at most element_table.MAX_INPUT: the exact list the runner keeps
    and root numbers (both build the same table from it)."""
    fx, fy, fw, fh = frame
    keep = [e for e in raw if isinstance(e, dict) and all(isinstance(e.get(k), int) for k in ("x", "y", "w", "h"))
            and fx <= e["x"] + e["w"] // 2 < fx + fw and fy <= e["y"] + e["h"] // 2 < fy + fh]
    return keep[:element_table.MAX_INPUT]


POINTER_WINDOW_ROLES = ("frame",)                       # the app's main window; dialogs and menus not yet (review #9)


def _top_window_role(node) -> str | None:
    """The role of the top-level window holding `node` (the child of the application), or None if unreadable."""
    try:
        cur, seen = node, 0
        while seen < 64:
            parent = cur.get_parent()
            if parent is None:
                return None
            if parent.get_role_name() == "application":
                return cur.get_role_name()
            cur, seen = parent, seen + 1
    except Exception:                                   # noqa: BLE001 — unreadable = not allowed
        return None
    return None


from desk.bench.lib_plan_real import REAL_NAMES, Gate, _Desktop, _on_top_at, app_env, empty_only  # noqa: E402,F401


def _pointer_act(ptr, a11y_table, kwin, pid: int, gate=lambda: ""):
    """press: the pointer glides to the element's centre and clicks; type and focus: it glides there and clicks first
    (the field takes the focus), then the action as without a pointer. Live try 18 Dec: under Wayland AT-SPI gives
    boxes relative to the window (the frame read [0, 0, 800, 533]) and the click landed elsewhere, the plan said
    «done»: the centre is moved by the app window's client origin (KWin's reader, by pid), and the cursor is read
    back from KWin before the click — not on the target (± 2 px) = stop, no click."""
    def origin() -> tuple[float, float]:
        got, _ = kwin.read()
        wins = [w for w in (got or {}).get("windows", []) if w.get("pid") == pid and w.get("normal") and w.get("client")]
        if len(wins) != 1:
            raise RuntimeError(f"the app's window not found once on the desktop ({len(wins)})")
        return float(wins[0]["client"][0]), float(wins[0]["client"][1])

    def brake(sent) -> None:
        """Owner, 18 Dec (before his own desktop): moving the mouse stops the plan. KWin's cursor must be on one of
        the points this glide sent (± 2 px, KWin may lag a few steps); anywhere else, a hand moved it."""
        got, _ = kwin.read()
        cur = (got or {}).get("cursor") or {}
        cx, cy = cur.get("x", -1e9), cur.get("y", -1e9)
        if not any(abs(cx - px) <= 2 and abs(cy - py) <= 2 for px, py in sent):
            raise RuntimeError(f"the cursor is at ({cx}, {cy}), off the path it was sent along — someone moved the "
                               "mouse: stopped, no click")

    def act(cmd, node) -> None:
        if cmd.verb in ("press", "type") and _top_window_role(node) not in POINTER_WINDOW_ROLES:
            # review 18 Dec #9: boxes in a dialog or a menu are relative to THEIR window, the origin read is the main
            # window's: the click would land elsewhere. Refused until the per-window origin is solved.
            raise RuntimeError("with the mouse only in the app's main window in this version (not a dialog or a menu)")
        if cmd.verb not in ("press", "type"):
            # C1016 (review, 18 Dec): «focus» is classed «legge» and passes v1_refusal with no name check; a click
            # for it would be an unreviewed press. Only press and type move and click; anything else as without it.
            _act(cmd, node)
            return
        try:
            from gi.repository import Atspi
            coord = Atspi.CoordType.WINDOW
        except ImportError:                              # the unit tests' fake nodes (no gi in the venv)
            coord = "window"
        box = a11y_table._box(node, coord)
        if box is None:
            raise RuntimeError("the element has no box in its window")
        ox, oy = origin()
        x, y = ox + box[0] + box[2] / 2, oy + box[1] + box[3] / 2
        ptr.glide(x, y, watch=brake)
        time.sleep(0.15)                                 # a beat on the target: seen before the click
        got, _ = kwin.read()
        cur = (got or {}).get("cursor") or {}
        if abs(cur.get("x", -1e9) - x) > 2 or abs(cur.get("y", -1e9) - y) > 2:
            raise RuntimeError(f"the cursor is at ({cur.get('x')}, {cur.get('y')}), not on the target ({x:.0f}, {y:.0f})"
                               " — someone moved the mouse: stopped, no click")
        if why := _on_top_at(got, x, y, pid):           # the same read as the cursor: one picture of the screen
            raise RuntimeError(why + ": stopped, no click")
        if why := gate():                               # the brake and the lock once more, right before the button
            raise RuntimeError(why + ": stopped, no click")
        ptr.click()
        if cmd.verb == "type":
            time.sleep(SETTLE)
            _act(cmd, node)
    return act


def _write(path: Path, obj) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False))
    os.replace(tmp, path)


def inner(a) -> int:
    from desk.app import a11y_table
    from desk.bench import a11y, bench as benchmod
    work = Path(a.work)
    b = _Desktop(work) if getattr(a, "target", "virtual") == "desktop" else benchmod.Bench(os.environ["N152_BENCH"])
    closing: list = []                                  # review 18 Dec #7: the grant ends with the session, always
    try:
        b.up()
        from gi.repository import Atspi
        a11y.init()
        Atspi.set_timeout(2000, 15000)
        env = b.wenv(LANG="it_IT.UTF-8", LC_ALL="it_IT.UTF-8", LANGUAGE="it", QT_LINUX_ACCESSIBILITY_ALWAYS_ON="1")
        before = {a11y.app_pid(x) for x in a11y.apps()}
        real = getattr(a, "target", "virtual") != "virtual"
        env, cwd = app_env(env, work, real, str(Path(b.desc["home"])))
        p = b.procs.start("plan-app", [a.exe], env, stdout=b.out("plan"), stderr=-2, cwd=cwd)
        pid, t0 = None, time.monotonic()
        while pid is None and time.monotonic() - t0 < 30:          # the app's own process (Kate re-launches itself)
            for x in a11y.apps():
                q = a11y.app_pid(x)
                if q not in before and x.get_child_count() and os.path.realpath(f"/proc/{q}/exe") == a.exe:
                    pid = q
            time.sleep(0.3)
        if pid is None:
            _write(work / "end.json", {"state": "stopped", "why": "the app did not appear"})
            return 0
        if isinstance(b, _Desktop):
            b.pid = pid                                 # closed at the end: this session's app, by its pid only
        time.sleep(1.0)
        got = a11y_table.read_live(pid)
        if got is None or got[2] is None:
            _write(work / "end.json", {"state": "stopped", "why": "the app has no window to read"})
            return 0
        frame, raw = list(got[2]), on_window(got[1], got[2])
        act = _act
        gate = Gate(getattr(a, "brake_fd", -1), lock=getattr(a, "target", "virtual") != "virtual")
        if a.pointer:                                   # owner, 18 Dec: the pointer seen moving (bench first)
            from desk.bench import ei_input
            portal = ei_input.Portal()
            if getattr(a, "target", "virtual") == "virtual":
                from desk.bench.p4_measure import approve   # the bench's consent clicker, on the bench's portal only
                fd = portal.connect(approve, timeout=20, devices=ei_input.OEFFIS_POINTER)
            else:                                       # review 18 Dec #1: on a real desktop the owner consents,
                fd = portal.connect(None, timeout=60, devices=ei_input.OEFFIS_POINTER)   # never Aurora
            closing.append(portal.close)
            ptr = ei_input.Pointer(fd)
            closing.insert(0, ptr.close)
            if not ptr.ready(10):
                _write(work / "end.json", {"state": "stopped", "why": "the pointer is not ready"})
                return 0
            from desk.bench.kwin_scripts import KWinScripts
            act = _pointer_act(ptr, a11y_table, KWinScripts(work / "kwin"), pid, gate)

        if real:
            act = empty_only(act, a11y_table._value)

        def read():
            nodes: list = []
            r = a11y_table.read_live(pid, nodes=nodes)
            return (r[1], nodes) if r is not None else (None, [])
        progress = work / "progress.jsonl"

        def tell(m):
            with open(progress, "a", encoding="utf-8") as f:
                f.write(json.dumps(m, ensure_ascii=False) + "\n")
        k, end_state = 0, {"state": "done", "why": "the session's last plan"}
        while True:                                     # plans in a row: each on the table the one before left
            _write(work / f"table-{k}.json", {"exe": a.exe, "pid": pid, "frame": frame, "raw": raw})
            plan_f, end = work / f"plan-{k}.json", time.monotonic() + a.open_s
            while not plan_f.exists() and time.monotonic() < end:
                time.sleep(0.3)
            if not plan_f.exists():
                end_state = {"state": "stopped" if k == 0 else "done",
                             "why": "no approved plan in time" if k == 0 else "no further plan"}
                break
            plan = json.loads(plan_f.read_text(encoding="utf-8"))
            table = element_table.build(Path(a.exe).name, pid, tuple(frame), raw)
            out = execute(plan["lines"], table, read, act, run_s=min(float(plan.get("run_s", RUN_S)), RUN_S), tell=tell,
                          braked=gate)
            _write(work / f"result-{k}.json", out)
            if out["state"] != "done":                  # a doubt ends the session, not only the plan
                end_state = {"state": "stopped", "why": out.get("why", "")}
                break
            after = a11y_table.read_live(pid)
            if after is None or after[2] is None:
                end_state = {"state": "stopped", "why": "the app has no window any more"}
                break
            frame, raw, k = list(after[2]), on_window(after[1], after[2]), k + 1
            if k >= MAX_PLANS:
                break
        _write(work / "end.json", end_state)
        b.procs.stop_one(p)
    finally:
        for close in closing:
            try:
                close()
            except Exception:                           # noqa: BLE001 — every close is tried
                pass
        b.down()
    return 0


def main() -> int:
    from desk.bench import bench as benchmod
    ap = argparse.ArgumentParser()
    ap.add_argument("--scratch", default=str(benchmod.default_scratch()))
    ap.add_argument("--work", required=True)
    ap.add_argument("--exe", required=True)
    ap.add_argument("--open-s", type=float, default=OPEN_S)
    ap.add_argument("--inside", action="store_true")
    ap.add_argument("--pointer", action="store_true", help="act with the pointer (libei), seen moving")
    ap.add_argument("--brake-fd", type=int, default=-1, help="root's brake descriptor, read before every action")
    ap.add_argument("--target", choices=("virtual", "desktop"), default="virtual")
    a = ap.parse_args()
    if a.inside or a.target == "desktop":            # the owner's desktop: no bench to bring up, no re-exec
        try:
            return inner(a)
        except RuntimeError as e:                       # its addresses missing: said, nothing touched
            Path(a.work).mkdir(parents=True, exist_ok=True)
            _write(Path(a.work) / "end.json", {"state": "stopped", "why": str(e)[:300]})
            return 0
    desc = benchmod.prepare(Path(a.scratch))
    argv = ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "--inside", "--work", str(Path(a.work)),
            "--exe", a.exe, "--open-s", str(a.open_s), *(["--pointer"] if a.pointer else [])]
    return benchmod.reexec_inside(desc, argv)


if __name__ == "__main__":
    sys.exit(main())
