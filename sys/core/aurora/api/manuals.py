# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📖 N179: the programs' manuals, for the admin (Administration › Manuali). The handbooks found on this computer, one
extraction at a time (local or cloud, the admin's choice; a cloud one for a public manual only), each program's card
kept under the status directory, then the actions' memory rebuilt (kno_actions) for the chat's desktop_skills."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from aurora import (desk_catalog, kno_action_route, kno_action_words, kno_actions, kno_cli, kno_manual_extract,
                    kno_manual_more, kno_manuals, kno_menus)
from fastapi import APIRouter, Depends, HTTPException

from .core import cfg, log, pipeline
from .users import admin_only

router = APIRouter()
_JOB: dict = {}
_LOCK = threading.Lock()
DOC_HTML = kno_manuals.DOC_HTML
CLOUD_WORKERS = 4


def _rebuild() -> int:
    """The actions' memory from the cards, the menus, the commands and the procedures. The merge by words only: the
    meaning check (kno_menus_meaning, rebuild's `reranker`) was measured no better (M431: wrong merges 3/40 as before,
    KWalletManager's «Chiudi tutti i portafogli» hidden behind a manual's «chiudere tutti i file aperti»)."""
    return kno_actions.rebuild(pipeline().search.embedder, desk_catalog.procedures(), cfg)


def _card_path(program: str, os_: str = "linux") -> Path:
    return kno_actions.cards_dir(cfg) / os_ / f"{program}.json"


def _menu_path(program: str, os_: str = "linux") -> Path:
    return kno_actions.menus_dir(cfg) / os_ / f"{program}.json"


def programs(doc_html: Path = DOC_HTML, lang: str = "it") -> list[dict]:
    """The programs with a handbook here: Aurora Desktop's own first, then the rest by name."""
    names = set()
    for lg in (lang, "en"):
        d = doc_html / lg
        if d.is_dir():
            names |= {p.name for p in d.iterdir() if (p / "index.docbook").is_file() and kno_manuals.SLUG.fullmatch(p.name)}
    known = set(kno_manuals.known_programs())
    out = []
    for n in sorted(names, key=lambda x: (x not in known, x)):
        card = _card_path(n)
        info = {"program": n, "desk": n in known, "installed": kno_actions.installed_here(n),
                "sources": [{"kind": s.kind, "lang": s.lang, "size": s.size} for s in kno_manuals.find(n, lang)]}
        if card.is_file():
            try:
                c = json.loads(card.read_text(encoding="utf-8"))
                info["card"] = {k: c.get(k) for k in ("tasks", "asked", "dropped", "seconds", "where")}
            except (OSError, ValueError):
                info["card"] = {"broken": True}
        menu = _menu_path(n)
        if menu.is_file():                              # part C: the program's own menus, read on the bench
            try:
                m = json.loads(menu.read_text(encoding="utf-8"))
                info["menu"] = {"items": len(m.get("items") or []), "shortcuts": m.get("shortcuts", 0)}
            except (OSError, ValueError):
                info["menu"] = {"broken": True}
        out.append(info)
    return out


@router.get("/v1/aurora/manuals", dependencies=[Depends(admin_only)])
def manuals_list() -> dict:
    with _LOCK:
        job = dict(_JOB)
    return {"programs": programs(), "job": job, "actions": len(kno_actions.load(cfg)[0])}


@router.get("/v1/aurora/manuals/{program}", dependencies=[Depends(admin_only)])
def manual_card(program: str) -> dict:
    try:
        kno_manuals._program(program)
    except kno_manuals.Refused as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    f = _card_path(program)
    if not f.is_file():
        raise HTTPException(status_code=404, detail="no card yet: extract it first")
    return json.loads(f.read_text(encoding="utf-8"))


def _run(program: str, where: str, sections: list) -> None:
    try:
        model = kno_manual_extract.model_for(where, pipeline().llm, cfg)

        def progress(i, n, title):
            with _LOCK:
                _JOB.update(done=i, of=n, section=title[:80])
        card = kno_manual_extract.manual(model, program, sections, progress,
                                         workers=CLOUD_WORKERS if where == "cloud" else 1)
        card["where"] = where
        f = _card_path(program)
        f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
        n = _rebuild()
        with _LOCK:
            _JOB.update(state="done", tasks=card["tasks"], dropped=card["dropped"], actions=n)
        log.info("manuals: %s extracted (%s), %d tasks; the actions' memory has %d", program, where, card["tasks"], n)
    except Exception as e:                              # noqa: BLE001 — said on the page, never hidden
        with _LOCK:
            _JOB.update(state="failed", why=f"{type(e).__name__}: {str(e)[:200]}")
        log.warning("manuals: %s failed: %s", program, e)


@router.post("/v1/aurora/manuals/extract", dependencies=[Depends(admin_only)])
def manuals_extract(body: dict) -> dict:
    program, where = str(body.get("program") or ""), str(body.get("where") or "")
    if where not in ("local", "cloud"):
        raise HTTPException(status_code=400, detail="where: local or cloud")
    try:
        srcs = [s for s in kno_manuals.find(program) if s.kind == "docbook"]
    except kno_manuals.Refused as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    if not srcs:
        raise HTTPException(status_code=404, detail=f"no handbook of {program} on this computer")
    with _LOCK:
        if _JOB.get("state") == "running":
            raise HTTPException(status_code=409, detail=f"one at a time: {_JOB.get('program')} is being read")
        sections = kno_manuals.sections(srcs[0])
        _JOB.clear()
        _JOB.update(state="running", program=program, where=where, done=0,
                    of=sum(1 for s in sections if s.use and s.text.strip()))
    threading.Thread(target=_run, args=(program, where, sections), daemon=True, name=f"manual-{program}").start()
    return dict(_JOB)


def _run_asks(program: str, where: str, more: bool = False) -> None:
    try:
        model = kno_manual_extract.model_for(where, pipeline().llm, cfg)
        f = _card_path(program)
        card = json.loads(f.read_text(encoding="utf-8"))
        if more:                                        # B8: the second reading first, then requests for the new
            srcs = [s for s in kno_manuals.find(program) if s.kind == "docbook"]
            if srcs:
                kno_manual_more.card_more(model, card, kno_manuals.sections(srcs[0]),
                                          workers=CLOUD_WORKERS if where == "cloud" else 1)
        t0 = time.monotonic()
        got = kno_action_words.card_asks(model, card, kno_actions.role(program),
                                         workers=CLOUD_WORKERS if where == "cloud" else 1)
        card["asks"] = {**got, "where": where, "seconds": round(time.monotonic() - t0, 1)}
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(f)
        n = _rebuild()
        with _LOCK:
            _JOB.update(state="done", asks=card["asks"], more=card.get("more"), actions=n)
        log.info("manuals: %s requests written (%s): %s; the actions' memory has %d", program, where, card["asks"], n)
    except Exception as e:                              # noqa: BLE001 — said on the page, never hidden
        with _LOCK:
            _JOB.update(state="failed", why=f"{type(e).__name__}: {str(e)[:200]}")
        log.warning("manuals: %s requests failed: %s", program, e)


@router.post("/v1/aurora/manuals/asks", dependencies=[Depends(admin_only)])
def manuals_asks(body: dict) -> dict:
    """B3: a model writes, for each task of a program's card, the requests a person would type (to find it by);
    `more` (B8): first a second reading of the manual for the tasks the first one missed."""
    program, where = str(body.get("program") or ""), str(body.get("where") or "")
    if where not in ("local", "cloud"):
        raise HTTPException(status_code=400, detail="where: local or cloud")
    try:
        kno_manuals._program(program)
    except kno_manuals.Refused as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    if not _card_path(program).is_file():
        raise HTTPException(status_code=404, detail="no card yet: extract it first")
    with _LOCK:
        if _JOB.get("state") == "running":
            raise HTTPException(status_code=409, detail=f"one at a time: {_JOB.get('program')} is being read")
        _JOB.clear()
        _JOB.update(state="running", program=program, where=where, step="more" if body.get("more") else "asks")
    threading.Thread(target=_run_asks, args=(program, where, bool(body.get("more"))), daemon=True,
                     name=f"asks-{program}").start()
    return dict(_JOB)


@router.post("/v1/aurora/manuals/judge", dependencies=[Depends(admin_only)])
def manuals_judge(body: dict) -> dict:
    """B7: the strict judge on given actions, by the model the admin picks (to compare judges on the same ones)."""
    q, where = str(body.get("query") or "")[:300], str(body.get("where") or "local")
    hits = [{"text": str(h.get("text") or "")[:1000], "program": str(h.get("program") or "")}
            for h in (body.get("hits") or [])[:kno_actions.SHOWN] if isinstance(h, dict)]
    try:
        model = kno_manual_extract.model_for(where, pipeline().llm, cfg)
    except kno_manual_extract.Refused as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    t0 = time.monotonic()
    return {"fit": kno_action_words.judge(model, q, hits), "judge_s": round(time.monotonic() - t0, 2)}


MENU_ITEMS = 3000                                       # a program's menus, read whole (Kate's: 412 leaves, M415)


@router.post("/v1/aurora/manuals/menus", dependencies=[Depends(admin_only)])
def manuals_menus(body: dict) -> dict:
    """Part C: a program's menus as the bench's reader gave them (the bench's menu_read.py: [{path, keys}]), kept beside
    the manuals' cards and merged into the actions' memory; part D: also its context menus, toolbars and settings
    (ui_read.py: {path, keys, src, tip}, src one of kno_menus.SOURCES). Data only: nothing here opens or runs a
    program."""
    program = str(body.get("program") or "")
    try:
        kno_manuals._program(program)
    except kno_manuals.Refused as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    raw = body.get("items")
    if not isinstance(raw, list) or not raw or len(raw) > MENU_ITEMS:
        raise HTTPException(status_code=400, detail=f"items: a list of 1 to {MENU_ITEMS} menu items")
    clean = [{"path": [str(x)[:160] for x in it["path"][:9]], "keys": str(it.get("keys") or "")[:60],
              **({"src": str(it["src"])} if str(it.get("src") or "") in kno_menus.SOURCES else {}),
              **({"tip": str(it["tip"])[:160]} if it.get("tip") else {})}
             for it in raw if isinstance(it, dict) and isinstance(it.get("path"), list) and it["path"]]
    card = kno_menus.card(program, clean, seconds=float(body.get("seconds") or 0))
    f = _menu_path(program)
    f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    # part D: several programs posted, the memory rebuilt once at the end (a rebuild encodes every action again)
    n = _rebuild() if body.get("rebuild", True) is not False else -1
    log.info("manuals: %s menus kept, %d items; the actions' memory has %d", program, len(card["items"]), n)
    return {"program": program, "items": len(card["items"]), "shortcuts": card["shortcuts"], "actions": n}


COMMAND_TEXT = 600_000                                  # curl's man page is ~250 kB


@router.post("/v1/aurora/manuals/commands", dependencies=[Depends(admin_only)])
def manuals_commands(body: dict) -> dict:
    """Phase 2: a command-line program's options, from the text of its `--help` or its man page (the caller runs it;
    nothing here runs a program), kept as a card of source «help» or «man» and merged into the actions' memory."""
    program, source = str(body.get("program") or ""), str(body.get("source") or "help")
    text = body.get("text")
    try:
        kno_manuals._program(program)
    except kno_manuals.Refused as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    if source not in kno_cli.SOURCES or not isinstance(text, str) or not text.strip() or len(text) > COMMAND_TEXT:
        raise HTTPException(status_code=400, detail=f"source in {kno_cli.SOURCES}, text: 1 to {COMMAND_TEXT} chars")
    card = kno_cli.card(program, text, source, str(body.get("lang") or "")[:8])
    if not card["options"]:
        raise HTTPException(status_code=400, detail="no option read from the text")
    f = kno_actions.commands_dir(cfg) / "linux" / f"{program}.json"
    f.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(card, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    n = _rebuild() if body.get("rebuild", True) is not False else -1
    log.info("manuals: %s %s kept, %d options; the actions' memory has %d", program, source, card["options"], n)
    return {"program": program, "source": source, "options": card["options"], "actions": n}


@router.post("/v1/aurora/manuals/rebuild", dependencies=[Depends(admin_only)])
def manuals_rebuild() -> dict:
    """The actions' memory again from the cards and the procedures of now (after an approval, say)."""
    return {"actions": _rebuild()}


@router.post("/v1/aurora/manuals/search", dependencies=[Depends(admin_only)])
def manuals_search(body: dict) -> dict:
    q = str(body.get("query") or "")[:300]
    p = pipeline()
    installed = kno_actions.installed_here if body.get("installed", True) else None
    t0, picked = time.monotonic(), None
    if body.get("route"):                               # B5: first the manual (the desktop's own router)
        picked = kno_action_route.route(q, p.search.reranker, cfg, installed)
    route_s = round(time.monotonic() - t0, 3)
    hits = kno_actions.search(q, p.search.embedder, p.search.reranker, cfg, k=kno_actions.SHOWN, installed=installed,
                              programs=set(picked) if picked else None)
    out = {"hits": hits, "route": picked, "route_s": route_s}
    if body.get("judge"):
        t0 = time.monotonic()                           # B3: the local model judges, as a private chat's agent would
        out.update(fit=kno_action_words.judge(p.llm, q, hits), judge_s=round(time.monotonic() - t0, 2))
    return out
