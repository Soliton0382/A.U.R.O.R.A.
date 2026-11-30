# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Agents, plugins (list, switch, icons, settings, tools) and approvals."""
from __future__ import annotations

import asyncio
import base64
import httpx
import io
import json
import subprocess
import threading
import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response

from .core import _admin, _runs, auth, cfg, give_way, in_thread, log, me, note, pipeline, plugin_host, start_run

from .users import admin_only  # noqa: E402
from aurora.sys_lang import say as _t  # noqa: E402 — each sentence in the reader's language (C526)

router = APIRouter()


# ---- agents, plugins, approvals ------------------------------------------------------------------
def _gap_check(agent, goal: str, report: str, emit, run_id: str, routine: str | None = None) -> None:
    """After an agent run, by code: a report saying a tool is missing becomes a forge request (agt_forge.detect_gap)."""
    from aurora import agt_forge, agt_forge_budget
    if agt_forge_budget.routine_quiet(agt_forge.requests(cfg), routine):   # C560: asked for it lately, not every round
        return
    try:
        need = agt_forge.detect_gap(pipeline()._for("route"), goal, report, getattr(agent, "requested", False))
    except Exception:                                    # the check never breaks the run
        log.exception("gap check")
        return
    if need:
        try:
            req = agt_forge.request(cfg, need, f"rilevato dopo il run: {goal[:300]}", run_id, routine)
        except agt_forge.Spent:                          # C560: failed or declined lately, or today's number used up
            log.info("gap after run %s: not queued, the forge's budget for this need is spent", run_id)
            return
        except agt_forge.CoreNeed:                       # Aurora's own data: the core's, never a plugin's
            log.info("gap after run %s: refused, it reaches Aurora's own stores", run_id)
            return
        emit("forge.request", {"id": req["id"], "need": req["need"], "status": req["status"], "by": "code"})
        note("forge", "forge.request", {"id": req["id"], "title": req["need"][:160]})
        log.info("gap found after run %s: forge request %s (%d chars)", run_id, req["id"], len(need))   # N64: no goal in api.log


def _agent_job(goal: str, context: str = "", after=None, remember: bool = False, label: str | None = None,
               asked: bool = False, quiet: tuple[str, ...] = (), local: bool = False, project: str = ""):
    """An agent run. `remember`: the owner asked for it, so goal and report become conversation turns
    (with the whole path), like any other answer; the autonomic ones become reflections (`after`). `asked`: the goal
    is the owner's own words (the chat, the agent page), so a home command it asks for is done (C281). `quiet`: the
    agent's notifications not sent (a project's plan tells its own). `local`: the whole run on the local model, from
    its first step, and no gap sent to the forge (owner, 2026-10-21, a patent not yet filed: «procedi solo locale»)."""
    def job(q, emit, run_id):
        from aurora.agt_loop import Agent
        from aurora.sol_schema import now_iso
        asked_at = now_iso()
        agent = Agent(pipeline(), cfg, notify=lambda e, p: None if e in quiet else note("agent", e, p), host=plugin_host())
        agent.asked = asked
        if project:                                    # C690: a project's phase is bound to its project, whatever
            agent.bound_project = project              # its goal names (prj_policy.bound)
        agent.between = give_way                       # every agent runs under start_run: a phase can last 48 min (C498)
        agent.cancelled = lambda: bool((_runs.get(run_id) or {}).get("cancel"))   # 🛑 said in a call (api/call)
        if local:
            agent.local_only = True
            emit("agent.local", {"plugin": "—", "why": "asked: the local model only"})
        ans = agent.run(goal, emit, run_id, context)
        if not local:
            _gap_check(agent, goal, ans.text, emit, run_id)
        if agent.produced:                             # the documents it wrote stay with its turn (downloadable)
            from aurora import sys_uploads
            for f in agent.produced:
                if not f["url"].startswith("/v1/aurora/uploads/"):    # a picture it painted is kept already
                    sys_uploads.link(cfg, run_id, f["name"], f["url"], f["mime"])
        keep = remember
        ans.kept_out = sorted(agent.kept_out())         # an MCP server whose answers are never hers (10 Nov): not kept,
        if ans.kept_out:                                # nor by what runs after (a reflection: audit, 10 Nov)
            emit("memory.skipped", {"servers": ans.kept_out})
            keep = False
        if keep:
            pipeline().remember(label or f"/agente {goal}", ans, run_id, emit, agent.trail, asked_at)
        if after:
            after(ans, emit)
        return ans
    return job


@router.post("/v1/aurora/agent", dependencies=[Depends(auth)])
async def agent(request: Request) -> dict:
    body = await request.json()
    goal = str(body.get("goal", "")).strip()
    if not goal:
        raise HTTPException(status_code=400, detail="empty goal")
    # «quiet»: a benchmark's run (bench_repair): its proposals are rejected by the bench itself, so the owner is not
    # notified of them (C314: four «Aurora aspetta la tua approvazione» for seeded bugs); the admin's only
    quiet = ("approval.pending", "forge.request", "project.update", "project.progress") \
        if body.get("quiet") and me() == _admin() else ()
    remember = body.get("remember", True) is not False
    local = bool(body.get("local")) and me() == _admin()        # the admin's: nothing of this run leaves the machine
    job = _agent_job(goal, str(body.get("context", "")), remember=remember, asked=True, quiet=quiet, local=local)
    if remember and not quiet:                       # 😠 the person's own words (kno_anger)
        from .core_route import mood_wrap
        job = mood_wrap(goal, job)
    return {"run_id": start_run(goal, origin="agent", job=job)["id"]}


_signed: dict = {}


def _unsigned_plugins() -> dict[str, int]:
    """{plugin: files not signed by the owner} (sys_ethics.code_drift), read again after a minute: a plugin Aurora forged
    works at once but is official only once the owner signs (owner, 2026-10-08: «un controllo nella WebUI che
    ufficializza gli agenti creati da Aurora… o un suggerimento che dice di lanciare il comando da shell»)."""
    import time as _time
    from aurora import sys_ethics
    if _signed.get("at", 0) > _time.time() - 60:
        return _signed["value"]
    d = sys_ethics.code_drift()
    out: dict[str, int] = {}
    for f in [] if "unsigned" in d else d["changed"] + d["added"]:
        parts = f.split("/")
        if len(parts) >= 3 and parts[:2] == ["sys", "plugins"]:
            out[parts[2]] = out.get(parts[2], 0) + 1
    _signed.update(at=_time.time(), value=out)
    return out


def _sign_command() -> str:
    from aurora import sys_rootcmd                   # aurora-root once installed, the setup before (9 Nov)
    return sys_rootcmd.command("sign", cfg.root)


@router.get("/v1/aurora/plugins/signature", dependencies=[Depends(admin_only)])
def plugins_signature() -> dict:
    """The plugins whose files are not signed (forged by Aurora, or changed) and the command the admin runs in a shell
    with root's rights to sign the code as it is now — never done from the web: the signing key is root's."""
    _signed.clear()
    return {"unsigned": _unsigned_plugins(), "command": _sign_command()}


def _forget_failure(name: str) -> None:
    """A plugin that could not start is not tried again for a while (plg_host._FAILED, C229): switching it on again or
    «Riprova» means now (the owner's colleague, 9 Oct: off, then on, and still the old failure)."""
    from aurora import plg_host
    for k in [k for k in plg_host._FAILED if k[0] == name]:
        plg_host._FAILED.pop(k, None)


def _why(p) -> str:
    """Why a plugin switched on does not run, in words: «Connection closed» says only that it died; the reason is the
    last line it wrote on its stderr (sys/logs/plugins/<name>.stderr.log)."""
    if not p.enabled or p.available or p.missing:
        return ""
    reason = ""
    try:
        lines = (cfg.path("AURORA_LOG_DIR") / "plugins" / f"{p.name}.stderr.log").read_text(
            encoding="utf-8", errors="replace").splitlines()[-40:]
        reason = next((l.strip() for l in reversed(lines) if l.strip() and not l.startswith((" ", "\t", "Traceback"))), "")
    except OSError:
        pass
    return " — ".join(x for x in (str(p.error or "").strip(), reason[:300]) if x) or _t("non parte (nessun dettaglio)", "it does not start (no detail)")


@router.get("/v1/aurora/plugins", dependencies=[Depends(auth)])
def plugins() -> list[dict]:
    from aurora import plg_access, plg_deps
    admin = me() == _admin()
    unsigned = _unsigned_plugins() if admin else {}
    return [{"name": p.name, "users": plg_access.for_users(cfg, p.name), "version": p.manifest.get("version"), "kind": p.manifest.get("kind"),
             "description": p.manifest.get("description", {}), "enabled": p.enabled, "available": p.available,
             "away": p.away or {"on": False, "from": "", "to": ""}, "paused": p.paused,
             "social": bool(p.manifest.get("social")), "missing": p.missing,
             "error": p.error if admin or not p.error else "not working: ask the admin",   # C595: its text is the admin's
             "setup": p.manifest.get("setup", {}),
             "oauth": p.manifest.get("oauth"),
             **({"install": plg_deps.state(p.folder, p.manifest)} if admin and p.manifest.get("install") else {}),
             **({"why": _why(p)} if admin else {}),
             "settings": [k for k in dict.fromkeys(p.manifest.get("env", []) + p.manifest.get("requires", [])
                                                   + list(p.manifest.get("env_as", {})) + p.manifest.get("settings", []))],
             "icon": f"/v1/aurora/plugins/{p.name}/icon?v={_icon_version(p)}",
             "page": p.manifest.get("page") or "",          # configured in that page, not in the Plugins grid
             **({"forged": bool(p.manifest.get("forged")), "forged_need": (p.manifest.get("forged") or {}).get("need", ""),
                 "unsigned": unsigned.get(p.name, 0)} if admin else {}),
             "tools": [{"name": t["name"], "effect": t["effect"], "description": t["description"],
                        "required": (t.get("input_schema") or {}).get("required", [])} for t in p.tools]}
            for p in plugin_host().plugins() if admin or not getattr(p, "admin_only", False)]


@router.put("/v1/aurora/plugins/{name}/away", dependencies=[Depends(auth)])
def plugin_away(name: str, body: dict) -> dict:
    """Its scheduled pause (plg_away): {"on", "from", "to"} in local time; the admin's."""
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin switches plugins")
    host = plugin_host()
    if name not in {p.name for p in host.plugins(with_tools=False)}:
        raise HTTPException(status_code=404, detail="unknown plugin")
    try:
        return {"name": name, "away": host.set_away(name, body)}
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e)) from None


# before the actions' route below, which would take «icon» as an action (C457: never reached until 29 Oct)
@router.post("/v1/aurora/plugins/{name}/icon", dependencies=[Depends(admin_only)])   # seen by everyone (C457)
async def plugin_icon_set(name: str, request: Request) -> dict:
    """The owner changes a plugin's icon: {"data": base64 image} or {"url": "https://..."} (checked,
    made a 64x64 PNG)."""
    import io
    from PIL import Image
    p = next((x for x in plugin_host().plugins(with_tools=False) if x.name == name), None)
    if p is None:
        raise HTTPException(status_code=404, detail="unknown plugin")
    body = await request.json()
    try:
        if body.get("url"):
            url = str(body["url"])
            if not url.startswith("https://"):
                raise ValueError("only https:// links")
            from aurora import net_public                # C426: never this machine, the LAN only for the admin
            from .core import _admin, me
            raw = net_public.request("GET", url, lan=me() == _admin(), timeout=20).content
        else:
            raw = base64.b64decode(body.get("data", ""), validate=True)
        if len(raw) > 5 * 1024 * 1024:
            raise ValueError("image larger than 5 MB")
        img = Image.open(io.BytesIO(raw))
        img.load()
        img = img.convert("RGBA")
        img.thumbnail((64, 64))
        canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        canvas.paste(img, ((64 - img.width) // 2, (64 - img.height) // 2))
        mine = cfg.path("AURORA_STATUS_DIR") / "plugins" / "icons"       # user data: the plugin's own icon stays
        mine.mkdir(parents=True, exist_ok=True)
        canvas.save(mine / f"{name}.png")
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"not a usable image: {e}")
    log.info("audit: icon of plugin %s changed", name)
    return {"name": name, "icon": f"/v1/aurora/plugins/{name}/icon"}


@router.post("/v1/aurora/plugins/{name}/{action}", dependencies=[Depends(auth)])
def plugin_switch(name: str, action: str) -> dict:
    """enable / disable (for everyone), share / unshare (the users may use it, or only the admin), delete (into the
    trash, plg_trash): the admin's."""
    from aurora import plg_access
    if action not in ("enable", "disable", "share", "unshare", "delete", "retry", "install", "uninstall"):
        raise HTTPException(status_code=404, detail="unknown action")
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin switches plugins")
    host = plugin_host()
    if name not in {p.name for p in host.plugins(with_tools=False)}:
        raise HTTPException(status_code=404, detail="unknown plugin")
    if action == "delete":
        from aurora import plg_trash
        if name == "cloudflare":                      # its service goes with it
            from .tunnel import stop_tunnel
            stop_tunnel()
        try:
            return plg_trash.delete(cfg, name)
        except plg_trash.TrashError as e:
            raise HTTPException(status_code=409, detail=str(e)) from None
    if action in ("share", "unshare"):
        plg_access.set_for_users(cfg, name, action == "share")
        log.info("audit: plugin %s %s", name, "shared with the users" if action == "share" else "kept for the admin")
        return {"name": name, "users": action == "share"}
    if action in ("install", "uninstall") or action == "enable":     # a plugin that brings its program (plg_deps, 101)
        from aurora import plg_deps
        p = host.get(name)
        st = plg_deps.state(p.folder, p.manifest)
        if action == "uninstall":
            freed = plg_deps.uninstall(p.folder)
            log.info("audit: plugin %s: its libraries and programs removed (%d bytes)", name, freed)
            return {"name": name, "freed": freed, **plg_deps.state(p.folder, p.manifest)}
        if action == "install" or (st["wanted"] and not st["installed"]):  # «attivo il plugin e lei scarica e installa»
            try:
                st = plg_deps.install(p.folder, p.manifest, log=lambda m: log.info("plugin %s: %s", name, m), cfg=cfg)
            except (RuntimeError, OSError, subprocess.SubprocessError) as e:
                raise HTTPException(status_code=409, detail=f"not installed: {e}") from None
            log.info("audit: plugin %s: installed in its own folder (%d bytes)", name, st["bytes"])
            _forget_failure(name)
            if action == "install":
                return {"name": name, **st}
    _forget_failure(name)
    if action == "retry":                             # started again at the next listing (the page lists at once)
        log.info("audit: plugin %s: start tried again", name)
        return {"name": name, "retry": True}
    host.set_enabled(name, action == "enable")
    if name == "cloudflare":                          # on: the tunnel set up and started; off: stopped (roadmap 56)
        from .tunnel import start_tunnel, stop_tunnel
        start_tunnel() if action == "enable" else stop_tunnel()
    return {"name": name, "enabled": action == "enable"}


@router.get("/v1/aurora/plugins-trash", dependencies=[Depends(auth)])
def plugins_trash() -> list[dict]:
    """The deleted plugins, newest first: the admin's."""
    from aurora import plg_trash
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin")
    return plg_trash.trashed(cfg)


@router.post("/v1/aurora/plugins-trash/{item}/purge", dependencies=[Depends(auth)])
def plugins_purge(item: str) -> dict:
    from aurora import plg_trash
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin")
    try:
        return plg_trash.purge(cfg, item)
    except plg_trash.TrashError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


@router.post("/v1/aurora/plugins-trash/{item}/restore", dependencies=[Depends(auth)])
def plugins_restore(item: str) -> dict:
    from aurora import plg_trash
    if me() != _admin():
        raise HTTPException(status_code=403, detail="only the admin")
    try:
        return plg_trash.restore(cfg, item)
    except plg_trash.TrashError as e:
        raise HTTPException(status_code=409, detail=str(e)) from None


ICON_DEFAULT = {"tool": "🛠️", "connector": "🔌", "service": "🛰️", "trigger": "⚡"}


def _icon_version(p) -> int:
    """Changes only when the icon does: the browser keeps it otherwise (the Plugins page loaded every icon again)."""
    for f in (cfg.path("AURORA_STATUS_DIR") / "plugins" / "icons" / f"{p.name}.png", p.folder / "icon.png"):
        if f.is_file():
            return int(f.stat().st_mtime)
    return 0


@router.get("/v1/aurora/plugins/{name}/icon", dependencies=[Depends(auth)])
def plugin_icon(name: str):
    """The owner's icon (user data, AURORA_STATUS_DIR/plugins/icons), else the plugin's own icon.png, else one for its kind."""
    p = next((x for x in plugin_host().plugins(with_tools=False) if x.name == name), None)
    if p is None:
        raise HTTPException(status_code=404, detail="unknown plugin")
    for f in (cfg.path("AURORA_STATUS_DIR") / "plugins" / "icons" / f"{name}.png", p.folder / "icon.png"):
        if f.is_file():
            return FileResponse(f, media_type="image/png", headers={"Cache-Control": "no-cache"})
    glyph = ICON_DEFAULT.get(p.manifest.get("kind", "tool"), "🧩")
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='64' height='64'><rect width='64' height='64' rx='14' "
           f"fill='#2a3350'/><text x='32' y='44' font-size='32' text-anchor='middle'>{glyph}</text></svg>")
    return Response(svg, media_type="image/svg+xml")


UNITS = ("aurora-llm", "aurora-models", "aurora-api", "aurora-rem", "aurora-harvester", "aurora-sentinel", "aurora-https")


@router.post("/v1/aurora/services/restart", dependencies=[Depends(admin_only)])
async def restart_services(request: Request) -> dict:
    """Restart services from the WebUI (after a settings change). aurora-api restarts last, after this
    answer has left: the page reconnects by itself."""
    import subprocess
    body = await request.json()
    wanted = [u for u in body.get("services", []) if u in UNITS
              and not (u == "aurora-llm" and str(cfg["AURORA_LLM_BACKEND"]) == "cloud")]   # no such unit there
    if not wanted:
        raise HTTPException(status_code=400, detail="no known service")
    others = [u for u in wanted if u != "aurora-api"]
    if "aurora-https" in others:                     # a changed name, port or certificate mode: Caddy reads the Caddyfile
        from aurora import net_https
        try:
            await asyncio.to_thread(lambda: net_https.write(net_https.fresh(cfg)))
        except net_https.HttpsError as e:
            raise HTTPException(status_code=422, detail=str(e)) from None
    if others:
        r = await asyncio.to_thread(subprocess.run, ["systemctl", "restart", "--no-block", *others],
                                    capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            raise HTTPException(status_code=500, detail=r.stderr.strip()[:300] or "systemctl failed")
    if "aurora-api" in wanted:
        threading.Timer(1.5, lambda: subprocess.run(["systemctl", "restart", "--no-block", "aurora-api"],
                                                    capture_output=True, timeout=30)).start()
    from aurora.sys_fresh import restart_origin
    log.info("audit: restart requested from %s: %s", restart_origin(body), ", ".join(wanted))
    return {"restarting": wanted}


@router.post("/v1/aurora/plugins/{name}/try/{tool}", dependencies=[Depends(auth)])
async def plugin_try(name: str, tool: str, request: Request) -> dict:
    """The owner tries a read-only tool from the Plugins page (e.g. is the token right?). Read only."""
    args = await request.json() if request.headers.get("content-length", "0") != "0" else {}

    def work():                                   # the host runs its own event loop: not inside this one
        host = plugin_host()
        p = host.get(name)
        if p is None or not p.available:
            raise HTTPException(status_code=409, detail="plugin not available")
        if p.effect(tool) != "read":
            raise HTTPException(status_code=403, detail="only read-only tools can be tried here")
        return host.call(name, tool, args or {})
    return await in_thread(work)


@router.get("/v1/aurora/approvals", dependencies=[Depends(auth)])
def approvals(status: str | None = None) -> list[dict]:
    from aurora.sys_approvals import Approvals, destination, social_plugins
    social = social_plugins(cfg)
    return [{**a, **destination(a, social)} for a in Approvals(cfg).list(status)]


@router.get("/v1/aurora/approvals/stats", dependencies=[Depends(auth)])
def approvals_stats() -> dict:
    from aurora.sys_approvals import Approvals, stats
    return stats(Approvals(cfg).list())


MACHINE_KINDS = ("code_change", "plugin_install", "plugin_update", "forge_cloud", "update")   # what changes the machine for everyone


def _reviewed(item: dict, what: str) -> None:
    """N149: what the owner decided after a review, in the review log (everything traced, owner 1 Dec)."""
    rid = (item.get("action") or {}).get("review")
    if rid:
        from aurora import agt_review
        try:
            agt_review.outcome(cfg, rid, what)
        except OSError:
            log.exception("review log")


@router.post("/v1/aurora/approvals/{approval_id}/{decision}", dependencies=[Depends(auth)])
def decide(approval_id: str, decision: str) -> dict:
    from aurora.sys_approvals import Approvals
    if decision not in ("approve", "reject"):
        raise HTTPException(status_code=404, detail="unknown decision")
    store = Approvals(cfg)
    item = store.get(approval_id)
    if item is None:
        raise HTTPException(status_code=404, detail="unknown request")
    if item["status"] != "pending":
        raise HTTPException(status_code=409, detail=f"already {item['status']}")
    from .core import _admin, me
    if item["kind"] in MACHINE_KINDS and me() != _admin():   # C422: a user approving a plugin for every user
        raise HTTPException(status_code=403, detail="only the admin decides on the machine's code and plugins")
    now = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    if decision == "reject":
        if store.claim(approval_id, status="rejected", decided=now) is None:     # C736: decided meanwhile
            raise HTTPException(status_code=409, detail="already decided")
        if item["kind"] in ("forge_cloud", "plugin_install", "plugin_update"):   # the forge request ends with the owner's no
            from aurora import agt_forge
            try:
                agt_forge.update(cfg, item["action"]["request"], status="declined", decided=time.time())
            except StopIteration:
                pass
        _reviewed(item, "rejected")
        note("owner", "approval.rejected", {"id": approval_id, "title": item["title"]})
        return {"id": approval_id, "status": "rejected"}
    if store.claim(approval_id, status="approved", decided=now) is None:         # C736: one tap runs it, not two
        raise HTTPException(status_code=409, detail="already decided")
    _reviewed(item, "approved")

    def job(q, emit, run_id):
        emit("approval.execute", {"id": approval_id, "kind": item["kind"], "title": item["title"]})
        try:
            if item["kind"] == "code_change":
                from aurora import agt_change
                # C541: the bytes the owner approved; a proposal of before (no hashes) is proposed again
                out = (agt_change.apply(item["action"]["sandbox_id"], emit, cfg, expect=item["action"]["hashes"])
                       if item["action"].get("hashes") is not None else
                       {"applied": False, "reason": "proposed before 9 Nov without its files' hashes: propose it again"})
                ok = out.get("applied", False)
            elif item["kind"] == "forge_cloud":             # the owner allowed the cloud for this request
                from aurora import agt_forge
                req = next(r for r in agt_forge.requests(cfg) if r["id"] == item["action"]["request"])
                rid = start_run(f"[forge, cloud] {agt_forge.shown(cfg, req)['need'][:100]}", origin="forge", job=_forge_job(req, cloud=True))["id"]
                out, ok = {"forge_run": rid}, True
            elif item["kind"] == "plugin_install":          # a forged plugin the owner approved
                from aurora import agt_forge
                a = item["action"]
                if a.get("hash") is None:                   # C540: proposed before its draft's digest was kept
                    out, ok = {"installed": None, "reason": "proposed before 12 Nov without its draft's digest: "
                                                            "forge it again"}, False
                else:
                    dest = agt_forge.install(cfg, a["stage"], expect=a["hash"])
                    _forge_done(a["request"], a["name"])
                    out, ok = {"installed": str(dest)}, True
            elif item["kind"] == "plugin_update":           # N175: an existing plugin's tool improved, approved
                from aurora import agt_forge, agt_forge_update
                a = item["action"]
                kept = agt_forge_update.apply(cfg, a["stage"], a["plugin"], a["hash"], a.get("base"))
                agt_forge.update(cfg, a["request"], status="installed", plugin=a["plugin"], installed=time.time())
                log.info("audit: plugin %s updated by the forge (%s), the old version in %s", a["plugin"], a["tool"],
                         kept.parent.name)
                out, ok = {"updated": f"{a['plugin']}.{a['tool']}", "old_version": kept.parent.name}, True
                if not (item.get("preview") or {}).get("firma", "").startswith(("plugin creato", "a plugin Aurora")):
                    out["sign"] = "sudo aurora-root sign"   # the owner's plugin: off until signed (rule of 9 Nov)
                    note("owner", "forge.sign", {"id": approval_id, "plugin": a["plugin"],
                                                 "text": f"«{a['plugin']}» aggiornato: firma per riaccenderlo"})
            elif item["kind"] == "update":
                from aurora import sys_update
                out = sys_update.apply(cfg, emit)
                ok = out.get("applied", False)
                if ok:
                    out["settings_added"] = _env_add_missing()
                    threading.Timer(3.0, lambda: subprocess.run(["systemctl", "restart", "--no-block", *UNITS],
                                                                capture_output=True)).start()
            else:
                a = item["action"]
                out = plugin_host().call(a["plugin"], a["tool"], a.get("arguments") or {}, run_id)
                ok = out["ok"]
        except Exception as e:                                # recorded, never lost
            out, ok = {"error": f"{type(e).__name__}: {e}"}, False
        store.update(approval_id, status="executed" if ok else "failed", result=out)
        emit("approval.done", {"id": approval_id, "ok": ok, "result": json.dumps(out, ensure_ascii=False)[:1500]})
        note("owner", "approval.done", {"id": approval_id, "ok": ok, "title": item["title"]})
        if not ok:                                        # an approved action that failed is told, never silent
            why = str(out.get("text") or out.get("error") or out)[:160]
            note("owner", "approval.failed", {"id": approval_id, "title": item["title"],
                                             "text": f"{item['title']}: {why}"})
            react("approval", item["title"], why, run_id)
        from aurora.kno_answer import Answer
        return Answer(run_id, q, ("Fatto: " if ok else "Non riuscito: ") + json.dumps(out, ensure_ascii=False)[:1500],
                      False, mode="agent")
    return {"id": approval_id, "status": "approved", "run_id": start_run(f"[approval] {item['title']}",
                                                                          origin="approval", job=job)["id"]}


def react(origin: str, title: str, error: str, run_id: str) -> str | None:
    """A request of the owner failed: diagnose it now (agt_react), not at the next self-review. Returns the repair's
    run id, or None when it was not started (not the owner's, already looked at, today's limit)."""
    from aurora import agt_react
    try:
        if not agt_react.should_react(cfg, origin, error):
            return None
        from aurora import agt_logguard                    # C562: the error and the log's lines are data, tried first
        ctx = agt_logguard.data(cfg, pipeline().llm, "react", agt_react.context(cfg, origin, title, error, run_id))
    except Exception:                                       # the reaction must never make the failure worse
        log.exception("react: not started")
        return None
    p = pipeline()

    def after(ans, emit):
        from aurora.kno_rem import Rem
        if not getattr(ans, "kept_out", None):
            Rem(p, cfg)._write(ans.text, "repair", f"react:{int(time.time())}",
                               {"failed_run": run_id, "origin": origin, "run_id": ans.run_id}, emit)
        note("react", "react.done", {"text": f"{title[:60]}: {ans.text[:160]}", "run_id": ans.run_id, "failed_run": run_id})
    log.info("react: a failed %s request (run %s) is diagnosed now", origin, run_id)   # N64: no title in api.log
    return start_run(f"[riparazione] {title[:80]}", origin="react", job=_agent_job(agt_react.GOAL, ctx, after))["id"]


@router.post("/v1/aurora/rem/repair", dependencies=[Depends(admin_only)])
def rem_repair() -> dict:
    """Self-repair: an agent works on the problems of the last self-review; its report becomes a memory."""
    p = pipeline()
    reviews = [s for s in p.reader.recent(40, domain="reflection") if s.extra.get("type") == "self_review"] \
        if p.reader.layout.shards("memory", "reflection") else []
    if not reviews:
        raise HTTPException(status_code=409, detail="no self-review yet")
    review = reviews[-1]
    goal = ("Autoriparazione: esamina i problemi della tua ultima autodiagnosi. Per ognuno verifica prima se è ancora "
            "presente (ultimo orario nei log, riavvii dei servizi, codice attuale): se la causa non c'è più, riportalo "
            "come risolto con la prova. Per ciò che resta, trova la causa nei log e nel codice, correggi nella sandbox "
            "ciò che ha una causa chiara e proponi la modifica; per il resto riporta cosa manca.")

    def after(ans, emit):
        from aurora.kno_rem import Rem
        if not getattr(ans, "kept_out", None):
            Rem(p, cfg)._write(ans.text, "repair", f"repair:{int(time.time())}",
                               {"review": review.sid, "run_id": ans.run_id}, emit)
    from aurora import sys_logread
    evidence = sys_logread.problem_evidence(cfg)
    line = lambda e: (f"- {e['component']}: {e['count']} × {e['kind'][:140]} [{e['first'][11:]} → {e['last'][11:]}]; "
                      f"{e['host_service']} last start {(e['host_last_start'] or '-')[11:]}")
    alive = [e for e in evidence if e["seen_after_last_start"] or e["unfixed"]]
    gone = [e for e in evidence if e not in alive]
    # Only problems seen again after their service last restarted, or many times with no code signed since (C505: a
    # restart hides, it does not fix), go to the agent: the others are, by measurement, not recurring; the code decides
    # this, not the model.
    if not alive:
        text = ("Autoriparazione: nessun problema dell'ultima autodiagnosi si è ripresentato dopo l'ultimo riavvio del "
                "servizio che lo ospita, quindi non c'è nulla da correggere adesso. Non ricomparsi:\n"
                + "\n".join(line(e) for e in gone[:30]))

        def quick(q, emit, run_id):
            from aurora.kno_answer import Answer
            emit("agent.finish", {"summary": text, "steps": 0, "seconds": 0})
            ans = Answer(run_id, q, text, False, mode="agent")
            after(ans, emit)
            return ans
        return {"run_id": start_run("[repair]", origin="rem", job=quick)["id"]}
    context = (f"SELF-REVIEW:\n{review.text}\n\nPROBLEMS STILL OCCURRING (seen again after their service last "
               f"started, or many times with no code changed since; work on these only):\n" + "\n".join(line(e) for e in alive)
               + "\n\nNOT RECURRING (not seen since the restart, and few: do not work on them):\n"
               + "\n".join(line(e) for e in gone[:20]))
    from aurora import agt_logguard                        # C562: the review and its evidence quote the logs
    context = agt_logguard.data(cfg, p.llm, "self-repair", context)
    return {"run_id": start_run("[repair]", origin="rem", job=_agent_job(goal, context, after))["id"]}


# names of sibling modules, looked up only when called: imported last, so that modules that use each
# other (routines, forge, agents) load in any order
from .forge import _forge_done, _forge_job  # noqa: E402
from .updates import _env_add_missing  # noqa: E402
from .system import status  # noqa: E402
