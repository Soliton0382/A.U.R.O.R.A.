# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Runs: ask (with attachments), acquire, the run list, their live events, history."""
from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse

from .core import _runs, answer_or_acquire, mine, own_run, auth, cfg, edit_pictures, make_video, picture_intent, pipeline, quiet, start_run, video_busy_answer, wait_events
from .core_guard import live
from .users import admin_only  # noqa: E402

router = APIRouter()


# ---- native: runs and events -----------------------------------------------------------------
@router.post("/v1/aurora/ask", dependencies=[Depends(auth)])
async def ask(request: Request) -> dict:
    """{"question": str, "attachments": [{"name", "mime", "data": base64}], "remember": true} -> {"run_id"}.

    "remember": false leaves the memory untouched (checks and tests must not become memories); it asks the vault alone,
    unless "tools": true — then the whole path (the tools' router, the agent and plugins, the shadow, the searches) with
    nothing remembered and no earlier turn read as context (the benchmarks, C270).
    "lessons": true answers with her lessons of method (kno_lessons): off by default since M191 (no effect measured).
    "roles": {role: {"provider", "model"}} (the admin only) — the models of this run alone, the installation's
    untouched (the benchmarks, C280).
    "think": vault, light, medium, deep or auto — how much to think for this message (kno_think; default the setting).
    "sources": ["legal", "medicine", …] — 📚 the vault's domains to search (kno_scope: groups or domain ids, several
    together; absent or ["auto"]: as before). Anything else: 422. The question then goes to the vault pipeline.
    "suggest": true asks for follow-up questions after a knowledge answer (the WebUI); "focus": [{"source", "domain"}]
    are the sources a suggested follow-up carries (kno_followup). "reply_to": {"run_id", "text"} is the message the owner
    replies to (↩️): read as the last turn, with its sources, however old (kno_followup.quoted). "shadow_seed": true (script/shadow_seed.py, with
    "remember": false) casts the answer's shadow as a seed (kno_shadow)."""
    body = await request.json()
    question = body.get("question", "").strip()
    anon = body.get("anonymous") is True             # 🕶️ the anonymous chat (sys_anon): nothing remembered, no trace
    if anon:                                          # C1109 (audit 26 Dec): the switch closed the page, not this door
        from aurora import sys_users_groups
        if not sys_users_groups.may_use_now(cfg.now(), "anonchat"):
            raise HTTPException(status_code=403, detail="the anonymous chat is not open to you")
    remember = body.get("remember", True) is not False and not anon
    suggest = body.get("suggest") is True
    from aurora.kno_think import MODES
    think = str(body.get("think") or "").lower() or None          # how much to think for this message (kno_think)
    if think and think not in MODES:
        raise HTTPException(status_code=422, detail=f"think: one of {', '.join(MODES)}")
    from aurora import kno_scope
    try:
        sources = kno_scope.parse(body.get("sources"))                  # 📚 the vault's domains to search
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    seed = body.get("shadow_seed") is True and not remember
    roles = None
    if body.get("roles"):                            # C280: a benchmark's models for this run only (the admin's)
        from aurora import mdl_router
        from .core import _admin, me
        if me() != _admin():
            raise HTTPException(status_code=403, detail="roles: only the admin")
        try:
            roles = mdl_router.check_roles(body["roles"])
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e))
    full = body.get("tools") is True or anon         # with remember: false, the whole path (tools, agent, search)
    lessons = body.get("lessons") is True            # her lessons of method (kno_lessons): only when asked (M191)
    from aurora import kno_followup, sol_schema
    focus = kno_followup.clean_focus(body.get("focus"), sol_schema.load_taxonomy())
    quote = kno_followup.quoted(pipeline().reader, body.get("reply_to"))      # ↩️ the message replied to
    files = []
    if body.get("attachments"):
        from aurora.kno_attach import AttachmentHandler, is_image
        handler = AttachmentHandler(pipeline(), cfg)
        for a in body["attachments"]:
            name = os.path.basename(a.get("name") or "file")
            try:
                data = base64.b64decode(a.get("data", ""), validate=True)
                handler.check(name, data, a.get("mime", ""))
            except (binascii.Error, ValueError) as e:
                raise HTTPException(status_code=422, detail=str(e))
            files.append((name, data, a.get("mime", "")))
        if not question:
            from aurora import sys_lang                  # asked in the language of whoever sent the file (C526)
            question = (sys_lang.say("Descrivi l'immagine.", "Describe the picture.", cfg.now())
                        if all(is_image(n, m) for n, _, m in files)
                        else sys_lang.say("Di cosa parla questo documento?", "What is this document about?", cfg.now()))
    if not question:
        raise HTTPException(status_code=400, detail="empty question")
    if body.get("talk") is True and remember and not files and not focus and not quote and not think and not sources:
        # 🗣️ a sentence of the chat's hands-free conversation (owner, 3 Nov): a call's quick path, plain talk at once
        from .call import _talk
        from .core_route import mood_wrap
        return {"run_id": start_run(question, origin="webui", job=mood_wrap(question, _talk))["id"]}
    def job(q, emit, run_id):
        attached = []
        if files and remember:                         # kept to show them again in the conversation (sys_uploads)
            from aurora import sys_uploads
            for name, data, mime in files:
                sys_uploads.save(cfg, run_id, name, mime, data)
        from aurora.kno_attach import is_image
        pictures = [(n, d) for n, d, m in files if is_image(n, m)]
        busy = video_busy_answer(q, emit, run_id)
        if busy:
            return busy
        if pictures:                                   # "anima questa foto": a video from the attached picture
            from aurora import mdl_video
            vp = mdl_video.plan(pipeline()._for("route"), q, True)
            if vp:
                return make_video(q, vp, pictures[0] if vp["from_picture"] else None, emit, run_id, remember)
        if pictures and picture_intent(q) == "edit":    # "ritagliala", "in bianco e nero": an edit, not a question
            return edit_pictures(q, pictures, emit, run_id, remember)
        if files:
            from aurora.kno_attach import AttachmentHandler
            attached = AttachmentHandler(pipeline(), cfg).prepare(files, q, emit, run_id)
        # remember: false asks the vault alone — unless "tools": true, everything on with nothing remembered (C270)
        # a suggested follow-up, or 📚 sources chosen (kno_scope), is a question for the vault: no shadow, no tools
        if attached or (not remember and not full) or focus or sources:
            ans = pipeline().run(q, emit=emit, run_id=run_id, attached=attached, remember=remember, focus=focus,
                                 suggest=suggest, think=think, quote=quote, alone=seed, lessons=lessons, sources=sources)
            if seed and cfg["AURORA_SHADOW"] and not attached and not ans.abstained and ans.mode == "knowledge" and ans.sources:
                from aurora import kno_shadow
                kno_shadow.add(cfg, pipeline().search.embedder, q, ans.text, ans.sources, origin="seed",
                               follow=ans.suggestions)
            return ans
        return answer_or_acquire(q, emit, run_id, suggest=suggest, think=think, quote=quote, remember=remember,
                                 lessons=lessons)
    if remember:                                     # 😠 the person's own words (a check's or a benchmark's are not)
        from .core_route import mood_wrap
        job = mood_wrap(question, job)
    if anon:
        from aurora import sys_context
        with sys_context.anonymous():                    # copied into the run's thread: its traces are not written
            return {"run_id": start_run(question, origin="anon", job=job)["id"]}
    if roles is None:
        return {"run_id": start_run(question, origin="webui", job=job)["id"]}
    from aurora import mdl_router
    token = mdl_router.RUN_ROLES.set(roles)             # copied into the run's thread (sys_context.start), then reset here
    try:
        return {"run_id": start_run(question, origin="webui", job=job)["id"]}
    finally:
        mdl_router.RUN_ROLES.reset(token)


@router.post("/v1/aurora/shadow/import", dependencies=[Depends(auth)])
def shadow_import() -> dict:
    """The seed published with the code (config/shadow_seed.json) into this user's shadow (script/shadow_seed.py)."""
    import json
    from aurora import kno_shadow
    f = cfg.root / "sys" / "core" / "config" / "shadow_seed.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="no seed published yet (config/shadow_seed.json)")
    rows = kno_shadow.seed_for(cfg, json.loads(f.read_text(encoding="utf-8")))     # its domains and language
    return {**kno_shadow.import_seed(cfg, pipeline().search.embedder, rows),
            **kno_shadow.stats(cfg)}


@router.post("/v1/aurora/acquire", dependencies=[Depends(auth)])
async def acquire(request: Request) -> dict:
    """An external action: the WebUI calls it only on the owner's click (AURORA_CONFIRM_EXTERNAL_ACTIONS)."""
    question = (await request.json()).get("question", "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="empty question")

    def job(q, emit, run_id):
        from aurora.kno_acquire import ArxivAgent
        return ArxivAgent(pipeline(), cfg).run(q, emit, run_id)
    return {"run_id": start_run(question, origin="acquire", job=job)["id"]}


@router.get("/v1/aurora/addons", dependencies=[Depends(auth)])
def addons() -> dict:
    """The installed add-ons' pages (sys_addons): the WebUI imports each entry module."""
    from aurora import sys_addons, sys_users_groups
    from .core import BASE, _admin, me
    who, admin = me(), _admin()
    return {"addons": sys_addons.listing(lambda n: sys_users_groups.may_use(BASE.base or BASE, who, f"addon:{n}", admin))}


@router.get("/v1/aurora/chat/commands", dependencies=[Depends(auth)])
def chat_commands(lang: str = "it") -> dict:
    """The «/» commands the composer lists (N158): a tool asked for by name; the automatic routing stays the default."""
    from aurora import chat_commands as C, sys_lang
    from .core_route import available_plugins
    # the reader's chosen language wins over the browser's (the composer sends navigator.language: C955)
    return {"commands": C.listing(sys_lang.reader(), available_plugins())}


@router.get("/v1/aurora/runs", dependencies=[Depends(auth)])
def runs() -> list[dict]:
    return [{"id": r["id"], "question": r["question"], "origin": r["origin"], "started": r["started"],
             "done": r["done"], "events": len(r["events"])} for r in reversed(_runs.values()) if mine(r)]


@router.get("/v1/aurora/runs/busy", dependencies=[Depends(admin_only)])
def runs_busy() -> dict:
    """How many runs of any user are working: a count, nothing of their questions (C512: the sentinel saw only the
    admin's runs, so a user's chat that searched the web looked like a connection «from nothing»)."""
    return {"open": sum(not r["done"] for r in list(_runs.values()))}


@router.get("/v1/aurora/runs/{run_id}/events", dependencies=[Depends(auth)])
async def run_events(request: Request, run_id: str, after: int = 0):
    run = own_run(run_id)                               # another user's run: as if it did not exist

    async def gen():
        seen = after
        while True:
            events, done = await asyncio.to_thread(wait_events, run, seen)
            for e in events:
                yield f"data: {json.dumps(e, ensure_ascii=False, default=str)}\n\n"
            seen += len(events)
            if done and seen >= len(run["events"]):
                yield "event: end\ndata: {}\n\n"
                break
    return StreamingResponse(quiet(live(request, gen())), media_type="text/event-stream")   # C535: caller re-checked


@router.get("/v1/aurora/chat/anon", dependencies=[Depends(auth)])
def anon_chat() -> dict:
    """🕶️ The anonymous chat of this person (sys_anon): its turns while its 24 hours last."""
    from aurora import sys_anon, sys_context
    return sys_anon.load(cfg, sys_context.user())


@router.post("/v1/aurora/chat/anon", dependencies=[Depends(auth)])
async def anon_chat_add(request: Request) -> dict:
    """{"turns": [{"role", "text", "created_at"}]}: kept sealed, only to be shown again."""
    from aurora import sys_anon, sys_context
    d = sys_anon.add(cfg, (await request.json()).get("turns") or [], sys_context.user())
    return {"started": d["started"], "expires": d["expires"], "n": len(d["turns"])}


@router.delete("/v1/aurora/chat/anon", dependencies=[Depends(auth)])
def anon_chat_clear() -> dict:
    """Emptied now, its key too."""
    from aurora import sys_anon, sys_context
    return {"cleared": sys_anon.clear(cfg, sys_context.user())}
