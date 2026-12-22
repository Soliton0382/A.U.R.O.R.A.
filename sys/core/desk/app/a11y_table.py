# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Read ONE application's accessibility tree into raw elements for desk/element_table.build (N178 step 2).

libatspi through gi (the same library the bench harness uses; nothing is imported from it). Only the target app is read (by its process id); nodes without a box on
screen are skipped. Never run against the owner's KDE session for tests (C854: a D-Bus query crashed KWin): the
unit tests use fake nodes, live runs go to the bench desktop first.
"""
from __future__ import annotations

LAYER_ROLES = {"menu": "menu", "popup menu": "menu", "dialog": "dialog", "alert": "dialog", "file chooser": "dialog",
               "tool tip": "popover"}
SKIP_ROLES = {"filler", "panel", "scroll pane", "viewport", "separator", "section", "redundant object", "unknown"}
MAX_NODES = 4000


def _safe(f, default=None):
    try:
        return f()
    except Exception:                                   # noqa: BLE001 — a node that changed or left
        return default


def _box(node, screen) -> tuple[int, int, int, int] | None:
    comp = _safe(node.get_component_iface)
    if comp is None:
        return None
    r = _safe(lambda: comp.get_extents(screen))
    if r is None:
        return None
    return int(r.x), int(r.y), int(r.width), int(r.height)


def _value(node) -> str | None:
    v = _safe(node.get_value_iface)
    if v is not None:
        cur = _safe(v.get_current_value)
        if cur is not None:
            return f"{cur:g}" if isinstance(cur, float) else str(cur)
    t = _safe(node.get_text_iface)
    if t is not None:
        # C1013 (live try 18 Dec, measured with a probe on the bench): after a plan typed into Kate's editor,
        # Atspi.Text.get_text(node, …) gave the 39 characters while the methods called on the node or on the iface
        # object gave nothing: every text field read empty. The interface's functions with the node first; the iface
        # object's methods as the fallback (the fake nodes of the tests).
        try:
            from gi.repository import Atspi
            n = Atspi.Text.get_character_count(node)
            return Atspi.Text.get_text(node, 0, min(n, 400))
        except Exception:                                # noqa: BLE001 — no gi, a fake node, a node that left
            pass
        n = _safe(t.get_character_count, 0) or 0
        return _safe(lambda: t.get_text(0, min(n, 400)))
    return None


def _enabled(node, state_enabled, state_sensitive) -> bool:
    st = _safe(node.get_state_set)
    if st is None:
        return True
    return bool(_safe(lambda: st.contains(state_enabled), True) and _safe(lambda: st.contains(state_sensitive), True))


def _showing(node, state_showing) -> bool:
    st = _safe(node.get_state_set)
    return st is None or bool(_safe(lambda: st.contains(state_showing), True))


def read(app, screen, state_enabled, state_sensitive, password_role: str = "password text",
         nodes: list | None = None, state_showing=None) -> list[dict]:
    """Raw elements of one app (dicts for element_table.build); passwords never carry their value. `nodes`, when given,
    gets each element's AT-SPI node at the same index (the plan executor, lib_plan, acts on them)."""
    out: list[dict] = []
    stack = [(app, None, "")]
    seen = 0
    while stack and seen < MAX_NODES:
        node, layer, ancestor = stack.pop()
        seen += 1
        role = _safe(node.get_role_name, "") or ""
        if state_showing is not None and role != "application" and not _showing(node, state_showing):
            continue                                     # live try 18 Dec: Kate's closed menus have boxes on screen
        name = _safe(node.get_name, "") or ""            # (193 of 260 elements); not showing → it and its subtree out
        layer = LAYER_ROLES.get(role, layer)
        if role not in SKIP_ROLES and role != "application":
            box = _box(node, screen)
            if box is not None and box[2] > 0 and box[3] > 0:
                el = {"role": role, "name": name, "x": box[0], "y": box[1], "w": box[2], "h": box[3],
                      "enabled": _enabled(node, state_enabled, state_sensitive)}
                if role != password_role:
                    v = _value(node)
                    if v:
                        el["value"] = v
                if not name and ancestor:
                    el["ancestor"] = ancestor
                if layer:
                    el["layer"] = layer
                out.append(el)
                if nodes is not None:
                    nodes.append(node)
        n = _safe(node.get_child_count, 0) or 0
        kids = [_safe(lambda i=i: node.get_child_at_index(i)) for i in range(n)]
        stack.extend((k, layer, name or ancestor) for k in reversed(kids) if k is not None)
    return out


def read_live(pid: int, nodes: list | None = None):
    """(app name, raw elements, frame of its first window) for the app with this process id; None if absent.
    Touches AT-SPI: bench desktop only until the owner allows his session."""
    import gi
    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi
    Atspi.init()
    desk = Atspi.get_desktop(0)
    for i in range(desk.get_child_count()):
        a = _safe(lambda: desk.get_child_at_index(i))
        if a is None or _safe(a.get_process_id, -1) != pid:
            continue
        win = _safe(lambda: a.get_child_at_index(0))
        frame = _box(win, Atspi.CoordType.SCREEN) if win is not None else None
        raw = read(a, Atspi.CoordType.SCREEN, Atspi.StateType.ENABLED, Atspi.StateType.SENSITIVE, nodes=nodes,
                   state_showing=Atspi.StateType.SHOWING)
        return _safe(a.get_name, "?"), raw, frame
    return None
