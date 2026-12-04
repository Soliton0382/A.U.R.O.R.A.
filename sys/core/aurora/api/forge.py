# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The capability forge (agt_forge): requests, and the builds aurora-rem starts."""
from __future__ import annotations

import re
import time

from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException

from .core import auth, cfg, log, note, pipeline, plugin_host, start_run
from .users import admin_only  # noqa: E402

router = APIRouter()


def _t(it: str, en: str) -> str:
    """The sentence in the language of the person served (C526)."""
    from aurora import sys_lang
    return sys_lang.say(it, en, cfg.now())


# ---- the capability forge (agt_forge): Aurora builds the plugin she is missing -----------------------------

def _forge_done(req_id: str, name: str) -> None:
    """A forged plugin is live: tell the owner, and run again the routine that asked for it."""
    from aurora import agt_forge, sys_routines
    req = agt_forge.shown(cfg, agt_forge.update(cfg, req_id, status="installed", plugin=name, installed=time.time()))
    note("forge", "forge.installed", {"id": req_id, "plugin": name,
                                      "text": _t(f"Mi sono costruita il plugin «{name}»: {req['need'][:160]}", f"I built myself the plugin «{name}»: {req['need'][:160]}")})
    r = sys_routines.get(cfg, req["routine"]) if req.get("routine") else None
    if r:
        _start_routine(r)


def _forge_job(raw: dict, cloud: bool = False):
    def job(q, emit, run_id):
        from aurora import agt_forge
        from aurora.kno_answer import Answer
        # N64: the build reads the need opened; whatever the admin sees (notes, approvals, the ledger, the plugin's
        # manifest) carries it as the admin may see it — another user's «(private: <user>)»
        seen = agt_forge.shown(cfg, raw)
        req = {**agt_forge.opened(cfg, raw), "public": seen["need"]}
        agt_forge.update(cfg, req["id"], status="building", started=time.time(), attempts=req.get("attempts", 0) + 1)
        emit("forge.start", {"id": req["id"], "need": seen["need"], "cloud": cloud})
        host = plugin_host()
        from aurora import agt_forge_update
        tgt = agt_forge_update.target(host, req["need"], req.get("why", ""))   # N175: a tool there already
        if tgt:
            emit("forge.update", {"id": req["id"], "plugin": tgt[0], "tool": tgt[1]})
        writer = "local"                                # N149: who wrote it, for the reviewer's independence
        if cloud:                                       # the owner allowed it for this request: masked samples only
            from aurora import mdl_router                 # the forge's cloud model, else the default, else Claude Code
            cc = mdl_router.forge_cloud(cfg)
            writer = f"{getattr(cc, 'name', 'cloud')} {getattr(cc, 'model', '')}".strip()
            res = (agt_forge_update.build(cfg, cc, host, req, emit, *tgt, masker=agt_forge.Masker(cfg)) if tgt else
                   agt_forge.build(cfg, cc, host, req, emit, masker=agt_forge.Masker(cfg)))
        elif tgt:
            res = agt_forge_update.build(cfg, pipeline()._for("forge_write"), host, req, emit, *tgt)
        else:
            res = agt_forge.build(cfg, pipeline()._for("forge_write"), host, req, emit,     # as assigned (local by default)
                                  judge=pipeline()._for("forge_judge"))
        if not res["ok"] and not cloud:                 # ask once whether the cloud may try, showing what would leave
            from aurora.sys_approvals import Approvals
            m = agt_forge.Masker(cfg)
            sample = m(agt_forge.peek(cfg, re.findall(r"[\w./-]+/[\w./-]+", req["need"])[:3] or ["sys/logs"]))
            item = Approvals(cfg).request("forge_cloud", "external", _t(f"Posso farmi aiutare dal cloud per «{seen['need'][:80]}»?", f"May the cloud help me with «{seen['need'][:80]}»?"),
                                          _t("La forgia locale non ci è riuscita. Il ragionatore cloud (Claude) vedrebbe la "
                                          "richiesta e questi campioni, mascherati (IP, email, token, nomi di dispositivi, "
                                          "i tuoi dati personali). Il plugin girerebbe comunque solo qui, nella gabbia.", "The local forge did not manage. The cloud reasoner (Claude) would see the "
                                          "request and these samples, masked (IPs, emails, tokens, device names, "
                                          "your personal data). The plugin would still run only here, in the cage."),
                                          {"need": seen["need"], "campioni mascherati": sample[:4000],
                                           **({"codice che uscirebbe": _t(f"anche lo strumento «{tgt[0]}.{tgt[1]}», mascherato (C799)", f"the tool «{tgt[0]}.{tgt[1]}» too, masked (C799)")} if tgt else {}),
                                           "errori locali": res["errors"][:3]}, {"request": req["id"]}, run_id)
            agt_forge.update(cfg, req["id"], status="awaiting_cloud", errors=res["errors"][:5], approval=item["id"])
            note("forge", "approval.pending", {"id": item["id"], "kind": "forge_cloud", "title": item["title"]})
            return Answer(run_id, q, _t("Forgia locale non riuscita: chiedo il permesso per il cloud.", "The local forge did not manage: I am asking permission for the cloud."), False, mode="agent")
        if not res["ok"]:
            agt_forge.update(cfg, req["id"], status="failed", errors=res["errors"][:5])
            note("forge", "forge.failed", {"id": req["id"], "text": _t(f"Non sono riuscita a costruire: {seen['need'][:120]}", f"I could not build: {seen['need'][:120]}")})
            return Answer(run_id, q, _t("Forgia non riuscita: ", "The forge did not manage: ") + "; ".join(res["errors"])[:1500], False, mode="agent")
        m = res["manifest"]
        from aurora import agt_review
        if tgt:                                         # N175: an update waits for the owner, whatever the mode
            emit("forge.review", {"id": req["id"]})
            return _propose_update(req, seen, res, run_id, q, _review("plugin_update", req, seen, res, writer))
        emit("forge.review", {"id": req["id"]})
        rv = _review("plugin_install", req, seen, res, writer)
        # N149: «by herself» only when the review ran and found nothing, certain points included; else she asks
        alone = agt_forge.installs_alone(m, cfg) and rv["clean"]
        if alone:                                       # read only or a project's tool, the forge «by herself» (C559)
            from aurora import plg_pin                  # C815: its manifest pinned as it goes live
            plg_pin.install(cfg, res["stage"], expect=rv["sha256"], how="auto")     # the bytes reviewed, no others
            agt_review.outcome(cfg, rv["id"], "installed_alone", "aurora")
            log.info("audit: forged plugin %s installed (%s)", m["name"],
                     "read only, no network" if agt_forge.read_only(m) else "a project's tool: projects folder, local model")
            from aurora import sys_autonomy
            sys_autonomy.log(cfg, "forge", f"plugin {m['name']} built and installed (read only): {seen['need'][:150]}")
            _forge_done(req["id"], m["name"])
            # said in the chat, always (owner, 1 Dec: «auto (ma lo dice almeno in chat) e cmq tutto deve essere tracciato»)
            note("forge", "forge.alone", {"id": req["id"], "plugin": m["name"], "review": rv["id"],
                                          "text": _t(f"Ho installato da sola «{m['name']}»: nessun punto trovato da un revisore IA ({rv['model']}); traccia {rv['id']} in Approvazioni › Revisioni.",
                                                     f"I installed «{m['name']}» by myself: no point found by an AI reviewer ({rv['model']}); trace {rv['id']} in Approvals › Reviews.")})
            text = _t(f"Plugin «{m['name']}» costruito, provato nella gabbia, rivisto e acceso ("
                      + ("sola lettura, senza rete)." if agt_forge.read_only(m) else "scrive solo nei progetti, rete solo verso il modello locale)."),
                      f"Plugin «{m['name']}» built, tried in the cage, reviewed and turned on ("
                      + ("read only, no network)." if agt_forge.read_only(m) else "writes only in the projects, network only to the local model)."))
        else:
            from aurora import agt_forge_label
            from aurora.sys_approvals import Approvals
            code = (Path(res["stage"]) / "server.py").read_text(encoding="utf-8")
            item = Approvals(cfg).request("plugin_install", agt_forge_label.install_effect(m), _t(f"Installare il plugin «{m['name']}»?", f"Install the plugin «{m['name']}»?"),
                                          f"{seen['need']}\n\n" + _t("Motivo: ", "Why: ") + str(seen.get('why', '')),
                                          {"revisione": agt_review.card(rv, sys_lang_of()),     # N149: first, unfolded
                                           "cosa potrà fare": "\n".join(agt_forge.powers(m, sys_lang_of())),   # plainly, first (9 Nov)
                                           "manifest": m, "server.py": code},      # whole: what is installed (C573)
                                          {"request": req["id"], "stage": res["stage"], "name": m["name"],
                                           "hash": rv["sha256"], "review": rv["id"]}, run_id)   # C540: what is approved = what was reviewed
            agt_forge.update(cfg, req["id"], status="proposed", plugin=m["name"], approval=item["id"])
            note("forge", "approval.pending", {"id": item["id"], "kind": "plugin_install", "title": item["title"]})
            why = (0 if agt_forge.installs_alone(m, cfg) else 1 if agt_forge.installs_alone(m) else 2)
            text = _t(f"Plugin «{m['name']}» costruito e provato: "
                      + ("la revisione ha trovato punti o non è stata eseguita, quindi", "la forgia è su «chiede», quindi",
                         "scrive, invia o usa la rete, quindi")[why] + " aspetta la tua approvazione.",
                      f"Plugin «{m['name']}» built and tried: "
                      + ("the review found points or did not run, so", "the forge is on «asks», so",
                         "it writes, sends or uses the network, so")[why] + " it waits for your approval.")
        return Answer(run_id, q, text, False, mode="agent")
    return job


def sys_lang_of() -> str:
    return _t("it", "en")


def _review(kind: str, req: dict, seen: dict, res: dict, writer: str) -> dict:
    """N149: the reviewer on the approval's object (the stage's files; for an update the diff first). Never raises:
    a review that could not run says why, and counts as points found."""
    from aurora import agt_forge, agt_forge_update, agt_review
    sha = agt_forge_update.digest(res["stage"]) if kind == "plugin_update" else agt_forge.digest(res["stage"])
    try:
        files = agt_review.stage_files(res["stage"])
        if kind == "plugin_update":
            files = {"diff": str(res.get("diff") or ""), **files}
        return agt_review.review(cfg, kind, sha, files, res["manifest"], seen["need"], writer, req["id"],
                                 int(req.get("attempts") or 0))
    except Exception as e:                              # noqa: BLE001 — the forge goes on, the owner decides
        log.exception("review of %s", req["id"])
        return {"id": "", "sha256": sha, "status": "not_run", "why": f"{type(e).__name__}: {str(e)[:160]}",
                "clean": False, "model": "", "precheck": [], "points": []}


def _propose_update(req: dict, seen: dict, res: dict, run_id: str, q, rv: dict):
    """N175: the improved tool as an approval: what changes (the diff), what stays (manifest, settings, the other
    tools); applied only on the owner's yes."""
    from aurora import agt_forge, agt_forge_label, agt_forge_update, agt_review
    from aurora.kno_answer import Answer
    from aurora.sys_approvals import Approvals
    plugin, tool = res["plugin"], res["tool"]
    item = Approvals(cfg).request(
        "plugin_update", agt_forge_label.install_effect(res["manifest"]),
        _t(f"Migliorare «{plugin}.{tool}»?", f"Improve «{plugin}.{tool}»?"),
        f"{seen['need']}\n\n" + _t("Motivo: ", "Why: ") + str(seen.get("why", "")),
        {"revisione": agt_review.card(rv, sys_lang_of()), "plugin": plugin, "tool": tool, "diff": res["diff"],
         "firma": (_t("plugin creato da Aurora: riparte subito", "a plugin Aurora made: it runs at once")
                   if res["manifest"].get("forged") else
                   _t("plugin tuo, firmato: dopo il sì resta spento finché non firmi (sudo aurora-root sign)",
                      "your plugin, signed: after the yes it stays off until you sign (sudo aurora-root sign)")),
         "resta uguale": _t("il manifest, le impostazioni e gli altri strumenti del plugin; la versione di ora resta "
                            "salvata per tornare indietro", "the manifest, the settings and the plugin's other tools; "
                            "the version of now stays saved to go back")},
        {"request": req["id"], "stage": res["stage"], "plugin": plugin, "tool": tool,
         "hash": rv["sha256"], "base": res.get("base"), "review": rv.get("id", "")}, run_id)
    agt_forge.update(cfg, req["id"], status="proposed", plugin=plugin, approval=item["id"])
    note("forge", "approval.pending", {"id": item["id"], "kind": "plugin_update", "title": item["title"]})
    return Answer(run_id, q, _t(f"Ho migliorato «{plugin}.{tool}» invece di costruire un plugin nuovo: aspetta la tua "
                                "approvazione.", f"I improved «{plugin}.{tool}» instead of building a new plugin: it "
                                "waits for your approval."), False, mode="agent")


@router.post("/v1/aurora/forge/revert/{plugin}", dependencies=[Depends(admin_only)])
def forge_revert(plugin: str) -> dict:
    """N175: the version of a plugin before the forge's last update, back."""
    from aurora import agt_forge_update
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", plugin):
        raise HTTPException(status_code=404, detail="unknown plugin")
    try:
        back = agt_forge_update.revert(cfg, plugin)
    except ValueError as e:                              # C818: not the version the forge kept
        log.warning("audit: plugin %s not put back: %s", plugin, e)
        raise HTTPException(status_code=409, detail=str(e))
    if back is None:
        raise HTTPException(status_code=404, detail="no version kept for this plugin")
    log.info("audit: plugin %s put back to its version of %s", plugin, back.parent.name)
    return {"plugin": plugin, "back_to": back.parent.name}


@router.get("/v1/aurora/reviews", dependencies=[Depends(admin_only)])
def reviews_list() -> dict:
    """N149: the reviews of the forge's code, newest first, each with what came of it; the chain checked."""
    from aurora import agt_review
    ok, n = agt_review.verify(cfg)
    es = agt_review.entries(cfg)
    after = {e["review"]: e["outcome"] for e in es if e.get("type") == "outcome"}
    out = [{"id": e["id"], "kind": e["kind"], "model": e.get("model"), "status": e.get("status"),
            "found": len(e.get("precheck") or []) + len(e.get("points") or []), "created": e.get("created", 0),
            "outcome": after.get(e["id"], ""), "card": agt_review.card(e, sys_lang_of())}
           for e in es if e.get("type") == "review"]
    return {"chain_ok": ok, "lines": n, "reviews": list(reversed(out))}


@router.get("/v1/aurora/forge", dependencies=[Depends(admin_only)])
def forge_list() -> dict:
    from aurora import agt_forge
    return {"requests": [agt_forge.shown(cfg, r) for r in reversed(agt_forge.requests(cfg))]}   # N64


@router.post("/v1/aurora/forge/tick", dependencies=[Depends(admin_only)])
def forge_tick() -> dict:
    """aurora-rem, every tick: the oldest pending request is built (one at a time)."""
    from aurora import agt_forge
    req = agt_forge.next_pending(cfg)
    if req is None:
        return {"started": None}
    agt_forge.update(cfg, req["id"], status="building", started=time.time())
    return {"started": start_run(f"[forge] {agt_forge.shown(cfg, req)['need'][:120]}", origin="forge", job=_forge_job(req))["id"]}


# names of sibling modules, looked up only when called: imported last, so that modules that use each
# other (routines, forge, agents) load in any order
from .routines import _start_routine  # noqa: E402
