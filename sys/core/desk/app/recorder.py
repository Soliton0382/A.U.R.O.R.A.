# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N152 version 1: the demonstration recorder (design bozza 8 §3, §10 R4/R5).

No libatspi in this process: one D-Bus connection to the AT-SPI bus (Gio), events registered for the chosen
application only (Registry.RegisterEvent with its bus name) and match rules with sender= (measured, M334: another
program's text never arrives). Kept: events of the chosen window (the frame chosen at «Mostrami») and of dialogs of the
same application that appear during the recording. Password fields: nothing of theirs is kept (not the value, not the
length); the event is counted as suppressed and dropped before any storage.
Text is rebuilt by offsets (M335: concatenating insertions in order is wrong). A Qt program is never asked
for its typing (C745 part 3, a limit chosen for privacy): a plain field's text is read when the focus leaves it."""
import re
import threading
import time

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

EVENTS = ["object:text-changed", "object:property-change:accessible-name", "object:state-changed",
          "object:children-changed", "window:", "focus:"]
IFACES = ("Object", "Window", "Focus")
OBJECT_MEMBERS = ("PropertyChange", "StateChanged", "ChildrenChanged")   # what EVENTS asks of Object, less TextChanged
# AtspiRole number -> name as libatspi (atspi_role_get_name) names it, generated once from the installed libatspi
# (25 Nov): Qt's GetRoleName answers other spellings («button menu» for «push button menu», «push button» for
# «button»), and the procedures are matched by the bench through libatspi. GetRole + this table = the same names.
ROLE_NAMES = {
    0: 'invalid', 1: 'accelerator label', 2: 'alert', 3: 'animation', 4: 'arrow', 5: 'calendar', 6: 'canvas',
    7: 'check box', 8: 'check menu item', 9: 'color chooser', 10: 'column header', 11: 'combo box',
    12: 'date editor', 13: 'desktop icon', 14: 'desktop frame', 15: 'dial', 16: 'dialog', 17: 'directory pane',
    18: 'drawing area', 19: 'file chooser', 20: 'filler', 21: 'focus traversable', 22: 'font chooser', 23: 'frame',
    24: 'glass pane', 25: 'html container', 26: 'icon', 27: 'image', 28: 'internal frame', 29: 'label',
    30: 'layered pane', 31: 'list', 32: 'list item', 33: 'menu', 34: 'menu bar', 35: 'menu item',
    36: 'option pane', 37: 'page tab', 38: 'page tab list', 39: 'panel', 40: 'password text', 41: 'popup menu',
    42: 'progress bar', 43: 'button', 44: 'radio button', 45: 'radio menu item', 46: 'root pane', 47: 'row header',
    48: 'scroll bar', 49: 'scroll pane', 50: 'separator', 51: 'slider', 52: 'spin button', 53: 'split pane',
    54: 'status bar', 55: 'table', 56: 'table cell', 57: 'table column header', 58: 'table row header',
    59: 'tearoff menu item', 60: 'terminal', 61: 'text', 62: 'toggle button', 63: 'tool bar', 64: 'tool tip',
    65: 'tree', 66: 'tree table', 67: 'unknown', 68: 'viewport', 69: 'window', 70: 'extended', 71: 'header',
    72: 'footer', 73: 'paragraph', 74: 'ruler', 75: 'application', 76: 'autocomplete', 77: 'editbar',
    78: 'embedded', 79: 'entry', 80: 'chart', 81: 'caption', 82: 'document frame', 83: 'heading', 84: 'page',
    85: 'section', 86: 'redundant object', 87: 'form', 88: 'link', 89: 'input method window', 90: 'table row',
    91: 'tree item', 92: 'document spreadsheet', 93: 'document presentation', 94: 'document text',
    95: 'document web', 96: 'document email', 97: 'comment', 98: 'list box', 99: 'grouping', 100: 'image map',
    101: 'notification', 102: 'info bar', 103: 'level bar', 104: 'title bar', 105: 'block quote', 106: 'audio',
    107: 'video', 108: 'definition', 109: 'article', 110: 'landmark', 111: 'log', 112: 'marquee', 113: 'math',
    114: 'rating', 115: 'timer', 116: 'static', 117: 'math fraction', 118: 'math root', 119: 'subscript',
    120: 'superscript', 121: 'description list', 122: 'description term', 123: 'description value',
    124: 'footnote', 125: 'content deletion', 126: 'content insertion', 127: 'mark', 128: 'suggestion',
    129: 'push button menu', 130: 'switch', 131: 'last defined'
}

ACC = "org.a11y.atspi.Accessible"
TOP_ROLES = {"frame", "dialog", "alert", "file chooser", "window", "popup menu", "menu"}
# a top-level of the same application born during the recording counts (its dialogs, its popup menus: a Qt popup
# opened by a key is a top-level of its own, seen in Dolphin); its other frames never do
PASSWORD_ROLES = {"password text"}
MASK_CHARS = set("•●*∗·\u25cf\u2022\u2217")
# fields treated like passwords by their name (bozza 2 §5.5: passwords, codes, payments; bozza 8 D2)
SECRET_NAME = re.compile(r"(?i)(password|passwort|parola d.ordine|\bpin\b|\botp\b|codice|\bcode\b|token|cvv|cvc"
                         r"|iban|carta di credito|credit card|segret|secret|passphrase|frase segreta)")
STATE_EDITABLE, STATE_READ_ONLY, STATE_FOCUSED = 7, 43, 12      # AtspiStateType (read from libatspi: 7, 43, 12)
QT_NO_TYPING = False                   # C745 part 3 kept off until it learns Qt typing (C789)
POLL_S = 0.25                          # a focused plain field of a Qt program read again this often (C789)
MAX_FOCUS_WALK = 600                   # nodes looked at, at start, for the field already in focus (C745 part 3)
MAX_EVENTS = 20000                     # bozza 8 §3: ~20 MiB at ~1 KiB per event (calculation)
# C792: what the draft and the recorder itself use of Object events; any other is dropped BEFORE a question to the
# program. On the owner's desktop Dolphin sent 1926 events, the recorder fell behind and asked about menu items Qt had
# already destroyed (1116 dropped, org.freedesktop.DBus.Error.UnknownObject: the right-button steps lost)
USED_STATES = ("showing", "focused")
USED_PROPS = ("accessible-name",)
USED_OBJECT = ("TextChanged", "StateChanged", "PropertyChange")
MAX_SECONDS = 30 * 60


def a11y_address() -> str:
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    r = bus.call_sync("org.a11y.Bus", "/org/a11y/bus", "org.a11y.Bus", "GetAddress", None,
                      GLib.VariantType("(s)"), Gio.DBusCallFlags.NONE, 3000, None)
    return r.unpack()[0]


def connect(addr: str) -> Gio.DBusConnection:
    flags = Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION
    return Gio.DBusConnection.new_for_address_sync(addr, flags, None, None)


class App:
    """Read-only questions to one application over its bus name (never to the others)."""

    def __init__(self, conn: Gio.DBusConnection, bus_name: str):
        self.c, self.bus = conn, bus_name
        self.cache = {}
        self.errors = {}        # C792: why a question failed, by D-Bus error name only (never a path or a message)

    def _call(self, path, iface, method, params=None, reply=None):
        return self.c.call_sync(self.bus, path, iface, method, params,
                                GLib.VariantType(reply) if reply else None, Gio.DBusCallFlags.NONE, 2000,
                                None).unpack()

    def _prop(self, path, name):
        return self._call(path, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", (ACC, name)),
                          "(v)")[0]

    def info(self, path: str) -> dict:
        if path in self.cache:
            return self.cache[path]
        d = {"path": path}
        try:
            num = self._call(path, ACC, "GetRole", None, "(u)")[0]
            d["role"] = ROLE_NAMES.get(num) or self._call(path, ACC, "GetRoleName", None, "(s)")[0]
            d["name"] = self._prop(path, "Name")
            try:
                d["id"] = self._prop(path, "AccessibleId")
            except GLib.Error:
                d["id"] = ""
            try:
                bits = self._call(path, ACC, "GetState", None, "(au)")[0]
                word = (bits[0] if bits else 0) | ((bits[1] if len(bits) > 1 else 0) << 32)
                d["editable"] = bool(word & (1 << STATE_EDITABLE))
                d["read_only"] = bool(word & (1 << STATE_READ_ONLY))
                d["focused"] = bool(word & (1 << STATE_FOCUSED))
            except GLib.Error:
                d["editable"] = d["read_only"] = d["focused"] = None
            parent = self._prop(path, "Parent")
            d["parent"] = parent[1] if parent and parent[0] == self.bus else ""
        except GLib.Error as e:
            d.update(role="?", name="", id="", parent="", error=e.message)
            k = Gio.DBusError.get_remote_error(e) or f"{GLib.quark_to_string(e.domain)}:{e.code}"
            self.errors[k] = self.errors.get(k, 0) + 1
            return d            # C792d: never cached, or one failure hides every later event below that object
        self.cache[path] = d
        return d

    def refresh_name(self, path: str, name: str) -> None:
        if path in self.cache:
            self.cache[path]["name"] = name

    def top(self, path: str) -> dict:
        """The top-level window above path: the ancestor hanging right under the application, whatever its role (a
        plain Qt window is a «filler», not a «frame»: seen on the bench, 25 Nov). At most 60 Parent links."""
        cur = self.info(path)
        for _ in range(60):
            p = cur.get("parent")
            if not p or p == "/org/a11y/atspi/accessible/root":
                return cur
            cur = self.info(p)
        return cur

    def children(self, path: str) -> list:
        try:
            # an application's children live on its own connection: the bus name it reports may be its
            # well-known or unique one, so the path is what counts
            return [p for _b, p in self._call(path, ACC, "GetChildren", None, "(a(so))")[0]]
        except GLib.Error as e:
            self.last_error = e.message
            return []

    def focused(self, top: str, limit: int = MAX_FOCUS_WALK) -> str:
        """The object in focus under a window, '' when none is found within `limit` nodes (breadth first): the
        deepest one, never a page tab (Qt marks the current tab focused too: seen in Dolphin, C789)."""
        todo, seen, found = [top], 0, ""
        while todo and seen < limit:
            p = todo.pop(0)
            seen += 1
            if p != top and self.info(p).get("focused") and self.info(p).get("role") != "page tab":
                found = p
            todo += self.children(p)
        return found

    def toolkit(self) -> str:
        """The application's toolkit as it names itself («Qt», «GTK»…), '' when it does not say."""
        try:
            return str(self._call("/org/a11y/atspi/accessible/root", "org.freedesktop.DBus.Properties", "Get",
                                  GLib.Variant("(ss)", ("org.a11y.atspi.Application", "ToolkitName")), "(v)")[0])
        except GLib.Error:
            return ""

    def text_or_none(self, path: str):
        """The text, None when it cannot be read (the object gone)."""
        try:
            n = self._call(path, "org.freedesktop.DBus.Properties", "Get",
                           GLib.Variant("(ss)", ("org.a11y.atspi.Text", "CharacterCount")), "(v)")[0]
            return self._call(path, "org.a11y.atspi.Text", "GetText", GLib.Variant("(ii)", (0, n)), "(s)")[0]
        except GLib.Error:
            return None

    def text(self, path: str) -> str:
        try:
            n = self._call(path, "org.freedesktop.DBus.Properties", "Get",
                           GLib.Variant("(ss)", ("org.a11y.atspi.Text", "CharacterCount")), "(v)")[0]
            return self._call(path, "org.a11y.atspi.Text", "GetText", GLib.Variant("(ii)", (0, n)), "(s)")[0]
        except GLib.Error:
            return ""


class Recorder:
    """Record one window of one application. start() returns at once; stop() returns the kept events."""

    def __init__(self, addr: str, app_bus: str, frame_path: str, warn: str = ""):
        self.addr, self.app_bus, self.frame = addr, app_bus, frame_path
        self.warn, self.is_qt = warn, False   # C745: a file the app watches — a Qt password field took the focus
        self.events = []
        self.counters = {"received": 0, "kept": 0, "other_window": 0, "password_suppressed": 0, "foreign_sender": 0}
        self.texts = {}                  # path -> text rebuilt by offsets
        self.started = None
        self._q = []
        self._lock = threading.Lock()
        self._marked = set()
        self.text_on = True              # C745: whether «object:text-changed» is asked of the registry right now
        self.no_text = False             # C745 part 3: a Qt program is never asked for its typing
        self._field = None               # (path, its text when the focus entered, its event) in a Qt program

    def _text_events(self, on: bool) -> None:
        """C745 (29 Nov): Qt 6.10 sends a password field's real characters in its text-changed events (M338), and a
        toolkit emits them only while someone asks the registry for them. While a protected field has the focus the
        recorder stops asking — when it is the only listener nothing is sent at all — and asks again when the focus
        leaves. Counted, never the content."""
        if on == self.text_on or self.no_text:
            return
        try:
            if on:
                self.conn.call_sync("org.a11y.atspi.Registry", "/org/a11y/atspi/registry", "org.a11y.atspi.Registry",
                                    "RegisterEvent", GLib.Variant("(sass)", ("object:text-changed", [], self.app_bus)),
                                    None, Gio.DBusCallFlags.NONE, 3000, None)
            else:
                self.conn.call_sync("org.a11y.atspi.Registry", "/org/a11y/atspi/registry", "org.a11y.atspi.Registry",
                                    "DeregisterEvent", GLib.Variant("(s)", ("object:text-changed",)), None,
                                    Gio.DBusCallFlags.NONE, 3000, None)
        except GLib.Error:
            self.counters["text_toggle_failed"] = self.counters.get("text_toggle_failed", 0) + 1
            return
        self.text_on = on
        if not on:
            self.counters["text_paused"] = self.counters.get("text_paused", 0) + 1

    def start(self) -> None:
        self.conn = connect(self.addr)
        self.app = App(self.conn, self.app_bus)
        self.tops_at_start = set(self.app.children("/org/a11y/atspi/accessible/root"))
        # C745 part 3: Qt's bridge sends a password field's real characters and keeps sending them once asked (M364).
        # With QT_NO_TYPING a Qt program is never asked for text-changed (the bus delivers its other Object members
        # only) and a plain field's text is read while it has the focus (every POLL_S, before any other event). Off:
        # measured on the bench it does not learn Kate's or KCalc's typing yet (C789, M367); the owner (30 Nov) left
        # the choice to the person — the app warns when a protected field of a Qt program takes the focus (warn).
        self.is_qt = self.app.toolkit().strip().lower().startswith("qt")
        self.no_text = self.is_qt and QT_NO_TYPING
        self.counters["text_events_asked"] = not self.no_text
        at_start = self.app.focused(self.frame)          # in focus already at start: no focus event comes for it
        if self.no_text:
            self._remember_field(at_start)
        for ev in EVENTS:
            if self.no_text and ev == "object:text-changed":
                continue
            self.conn.call_sync("org.a11y.atspi.Registry", "/org/a11y/atspi/registry", "org.a11y.atspi.Registry",
                                "RegisterEvent", GLib.Variant("(sass)", (ev, [], self.app_bus)), None,
                                Gio.DBusCallFlags.NONE, 3000, None)
        if at_start:                                     # C809 (audit 1 Dec): a protected field focused at the start
            first = self.app.info(at_start)              # sends no focus event: paused (and warned) here, not later
            if first.get("role") in PASSWORD_ROLES or SECRET_NAME.search(first.get("name") or ""):
                self._text_events(False)
                self.counters["secret_at_start"] = 1
                if self.is_qt and self.warn and not self.counters.get("warned"):
                    try:
                        with open(self.warn, "x") as fw:
                            fw.write("1")
                    except OSError:
                        pass
                    self.counters["warned"] = 1
        for rule in self.match_rules():
            self.conn.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "AddMatch",
                                GLib.Variant("(s)", (rule,)), None, Gio.DBusCallFlags.NONE, 3000, None)
        self.conn.add_filter(self._filter)
        self.started = time.monotonic()
        if at_start:                                     # C789: where the person starts (a context menu's view)
            info, top = self.app.info(at_start), self.app.top(at_start)
            if top.get("path") == self.frame and not (info.get("role") in PASSWORD_ROLES or
                                                      SECRET_NAME.search(info.get("name") or "")):
                self.events.append({"t": 0.0, "kind": "Focus:Focus", "detail": "", "path": at_start,
                                    "role": info.get("role"), "name": info.get("name"), "id": info.get("id"),
                                    "top": top.get("path"), "top_role": top.get("role"),
                                    "editable": info.get("editable"), "read_only": info.get("read_only"),
                                    "at_start": True})
                self.counters["kept"] += 1

    def match_rules(self) -> list[str]:
        """The bus's match rules: this program's signals only; of a Qt program's Object signals, every member but
        TextChanged (C745 part 3)."""
        out = []
        for iface in IFACES:
            base = f"type='signal',interface='org.a11y.atspi.Event.{iface}',sender='{self.app_bus}'"
            if iface == "Object" and self.no_text:
                out += [f"{base},member='{m}'" for m in OBJECT_MEMBERS]
            else:
                out.append(base)
        return out

    def _remember_field(self, path: str) -> None:
        """A plain editable field of the recorded window, its text as the focus enters it; never a protected one."""
        if not path or (self._field is not None and self._field[0] == path):
            return
        info = self.app.info(path)
        if info.get("role") in PASSWORD_ROLES or SECRET_NAME.search(info.get("name") or "") or \
                not info.get("editable") or info.get("read_only"):
            return
        top = self.app.top(path)
        tp = top.get("path")
        if tp != self.frame and not (top.get("role") in TOP_ROLES - {"frame"} and tp not in self.tops_at_start):
            return
        now = self.app.text_or_none(path) or ""
        base = {"path": path, "role": info.get("role"), "name": info.get("name"), "id": info.get("id"), "top": tp,
                "top_role": top.get("role"), "editable": info.get("editable"), "read_only": info.get("read_only")}
        self._field = [path, now, time.monotonic(), base]     # path, its text as last told, when read, its event

    def _emit_text(self, base: dict, t: float, old: str, new: str) -> None:
        """C789: a change read from the field told as the typing would have told it — text added at the end, cut at
        the end, or the whole rewritten (the program's result) — so the draft sees a run, an Enter, a rewrite."""
        if new.startswith(old):
            parts = [("insert:read", len(old), len(new) - len(old))]
        elif old.startswith(new):
            parts = [("delete:read", len(new), len(old) - len(new))]
        else:
            parts = ([("delete:read", 0, len(old))] if old else []) + ([("insert:read", 0, len(new))] if new else [])
        for detail, off, n in parts:
            after = "" if (detail.startswith("delete") and off == 0 and len(parts) == 2) else new
            self.events.append({**base, "t": round(t - self.started, 3), "kind": "Object:TextChanged",
                                "detail": detail, "off": off, "n": n, "text_after": after})
            self.counters["kept"] += 1
        self.texts[base["path"]] = new
        self.counters["text_read"] = self.counters.get("text_read", 0) + 1

    def _sync_field(self, t: float) -> None:
        """C789: the focused plain field of a Qt program read now; a change becomes text events. A field gone (a
        dialog closed by its Enter) keeps what was last read. Never a protected field (never the one kept here)."""
        f = self._field
        if f is None:
            return
        f[2] = time.monotonic()
        now = self.app.text_or_none(f[0])
        if now is None or now == f[1]:
            return
        self._emit_text(f[3], t, f[1], now)
        f[1] = now

    def _poll_field(self) -> None:
        """The focused field read again every POLL_S (C789: typing then a shortcut, a menu or Enter never leaves it)."""
        if self._field is not None and time.monotonic() - self._field[2] >= POLL_S:
            self._sync_field(time.monotonic())

    def _read_field(self, t: float) -> None:
        """The field the focus leaves: read a last time, then forgotten."""
        self._sync_field(t)
        self._field = None

    def _filter(self, _c, msg, incoming):
        if incoming and msg.get_message_type() == Gio.DBusMessageType.SIGNAL and \
                (msg.get_interface() or "").startswith("org.a11y.atspi.Event."):
            with self._lock:
                self._q.append((time.monotonic(), msg.get_sender(), msg.get_interface().rsplit(".", 1)[-1],
                                msg.get_member(), msg.get_path(), msg.get_body()))
        return msg

    def pump(self, seconds: float) -> None:
        """Process queued signals for up to `seconds` (queries to the app happen here, not in the filter thread)."""
        end = time.monotonic() + seconds
        ctx = GLib.MainContext.default()
        while time.monotonic() < end:
            while ctx.pending():
                ctx.iteration(False)
            with self._lock:
                batch, self._q = self._q, []
            for item in batch:
                self._handle(*item)
            self._poll_field()
            if not batch:
                time.sleep(0.02)

    def _handle(self, t, sender, iface, member, path, body) -> None:
        self.counters["received"] += 1
        lag = int((time.monotonic() - t) * 1000)          # C792: how far behind its events the recorder is
        if lag > self.counters.get("lag_max_ms", 0):
            self.counters["lag_max_ms"] = lag
        if sender != self.app_bus:                       # the bus filtered already; counted if it ever fails
            self.counters["foreign_sender"] += 1
            return
        if len(self.events) >= MAX_EVENTS or time.monotonic() - self.started > MAX_SECONDS:
            return
        if self.no_text and member == "TextChanged":     # the bus should never deliver it (match_rules): dropped
            self.counters["qt_text_arrived"] = self.counters.get("qt_text_arrived", 0) + 1     # counted, never read
            return
        u = body.unpack() if body is not None else ()
        detail = u[0] if u else ""
        if iface == "Object" and (member not in USED_OBJECT or
                                  (member == "StateChanged" and str(detail) not in USED_STATES) or
                                  (member == "PropertyChange" and str(detail) not in USED_PROPS)):
            self.counters["unused_dropped"] = self.counters.get("unused_dropped", 0) + 1     # nothing asked of it
            return
        if self.no_text and self._field is not None and path != self._field[0] and \
                (member != "StateChanged" or str(detail) in ("showing", "focused") or
                 time.monotonic() - self._field[2] >= 0.05):
            self._sync_field(t)                          # C789: what was typed, before what follows it
        info = self.app.info(path)
        secret = info.get("role") in PASSWORD_ROLES or SECRET_NAME.search(info.get("name") or "")
        focus = member == "Focus" or (member == "StateChanged" and str(detail) == "focused" and len(u) > 1 and int(u[1]))
        if focus:
            self._text_events(not secret)                # C745: no text events asked while a protected field is focused
            if self.no_text and (self._field is None or self._field[0] != path):
                self._read_field(t)                      # C745 part 3: the field left, read once
        if secret and focus and self.is_qt and self.warn and not self.counters.get("warned"):
            try:                                         # content-free: only «it happened», for the app to warn
                with open(self.warn, "x") as fw:
                    fw.write("1")
            except OSError:
                pass
            self.counters["warned"] = 1
        if secret:
            self.counters["password_suppressed"] += 1    # nothing of it: not the value, not the length
            if member == "TextChanged" and len(u) > 3 and str(u[3]):
                # counted only (never kept): whether the toolkit sends a protected field's characters at all
                self.counters["password_events_with_text"] = self.counters.get("password_events_with_text", 0) + 1
                if set(str(u[3])) - MASK_CHARS:              # characters that are not a toolkit's mask
                    k = "plain_from_password_role" if info.get("role") in PASSWORD_ROLES else "plain_from_secret_name"
                    self.counters[k] = self.counters.get(k, 0) + 1
            if path not in self._marked:                 # one content-free mark: «here the owner is needed»
                self._marked.add(path)
                self.events.append({"t": round(t - self.started, 3), "kind": "Suppressed", "detail": "",
                                    "path": "", "role": "", "name": "", "id": "", "top": "", "top_role": ""})
            return
        top = self.app.top(path)
        tp = top.get("path")
        if tp != self.frame and not (top.get("role") in TOP_ROLES - {"frame"} and tp not in self.tops_at_start):
            self.counters["other_window"] += 1
            k = f"{top.get('role')}{'(new)' if tp not in self.tops_at_start else ''}"
            self.counters.setdefault("other_tops", {})[k] = self.counters.get("other_tops", {}).get(k, 0) + 1
            return
        ev = {"t": round(t - self.started, 3), "kind": f"{iface}:{member}", "detail": detail, "path": path,
              "role": info.get("role"), "name": info.get("name"), "id": info.get("id"), "top": tp,
              "top_role": top.get("role"), "editable": info.get("editable"), "read_only": info.get("read_only")}
        if focus and self.no_text:
            self._remember_field(path)
        if member == "TextChanged":
            off, n, val = int(u[1]), int(u[2]), u[3]
            s = self.texts.get(path, "")
            if str(detail).startswith("insert"):
                s = s[:off] + str(val) + s[off:]
            elif str(detail).startswith("delete"):
                s = s[:off] + s[off + n:]
            self.texts[path] = s
            ev.update(off=off, n=n, text_after=s)
        elif member == "PropertyChange" and detail == "accessible-name":
            ev["value"] = str(u[3])
            self.app.refresh_name(path, ev["value"])
        elif member == "StateChanged":
            ev["value"] = int(u[1])
        self.events.append(ev)
        self.counters["kept"] += 1

    def stop(self) -> dict:
        self.pump(0.3)
        if self.no_text:
            self._read_field(time.monotonic())           # the field in focus when the recording stops
        try:
            for ev in EVENTS:
                self.conn.call_sync("org.a11y.atspi.Registry", "/org/a11y/atspi/registry",
                                    "org.a11y.atspi.Registry", "DeregisterEvent", GLib.Variant("(s)", (ev,)), None,
                                    Gio.DBusCallFlags.NONE, 2000, None)
        except GLib.Error:
            pass
        self.conn.close_sync(None)
        return {"events": self.events, "texts": dict(self.texts),
                "counters": dict(self.counters, info_errors=dict(self.app.errors) if getattr(self, "app", None) else {})}


def main() -> int:
    """A recorder process of its own (no libatspi in it, R4): records until --stop exists, then writes --out."""
    import argparse
    import json
    import os
    ap = argparse.ArgumentParser()
    ap.add_argument("--addr", required=True)
    ap.add_argument("--app-bus", required=True)
    ap.add_argument("--frame", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--stop", required=True)
    ap.add_argument("--warn", default="")
    a = ap.parse_args()
    r = Recorder(a.addr, a.app_bus, a.frame, a.warn)
    r.start()
    with open(a.out + ".ready", "w") as f:
        f.write("ready")
    while not os.path.exists(a.stop):
        r.pump(0.1)
    res = r.stop()
    fd = os.open(a.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(res, f, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
