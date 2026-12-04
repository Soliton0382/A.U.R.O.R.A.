# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part B (PRED_N179_B 8ee13660): the memory of the actions — one soliton per way of doing something on a
computer, found by meaning (the owner, 2 Dec: «non addestrare un modello ma sfruttare il nostro concetto solitonico
per il retrieval delle azioni»).

Three levels in one space, said apart (A3):
- «procedura»: a procedure of the general library or one the owner approved — Aurora can do it (desk_run);
- «manuale»: a task from a program's manual, its steps anchored to their section — she knows how it is done and can
  explain it, or be taught it;
- nothing the judge keeps (kno_action_words.judge, B3): she says she does not know (A2).
Kept apart from the knowledge (its own folder under the status directory, its own vectors): a manual's steps never
come into an answer about physics. The same encoder and reranker as the knowledge's.
"""
from __future__ import annotations

import json
import re
import shutil
import threading
from pathlib import Path

import numpy as np

from . import sys_config, sys_log
from .sol_schema import Soliton

LEVELS = ("procedura", "manuale")
SHOWN = 8                         # the closest actions the judge reads (B3: 5; B6: 8); a threshold on the score does not
                                  # separate «known» from «not known» (C836: right answers down to 0.009, none 0.040)
_LOCK = threading.Lock()


def folder(cfg: sys_config.Config | None = None) -> Path:
    cfg = cfg or sys_config.get()
    return Path(cfg.path("AURORA_STATUS_DIR")) / "desk_actions"


# ---- solitons from a manual's card and from the libraries ----------------------------------------------------------
ROLE_OF = {"fundamentals": "comune a tutti i programmi KDE", "plasma-desktop": "il desktop Plasma",
           "kdesu": "eseguire un comando come un altro utente"}     # handbooks with no launcher of their own
APPS = Path("/usr/share/applications")


def role(program: str, lang: str = "it", apps: Path = APPS, fields: tuple | None = None) -> str:
    """What the program is, in the words of its own launcher (B2, the owner 3 Dec: «le azioni devono essere collegate
    al loro programma»): GenericName[lang], then GenericName, then Comment[lang]; a part's handbook takes its
    program's role. «» when nothing says it."""
    if program in ROLE_OF:
        return ROLE_OF[program] if fields is None else ""
    program = PART_OF.get(program, program)
    for f in [*sorted(apps.glob(f"*.{program}.desktop")), apps / f"{program}.desktop"]:
        try:
            keys = dict(ln.split("=", 1) for ln in f.read_text(encoding="utf-8").split("\n[", 1)[0].splitlines()
                        if "=" in ln)
        except OSError:
            continue
        for k in fields or (f"GenericName[{lang}]", "GenericName", f"Comment[{lang}]"):
            if keys.get(k, "").strip():
                return keys[k].strip()[:80].lower()
    return ""


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^\w+›]", " ", s.lower()).split())


def from_cards(cards: list[tuple[str, dict]], lang: str = "it", roles=None, menus: list | None = None,
               stats: dict | None = None, meaning=None) -> list[Soliton]:
    """One soliton per action; the same action in several programs (task and steps, or keys and what they do, the
    same once normalized) is ONE soliton naming all of them (B2: «così evitiamo ripetizioni»). The same aim with
    other steps stays apart: its steps would be wrong for the other program. `menus` (part C): the programs' own
    menus, each item joined to the manual's action that speaks of it or kept as an action of source «menu»; part D:
    also their context menus, toolbars and settings pages, and `meaning` (kno_menus_meaning.Meaning, C860) checks
    the merges by meaning."""
    roles = roles or role
    groups: dict[tuple, dict] = {}
    for os_, card in cards:
        program = card["program"]
        for sec in card.get("sections", []):
            items = [(t["task"], list(t["how"]), t.get("asks") or []) for t in sec.get("tasks", [])]
            items += [(s["does"], [s["keys"]], s.get("asks") or []) for s in sec.get("shortcuts", [])]
            for title, how, asks in items:
                g = groups.setdefault((os_, _norm(title), tuple(_norm(h) for h in how)),
                                      {"os": os_, "title": title, "how": how, "programs": [], "where": [], "asks": [],
                                       "kind": card.get("source") if card.get("source") in ("man", "help")
                                       else "manuale"})
                g["asks"] += [a for a in asks if a not in g["asks"]]
                if program not in g["programs"]:
                    g["programs"].append(program)
                    g["where"].append([program, sec["section"]])
    if menus:
        from . import kno_menus
        got = kno_menus.attach(groups, menus, meaning)
        if stats is not None:
            stats.update(got)
    out = []
    for g in groups.values():
        progs = g["programs"]
        said = list(dict.fromkeys(r for r in (roles(p) for p in progs) if r))
        head = ", ".join(progs) + (f" — {'; '.join(said)}" if said else "")
        tail = f" ({g['how'][0]})" if len(g["how"]) == 1 and len(g["how"][0]) <= 25 else ". " + " ; ".join(g["how"])
        asked = f" — si chiede: {' | '.join(g['asks'])}" if g["asks"] else ""      # B3: only to be found by
        srcs = g.get("srcs") or (["menu"] if g.get("menu") else [])
        if g.get("only_menu"):                          # part C: what the program's own menu says, nothing more
            from . import kno_menus
            tail = f" ({kno_menus.SOURCES.get(srcs[0], 'menu')} {' , '.join(g['how'])})"
            tail += f" — {g['tip']}" if g.get("tip") else ""
            tail += f" — scelte: {', '.join(g['choices'])}" if g.get("choices") else ""
        elif g.get("menu"):
            from . import kno_menus
            tail += kno_menus.said(g)
        source = srcs if g.get("only_menu") else [g.get("kind", "manuale"), *srcs]   # phase 2: «man», «help»
        extra = {"level": "manuale", "os": g["os"], "program": progs[0], "programs": progs, "how": g["how"],
                 "section": g["where"][0][1], "where": g["where"], "source": source}
        if g.get("menu"):
            extra["menu"] = g["menu"]
        out.append(Soliton.new(f"{head}: {g['title']}{tail}{asked}", "desktop_actions", "knowledge", lang,
                               f"{'menu' if g.get('only_menu') else 'manual'}:{g['os']}/{progs[0]}", title=g["title"],
                               extra=extra))
    return out


def from_card(card: dict, os_: str = "linux", lang: str = "it") -> list[Soliton]:
    return from_cards([(os_, card)], lang)


def from_procedures(procs: list[dict], lang: str = "it") -> list[Soliton]:
    out = []
    for p in procs:
        title = (p.get("title") or {}).get(lang) or (p.get("title") or {}).get("en") or p.get("id", "")
        prog = (p.get("program") or {}).get("name", "")
        about = (p.get("description") or {}).get(lang, "") if isinstance(p.get("description"), dict) else ""
        text = f"{prog}: {title}. {about}".strip()
        out.append(Soliton.new(text, "desktop_actions", "knowledge", lang, f"procedure:{p.get('id')}", title=title,
                               extra={"level": "procedura", "os": p.get("os"), "program": prog, "id": p.get("id"),
                                      "params": sorted(p.get("params", {}))}))
    return out


# ---- the store ----------------------------------------------------------------------------------------------------
def save(solitons: list[Soliton], embedder, cfg: sys_config.Config | None = None) -> int:
    """All of them, written at once (rows + vectors), the old set replaced only when the new one is whole."""
    d = folder(cfg)
    seen, rows = set(), []
    for s in solitons:
        if s.sid not in seen:
            seen.add(s.sid)
            rows.append(s)
    vec = embedder.encode_documents([s.text for s in rows]) if rows else np.zeros((0, 1), dtype=np.float16)
    with _LOCK:
        tmp = d.with_name(d.name + ".new")
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True, mode=0o700)
        (tmp / "actions.jsonl").write_text("".join(json.dumps(s.to_row(), ensure_ascii=False) + "\n" for s in rows),
                                           encoding="utf-8")
        np.save(tmp / "vectors.npy", np.asarray(vec, dtype=np.float16))
        old = d.with_name(d.name + ".old")
        if old.exists():
            shutil.rmtree(old)
        if d.exists():
            d.rename(old)
        tmp.rename(d)
        if old.exists():
            shutil.rmtree(old)
    return len(rows)


def load(cfg: sys_config.Config | None = None) -> tuple[list[Soliton], np.ndarray]:
    d = folder(cfg)
    try:
        rows = [Soliton.from_row(json.loads(ln)) for ln in
                (d / "actions.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
        vec = np.load(d / "vectors.npy")
    except (OSError, ValueError):
        return [], np.zeros((0, 1), dtype=np.float16)
    return (rows, vec) if len(rows) == len(vec) else ([], np.zeros((0, 1), dtype=np.float16))


def cards_dir(cfg: sys_config.Config | None = None) -> Path:
    return folder(cfg).with_name("desk_manuals")


def menus_dir(cfg: sys_config.Config | None = None) -> Path:
    return folder(cfg).with_name("desk_menus")


def commands_dir(cfg: sys_config.Config | None = None) -> Path:
    """Phase 2: the command-line programs' options (kno_cli cards, from --help or man), one per program."""
    return folder(cfg).with_name("desk_commands")


def rebuild(embedder, procs: list[dict], cfg: sys_config.Config | None = None, reranker=None) -> int:
    """The store from every card kept (one per program), the programs' menus read (part C) and the procedures; with
    the search's reranker the menus' merge is checked by meaning (part D, C860)."""
    cards = []
    for f in sorted(cards_dir(cfg).glob("*/*.json")) + sorted(commands_dir(cfg).glob("*/*.json")):
        try:
            card = json.loads(f.read_text(encoding="utf-8"))
            from_card(card)                               # a broken card is said here, and left out
            cards.append((f.parent.name, card))
        except (OSError, ValueError, KeyError, TypeError) as e:
            sys_log.get_logger("manuals").warning("card %s: %s", f.name, e)
    from . import kno_menus
    meaning = None
    if reranker is not None:
        from .kno_menus_meaning import Meaning
        meaning = Meaning(embedder, reranker)
    n = save(from_procedures(procs) + from_cards(cards, menus=kno_menus.load_all(menus_dir(cfg)), meaning=meaning),
             embedder, cfg)
    from . import kno_action_route                     # B5: one text per program, for the desktop's own router
    kno_action_route.write(cards, cfg)
    return n


# ---- the search ---------------------------------------------------------------------------------------------------
def search(query: str, embedder, reranker, cfg: sys_config.Config | None = None, installed=None, k: int = 5,
           candidates: int = 30, programs: set | None = None) -> list[dict]:
    """The best actions for a request: dense candidates, then the reranker; programs not installed left out; with
    `programs` (the router's, B5) only their actions, the procedures always."""
    rows, vec = load(cfg)
    if not rows or not query.strip():
        return []
    q = np.asarray(embedder.encode_queries([query])[0], dtype=np.float32)
    dense = np.asarray(vec, dtype=np.float32) @ q
    def of(i):
        return rows[i].extra.get("programs") or [rows[i].extra.get("program", "")]
    order = [i for i in np.argsort(-dense) if (installed is None or any(installed(p) for p in of(i)))
             and (programs is None or rows[i].extra.get("level") == "procedura" or programs & set(of(i)))]
    order = order[:candidates]
    # C913 (PRED_C913): the command line's options, a pool of their own beside the desktop's (the router's program
    # filter does not apply): «copia una cartella con tutto» is also `cp -r`, which lost every place to Dolphin's
    cli = [i for i in np.argsort(-dense) if _cli(rows[i]) and i not in order
           and (installed is None or any(installed(p) for p in of(i)))][:CLI_POOL]
    if not order and not cli:
        return []
    scores = reranker.score([(query, rows[i].text) for i in order + cli])
    ranked = sorted(zip(order + cli, scores), key=lambda x: -float(x[1]))
    shown = ranked[:k]
    lack = min(_cli_places(query, rows), k) - sum(_cli(rows[i]) for i, _ in shown)
    if lack > 0:                                      # the best options take the last places, in the reranker's order
        extra = [r for r in ranked[k:] if _cli(rows[r[0]])][:lack]
        gui = [r for r in shown if not _cli(rows[r[0]])]
        shown = sorted([r for r in shown if _cli(rows[r[0]])] + gui[:len(gui) - len(extra)] + extra,
                       key=lambda x: -float(x[1]))
    return [{"text": rows[i].text, "score": round(float(s), 3), "dense": round(float(dense[i]), 3), **rows[i].extra}
            for i, s in shown]


CLI_POOL = 10                     # C913: the command-line options looked at besides the 30 candidates
CLI_KEEP = 2                      # places kept for them among the shown when the request names no program
CLI_TERMINAL = 4                  # ... and when it is phrased for a terminal
TERMINAL = re.compile(r"(?i)\b(terminale|riga di comando|linea di comando|comando|comandi|shell|bash|script|"
                      r"command line|command|terminal)\b|\s--?[a-z]\w*|\|")


def _cli_places(query: str, rows) -> int:
    """C913: the places kept for the command line — 4 for a request phrased for a terminal, 2 when it names no desktop
    program, none when it names one (its own actions answer it)."""
    if TERMINAL.search(f" {query} "):
        return CLI_TERMINAL
    words = set(re.findall(r"[\w.+-]+", query.lower()))
    named = {str(r.extra.get("program") or "").lower() for r in rows if not _cli(r)} & words
    return 0 if named else CLI_KEEP


def _cli(row) -> bool:
    src = row.extra.get("source") or []
    return any(x in ("help", "man") for x in (src if isinstance(src, list) else [src]))


def answer(hits: list[dict], fit: list[int] | None = None) -> str:
    """What the chat's agent reads: the actions the judge kept (`fit`, B3), the level said first, the steps with their
    source; none kept = «not known»; no judge (None) = the closest 3, said not checked."""
    if fit is not None:
        good = [hits[i] for i in fit if 0 <= i < len(hits)]
    else:
        good = hits[:3]
    if not good:
        return ("NOT KNOWN: nothing in the procedures nor in the programs' manuals answers this request. Say so; "
                "the owner can teach it in Aurora Desktop.")
    lines = []
    for h in good:
        if h["level"] == "procedura":
            lines.append(f"- PROCEDURE {h['id']} ({h['program']}, values: {', '.join(h['params']) or 'none'}): "
                         f"she can do it with desk_run — {h['text']}")
        else:
            where = "; ".join(f"{p} «{s}»" for p, s in h.get("where") or [[h["program"], h["section"]]])
            src = h.get("source") or ["manuale"]
            said = "THE MANUAL" if "manuale" in src else "THE PROGRAM'S OWN MENU" if src == ["menu"] else \
                "THE COMMAND'S OWN HELP" if src[0] in ("man", "help") else f"THE PROGRAM ITSELF ({', '.join(src)})"
            lines.append(f"- FROM {said} of {where}: {h['text']} — she knows how it is "
                         f"done, not learned as a procedure: explain it, or ask to be taught it in Aurora Desktop")
    head = "" if fit is not None else ("NOT CHECKED: the closest found; use one only if it truly does what was asked, "
                                       "otherwise say it is not known.\n")
    return head + "What Aurora knows for this request (best first):\n" + "\n".join(lines)


PART_OF = {"katepart": "kate", "plasma-desktop": "plasmashell", "fundamentals": "plasmashell",
           "kcontrol": "systemsettings", "kioworker6": "dolphin"}      # handbooks of a part, not of a program


def installed_here(program: str) -> bool:
    """A program of this computer: its executable, or its KDE/GNOME launcher (a handbook of a part — Kate's editor,
    the desktop's fundamentals — counts when its program is here)."""
    if not program:
        return False
    program = PART_OF.get(program, program)
    if shutil.which(program) or any(Path("/usr/lib").glob(f"*/libexec/kf6/{program}")):
        return True
    apps = Path("/usr/share/applications")
    return any(apps.glob(f"*.{program}.desktop")) or (apps / f"{program}.desktop").exists()
