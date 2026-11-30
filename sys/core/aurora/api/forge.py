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
        if cloud:                                       # the owner allowed it for this request: masked samples only
            from aurora import mdl_router                 # the forge's cloud model, else the default, else Claude Code
            res = (agt_forge_update.build(cfg, mdl_router.forge_cloud(cfg), host, req, emit, *tgt,
                                          masker=agt_forge.Masker(cfg)) if tgt else
                   agt_forge.build(cfg, mdl_router.forge_cloud(cfg), host, req, emit, masker=agt_forge.Masker(cfg)))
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
        if tgt:                                         # N175: an update waits for the owner, whatever the mode
            return _propose_update(req, seen, res, run_id, q)
        if agt_forge.installs_alone(m, cfg):            # read only or a project's tool, the forge «by herself» (C559)
            agt_forge.install(cfg, res["stage"])
            log.info("audit: forged plugin %s installed (%s)", m["name"],
                     "read only, no network" if agt_forge.read_only(m) else "a project's tool: projects folder, local model")
            from aurora import sys_autonomy
            sys_autonomy.log(cfg, "forge", f"plugin {m['name']} built and installed (read only): {seen['need'][:150]}")
            _forge_done(req["id"], m["name"])
            text = (f"Plugin «{m['name']}» costruito, provato nella gabbia e acceso ("
                    + ("sola lettura, senza rete)." if agt_forge.read_only(m) else "scrive solo nei progetti, rete solo verso il modello locale)."))
        else:
            from aurora import agt_forge_label
            from aurora.sys_approvals import Approvals
            code = (Path(res["stage"]) / "server.py").read_text(encoding="utf-8")
            item = Approvals(cfg).request("plugin_install", agt_forge_label.install_effect(m), f"Installare il plugin «{m['name']}»?",
                                          f"{seen['need']}\n\nMotivo: {seen.get('why', '')}",
                                          {"cosa potrà fare": "\n".join(agt_forge.powers(m, "it")),   # plainly, first (9 Nov)
                                           "manifest": m, "server.py": code},      # whole: what is installed (C573)
                                          {"request": req["id"], "stage": res["stage"], "name": m["name"],
                                           "hash": agt_forge.digest(res["stage"])}, run_id)   # C540: what is approved
            agt_forge.update(cfg, req["id"], status="proposed", plugin=m["name"], approval=item["id"])
            note("forge", "approval.pending", {"id": item["id"], "kind": "plugin_install", "title": item["title"]})
            text = (f"Plugin «{m['name']}» costruito e provato: " + ("la forgia è su «chiede», quindi" if agt_forge.installs_alone(m)
                                                                     else "scrive, invia o usa la rete, quindi")
                    + " aspetta la tua approvazione.")
        return Answer(run_id, q, text, False, mode="agent")
    return job


def _propose_update(req: dict, seen: dict, res: dict, run_id: str, q):
    """N175: the improved tool as an approval: what changes (the diff), what stays (manifest, settings, the other
    tools); applied only on the owner's yes."""
    from aurora import agt_forge, agt_forge_label, agt_forge_update
    from aurora.kno_answer import Answer
    from aurora.sys_approvals import Approvals
    plugin, tool = res["plugin"], res["tool"]
    item = Approvals(cfg).request(
        "plugin_update", agt_forge_label.install_effect(res["manifest"]),
        _t(f"Migliorare «{plugin}.{tool}»?", f"Improve «{plugin}.{tool}»?"),
        f"{seen['need']}\n\n" + _t("Motivo: ", "Why: ") + str(seen.get("why", "")),
        {"plugin": plugin, "tool": tool, "diff": res["diff"],
         "firma": (_t("plugin creato da Aurora: riparte subito", "a plugin Aurora made: it runs at once")
                   if res["manifest"].get("forged") else
                   _t("plugin tuo, firmato: dopo il sì resta spento finché non firmi (sudo aurora-root sign)",
                      "your plugin, signed: after the yes it stays off until you sign (sudo aurora-root sign)")),
         "resta uguale": _t("il manifest, le impostazioni e gli altri strumenti del plugin; la versione di ora resta "
                            "salvata per tornare indietro", "the manifest, the settings and the plugin's other tools; "
                            "the version of now stays saved to go back")},
        {"request": req["id"], "stage": res["stage"], "plugin": plugin, "tool": tool,
         "hash": agt_forge_update.digest(res["stage"]), "base": res.get("base")}, run_id)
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
    back = agt_forge_update.revert(cfg, plugin)
    if back is None:
        raise HTTPException(status_code=404, detail="no version kept for this plugin")
    log.info("audit: plugin %s put back to its version of %s", plugin, back.parent.name)
    return {"plugin": plugin, "back_to": back.parent.name}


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
