# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Routines (sys_routines): proposals, the owner's routines, the tick of aurora-rem."""
from __future__ import annotations

import json
import re
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from .core import _admin, _run_lock, _runs, auth, cfg, everyone, log, me, note, pipeline, plugin_host, start_run

from .users import admin_only, may_manage  # noqa: E402

router = APIRouter()


def _reader() -> str:
    """"it" or "en": the language of the person served, not the machine's (C526)."""
    from aurora import sys_lang
    return sys_lang.reader(cfg.now())


def _t(it: str, en: str) -> str:
    return en if _reader() == "en" else it


# ---- routines: periodic checks the owner switched on (sys_routines) -------------------------------------

def _routine_job(r: dict):
    from aurora import sys_routines
    from aurora.kno_answer import Answer

    def job(q, emit, run_id):
        ok, text, files = True, "", []
        kept_out: list[str] = []                             # set by an agent's run that used a memory: false server
        reads = ""                                           # N154: what an agent's reading tools gave back
        if r["kind"] == "story":                             # Aurora's videos on a schedule (kno_story_auto)
            from aurora import kno_story_auto
            try:
                if r.get("action") == "publish":
                    text = kno_story_auto.publish(cfg, plugin_host(), emit, run_id, str(r.get("format") or ""), pipeline().llm)
                    ok = not text.startswith("Video «")
                else:
                    out = kno_story_auto.make(pipeline(), cfg, plugin_host(), emit)
                    text = f"🎬 Video pronto: «{out['topic']}» ({out['length_s']:.0f} s, {out['video']})" + (
                        "\nScartati: " + " · ".join(out["tried"]) if out["tried"] else "")
            except Exception as e:                       # noqa: BLE001 - a failed video is recorded and said
                log.exception("routine %s (video) failed", r["id"])
                ok, text = False, f"{type(e).__name__}: {str(e)[:300]}"
            ans = Answer(run_id, q, text, False, mode="agent")
        elif r["kind"] == "firewall":                         # the firewall restarted on a schedule (sec_fwpower)
            from aurora import sec_fwpower
            try:
                out = sec_fwpower.restart(cfg)
                ok = out["ok"]
                text = (f"🔥 Firewall riavviato: di nuovo raggiungibile dopo {out['away_s']} s" if ok else
                        f"⚠️ Firewall riavviato ma la sua API non risponde dopo {out['away_s']} s: controllalo")
            except Exception as e:                       # noqa: BLE001 - a restart not sent is recorded and said
                log.exception("routine %s (firewall) failed", r["id"])
                ok, text = False, _t(f"Riavvio del firewall non inviato: {type(e).__name__}: {str(e)[:300]}", f"The firewall's restart was not sent: {type(e).__name__}: {str(e)[:300]}")
            emit("routine.result", {"routine": r["id"], "ok": ok, "text": text})
            ans = Answer(run_id, q, text, False, mode="agent")
        elif r["kind"] == "tool":
            host = plugin_host()
            p = host.get(r["plugin"])
            if p is None or not p.available:
                ok, text = False, f"plugin {r['plugin']} not available"
            elif p.effect(r["tool"]) != "read":                  # a routine by itself only reads
                ok, text = False, f"{r['plugin']}.{r['tool']} is not read-only: a routine cannot call it"
            else:
                res = host.call(r["plugin"], r["tool"], r.get("args") or {}, run_id=run_id)
                ok, text = res["ok"], res["text"].strip()
            emit("routine.result", {"routine": r["id"], "ok": ok, "text": text[:2000]})
            ans = Answer(run_id, q, text or "Niente da segnalare.", False, mode="agent")
        else:
            from aurora.agt_loop import Agent
            # the owner's words may carry the schedule ("ogni mattina..."): the schedule exists, the task is now (C68)
            goal = (f"Do this task now, once, and report the result: {r['goal']}\n(It is one run of a periodic check the "
                    "owner already scheduled: do not create or change routines, do not study Aurora's code to do it; use "
                    "the tools that read the data. If no tool can read what is needed, say so in one line.)")
            try:
                agent = Agent(pipeline(), cfg, notify=lambda e, p: note("agent", e, p), host=plugin_host())
                agent.routine = r["id"]                     # a capability it requests runs this routine again
                if r.get("plugins"):                        # a personal agent: only the plugins the owner chose
                    agent.allow = set(r["plugins"])
                agent.max_steps = int(r.get("steps") or agent.max_steps)
                agent.max_min = float(r.get("minutes") or agent.max_min)
                if r.get("memory") and r.get("memory_text"):         # its own memory: only what is new
                    from datetime import datetime
                    goal += (f"\n\nLAST TIME ({datetime.fromtimestamp(r['memory_at']):%d/%m/%Y %H:%M}) YOU REPORTED:\n"
                             f"{r['memory_text'][:2000]}\n\nReport only what is new or changed since then; if nothing is, "
                             "answer exactly NOTHING.")
                from aurora import sys_approvals
                auto = r.get("propose") and cfg["AURORA_SOCIAL_AUTONOMY"]
                rule = (f"You may publish posts on your social pages by yourself ({', '.join(sorted(sys_approvals.auto_tools(cfg)))};"
                        f" at most {cfg['AURORA_SOCIAL_POSTS_PER_DAY']} a day, the owner is told); any other action that "
                        "writes or publishes waits for the owner's approval." if auto else
                        "You may propose actions that write or publish: each one waits for the owner's approval, "
                        "never runs by itself." if r.get("propose") else "Read only.")
                ans = agent.run(goal, emit, run_id, f"Routine: {r.get('title', '')}. {rule}")
                text, files = ans.text.strip(), agent.produced
                from aurora import kno_reading                # N154: what its reading tools gave back
                reads = kno_reading.reads_of(agent)
                kept_out = sorted(agent.kept_out())          # memory: false servers used (audit, 10 Nov): shown, not kept
                if kept_out:
                    emit("memory.skipped", {"servers": kept_out})
                # R5 (2026-10-06): "I cannot read your e-mail" with no call made is a routine that did not work, not ✅
                if not agent.ledger and re.match(r"(?i)\s*(⚠️[^\n]*\n+)?\s*(non posso|non riesco|non ho (?:nessuno|alcuno)|"
                                                 r"nessuno dei miei strumenti|i cannot|i can't|i can not|none of my tools)", text):
                    ok = False
                if not kept_out:                             # their answers never into a forge request either
                    _gap_check(agent, r["goal"], text, emit, run_id, r["id"])
                # a report becomes a PDF; a routine that proposes actions (a post) does not: its result is the proposal;
                # nor «NOTHING»: the actions' footer made it 200 characters, a PDF of nothing at every round (C327)
                if (not r.get("propose") and len(text) >= 200 and not sys_routines.NOTHING.match(text)
                        and not any(f.get("mime") == "application/pdf" for f in files)):
                    files = files + sys_routines.report_pdf(cfg, r, text, run_id, emit, log)
            except Exception as e:                       # a failed routine is recorded and said, never left pending
                log.exception("routine %s failed", r["id"])
                ok, text = False, f"{type(e).__name__}: {str(e)[:300]}"
                ans = Answer(run_id, q, _t(f"Routine non riuscita: {text}", f"The routine did not succeed: {text}"), False, mode="agent")
        try:
            routine, notify = sys_routines.record(cfg, r["id"], text, ok, run_id, files, remember=not kept_out,
                                                  reads=reads)
        except KeyError:                                     # removed while it ran (2026-10-06): nothing to record
            log.info("routine %s removed while it ran: result not kept", r["id"])
            return ans
        if not ok:                                           # a routine of the owner failed: diagnosed now
            react("routine", r.get("title", r["id"]), text, run_id)
        if notify:
            note("routine", r.get("event", "routine.done") if ok else "routine.failed",
                 {"routine": r["id"], "title": routine.get("title", ""), "run_id": run_id,
                  "text": (f"{routine.get('title', '')}: " if r.get("event", "routine.done") == "routine.done" else "") + text})
        return ans
    return job


def _start_routine(r: dict) -> str:
    from aurora import sys_routines
    sys_routines.mark_started(cfg, r["id"])
    return start_run(f"[routine] {r.get('title', r['id'])}", origin="routine", job=_routine_job(r))["id"]


@router.get("/v1/aurora/routines", dependencies=[Depends(auth)])
def routines() -> dict:
    from aurora import sys_routines
    plugins = plugin_host().plugins(with_tools=False)
    rs = sys_routines.all_routines(cfg)
    lang = _reader()
    return {"routines": rs, "suggestions": sys_routines.suggestions(plugins, rs),
            "welcome": [{"plugin": p.name, "text": (p.manifest.get("welcome") or {}).get(lang, "")}
                        for p in plugins if p.available and p.manifest.get("welcome")]}


@router.post("/v1/aurora/routines", dependencies=[Depends(may_manage("routines"))])
async def routine_create(request: Request) -> dict:
    from aurora import sys_routines
    body = await request.json()
    lang = _reader()
    try:
        if body.get("kind") == "story" and me() != _admin():
            raise HTTPException(status_code=403, detail="the videos on a schedule are the admin's (GPU and the page)")
        if body.get("kind") == "firewall" and me() != _admin():
            raise HTTPException(status_code=403, detail="the firewall's restart is the admin's")
        if body.get("kind") == "tool" and me() != _admin() and body.get("plugin") not in \
                {p.name for p in plugin_host().plugins(with_tools=False) if p.available}:
            raise HTTPException(status_code=403, detail="a routine of a plugin that is not yours")
        if body.get("suggestion"):
            r = sys_routines.from_suggestion(cfg, plugin_host().plugins(with_tools=False), str(body["suggestion"]), lang)
        else:
            r = sys_routines.create(cfg, body)
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown suggestion")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    log.info("audit: routine %s switched on", r["id"])   # C593: its title is the person's words, sealed in its file
    return r


@router.put("/v1/aurora/routines/{rid}", dependencies=[Depends(may_manage("routines"))])
async def routine_update(rid: str, request: Request) -> dict:
    from aurora import sys_routines
    try:
        r = sys_routines.update(cfg, rid, await request.json())
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown routine")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    log.info("audit: routine %s changed", rid)
    return r


@router.delete("/v1/aurora/routines/{rid}", dependencies=[Depends(may_manage("routines"))])
def routine_delete(rid: str) -> dict:
    from aurora import sys_routines
    if not sys_routines.delete(cfg, rid):
        raise HTTPException(status_code=404, detail="unknown routine")
    log.info("audit: routine %s removed", rid)
    return {"deleted": rid}


@router.post("/v1/aurora/routines/{rid}/clone", dependencies=[Depends(may_manage("routines"))])
def routine_clone(rid: str) -> dict:
    from aurora import sys_routines
    try:
        r = sys_routines.clone(cfg, rid)
    except KeyError:
        raise HTTPException(status_code=404, detail="unknown routine") from None
    log.info("audit: routine %s cloned as %s", rid, r["id"])
    return r


@router.post("/v1/aurora/routines/{rid}/run", dependencies=[Depends(may_manage("routines"))])
def routine_run(rid: str) -> dict:
    from aurora import sys_routines
    r = sys_routines.get(cfg, rid)
    if r is None:
        raise HTTPException(status_code=404, detail="unknown routine")
    return {"run_id": _start_routine(r)}


_ticking = threading.Lock()
TICK_PHOTO_S = 10                     # a tick still running after this long: what every thread of the API is doing, logged


def threads_photo(skip: int | None = None, depth: int = 4) -> str:
    """Each of the API's threads at this instant: its name and the last frames of Aurora's own code (13 Nov: the
    plugin host took 5.4 s inside the API and 0.08 s outside it — something in the process was crowding the rest)."""
    import sys as _sys
    import traceback
    names = {t.ident: t.name for t in threading.enumerate()}
    rows = []
    for ident, frame in _sys._current_frames().items():
        if ident == skip:
            continue
        stack = [f for f in traceback.extract_stack(frame) if "/aurora/" in f.filename or "/script/" in f.filename]
        if not stack:
            continue
        where = " < ".join(f"{f.filename.rsplit('/', 1)[-1]}:{f.lineno} {f.name}" for f in reversed(stack[-depth:]))
        rows.append(f"{names.get(ident, ident)}: {where}")
    return "; ".join(sorted(rows)) or "no thread in Aurora's code"


@router.post("/v1/aurora/routines/tick", dependencies=[Depends(admin_only)])
def routine_tick() -> dict:
    """aurora-rem, every tick: one at a time (13 Nov: past aurora-rem's 30 s, rem sent the next while the first
    still ran, and two ticks ran together — each slower: 74 slow ticks in a night, up to 176 s)."""
    if not _ticking.acquire(blocking=False):
        log.info("routines tick: the one before is still running, this one skipped")
        _count_tick(None, busy=True)
        return {"started": [], "welcomed": [], "busy": True}
    photo = threading.Timer(TICK_PHOTO_S, lambda: log.warning("routines tick still running after %d s; the API's "
                                                             "threads: %s", TICK_PHOTO_S, threads_photo(skip=threading.get_ident())))
    photo.daemon = True
    photo.start()
    try:
        return _routine_tick()
    finally:
        photo.cancel()
        _ticking.release()


def _routine_tick() -> dict:
    """Start what is due, for every user (their routines run as their work); tell each, once, what a newly ready
    plugin can do."""
    from aurora import sys_context, sys_routines
    from .assist import expire_due
    from .core import trim_memory
    import time as _t
    spent: dict[str, float] = {}                      # 12 Nov: the tick passed aurora-rem's 30 s, 38 times a day —
    t0 = _t.monotonic()                               # each step timed, the slow ones said

    def timed(name, fn, *a):
        s = _t.monotonic()
        try:
            return fn(*a)
        finally:
            spent[name] = spent.get(name, 0.0) + _t.monotonic() - s

    parts: dict[str, float] = {}                      # C600: a step's own parts («automations.due», «scenes.plugin»)

    def said(deferred=False):
        total = _t.monotonic() - t0
        if total >= 10:
            slow = sorted(spent.items(), key=lambda x: -x[1])[:4]
            log.warning("routines tick took %.1f s: %s", total, ", ".join(f"{k} {v:.1f} s" for k, v in slow))
        _count_tick(total, {**spent, **parts}, deferred)

    timed("expire_due", expire_due)                   # 🛟 an assistance window ended by its time: the user told
    timed("trim_memory", trim_memory)                 # C389: the memory glibc holds free, given back every half hour
    for who in everyone():                            # the home's automations keep their time, talk or not
        with sys_context.acting_as(who):
            timed("automations", _automations, who, parts)
            timed("anon_expired", _anon_expired, who)
    if (wait := _someone_talking()) is not None:      # a person first: the routines wait (owner, 2026-10-07)
        said(deferred=True)
        return {"started": [], "welcomed": [], "deferred": wait}
    started, welcomed = [], set()
    for who in everyone():
        with sys_context.acting_as(who):
            started += [timed("start_routine", _start_routine, r) for r in timed("due", sys_routines.due, cfg)]
            welcomed |= set(timed("welcome", _welcome, sys_routines))
            timed("devices", _devices_if_due, who, parts)
            timed("scenes", _scenes_again, who, parts)
            timed("local_ticks", _local_ticks, who, parts)
            timed("astro", _astro_again, who, parts)
            timed("people", _people_first, who)
    said()
    return {"started": started, "welcomed": sorted(welcomed)}


def _people_first(who: str | None) -> None:
    """🪪 A new person's first proposals for their card, once there are memories (api/people.first_proposals)."""
    try:
        from .people import first_proposals
        first_proposals(who)
    except Exception:                                    # noqa: BLE001 — the local model busy: the next tick
        log.exception("people: first proposals failed")


def _count_tick(total: float | None, steps: dict | None = None, deferred: bool = False, busy: bool = False) -> None:
    """C600: every tick counted, by day (sys_ticks), not only the slow ones api.log says; never a failed tick."""
    from aurora import sys_ticks
    try:
        sys_ticks.record(cfg, total, steps, deferred=deferred, busy=busy, log=log)
    except Exception as e:                               # noqa: BLE001 — a counter, never the tick's failure
        log.warning("routines tick: not counted: %s", e)


PLUGIN_SLOW_S = 2                                         # the plugin host's answer to the tick, said past this


def _plugin_on(name: str, parts: dict | None = None, part: str = "") -> bool:
    """Whether plugin `name` is on for this user, starting none. C600: get() lists every plugin's tools — at each
    start of the API every user's host started them all (4–5 s a user, up to 323 s once): every tick over 30 s since
    18 Nov. The tick's steps reach Home Assistant directly (hom_scenes._ha): the plugin on is enough."""
    s = time.monotonic()
    from aurora.plg_access import plugin_on
    on = plugin_on(plugin_host(), name)
    waited = time.monotonic() - s
    if parts is not None and part:
        parts[part] = parts.get(part, 0.0) + waited
    if waited >= PLUGIN_SLOW_S:
        log.warning("routines tick: the plugin host took %.1f s to say whether %s is on", waited, name)
    return on


def _astro_again(who: str | None, parts: dict | None = None) -> None:
    """The guiding tuner the person turned on runs again after a restart, without the page open (ast_autoguide)."""
    if not _plugin_on("astro", parts, "astro.plugin"):
        return
    try:
        from aurora.api.astro import autoguide_again
        autoguide_again()
    except Exception:                                    # noqa: BLE001 — the next tick tries again
        log.exception("astro: the guiding tuner not started again")


_looking: set[str] = set()


def _scenes_again(who: str | None, parts: dict | None = None) -> None:
    """A light scene that was running when the API stopped starts again, with the time it had left (hom_scenes)."""
    from aurora import hom_scenes
    if not _plugin_on("homeassistant", parts, "scenes.plugin"):
        return
    try:
        if again := hom_scenes.resume(cfg, who or "", log):
            log.info("scenes started again: %s", again)
    except Exception:                                    # noqa: BLE001 — the next tick tries again
        log.exception("scenes: not started again")


def _anon_expired(who: str | None) -> None:
    """🕶️ An anonymous chat past its 24 hours: emptied, its key deleted, even when nobody opens it (sys_anon)."""
    from aurora import sys_anon
    try:
        if sys_anon.purge_due(cfg, who):
            log.info("anonymous chat emptied after its hours")
    except Exception:                                    # noqa: BLE001 — the next tick tries again
        log.exception("anonymous chat: not emptied")


def _automations(who: str | None, parts: dict | None = None) -> None:
    """The home's automations due now (hom_auto), each user's: run."""
    from aurora import hom_auto
    if not _plugin_on("homeassistant", parts, "automations.plugin"):     # C600: was get(), every plugin started
        return
    try:
        if ran := hom_auto.tick(cfg, who or "", log, spent=parts, prefix="automations."):
            log.info("home automations ran: %s", ran)
    except Exception:                                    # noqa: BLE001 — Home Assistant away: the next tick tries again
        log.exception("home automations: not run")


def _local_ticks(who: str | None, parts: dict | None = None) -> None:
    """The installed add-ons' and this installation's own extensions' (aurora/local) ticks, each user's, each timed
    (C600); none: nothing."""
    import importlib.util
    from aurora import sys_addons                       # the installed add-ons' ticks first (27 Nov), then local's
    ticks = list(sys_addons.ticks())
    if importlib.util.find_spec("aurora.local"):
        from aurora import local
        ticks += list(local.ticks())
    for tick in ticks:
        s = time.monotonic()
        try:
            tick(who)
        except Exception:                                # noqa: BLE001 — the next tick tries again
            log.exception("local extension: tick failed")
        finally:
            if parts is not None:
                k = f"local_ticks.{getattr(tick, '__module__', '').rsplit('.', 1)[-1]}.{getattr(tick, '__name__', '?')}"
                parts[k] = parts.get(k, 0.0) + time.monotonic() - s


def _devices_if_due(who: str | None, parts: dict | None = None) -> None:
    """A new device in this user's Home Assistant gets its agents (hom_devices), in the background."""
    from aurora import hom_devices, sys_context
    if (who or "") in _looking or not hom_devices.due(cfg) or not _plugin_on("homeassistant", parts, "devices.plugin"):
        return                                           # the call itself (plugin_host().call) runs in the background

    def work(_who):
        try:
            out = plugin_host().call("homeassistant", "devices", {})
            if not out.get("ok"):
                log.warning("devices: Home Assistant not read: %s", str(out.get("text", ""))[:200])
                hom_devices.tried(cfg)                  # again at the usual interval, not the next minute (C339)
                return
            report = hom_devices.welcome(cfg, pipeline()._for("service"), json.loads(out["text"]))
            if report["new"] or report.get("followed"):
                log.info("devices: new in Home Assistant %s; %d agents proposed, %d created; renamed %s; agents "
                         "following a new entity id: %s", report["new"], report["proposed"], len(report["created"]),
                         report.get("renamed"), report.get("followed"))
                note("home", "devices.new", {"text": hom_devices.message(report)})
            elif report.get("renamed"):
                log.info("devices: renamed in Home Assistant %s (the page and the proposals follow by id)", report["renamed"])
        except Exception:                                # noqa: BLE001 — the next look tries again
            log.exception("devices: the look at Home Assistant failed")
        finally:
            _looking.discard(_who or "")
    _looking.add(who or "")
    sys_context.start(work, who, name="ha-devices")


PEOPLE = ("webui", "openai", "acquire")               # a person's runs; routines, REM, forge… are Aurora's own
_deferred_since: list[float] = []


def _someone_talking(now: float | None = None) -> str | None:
    """Why the routines wait now, or None: a person's question running or asked in the last AURORA_ROUTINE_QUIET_S
    seconds — 7 October: «Che tempo farà domani?» waited 51.7 s behind the daily post that started 1 s before it. Never
    more than 15 minutes in a row: a routine due waits, it is never lost (sys_routines.is_due)."""
    from aurora import sys_routines
    return sys_routines.person_first(list(_runs.values()), now or time.time(), float(cfg["AURORA_ROUTINE_QUIET_S"] or 0),
                                     _deferred_since, PEOPLE)


def _welcome(sys_routines) -> list[str]:
    """This user's message about the plugins newly ready for them."""
    lang = _reader()
    new = sys_routines.newly_ready(cfg, plugin_host().plugins(with_tools=False))
    if new:
        n = sum(len(p.manifest.get("routines", [])) for p in new)
        note("plugins", "plugin.ready", {"plugins": [p.name for p in new], "text": " ".join(
            (p.manifest.get("welcome") or {}).get(lang, "") for p in new)
            + (f" Ti propongo {n} controlli periodici nella pagina 🔁 Routine." if n and lang == "it"
               else f" I suggest {n} periodic checks in the 🔁 Routines page." if n else "")})
    return [p.name for p in new]


@router.post("/v1/aurora/update/apply", dependencies=[Depends(admin_only)])
def update_apply() -> dict:
    """The owner's click on "update now" in the Updates page: the same path as an approved update."""
    from aurora import sys_update
    info = sys_update.check(cfg)
    if info.get("error") or not info.get("commits"):
        raise HTTPException(status_code=409, detail=info.get("error") or "already up to date")
    if info["protected"]:
        raise HTTPException(status_code=409, detail=f"protected files change: {', '.join(info['protected'])}")
    return {"run_id": _start_update(info["there"])}


@router.get("/v1/aurora/images/{name}", dependencies=[Depends(auth)])
def image(name: str):
    import re
    if not re.fullmatch(r"[a-z0-9-]+\.png", name):
        raise HTTPException(status_code=404, detail="no such image")
    f = cfg.path("AURORA_IMAGE_DIR") / name
    if not f.is_file():
        raise HTTPException(status_code=404, detail="no such image")
    return FileResponse(f, media_type="image/png")


@router.get("/v1/aurora/metrics", dependencies=[Depends(auth)])
def metrics() -> dict:
    from aurora import sys_metrics
    m = sys_metrics.sample()
    m["busy"] = _run_lock.locked()
    return m


@router.get("/v1/aurora/metrics/who", dependencies=[Depends(auth)])
def metrics_who() -> dict:
    """Who is using the CPU and the GPUs now: the top bar's popup, asked only when someone looks."""
    from aurora import sys_metrics
    from .core import _runs
    return sys_metrics.who(cfg, sum(not r["done"] for r in list(_runs.values())))


from .agents import _gap_check, agent, plugins, react  # noqa: E402
from .updates import _start_update  # noqa: E402
from .social import social  # noqa: E402
