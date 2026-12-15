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


_CUT = re.compile(r"[«»\"“”›|:;,()]")


def _ends(want: str, st: str) -> bool:
    """`want` inside the step, nothing after it but keys («File › Salva o Ctrl+S»): not «Copia» in «Copia nella vista
    divisa inattiva» (C860, 16 Dec)."""
    j = st.find(want)
    if j < 0 or (j and st[j - 1] != " "):
        return False
    after = st[j + len(want):].split()
    return not after or bool(keyset(" ".join(after))) or (after[0] in ("o", "oppure", "or")
                                                           and bool(keyset(" ".join(after[1:]))))


def _label(leaf: str, raw: str) -> bool:
    """The item's name is a whole label of the step — quoted, between two ›, or the whole step — not a piece of a
    longer one («Ritorno a capo dinamico» is not «Ignora i limiti delle parole per il ritorno a capo dinamico»)."""
    return _plain(raw) == leaf or any(_plain(x) == leaf for x in _CUT.split(str(raw)))


def _path_hit(e: dict, g: dict, steps: list, own: bool) -> bool:
    """C860 by identity (owner, 16 Dec: «C860 ok»): the item's whole path in a step (or across a step and the next),
    the task ending there and passing through no other menu item unless it is only a list of items (Emmet's «Aumenta
    numero di 1 | di 10»); or, in its own program, its name of three words or more as a whole label of a step. An
    item opening a dialog («Configura…») joins only a task named with one of its words (part C's rule, kept)."""
    how, want, leaf = g["how"], e["want"], _plain(e["it"]["path"][-1])
    if e["it"]["path"][-1].rstrip().endswith(("…", "...")) and not _stems(leaf) & g["_tstems"]:
        return False                                  # a dialog joins only a task named with one of its words
    listed = all("›" in h or keyset(h) for h in how)
    for i, st in enumerate(steps):
        if listed or not any("›" in h for j, h in enumerate(how) if j != i):
            if _ends(want, st) and all(keyset(x) for x in steps[i + 1:]):
                return True
            if "›" in how[i] and i + 1 < len(steps) and _ends(want, st + " " + steps[i + 1]) and \
                    all(keyset(x) for x in steps[i + 2:]):
                return True
        if own and len(_stems(leaf)) >= 3 and _label(leaf, how[i]) and (
                all(keyset(x) for x in steps[i + 1:]) or len(_stems(leaf) & g["_tstems"]) >= 2):
            return True
    return False


def _lexical(groups: dict, entries: list) -> None:
    """Which manual actions an item is (C860, 16 Dec — merge only on identity, a duplicate is better than a wrong
    merge): its path or its exact name in the task's steps (_path_hit); else its very shortcut — a real one, not
    Qt's mnemonic — on a one-shortcut entry of its program with two words in common, or all of the item's; never a
    task whose keys are other ones (_conflict). Measured on fresh samples of 40: 0 wrong (M467)."""
    by_path, by_keys = [], {}
    for g in groups.values():
        fams = {_family(p) for p in g["programs"]}
        by_path.append((g, fams, [_plain(h) for h in g["how"]]))
        g.setdefault("_stems", _stems(g["title"] + " " + " ".join(g["how"])))
        g.setdefault("_tstems", _stems(g["title"]))
        g.setdefault("_title", _plain(g["title"]))
        if len(g["how"]) == 1 and keyset(g["how"][0]):
            by_keys.setdefault(frozenset(keyset(g["how"][0])), []).append((g, fams))
    for e in entries:
        it, fam, keys = e["it"], e["fam"], e["keys"]
        hits = []
        if len(it["path"]) >= 2:
            hits = [g for g, fams, steps in by_path if (fam in fams or COMMON in fams)
                    and _path_hit(e, g, steps, fam in fams)]
        if not hits and keys and not _MNEMONIC.match(keys.strip()):
            words = _stems(it["path"][-1])
            hits = [g for g, fams in by_keys.get(frozenset(keyset(keys)), []) if fam in fams and words
                    and (len(words & g["_tstems"]) >= 2 or words <= g["_tstems"])]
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
                same = by_leaf.get((e["program"], e["leaf"])) if e["src"] != "impostazioni" else None   # C860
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
