# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part C (PRED_N179_C 797fa5d1): a running program's own menus and shortcuts, read from its accessibility tree
on the virtual desktop's bench only (N152; never the owner's session: C854, C858).

Each program runs in Italian, in the bench's HOME, with no crash handler and no core (RLIMIT_CORE 0, KDE_DEBUG): a
crash of the bench never reaches the owner's crash reporter. The menu bar and its submenus are read as they are; a
menu that is still empty (filled when shown) is opened with its own «show menu» action and read, then closed — no item
that is not a submenu is ever activated.

    /usr/bin/python3 -I -B menu_read.py --scratch DIR --programs kcalc,kate,dolphin
Results in DIR/run-*/menus.json: {program: {"items": [{path, keys, role}], "seconds", "opened", ...}}."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from desk.bench import a11y, bench as benchmod  # noqa: E402

ITALIAN = {"LANG": "it_IT.UTF-8", "LC_ALL": "it_IT.UTF-8", "LANGUAGE": "it",
           "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1", "KDE_DEBUG": "1"}      # KDE_DEBUG: no KCrash, no DrKonqi
DUMP = False
NEVER = {"partitionmanager", "systemsettings", "kinfocenter"}            # they ask the system bus (PRED_N179_C)
LEAF_ROLES = {"menu item", "check menu item", "radio menu item"}
CONTAINERS = {"popup menu", "menu"}
BIN = {"kwalletmanager": "kwalletmanager5"}
# Kate leaves its terminal (a fork) unless it blocks; with no document its editor's menus are not there: an empty
# file of the bench HOME, opened and never saved
ARGS = {"kate": ["--block", "{home}/vuoto.txt"]}
SHOW = ("Show Menu", "ShowMenu", "showMenu")                              # Qt's submenu action: opens, never runs
# the bench HOME's settings that only show a menu bar the program hides by default (Dolphin's hamburger menu)
RC = {"dolphinrc": "[MainWindow]\nMenuBar=Enabled\n", "konsolerc": "[MainWindow]\nMenuBar=Enabled\n",
      "okularrc": "[MainWindow]\nMenuBar=Enabled\n", "gwenviewrc": "[MainWindow]\nMenuBar=Enabled\n"}


def _safe(f, default=""):
    try:
        return f()
    except Exception:                                   # noqa: BLE001 — a node that just went away
        return default


def keys_of(node) -> str:
    """The shortcut AT-SPI gives for the node's first action («mnemonic;sequence;shortcut», each part optional)."""
    a = _safe(node.get_action_iface, None)
    if a is None:
        return ""
    return _safe(lambda: a.get_key_binding(0) or "", "")


def _kids(node) -> list:
    out = []
    for i in range(_safe(node.get_child_count, 0)):
        c = _safe(lambda: node.get_child_at_index(i), None)
        if c is not None:
            out.append(c)
    return out


def _show(node, opened: list) -> bool:
    """Open an empty submenu with its own «show menu» action (never «Press»: that would run a leaf)."""
    a = _safe(node.get_action_iface, None)
    if a is None:
        return False
    for i in range(_safe(a.get_n_actions, 0)):
        if _safe(lambda: a.get_action_name(i)) in SHOW:
            _safe(lambda: a.do_action(i), False)
            opened.append(_safe(node.get_name))
            time.sleep(0.4)
            return True
    return False


def _actions(node) -> list:
    a = _safe(node.get_action_iface, None)
    return [] if a is None else [_safe(lambda: a.get_action_name(i)) for i in range(_safe(a.get_n_actions, 0))]


def _filled(node) -> bool:
    """A submenu item's popup (Qt: item › popup menu › items) has items."""
    return any(_safe(c.get_child_count, 0) for c in _kids(node)) or \
        any(_safe(c.get_role_name) in LEAF_ROLES for c in _kids(node))


def read_menu(node, path: list, out: list, opened: list, depth: int = 0) -> None:
    """Every leaf under a menu node: its path (menu › … › item), its shortcut, its role."""
    if depth > 8:
        return
    for c in _kids(node):
        role, name = _safe(c.get_role_name), (_safe(c.get_name) or "").strip()
        if role == "separator":
            continue
        if role in CONTAINERS:                          # the popup itself: no step of the path
            read_menu(c, path + ([name] if role == "menu" and name else []), out, opened, depth + 1)
        elif any(x in SHOW for x in _actions(c)) or _safe(c.get_child_count, 0):     # a submenu item
            if not _filled(c):
                _show(c, opened)
            read_menu(c, path + [name] if name else path, out, opened, depth + 1)
        elif role in LEAF_ROLES and name:
            out.append({"path": path + [name], "keys": keys_of(c), "role": role})


def binary(program: str) -> str:
    """The program's own executable, in the system's folders only (never a PATH of the caller)."""
    name = BIN.get(program, program)
    return next((f"{d}/{name}" for d in ("/usr/bin", "/usr/games") if os.access(f"{d}/{name}", os.X_OK)), "")


def menubars(app) -> list:
    return [n for _, n in a11y.walk(app, limit=20000) if _safe(n.get_role_name) == "menu bar"]


def app_of(pid: int, timeout: float = 40.0):
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        app = next((a for a in a11y.apps() if a11y.app_pid(a) == pid and a.get_child_count()), None)
        if app is not None:
            time.sleep(2.0)                             # the menus are built after the window
            return app
        time.sleep(0.3)
    return None


def read_program(b, program: str) -> dict:
    t0 = time.monotonic()
    argv = [binary(program), *[x.format(home=b.desc["home"]) for x in ARGS.get(program, [])]]
    p = b.procs.start(program, argv, b.wenv(**ITALIAN), stdout=b.out(program), stderr=-2)
    res = {"program": program, "pid": p.pid, "items": [], "opened": []}
    try:
        app = app_of(p.pid)
        if app is None:
            res["error"] = "no accessible window"
            return res
        bars = menubars(app)
        res["menubars"] = len(bars)
        if DUMP:                                        # development only: the bar's subtree as it is
            res["dump"] = [(d, i, _safe(lambda: [n.get_action_iface().get_action_name(k) for k in
                            range(n.get_action_iface().get_n_actions())], []))
                           for bar in bars[:1] for d, n in a11y.walk(bar, limit=400) for i in [a11y.info(n)]]
        for bar in bars[:1]:
            read_menu(bar, [], res["items"], res["opened"])
        res["alive"] = p.poll() is None
    finally:
        b.procs.stop_one(p)
        res["rc"] = p.returncode
        res["seconds"] = round(time.monotonic() - t0, 1)
    return res


def inner(a) -> int:
    base = Path(os.environ["N152_BENCH"])
    b = benchmod.Bench(base)
    out = {"programs": {}}
    f = base / "menus.json"
    try:
        out["up"] = b.up()
        for prog in [x for x in a.programs.split(",") if x]:
            if prog in NEVER or not binary(prog):
                out["programs"][prog] = {"skipped": True}
                continue
            try:
                out["programs"][prog] = read_program(b, prog)
            except Exception as e:                       # noqa: BLE001 — said, the next program still read
                out["programs"][prog] = {"error": f"{type(e).__name__}: {e}"}
            f.write_text(json.dumps(out, ensure_ascii=False, indent=1))
            b.check_real()
    except Exception as e:                               # noqa: BLE001
        out["fatal"] = f"{type(e).__name__}: {e}"
    finally:
        try:
            out["down"] = b.down()
        except Exception as e:                           # noqa: BLE001
            out["down"] = str(e)
        f.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if "fatal" not in out else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scratch", required=True)
    ap.add_argument("--programs", default="kcalc,kate,dolphin")
    ap.add_argument("--inside", action="store_true")
    ap.add_argument("--dump", action="store_true")
    a = ap.parse_args()
    if a.inside:
        global DUMP
        DUMP = a.dump
        return inner(a)
    for k in ("N152_WINDOWED", "N152_PROGRESS"):        # never a window on the owner's desktop
        os.environ.pop(k, None)
    import resource                                      # C858: a bench crash leaves no core for the owner's DrKonqi
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    desc = benchmod.prepare(Path(a.scratch))
    cfg = Path(desc["home"]) / ".config"
    for name, text in RC.items():
        (cfg / name).write_text(text)
    (Path(desc["home"]) / "vuoto.txt").write_text("")
    argv = ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "--inside", "--programs", a.programs,
            "--scratch", a.scratch] + (["--dump"] if a.dump else [])
    return benchmod.reexec_inside(desc, argv)


if __name__ == "__main__":
    sys.exit(main())
