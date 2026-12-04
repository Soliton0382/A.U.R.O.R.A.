# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part C (PRED_N179_C 797fa5d1): a program's own menus and shortcuts, read from the running program's
accessibility tree (the bench's menu_read.py, on the virtual desktop only), merged into the actions' memory.

A menu item is an action: its path (File › Salva come…), its shortcut, its program. The same action the manual gave
(the item's path written in the task's steps, or the same keys of the same program) is ONE action that says both
sources («manuale» and «menu»); an item no manual speaks of is a new action of source «menu». Data the program lists in
a menu (its recent files, the journal's units, the system's log names) are not actions: a submenu of more than
DATA_LIST items with no shortcut among them is kept as one entry, its items never stored.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

DATA_LIST = 40
# Qt gives an item's mnemonic (Alt + the underlined letter) where it has no shortcut: not a shortcut of the program
_MNEMONIC = re.compile(r"^Alt\+(\w)$", re.I)
_KEY = {"spazio": "space", "invio": "return", "enter": "return", "canc": "del", "delete": "del", "maiusc": "shift",
        "esc": "esc", "escape": "esc", "ins": "ins", "insert": "ins", "pagsu": "pgup", "pagup": "pgup",
        "pggiù": "pgdown", "paggiù": "pgdown", "pagdown": "pgdown", "backspace": "backspace", "tab": "tab",
        "control": "ctrl", "meta": "meta", "win": "meta", "home": "home", "inizio": "home", "fine": "end",
        "end": "end", "freccia su": "up", "freccia giù": "down", "sinistra": "left", "destra": "right",
        "freccia sinistra": "left", "freccia destra": "right", "su": "up", "giù": "down", "space": "space",
        "return": "return", "left": "left", "right": "right", "up": "up", "down": "down", "pgup": "pgup",
        "pgdown": "pgdown", "del": "del", "↑": "up", "↓": "down", "←": "left", "→": "right", "↖": "home",
        "↘": "end"}                                     # C910: the handbooks write arrows as glyphs
FAMILY = {"katepart": "kate", "kioworker6": "dolphin"}        # a part's handbook speaks for its program's menus
COMMON = "fundamentals"                                      # the KDE fundamentals: File › Salva in every program


def _plain(s: str) -> str:
    s = s.replace("…", "").replace("...", "").replace("&", "")
    return " ".join(re.sub(r"[^\w›+]", " ", s.lower()).split())


def path_text(path: list) -> str:
    return " › ".join(p.replace("&", "").strip() for p in path)


def shortcut(keys: str, name: str = "") -> str:
    """The real shortcut of an item: AT-SPI's «mnemonic;sequence;shortcut» or Qt's one string, the mnemonic dropped."""
    parts = [p.strip() for p in (keys or "").split(";")]
    k = next((p for p in reversed(parts) if p), "")
    m = _MNEMONIC.match(k)
    if m and m.group(1).lower() in name.lower():
        return ""
    return k


_MODS = ("ctrl", "shift", "alt", "meta")


def keyset(text: str) -> set:
    """«Ctrl+C / Ctrl+Ins», «Ctrl+Maiusc+S», «Ctrl++», «Ctrl+/» as a set of normalized sequences; a lone word that is
    no key («Copia») is none."""
    out = set()
    for alt in re.split(r"\s+(?:/|o|oppure)\s+|\s*,\s+", (text or "").strip()):
        alt = alt.split(". ")[0].strip()                 # «Ctrl+A. Questo …»: the keys, not the sentence after
        alt = alt.rstrip(".") if not alt.endswith("+.") else alt[:-1]
        keys = [k.strip().lower() for k in re.split(r"\+(?!$)", alt)] if alt else []
        keys = [_KEY.get(k, k) for k in keys if k]
        rest = [k for k in keys if k not in _MODS]
        mods = sorted(k for k in keys if k in _MODS)
        if len(rest) != 1 or not (mods or len(rest[0]) == 1 or rest[0] in _KEY.values()
                                  or re.fullmatch(r"f\d{1,2}", rest[0])):
            continue
        out.add("+".join(mods + rest))
    return out


_FUNC = {"o", "oppure", "e", "per", "poi", "quindi", "se", "nel", "nella", "dal", "dalla", "del", "della", "premi",
         "premere", "oppure", "dove", "che", "con", "in", "a"}


def _bounded(want: str, st: str) -> bool:
    """`want` inside the step `st`, ending there: not «Copia» inside «Copia input a › Nessuna», not «Salva sessione»
    for «Salva sessione come» (what follows is a word like «o», «per», or keys)."""
    j = st.find(want)
    if j < 0 or (j and st[j - 1] != " "):
        return False
    after = st[j + len(want):].strip()
    return not after or after.split()[0] in _FUNC or bool(keyset(after))


def _step_hit(want: str, leaf: str, steps: list, title_stems: set, own: bool, dialog: bool = False,
              title: str = "") -> bool:
    """The item is a step of the task — its path, or (same program) its own name as the whole step or, when it is long,
    inside one — and the task ends there (no further step but keys) or is named like it (two words in common: the
    later steps are the item's dialog). Not a task that only passes through the item: an item that opens a dialog
    («Configura KSudoku…») joins only a task named with one of its words."""
    lw = leaf.split()
    if dialog and not _stems(leaf) & title_stems:
        return False
    if own and len(lw) >= 2 and leaf == title:                # the task is named as the item («Espandi abbreviazione»)
        return True
    for i, st in enumerate(steps):
        found = _bounded(want, st) or (own and len(lw) >= 2 and st == leaf) or (own and len(lw) >= 3 and
                                                                                 _bounded(leaf, st))
        if not found:
            continue
        if all(keyset(x) for x in steps[i + 1:]) or len(_stems(leaf) & title_stems) >= 2:
            return True
    return False


def _stems(text: str) -> set:
    return {w[:5] for w in re.findall(r"\w+", text.lower()) if len(w) >= 4}


SOURCES = {"menu": "menu", "contesto": "menu contestuale", "barra": "barra degli strumenti",
           "impostazioni": "impostazioni"}            # part D: where in the program an item was read
FOLDED = ("menu", "contesto")                         # a settings page's options are never a list of data


def items(raw: list) -> list[dict]:
    """The bench's raw leaves ({path, keys, role, src, tip}) as actions: real shortcuts only, data lists folded — the
    shortest submenu (below the menu bar's own) with more than DATA_LIST leaves and no shortcut among them is one
    entry, with the names of its first choices."""
    leaves = []
    for it in raw:
        path = [str(p) for p in it.get("path") or [] if str(p).strip()]
        src = str(it.get("src") or "menu")
        keys = str(it.get("keys") or "")
        if path and "\t" in path[-1]:                  # a context menu's «Copia\tCtrl+C»: the name, then its keys
            name, after = path[-1].split("\t", 1)
            path[-1] = name.strip() or path[-1]
            keys = after.strip() if keyset(after) and not shortcut(keys, path[-1]) else keys
        if path and src in SOURCES:
            x = {"path": path, "keys": shortcut(keys, path[-1])}
            if src != "menu":
                x["src"] = src
            if str(it.get("tip") or "").strip() and _plain(str(it["tip"])) != _plain(path[-1]):
                x["tip"] = str(it["tip"]).strip()[:160]
            leaves.append(x)
    under: dict[tuple, list] = {}
    for x in leaves:
        if x.get("src", "menu") in FOLDED:
            for n in range(2, len(x["path"])):
                under.setdefault(tuple(x["path"][:n]), []).append(x)
    folds = sorted((p for p, xs in under.items() if len(xs) > DATA_LIST and not any(x["keys"] for x in xs)), key=len)
    out, done = [], set()
    for x in leaves:
        top = next((p for p in folds if tuple(x["path"][:len(p)]) == p), None) \
            if x.get("src", "menu") in FOLDED else None
        if top is None:
            out.append(x)
        elif top not in done:
            done.add(top)
            kids = list(dict.fromkeys(y["path"][len(top)] for y in under[top]))
            out.append({"path": list(top), "keys": "", "list": len(under[top]), "choices": kids[:12],
                        **({"src": x["src"]} if "src" in x else {})})
    seen, uniq = set(), []
    for x in out:
        k = (path_text(x["path"]), x["keys"], x.get("src", "menu"))
        if k not in seen:
            seen.add(k)
            uniq.append(x)
    return uniq


def card(program: str, raw: list, os_: str = "linux", seconds: float = 0.0) -> dict:
    got = items(raw)
    per: dict[str, int] = {}
    for x in got:
        per[x.get("src", "menu")] = per.get(x.get("src", "menu"), 0) + 1
    return {"program": program, "os": os_, "source": "menu", "items": got, "read": len(raw),
            "shortcuts": sum(1 for x in got if x["keys"]), "folded": sum(1 for x in got if x.get("list")),
            "sources": per, "seconds": seconds}


# ---- merged with the manuals' actions (kno_actions.from_cards' groups) ------------------------------------------
def _family(program: str) -> str:
    return FAMILY.get(program, program)


def _task_keys(g: dict) -> set:
    return set().union(*[keyset(h) for h in g["how"]] or [set()])


def _lexical(groups: dict, entries: list) -> None:
    """kno_menus' rules of part C (C859): the item's path in a task's steps, or the same keys and a word in common;
    then C860's keys' conflict: an item with keys never joins a task whose keys are other ones."""
    by_path, by_keys = [], {}
    for g in groups.values():
        fams = {_family(p) for p in g["programs"]}
        by_path.append((g, fams, [_plain(h) for h in g["how"]]))
        g.setdefault("_stems", _stems(g["title"] + " " + " ".join(g["how"])))
        g.setdefault("_tstems", _stems(g["title"]))
        g.setdefault("_title", _plain(g["title"]))
        if len(g["how"]) == 1:
            for k in keyset(g["how"][0]):
                by_keys.setdefault(k, []).append((g, fams))
    for e in entries:
        it, fam, want, keys = e["it"], e["fam"], e["want"], e["keys"]
        hits = []
        if len(it["path"]) >= 2:
            leaf = _plain(it["path"][-1])
            hits = [g for g, fams, steps in by_path if (fam in fams or COMMON in fams)
                    and _step_hit(want, leaf, steps, g["_tstems"], fam in fams,
                                  it["path"][-1].rstrip().endswith(("…", "...")), g["_title"])]
        if not hits and keys:
            ks, words = keyset(keys), _stems(e["pt"])
            hits = [g for k in ks for g, fams in by_keys.get(k, []) if fam in fams and words & g["_stems"]]
        ik = keyset(keys)
        e["hits"] = [g for g in {id(g): g for g in hits}.values() if not _conflict(ik, _task_keys(g))]


def _conflict(a: set, b: set) -> bool:
    """C860: the same key with other modifiers (KPat's Ctrl+Shift+N is not the manual's Ctrl+N); keys on other keys
    may be a second shortcut of the same action (Dolphin's Indietro: Alt+Left and Backspace)."""
    if not a or not b or a & b:
        return False
    return bool({k.rsplit("+", 1)[-1] for k in a} & {k.rsplit("+", 1)[-1] for k in b})


def _resolve(groups: dict, entries: list, meaning, stats: dict) -> None:
    """The words' merges, checked by meaning; the items left alone joined to the closest manual action when the
    meaning says they are the same (kno_menus_meaning, C860)."""
    _lexical(groups, entries)
    if meaning is None:
        return
    from . import kno_menus_meaning as KM
    for e in entries:
        e["text"] = KM.item_text(e["it"]["path"], e["keys"], e["it"].get("tip", ""))
    pairs = [(i, g) for i, e in enumerate(entries) for g in e["hits"]]
    score = {}
    for (i, g), s in zip(pairs, meaning.alike([(entries[i]["text"], KM.action_text(g)) for i, g in pairs])):
        score[(i, id(g))] = s
    for i, e in enumerate(entries):                     # one item is one action: the hits far below its best are not
        best = max((score[(i, id(g))] for g in e["hits"]), default=0.0)
        keep = [g for g in e["hits"] if score[(i, id(g))] >= max(KM.KEEP, best - KM.MARGIN)]
        stats["dropped"] = stats.get("dropped", 0) + len(e["hits"]) - len(keep)
        e["hits"] = keep
    alone = [e for e in entries if not e["hits"] and len(e["it"]["path"]) >= 2]
    manual = [g for g in groups.values() if not g.get("only_menu")]
    fams = [{_family(p) for p in g["programs"]} for g in manual]
    near = meaning.nearest([(e["text"], {e["fam"], COMMON}) for e in alone], manual, fams)
    for e, (j, s) in zip(alone, near):
        if j >= 0 and s >= KM.JOIN and not _conflict(keyset(e["keys"]), _task_keys(manual[j])):
            e["hits"] = [manual[j]]
            stats["joined"] = stats.get("joined", 0) + 1


def attach(groups: dict, menus: list[dict], meaning=None) -> dict:
    """Mutates `groups` (kno_actions.from_cards): each item joins the manual actions that speak of it, or becomes a
    new group of its source (the same item in several programs: one group naming them all). The menu bar first; an
    item read elsewhere in the program (a toolbar's, a context menu's) with the name of one of its menu items is that
    item (Qt gives both the same action). `meaning` (kno_menus_meaning.Meaning): C860's check. Returns the counts."""
    stats = {"items": 0, "known": 0, "new": 0}
    entries = []
    for m in menus:
        for it in m.get("items", []):
            pt, keys = path_text(it["path"]), it.get("keys", "")
            entries.append({"program": m["program"], "os": m.get("os", "linux"), "fam": _family(m["program"]),
                            "it": it, "src": it.get("src", "menu"), "pt": pt, "keys": keys, "want": _plain(pt),
                            "leaf": _plain(it["path"][-1])})
    new: dict[tuple, dict] = {}
    by_leaf: dict[tuple, list] = {}
    for phase in (True, False):
        part = [e for e in entries if (e["src"] == "menu") == phase]
        if not phase:
            for e in part:
                same = by_leaf.get((e["program"], e["leaf"]))
                if same and not _conflict(keyset(e["keys"]), set().union(*[_task_keys(g) for g in same])):
                    e["same"] = same
            if any(e.get("same") for e in part):
                stats["same_item"] = sum(1 for e in part if e.get("same"))
        _resolve(groups, [e for e in part if not e.get("same")], meaning, stats)
        for e in part:
            hits = e.get("same") or e["hits"]
            program, pt, keys, src = e["program"], e["pt"], e["keys"], e["src"]
            stats["items"] += 1
            where = [program, f"{SOURCES[src]} › {pt}"]
            if hits:
                stats["known"] += 1
                for g in hits:
                    g.setdefault("menu", [])
                    g.setdefault("srcs", [])
                    if [program, pt, keys] not in g["menu"]:
                        g["menu"].append([program, pt, keys])
                    if src not in g["srcs"]:
                        g["srcs"].append(src)
                    if program not in g["programs"]:
                        g["programs"].append(program)
                        g["where"].append(where)
            else:
                stats["new"] += 1
                it = e["it"]
                g = new.setdefault((e["os"], "menu", e["want"], keys), {
                    "os": e["os"], "title": it["path"][-1].replace("&", "").rstrip(".…").strip(),
                    "how": [pt] + ([keys] if keys else []), "programs": [], "where": [], "asks": [], "menu": [],
                    "srcs": [src], "only_menu": True, "choices": it.get("choices", []), "tip": it.get("tip", "")})
                if program not in g["programs"]:
                    g["programs"].append(program)
                    g["where"].append(where)
                    g["menu"].append([program, pt, keys])
                hits = [g]
            if phase:
                by_leaf.setdefault((program, e["leaf"]), [])
                by_leaf[(program, e["leaf"])] += [g for g in hits if g not in by_leaf[(program, e["leaf"])]]
    for k, g in new.items():
        groups[k] = g
    for g in groups.values():
        g.pop("_stems", None)
        g.pop("_tstems", None)
        g.pop("_title", None)
    return stats


def said(g: dict) -> str:
    """The menu's words added to a manual action's text (only what its steps do not say already)."""
    steps = " ".join(_plain(h) for h in g["how"])
    extra = []
    for _, pt, keys in g.get("menu", []):
        bit = pt if _plain(pt) not in steps else ""
        if keys and not keyset(keys) & set().union(*[keyset(h) for h in g["how"]] or [set()]):
            bit = f"{bit} ({keys})" if bit else keys
        if bit and bit not in extra:
            extra.append(bit)
    return f" — nel menu: {'; '.join(extra)}" if extra else ""


# ---- the menu cards kept (one per program, beside the manuals' cards) ----------------------------------------------
def load_all(folder: Path) -> list[dict]:
    out = []
    for f in sorted(Path(folder).glob("*/*.json")):
        try:
            c = json.loads(f.read_text(encoding="utf-8"))
            if c.get("source") == "menu" and isinstance(c.get("items"), list) and c.get("program"):
                out.append({**c, "os": f.parent.name})
        except (OSError, ValueError):
            continue
    return out
