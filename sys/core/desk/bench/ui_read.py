# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part D (PRED_N179_D 2c39bd66): what a running program shows outside its menu bar — its context menus, its
toolbars and window buttons, its settings pages — read from its accessibility tree on the virtual desktop's bench
only (N152; never the owner's session: C854, C858).

Read-only on the program:
- toolbars and buttons: name, tooltip, shortcut as the tree gives them; no button is pressed;
- context menus: the keyboard's Menu key on the main view (and on its first item, selected, where the view has a
  selection), the popup read as menu_read reads a menu (submenus opened with their own «show menu»), then Esc;
- settings: the menu bar's «Configura <program>…» item is the only one activated (it opens a dialog, it changes
  nothing); the dialog's pages are selected one by one in its page list (a selection, not a change), every option's
  label read, then the dialog is closed with its Cancel button or Esc — never OK, never Apply.
The program runs as in menu_read: Italian, the bench HOME, RLIMIT_CORE 0, KDE_DEBUG (no crash handler).

    /usr/bin/python3 -I -B ui_read.py --scratch DIR --programs kcalc,kate,dolphin
Results in DIR/run-*/ui.json: {program: {"toolbar": [...], "context": [...], "settings": [...], "seconds", ...}}."""
import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from desk.bench import a11y, bench as benchmod, menu_read as mr  # noqa: E402

BUTTONS = {"button", "push button", "push button menu", "toggle button", "check box"}     # Qt 6's roles (measured)
OPTION_ROLES = {"check box", "radio button"}
FIELDS = {"combo box", "spin button", "slider", "text", "entry"}
LISTS = {"list", "table", "tree table", "tree", "list box"}
VIEWS = {"terminal", "text", "document frame", "document text", "document web", "list", "table", "tree table",
         "tree", "canvas", "drawing area", "image", "layered pane"}
VIEWS_ORDER = ("terminal", "document frame", "document web", "document text", "text", "list", "table", "tree table",
               "tree", "canvas", "drawing area", "image", "layered pane")
CANCEL = ("Annulla", "Cancel", "Chiudi", "Close")              # the only buttons ever pressed in a settings dialog
NEVER_PRESS = {"OK", "Ok", "Applica", "Apply", "Predefiniti", "Valori predefiniti", "Defaults", "Ripristina", "Reset"}
SKIP_CONFIG = ("scorciatoie", "barre degli strumenti", "notifiche", "lingua", "shortcuts", "toolbars")
MENU_KEY = 127                                                 # evdev KEY_COMPOSE: Qt's Key_Menu
NUMBERS = {"zero", "uno", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove"}
_safe = mr._safe
# a text field's own menu (Qt's QLineEdit/QTextEdit): not the program's, never kept
GENERIC = {"Annulla", "Rifai", "Taglia", "Copia", "Incolla", "Elimina", "Seleziona tutto", "Pulisci",
           "Inserisci carattere di controllo Unicode", "Inverti la direzione del testo"}


def _st(node, name: str) -> bool:
    from gi.repository import Atspi
    s = _safe(node.get_state_set, None)
    return bool(s and s.contains(getattr(Atspi.StateType, name)))


def _desc(node) -> str:
    return (_safe(node.get_description) or "").strip()


# ---- toolbars and window buttons ----------------------------------------------------------------------------------
def toolbars(app) -> list:
    """Every toolbar's buttons (name, tooltip, keys), then the main window's own buttons outside any toolbar (KCalc's
    keys: the digits left out). Nothing is pressed."""
    out, seen = [], set()
    for _, n in a11y.walk(app, limit=20000):
        if _safe(n.get_role_name) != "tool bar":
            continue
        bar = (_safe(n.get_name) or "").strip() or "Barra degli strumenti"
        for _, b in a11y.walk(n, limit=400):
            name = (_safe(b.get_name) or "").strip()
            if _safe(b.get_role_name) in BUTTONS and name and (bar, name) not in seen:
                seen.add((bar, name))
                out.append({"path": [f"Barra «{bar}»", name], "keys": mr.keys_of(b), "tip": _desc(b), "src": "barra"})
    names = {x["path"][-1] for x in out}
    for w in _windows(app)[:1]:
        for _, n in a11y.walk(w, limit=20000):
            name = (_safe(n.get_name) or "").strip()
            if _safe(n.get_role_name) in BUTTONS - {"check box"} and _st(n, "SHOWING") and len(name) > 1 and \
                    name.lower() not in NUMBERS and name not in names:
                names.add(name)
                out.append({"path": ["Pulsanti della finestra", name], "keys": mr.keys_of(n), "tip": _desc(n),
                            "src": "barra"})
    return out


# ---- context menus ------------------------------------------------------------------------------------------------
class Popups:
    """The popups the program announces (Qt leaves a popup window out of the application's children: it is found
    only by its «showing» event, as lib_real's Task finds them)."""

    def __init__(self):
        from gi.repository import Atspi
        self.pid, self.shown = 0, {}
        self._l = Atspi.EventListener.new(self._on)
        self._l.register("object:state-changed:showing")

    def _on(self, ev) -> None:
        src = _safe(lambda: ev.source, None)
        if src is None or _safe(src.get_role_name) != "popup menu" or _safe(src.get_process_id, 0) != self.pid:
            return
        if ev.detail1:
            self.shown[_safe(lambda: src.path)] = src
        else:
            self.shown.pop(_safe(lambda: src.path), None)

    def now(self) -> list:
        from gi.repository import GLib
        ctx = GLib.MainContext.default()
        for _ in range(500):
            if not ctx.iteration(False):
                break
        return [n for n in self.shown.values() if _st(n, "SHOWING") and not _inside_bar(n)]

    def close(self) -> None:
        _safe(lambda: self._l.deregister("object:state-changed:showing"))


POP: dict = {}


def _popups(app) -> list:
    return POP["p"].now() if "p" in POP else []


def _inside_bar(node) -> bool:
    for _ in range(12):
        node = _safe(node.get_parent, None)
        if node is None:
            return False
        if _safe(node.get_role_name) == "menu bar":
            return True
    return False


def _focused(app):
    return next((n for _, n in a11y.walk(app, limit=20000) if _st(n, "FOCUSED")), None)


def _area(node) -> int:
    from gi.repository import Atspi
    c = _safe(node.get_component_iface, None)
    r = _safe(lambda: c.get_extents(Atspi.CoordType.WINDOW), None) if c is not None else None
    return max(r.width, 0) * max(r.height, 0) if r is not None else 0


def main_view(app):
    """The main window's widest showing view of the first kind found (Kate's editor, Dolphin's file list, Konsole's
    terminal); a layered pane only when nothing else is."""
    best = {}
    for w in _windows(app)[:1]:
        for _, n in a11y.walk(w, limit=20000):
            role = _safe(n.get_role_name)
            if role in VIEWS and _st(n, "SHOWING") and not _inside_bar(n):
                a = _area(n)
                if a > best.get(role, (0, None))[0]:
                    best[role] = (a, n)
    for role in VIEWS_ORDER:
        if role in best and best[role][0] >= 40000:     # at least 200 × 200: not a field nor a side panel
            return best[role][1]
    return max(best.values(), key=lambda x: x[0])[1] if best else None


def focus(node) -> bool:
    c = _safe(node.get_component_iface, None)
    ok = bool(_safe(lambda: c.grab_focus(), False)) if c is not None else False
    time.sleep(0.4)
    return ok


def context(app, kb, where: str) -> list:
    """The Menu key (then Shift+F10) on what has the focus; the popup's leaves, then Esc until no popup is left."""
    kb.key(MENU_KEY, True)
    kb.key(MENU_KEY, False)
    time.sleep(1.2)
    if not _popups(app):
        kb.tap("Shift", "F10")
        time.sleep(1.2)
    out, opened = [], []
    for pop in _popups(app)[:1]:
        raw = []
        mr.read_menu(pop, [], raw, opened)
        if {x["path"][-1].split("\t")[0].strip() for x in raw} <= GENERIC:
            continue
        out += [{"path": [where] + x["path"], "keys": x["keys"], "src": "contesto"} for x in raw]
    for _ in range(4):
        if not _popups(app):
            break
        kb.tap("Esc")
        time.sleep(0.4)
    return out


def select_first(view) -> str:
    """The view's first item selected (a selection: nothing changes); its name, or «» with no selection."""
    sel = _safe(view.get_selection_iface, None)
    if sel is None or not _safe(view.get_child_count, 0):
        return ""
    if not _safe(lambda: sel.select_child(0), False):
        return ""
    time.sleep(0.5)
    return (_safe(lambda: view.get_child_at_index(0).get_name()) or "?").strip()


# ---- settings pages -----------------------------------------------------------------------------------------------
def config_item(bar, program: str = ""):
    """The «Configura <program>…» leaf of the menu bar's Impostazioni menu (not shortcuts, toolbars, notifications,
    language; never a plugin's «Configura…» elsewhere); the one naming the program first (Okular's, not its
    «Configura backend…»)."""
    found = []
    for top in mr._kids(bar):
        if (_safe(top.get_name) or "").strip() not in ("Impostazioni", "Settings"):
            continue
        for _, n in a11y.walk(top, limit=4000):
            name = (_safe(n.get_name) or "").strip()
            low = name.lower()
            if _safe(n.get_role_name) == "menu item" and low.startswith(("configura ", "configure ")) and \
                    name.endswith(("…", "...")) and not any(w in low for w in SKIP_CONFIG):
                found.append((program[:4] not in low.replace(" ", ""), n))
    return min(found, key=lambda x: x[0])[1] if found else None


def _windows(app) -> list:
    return [w for w in (_safe(lambda i=i: app.get_child_at_index(i), None) for i in range(_safe(app.get_child_count, 0)))
            if w is not None]


def _showing_walk(node, depth: int = 0, limit: int = 8000, stop=LISTS | {"combo box"}):
    """(depth, node) over the showing part of a subtree: a hidden page or tab is never entered; a list's, a table's
    or a combo box's rows (data, or the choices of a field) never read."""
    stack, seen = [(depth, node)], 0
    while stack and seen < limit:
        d, n = stack.pop()
        seen += 1
        yield d, n
        if _safe(n.get_role_name) in stop:
            continue
        kids = [c for c in mr._kids(n) if _st(c, "SHOWING")]
        stack.extend((d + 1, c) for c in reversed(kids))


def options(dlg) -> list:
    """The shown page's options: a box's own name (with the field's label before it, «Dimensione della cartella:»),
    a field's label; the group box it sits in, by ancestry."""
    out, field, groups = [], "", []
    for d, n in _showing_walk(dlg):
        role, name = _safe(n.get_role_name), (_safe(n.get_name) or "").strip()
        while groups and groups[-1][0] >= d:
            groups.pop()
        group = groups[-1][1] if groups else ""
        if role in ("panel", "grouping") and name:
            groups.append((d, name))
        elif role == "label" and name:
            field = name if name.rstrip().endswith(":") else field
        elif role in OPTION_ROLES and name:
            out.append({"label": name, "field": field.rstrip(": ") if role == "radio button" else "", "kind": role,
                        "group": group})
        elif role in FIELDS and (role != "combo box" and name or field):
            out.append({"label": (field if role == "combo box" else name or field).rstrip(": "), "field": "",
                        "kind": role, "group": group})
    return out


def _page_list(dlg):
    """The dialog's page list (KPageDialog: a showing list or tree of 2–60 pages, never a combo box's list)."""
    for _, n in _showing_walk(dlg, limit=4000):
        if _safe(n.get_role_name) in LISTS and _safe(n.get_selection_iface, None):
            kids = [c for c in mr._kids(n) if _safe(c.get_role_name) in ("list item", "tree item", "table cell")]
            if 2 <= len(kids) <= 60:
                return n, kids
    return None, []


def _tabs(dlg) -> list:
    return [n for _, n in _showing_walk(dlg, limit=4000) if _safe(n.get_role_name) == "page tab list"]


def _close(app, dlg, kb, log: list) -> bool:
    """The dialog's own Cancel (its button row, near the top of its tree: never a page's «Chiudi»), else Esc."""
    near = [(d, (_safe(n.get_name) or "").strip(), n) for d, n in a11y.walk(dlg, limit=8000)
            if d <= 3 and _safe(n.get_role_name) in ("button", "push button")]
    pick = next((x for want in CANCEL for x in near if x[1] == want), None)
    if pick is not None and pick[1] not in NEVER_PRESS:
        a11y.do_action(pick[2], ("Press",))
        log.append(f"pressed {pick[1]}")
    else:
        kb.tap("Esc")
        log.append("Esc")
    time.sleep(0.8)
    return not any(_safe(w.get_name) == _safe(dlg.get_name) for w in _windows(app) if _st(w, "SHOWING"))


def _read_tabs(dlg, base: list, out: list) -> None:
    """The shown page, then each of its tabs (a tab chosen is a view, not a change)."""
    tabs = _tabs(dlg)
    if not tabs:
        out += [dict(o, at=base) for o in options(dlg)]
        return
    sel = _safe(tabs[0].get_selection_iface, None)
    names = [(_safe(t.get_name) or "").strip() for t in mr._kids(tabs[0]) if _safe(t.get_role_name) == "page tab"]
    for j, tname in enumerate(names):
        if sel is not None:
            _safe(lambda: sel.select_child(j), False)
            time.sleep(0.4)
        out += [dict(o, at=base + [tname]) for o in options(dlg)]


def config_button(app):
    """A program with no menu bar (Spectacle): its window's own «Configura…» button, the only button ever pressed."""
    for w in _windows(app)[:1]:
        for _, n in a11y.walk(w, limit=20000):
            name = (_safe(n.get_name) or "").strip()
            if _safe(n.get_role_name) in ("button", "push button") and _st(n, "SHOWING") and \
                    name.lower().startswith(("configura", "configure")) and not any(x in name.lower() for x in SKIP_CONFIG):
                return n
    return None


def settings(app, kb, log: list, program: str = "") -> list:
    bar = (mr.menubars(app) or [None])[0]
    item = config_item(bar, program) if bar is not None else config_button(app)
    if item is None:
        log.append("no Configura item")
        return []
    entry = (_safe(item.get_name) or "").strip()
    before = [_safe(w.get_name) for w in _windows(app) if _st(w, "SHOWING")]
    try:                                                # a modal dialog may hold the action's reply until it closes
        a11y.do_action(item, ("Press", "press", "Trigger", "activate", "Click"))
    except Exception as e:                              # noqa: BLE001
        log.append(f"no reply to the item ({type(e).__name__})")
    log.append(f"opened {entry}")
    dlg = None
    for _ in range(40):
        time.sleep(0.3)
        dlg = next((w for w in _windows(app) if _st(w, "SHOWING") and _safe(w.get_name) not in before and
                    _safe(w.get_role_name) in ("dialog", "frame", "window")), None)
        if dlg is not None:
            break
    if dlg is None:
        log.append("no dialog")
        return []
    time.sleep(1.0)
    got = []
    try:
        plist, pages = _page_list(dlg)
        sel = _safe(plist.get_selection_iface, None) if plist is not None else None
        names = [(_safe(p.get_name) or "").strip() for p in pages] or [""]
        for i, pname in enumerate(names):
            if sel is not None:
                _safe(lambda: sel.select_child(i), False)
                time.sleep(0.6)
            _read_tabs(dlg, [pname] if pname else [], got)
        log.append(f"pages {len(names)}")
    finally:
        log.append(f"closed {_close(app, dlg, kb, log)}")
    out, seen = [], set()
    for o in got:                                       # the dialog's frame (its title, its buttons' row) seen once
        path = ["Impostazioni", entry] + o["at"] + [x for x in (o["group"], o["field"]) if x] + [o["label"]]
        k = tuple(path[2:])
        if o["label"] and k not in seen and len(o["label"]) <= 160:
            seen.add(k)
            out.append({"path": path, "keys": "", "kind": o["kind"], "src": "impostazioni"})
    return out


def _guard(f, res: dict, default):
    """One part of the reading; an AT-SPI timeout said, the next part still read."""
    t0 = time.monotonic()
    try:
        return f()
    except Exception as e:                              # noqa: BLE001
        res["log"].append(f"{type(e).__name__} after {time.monotonic() - t0:.1f} s: {str(e)[:60]}")
        return default


# ---- one program --------------------------------------------------------------------------------------------------
def read_program(b, program: str, keyboard) -> dict:
    t0 = time.monotonic()
    argv = [mr.binary(program), *[x.format(home=b.desc["home"]) for x in mr.ARGS.get(program, [])]]
    p = b.procs.start(program, argv, b.wenv(**mr.ITALIAN), stdout=b.out(program), stderr=-2)
    res = {"program": program, "pid": p.pid, "toolbar": [], "context": [], "settings": [], "log": []}
    try:
        app = mr.app_of(p.pid)
        if app is None:
            res["error"] = "no accessible window"
            return res
        kb = keyboard()
        time.sleep(1.0)
        res["toolbar"] = _guard(lambda: toolbars(app), res, [])
        # the settings first: their dialog, once closed, gives the keyboard's focus back to the main window
        res["settings"] = _guard(lambda: settings(app, kb, res["log"], program), res, [])
        res["active"] = _st(_windows(app)[0], "ACTIVE") if _windows(app) else None
        POP.setdefault("p", Popups()).pid = p.pid
        POP["p"].shown.clear()
        view = main_view(app)
        if view is not None:
            res["view"] = [_safe(view.get_role_name), (_safe(view.get_name) or "")[:60], focus(view)]
            res["context"] = _guard(lambda: context(app, kb, "Tasto destro sulla vista"), res, [])
            picked = _guard(lambda: select_first(view), res, "")
            if picked:
                res["selected"] = picked                # the item's name stays in the bench's file, never in a card
                res["context"] += _guard(lambda: context(app, kb, "Tasto destro su un elemento"), res, [])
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
    f = base / "ui.json"
    kb = {}

    def keyboard():
        if "kb" not in kb:                              # the portal wants a window open before its consent
            from desk.bench import ei_input
            from desk.bench.p4_measure import approve
            pt = ei_input.Portal()
            k = ei_input.Keyboard(pt.connect(approve, timeout=20))
            if not k.ready(10):
                raise RuntimeError("keyboard not ready")
            kb.update(pt=pt, kb=k)
        return kb["kb"]
    try:
        out["up"] = b.up()
        for prog in [x for x in a.programs.split(",") if x]:
            if prog in mr.NEVER or not mr.binary(prog):
                out["programs"][prog] = {"skipped": True}
                continue
            try:
                out["programs"][prog] = read_program(b, prog, keyboard)
            except Exception as e:                       # noqa: BLE001 — said, the next program still read
                out["programs"][prog] = {"error": f"{type(e).__name__}: {e}"}
            f.write_text(json.dumps(out, ensure_ascii=False, indent=1))
            b.check_real()
    except Exception as e:                               # noqa: BLE001
        out["fatal"] = f"{type(e).__name__}: {e}"
    finally:
        if "kb" in kb:
            kb["kb"].close()
        if "p" in POP:
            POP.pop("p").close()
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
    a = ap.parse_args()
    if a.inside:
        return inner(a)
    for k in ("N152_WINDOWED", "N152_PROGRESS"):        # never a window on the owner's desktop
        os.environ.pop(k, None)
    import resource                                      # C858: a bench crash leaves no core for the owner's DrKonqi
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    desc = benchmod.prepare(Path(a.scratch))
    cfg = Path(desc["home"]) / ".config"
    for name, text in mr.RC.items():
        (cfg / name).write_text(text)
    (Path(desc["home"]) / "vuoto.txt").write_text("")
    argv = ["/usr/bin/python3", "-I", "-B", str(Path(__file__).resolve()), "--inside", "--programs", a.programs,
            "--scratch", a.scratch]
    return benchmod.reexec_inside(desc, argv)


if __name__ == "__main__":
    sys.exit(main())
