# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N152 version 1: the personal library and the accessibility switch (design bozza 7 §2, bozza 8 §2, §4).

- personal library: ~/.local/state/aurora-desk/library/ (0700), drafts in bozze/<os>/<program>/<name>.json (0600),
  examples kept apart in <name>.esempi.json (0600), only the ones the owner keeps; never under usr/, never backed up;
- the accessibility switch persists in dconf (M334 P1): before turning it on, the value before and the value written
  are saved in a11y.json; it is put back only if it still holds the value written (the owner may have changed it);
- the app's runtime folder: $XDG_RUNTIME_DIR/aurora-desk (0700): lock, stop files."""
import fcntl
import hashlib
import json
import time
import os
import re
from pathlib import Path

STATE = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state") / "aurora-desk"
LIBRARY = STATE / "library"
DRAFTS = LIBRARY / "bozze"
BENCH = STATE / "bench"
A11Y = STATE / "a11y.json"
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")


def private_dir(p: Path) -> Path:
    """Create p (0700) or check it: ours, 0700, not a link."""
    p.mkdir(parents=True, exist_ok=True, mode=0o700)
    st = os.lstat(p)
    if os.path.islink(p) or st.st_uid != os.getuid():
        raise PermissionError(f"{p}: not ours or a link")
    if st.st_mode & 0o077:
        os.chmod(p, 0o700)
    return p


def runtime_dir() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        raise RuntimeError("no XDG_RUNTIME_DIR")
    return private_dir(Path(base) / "aurora-desk")


def single_instance():
    """A lock in the runtime folder: one aurora-desk at a time. Returns the open file (keep it) or None."""
    f = open(runtime_dir() / "lock", "a")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f


def write_private(path: Path, data: str) -> None:
    """Write a 0600 file without following a link; replace atomically."""
    private_dir(path.parent)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)                                 # C818: a .tmp left by a crash kept its own mode
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(data)
    os.replace(tmp, path)


def export_copy(src: Path, dest: Path) -> None:
    """A procedure copied where the person chose, 0600 whatever the umask (C818), never through a link; the folder chosen
    left as it is."""
    data = Path(src).read_bytes()
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)


# --- the accessibility switch -------------------------------------------------------------------------------------

def _bus():
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION, None)


def a11y_enabled() -> bool:
    from gi.repository import Gio, GLib
    r = _bus().call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Get",
                         GLib.Variant("(ss)", ("org.a11y.Status", "IsEnabled")), None, Gio.DBusCallFlags.NONE,
                         3000, None)
    return bool(r.unpack()[0])


def _set_a11y(on: bool) -> None:
    from gi.repository import Gio, GLib
    _bus().call_sync("org.a11y.Bus", "/org/a11y/bus", "org.freedesktop.DBus.Properties", "Set",
                     GLib.Variant("(ssv)", ("org.a11y.Status", "IsEnabled", GLib.Variant("b", on))), None,
                     Gio.DBusCallFlags.NONE, 3000, None)


def a11y_on() -> dict:
    """Turn accessibility on for a demonstration, remembering the value before."""
    before = a11y_enabled()
    rec = {"before": before, "wrote": True}
    if not A11Y.exists():                               # an older record wins: it holds the owner's real «before»
        write_private(A11Y, json.dumps(rec))
    if not before:
        _set_a11y(True)
    return rec


def a11y_restore() -> str:
    """Put the switch back: only if it still holds what aurora-desk wrote. Returns what was done."""
    if not A11Y.exists():
        return "nothing recorded"
    rec = json.loads(A11Y.read_text())
    now = a11y_enabled()
    if now != rec.get("wrote"):
        A11Y.unlink()
        return "changed by someone else meanwhile: left as it is"
    if rec.get("before") != now:
        _set_a11y(bool(rec.get("before")))
    A11Y.unlink()
    return f"back to {rec.get('before')}"


# --- the personal library -----------------------------------------------------------------------------------------

def slug(text: str) -> str:
    """A name as the library takes it (C788: «Avvio_Win11_Apertura_PS» was refused after the demonstration, and lost):
    accents off, lowercase, every other character a «-», at most 60; '' when nothing is left."""
    import unicodedata
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:60].strip("-")


def counts_of(data: dict) -> dict:
    """What a recording was made of, in numbers only (C792): the recorder's counters and the kept events by kind
    and by the kind of window they came from. Never a name, a text, an id or a path: it answers «why is a step
    missing» (an event that never came, or came from a window not kept) without the raw events, which never stay."""
    c = data.get("counters") or {}
    out = {k: v for k, v in c.items() if isinstance(v, (int, bool))}
    out["other_tops"] = {str(k): int(v) for k, v in (c.get("other_tops") or {}).items() if isinstance(v, int)}
    # D-Bus error names only («org.freedesktop.DBus.Error.UnknownObject»): generic, never a path or a message
    out["info_errors"] = {str(k)[:80]: int(v) for k, v in (c.get("info_errors") or {}).items()
                          if isinstance(v, int) and "/" not in str(k)}
    by_kind, by_top = {}, {}
    for e in data.get("events") or []:
        k, t = str(e.get("kind", "")), str(e.get("top_role", ""))
        by_kind[k] = by_kind.get(k, 0) + 1
        by_top[t] = by_top.get(t, 0) + 1
    out["kept_by_kind"], out["kept_by_top"] = by_kind, by_top
    out["format"] = 1
    return out


def draft_path(os_: str, program: str, name: str) -> Path:
    if not NAME.match(name) or not NAME.match(program):
        raise ValueError("a name: lowercase letters, digits and «-», up to 60")
    return DRAFTS / os_ / program / f"{name}.json"


def save_draft(proc: dict, os_: str, program: str, name: str, examples_kept: dict, counts: dict | None = None) -> dict:
    """Validate as a personal procedure and save; returns {"path", "sha256", "errors"}."""
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from desk import library_check
    path = draft_path(os_, program, name)
    proc = dict(proc, id=f"per:{os_}/{program}/{name}")
    raw = json.dumps(proc, ensure_ascii=False, indent=1)
    probe = BENCH / "check" / os_ / program / f"{name}.json"   # checked in place before saving
    write_private(probe, raw)
    errs = library_check.check(probe, BENCH / "check", ns="per")
    probe.unlink()
    if errs:
        return {"path": None, "sha256": None, "errors": errs}
    write_private(path, raw)
    if examples_kept:
        write_private(path.with_name(f"{name}.esempi.json"), json.dumps(examples_kept, ensure_ascii=False))
    if counts:
        write_private(path.with_name(f"{name}.conti.json"), json.dumps(counts, ensure_ascii=False))
    return {"path": str(path), "sha256": hashlib.sha256(raw.encode()).hexdigest(), "errors": []}


SIDE = (".esempi.json", ".prove.json", ".conti.json")   # files kept beside a draft, not drafts themselves
REMOVED = "tolte"                                        # «Togli» moves a draft into LIBRARY/tolte: it can go back


def list_drafts() -> list:
    out = []
    if DRAFTS.exists():
        for f in sorted(DRAFTS.rglob("*.json")):
            if f.name.endswith(SIDE):
                continue
            out.append(f)
    return out


def trials_path(draft: Path) -> Path:
    return draft.with_name(draft.stem + ".prove.json")


def record_trial(draft: Path, ok: bool, steps: list) -> None:
    """Every bench trial of a draft is kept beside it (C747: what was learned must be checkable, not claimed)."""
    f = trials_path(draft)
    try:
        old = json.loads(f.read_text()) if f.exists() else []
    except (OSError, ValueError):
        old = []
    old.append({"date": time.strftime("%Y-%m-%d"), "ok": bool(ok), "steps_ok": sum(1 for s in steps if s.get("ok")),
                "steps": len(steps)})
    write_private(f, json.dumps(old, ensure_ascii=False))


def learned(general_root: Path) -> list:
    """What Aurora knows: the general library (signed, under general_root) and the person's drafts (not approved)."""
    out = []
    for kind, root, files in (("generale", general_root, sorted(general_root.rglob("*.json")) if general_root.exists() else []),
                              ("bozza", DRAFTS, list_drafts())):
        for f in files:
            try:
                proc = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            tf = trials_path(f)
            try:
                trials = json.loads(tf.read_text()) if kind == "bozza" and tf.exists() else []
            except (OSError, ValueError):
                trials = []
            out.append({"kind": kind, "path": f, "id": proc.get("id", ""), "os": proc.get("os", ""),
                        "program": (proc.get("program") or {}).get("name", ""),
                        "title": (proc.get("title") or {}).get("it") or proc.get("id", f.stem),
                        "steps": proc.get("steps", []), "params": proc.get("params", {}),
                        "saved": time.strftime("%Y-%m-%d", time.localtime(f.stat().st_mtime)), "trials": trials})
    return out


def rename_draft(draft: Path, typed: str) -> dict:
    """A draft given another name (the owner, 1 Dec): the name typed becomes its title, its slug the file's and the id's
    name; the files beside it follow. Checked as a new save first: on any error nothing changes. Never a general one."""
    draft = draft.resolve()
    if DRAFTS.resolve() not in draft.parents:
        raise PermissionError("only the person's drafts can be renamed")
    typed = " ".join(typed.split())[:80]
    name = slug(typed)
    if not name or not NAME.match(name):
        return {"path": None, "errors": ["un nome con almeno una lettera o una cifra"]}
    os_, program = draft.parent.parent.name, draft.parent.name
    new = draft_path(os_, program, name)
    if new.resolve() != draft and new.exists():
        return {"path": None, "errors": [f"c'è già un apprendimento chiamato «{name}»"]}
    proc = json.loads(draft.read_text(encoding="utf-8"))
    loc = next(iter(proc.get("title") or {"it": ""}))
    proc["title"] = {loc: typed}
    res = save_draft(proc, os_, program, name, {})
    if res["errors"]:
        return {"path": None, "errors": res["errors"]}
    if new.resolve() != draft:
        for s in SIDE:
            f = draft.with_name(draft.stem + s)
            if f.exists():
                f.rename(new.with_name(name + s))
        draft.unlink()                                   # its content lives on under the new name, just written
    return {"path": str(new), "errors": []}


def remove_draft(draft: Path) -> Path:
    """Move a draft (and the files beside it) to «tolte»; never a general procedure, never a deletion."""
    draft = draft.resolve()
    if DRAFTS.resolve() not in draft.parents:
        raise PermissionError("only the person's drafts can be taken away")
    dest_dir = private_dir(LIBRARY / REMOVED / draft.parent.relative_to(DRAFTS.resolve()))
    # C818: one taken away before under the same name stays — this one gets the first free «-2», «-3»… (with its files)
    name, n = draft.stem, 1
    while any((dest_dir / (name + s)).exists() for s in (".json", *SIDE)):
        n += 1
        name = f"{draft.stem}-{n}"
    for s in (".json", *SIDE):
        f = draft.with_name(draft.stem + s)
        if f.exists():
            f.rename(dest_dir / (name + s))
    return dest_dir / (name + ".json")
