# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""One tool call of the agent, dispatched: Aurora's own tools first (the vault, the people, the projects' engines,
the desktop, compute and proofs), then a plugin's through its gate and the owner's approval when it changes something
— a part of the Agent (agt_loop) kept apart: no monoliths (the module size rule)."""
from __future__ import annotations

import json
import re

from . import (agt_antivirus, agt_asked, agt_health, agt_phone, agt_printer, agt_tools, desk_catalog, desk_plan, desk_run, kno_compute, kno_prove, prj_discover, prj_longrun,
               kno_sources_audit, prj_novelty, prj_prereg, prj_proof)
from . import agt_loop as L  # its own names read at the call
from .agt_loop_report import SEP
from .sys_approvals import needs_owner

LATE_CHARS = 6000   # C1004: an approved call's result given back late, at most this much


# ---- her own tools (the plugins' are listed by the host) ---------------------------------------------------
LOOP_TOOLS = [
    {"name": "propose_change", "description": "Propose the code change made in a sandbox. Its tests are run again; "
     "if they pass, the change waits for the owner's approval (or is applied, if forging is automatic).",
     "input_schema": {"type": "object", "properties": {
         "sandbox_id": {"type": "string"}, "title": {"type": "string", "description": "short title"},
         "purpose": {"type": "string", "description": "the problem, its cause, why this change fixes it"}},
         "required": ["sandbox_id", "title", "purpose"]}},
    {"name": "request_capability", "description": "No tool here can do what the goal needs (read some data, use a "
     "service): ask the forge to build it. Describe the capability precisely (what data, from where, what to return). "
     "The forge builds and tests a plugin in the background; then go on without it or finish, saying it was requested. "
     "Never for Aurora's own internal data (people's cards, memories, users, keys, settings, sealed files): refused.",
     "input_schema": {"type": "object", "properties": {
         "need": {"type": "string", "description": "the missing capability, precise"},
         "why": {"type": "string", "description": "what the goal needed it for"}}, "required": ["need", "why"]}},
    {"name": "create_picture", "description": "Paint a new picture on this computer (SDXL, about a minute; the reasoner "
     "may pause meanwhile). It is shown in the conversation and in the Files page, marked as AI-generated. Returns its "
     "file name, to publish it with a tool that takes a picture.",
     "input_schema": {"type": "object", "properties": {
         "prompt": {"type": "string", "description": "what the picture shows, in English: subject, style, light, colours"},
         "title": {"type": "string", "description": "a short title in the owner's language"}}, "required": ["prompt", "title"]}},
    {"name": "create_artifact", "description": "Make an interactive page shown live in the conversation: a chart, a "
     "calculator, a simulation, a small game or app. ONE self-contained HTML page: CSS and JavaScript inline, data inline, "
     "drawn with SVG or canvas; it has NO network (no CDN, no external script, font or image, no fetch). It must fit "
     "a phone screen (width 100%, sizes from the window, no fixed 600 px). Call it ONCE with the finished page, never a "
     "test page. Returns its file name.",
     "input_schema": {"type": "object", "properties": {
         "title": {"type": "string", "description": "a short title in the owner's language"},
         "html": {"type": "string", "description": "the whole page"}}, "required": ["title", "html"]}},
    {"name": "run_in_project", "description": "Run a command in one of the owner's local projects (made with "
     "projects.project_create): its tests (python -m pytest -q), the program. A cage with NO network, no keys, only the "
     "project's folder writable, a time limit. Returns the exit code and the output's end: read it, fix the files "
     "with projects.project_write_file, run again until it works. Never commit: the commits are the owner's (C718).",
     "input_schema": {"type": "object", "properties": {
         "project": {"type": "string", "description": "the project's name"},
         "command": {"type": "string", "description": "a shell command run in the project's folder"}},
         "required": ["project", "command"]}},
    agt_phone.TOOL,                                          # 📱 the owner's phone (N68)
    {"name": "finish", "description": "End the work with a report for the owner, in the language of their request.",
     "input_schema": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}},
]




def _firewall_plan(cfg, plugin: str, tool: str, args: dict) -> str:
    """C1099 (audit 26 Dec): «security.firewall_apply {change_id}» showed the owner an id only — the plan it applies
    (every object and rule) written in the approval card, as the Security page shows it."""
    if plugin != "security" or tool not in ("firewall_apply", "firewall_revert"):
        return ""
    try:
        from . import sec_fwwrite
        return sec_fwwrite.text(sec_fwwrite.get_change(cfg, str(args.get("change_id") or "")))[:4000]
    except Exception:  # noqa: BLE001 — no such change: the tool itself says so after the yes
        return "(no such planned change)"

class AgentCalls:
    """Mixed into agt_loop.Agent: uses its cfg, host, approvals, notify, ledger and the rest of its state."""

    def _call(self, name: str, args: dict, index: dict, emit, run_id: str) -> str:
        out = self._call_inner(name, args, index, emit, run_id)
        late = self._late_results(emit, run_id)              # C1004: what the owner approved meanwhile
        return f"{late}\n\n{out}" if late else out

    def _late_results(self, emit, run_id: str = "") -> str:
        """C1004: a call that waited for the owner, approved and run while this run went on: its result given back to
        the agent with the next tool's answer (once), instead of being lost. Rejected or failed: said too."""
        waiting = getattr(self, "_held_ids", None)
        if not waiting:
            return ""
        parts = []
        for rid in list(waiting):
            item = self.approvals.get(rid)
            st = (item or {}).get("status")
            if st in (None, "pending"):
                if item is None:
                    waiting.remove(rid)
                continue
            waiting.remove(rid)
            res = item.get("result")
            if st == "executed":
                text = res.get("text") if isinstance(res, dict) and "text" in res else res
                text = text if isinstance(text, str) else json.dumps(text, ensure_ascii=False, default=str)
                text = self._late_gate(item, text, emit, run_id)   # C1086: the same gates as a live answer
                parts.append(f"RESULT OF REQUEST {rid} ({item.get('title', '')}), approved by the owner and run:\n"
                             f"{text[:LATE_CHARS]}")
            else:
                parts.append(f"REQUEST {rid} ({item.get('title', '')}): {st} — no result.")
            emit("approval.late", {"id": rid, "status": st})
        return "\n\n".join(parts)

    def _late_gate(self, item: dict, text: str, emit, run_id: str) -> str:
        """C1086 (audit 26 Dec): a late result is a tool's answer like any other — the narrowing (mark, saw), the decoy
        (sec_detonate) and the log guard run on it before the agent reads it; blocked, the agent gets the refusal."""
        act = item.get("action") or {}
        plugin, tool, a = str(act.get("plugin") or ""), str(act.get("tool") or ""), act.get("arguments") or {}
        if not plugin or not tool:
            return text
        from . import agt_logguard, sec_detonate
        agt_asked.mark(self, plugin, tool, emit)
        agt_asked.saw(self, plugin, tool, text, a)
        if (blocked := sec_detonate.agent_gate(self, plugin, tool, a, text, emit, run_id)):
            return blocked
        seen = agt_logguard.agent_gate(self, plugin, tool, text, emit)
        return text if seen is None else seen

    def _call_inner(self, name: str, args: dict, index: dict, emit, run_id: str) -> str:
        if self.loop_tools is not None and name not in index and name not in self.loop_tools | {"finish", "more_tools"}:
            return f"ERROR: {name} is not one of this agent's tools"     # a built-in it was never offered (audit)
        from . import sys_anon                               # 🕶️ the anonymous chat: she only reads
        if (refused := sys_anon.refusal(name, index, self.host)):
            return refused
        from . import sys_age_gate, sys_context              # N197 F3a: a minor's band, the built-ins here
        if name not in index and name in getattr(self, "builtin_names", ()) and (lv := sys_age_gate.level(
                self.cfg, sys_context.user(),
                kind := sys_age_gate.builtin_kind(name))) < 2:
            return sys_age_gate.refusal(kind, 0)            # no hold for a built-in: not done
        from . import prj_policy                             # C705: a built-in leaving the machine, reserved run
        if (refused := prj_policy.builtin_net_refusal(self, name, args)):
            return refused
        if name == "home_scene":                              # Aurora's own light scenes (hom_scenes, owner 2026-10-12)
            from . import hom_scenes
            out = hom_scenes.tool(self.cfg, args, self._may_command("home_scene", args), self.log)
            if out.startswith(("STARTED", "STOPPED")):
                self.notify("home.command", {"title": f"home_scene.{args.get('action')}", "arguments": args})
            return out
        if name == "home_automation":                         # Aurora's own automations on every device (hom_auto)
            from . import hom_auto
            out = hom_auto.tool(self.cfg, args, self._may_command("home_automation", args), self.log)
            if out.startswith("RAN"):
                self.notify("home.command", {"title": "home_automation.run", "arguments": args})
            return out
        if name == "create_artifact":
            return self._artifact(args, emit, run_id)
        if name == "phone_action":                           # 📱 done by the app on the owner's phone (agt_phone)
            if not self.asked:
                return "ERROR: the phone acts only when the owner asks for it in the conversation"
            if not agt_asked.covers(self, "phone_action", args):     # C561: after a page or a message was read
                return agt_asked.refusal(self, "action on the phone")
            act = agt_phone.prepare(args)
            if isinstance(act, str):
                return act
            emit("phone.action", act)
            return (f"SENT to the owner's phone: {agt_phone.said(act)}. The Aurora app does it now (in a browser the "
                    "owner gets a button); a call or a message waits for the owner's tap.")
        if name == "create_picture":
            return self._picture(args, emit, run_id)
        if name == "people_cards":                           # 🪪 who the people are (sys_people): the core reads it
            return self._people()
        if name == "search_vault":                           # what the vault knows that the model does not
            from . import agt_vault
            out = agt_vault.run(self.p, args, emit)
            agt_asked.mark_core(self, "search_vault", emit)  # C1104: the vault holds pages harvested from the web
            return out
        if name in prj_prereg.NAMES or name in (prj_proof.NAME, prj_discover.NAME, prj_longrun.NAME, prj_novelty.NAME,
                                                kno_sources_audit.NAME, "run_in_project"):
            from . import prj_policy                         # C690: bound to the run's project, its policy first
            if (refused := prj_policy.builtin_guard(self, name, args, emit)):
                return refused
        if name in prj_prereg.NAMES:                         # 🔒 frozen predictions in a project (N142)
            return prj_prereg.agent_call(self, name, args)
        if name == prj_proof.NAME:                           # 📐 a Lean proof, checked in a read-only cage (N143)
            return prj_proof.agent_call(self, args)
        if name == kno_prove.NAME:                           # 📐 the Lean mathematician: a claim proved or not (N144)
            return kno_prove.agent_call(self, args)
        if name == kno_compute.NAME:                         # 🧮 compute instead of remembering, in the cage (N158)
            return kno_compute.agent_call(self, args)
        if name in agt_printer.NAMES:                        # 🖨️ the 3-D printer section, in the chat (owner, 30 Dec)
            return agt_printer.agent_call(self, name, args)
        if name in agt_antivirus.NAMES:                      # 🦠 the antivirus section, in the chat (owner, 30 Dec)
            return agt_antivirus.agent_call(self, name, args)
        if name in agt_health.NAMES:                         # 🩺 Aurora's own health, as the Status page (C1183)
            return agt_health.agent_call(self, name, args)
        if name == desk_catalog.NAME:                        # 🖥️ what she knows on a desktop, read only (N157 phase A)
            return desk_catalog.agent_call(self, args)
        if name == desk_run.NAME:                            # 🖥️ do one, approved on the phone (N157 stage 4a)
            return desk_run.agent_call(self, args)
        if name == desk_plan.OPEN:                           # 🖥️ N178: a program opened for plans, its table
            return desk_plan.open_call(self, args)
        if name == desk_plan.PLAN:                           # 🖥️ N178: a plan, approved on the phone, run
            return desk_plan.plan_call(self, args)
        if name == prj_discover.NAME:                        # 🔭 a law found in a table, tested on unseen rows (N147)
            return prj_discover.agent_call(self, args)
        if name == prj_longrun.NAME:                         # ⏳ a long experiment in the background (N145)
            return prj_longrun.agent_call(self, args)
        if name == prj_novelty.NAME:                         # 📚 the literature before «new» (N146)
            out = prj_novelty.agent_call(self, args)
            agt_asked.mark_core(self, prj_novelty.NAME, emit)   # C1104: the archives' abstracts are strangers' words
            return out
        if name == kno_sources_audit.NAME:                   # 🔎 the cited sources' integrity (N206)
            out = kno_sources_audit.agent_call(self, args)
            agt_asked.mark_core(self, kno_sources_audit.NAME, emit)   # the indexes' titles are strangers' words
            return out
        if name == "run_in_project":                         # Aurora's own code, in a cage without network (prj_run)
            from . import prj_run
            # «name» as the projects plugin's tools call it (C392: the local model wrote it, the run said the name
            # was not valid and the phase stopped)
            name = str(args.get("project") or args.get("name") or "")
            if not name:
                return "ERROR: run_in_project needs «project» (the project's name) and «command»."
            if (refused := prj_prereg.strict_refusal(self.cfg, name, self.__dict__.get("prereg_frozen"))):
                return refused
            try:
                r = prj_run.run(self.cfg, name, str(args.get("command", "")))
            except (ValueError, RuntimeError) as e:
                return f"ERROR: {e}"
            emit("project.run", {"project": name, "command": str(args.get("command", ""))[:200],
                                 "exit": r["exit"], "seconds": r["seconds"]})
            self.commands.append((name, str(args.get("command", ""))[:160], r["exit"], r["seconds"]))
            self.projects.add(name)
            self.touched.update((name, f) for f in r.get("changed", []))   # files its commands wrote (C384)
            if r["exit"] == 0 and name not in self.passed:     # the owner is told the first time it works
                self.passed.add(name)
                self.notify("project.progress", {"project": name, "text": f"{name}: ok in {r['seconds']} s — "
                                                                           f"{str(args.get('command', ''))[:80]}"})
            return f"EXIT {r['exit']} in {r['seconds']} s\n{r['output']}"
        if name == "propose_change":
            return self._propose(args, emit, run_id)
        if name == "more_tools":                             # a plugin on request (agt_tools)
            return agt_tools.more(getattr(self, "deferred", []), str(args.get("plugin", "")), index, SEP)
        if name == "request_capability":                     # the forge builds what is missing (agt_forge)
            from . import agt_forge
            try:
                req = agt_forge.request(self.cfg, str(args.get("need", "")), str(args.get("why", "")), run_id,
                                        getattr(self, "routine", None))
            except agt_forge.Refused as e:                    # Aurora's own data, or the forge's budget spent (C560)
                emit("forge.refused", {"need": str(args.get("need", ""))[:160]})
                return str(e)
            self.requested = True
            emit("forge.request", {"id": req["id"], "need": req["need"], "status": req["status"]})
            self.notify("forge.request", {"id": req["id"], "title": req["need"][:160]})
            return (f"REQUESTED (forge request {req['id']}, {req['status']}): the plugin is built and tested in the "
                    "background. Do not try to do it another way; finish, saying the capability was requested.")
        if name not in index:                               # C722: the names it may have meant
            return agt_tools.unknown(name, index, SEP, getattr(self, "deferred", []))
        plugin, tool, effect = index[name]
        agt_asked.widen(self.host.get(plugin), plugin, tool, effect)   # C590: from the network? the core decides
        akind = sys_age_gate.kind_of(plugin, getattr(self.host.get(plugin), "manifest", None), tool, effect)
        parent = (alevel := sys_age_gate.level(self.cfg, sys_context.user(), akind)) == 1   # F3a: the parent decides
        if alevel == 0:
            return sys_age_gate.refusal(akind, 0)
        # the project's own way: local only, never published; every project named joins self.projects, and a run
        # touching a reserved one reaches no network (C704) — before the link check, which asks services outside
        from . import prj_policy
        manifest = getattr(self.host.get(plugin), "manifest", None) or {}
        if refused := prj_policy.guard(self, plugin, tool, args, emit, effect=effect, manifest=manifest):
            return refused
        from . import sec_linkcheck                         # a link of bad reputation is never opened (linkcheck)
        refused = sec_linkcheck.tool_call(self.cfg, plugin, args, emit, self.log)
        if refused:
            return refused
        if self.host.get(plugin).manifest.get("private") and not self.local_only:
            # health data never reaches a cloud model (owner, 2026-10-05) — but the question is answered (2026-10-06:
            # "a che ora ho il medico?" was refused): from here the run goes on with the local model only
            from . import mdl_router
            if mdl_router.private_model(self.p.llm, self.cfg) is None:     # no local model here: not even read (C213)
                emit("agent.private_refused", {"plugin": plugin, "tool": tool})
                return (f"ERROR: {plugin} holds private data that never reaches a cloud model, and this installation "
                        "has no local model: the owner reads it in its own page")
            if not mdl_router.is_local(self.p._for("agent"), self.p.llm):
                self.local_only = True
                emit("agent.local", {"plugin": plugin, "why": "private data: the local model reads it"})
        field = (self.host.get(plugin).manifest.get("publishes") or {}).get(tool) if effect == "external" else None
        if field and isinstance(args.get(field), str):       # EU AI Act art. 50: what is published says it is AI
            from . import sys_disclosure, txt_lang
            args[field] = sys_disclosure.mark_text(args[field], txt_lang.detect(args[field]), self.cfg)
        if field and tool.startswith("publish") and isinstance(args.get(field), str):
            from . import sys_social_guard                   # a post repeating one of the last 7 days: not published
            if (again := sys_social_guard.check(self.cfg, args[field])):
                emit("agent.repeat", {"plugin": plugin, "tool": tool})
                return again
        private = []                                         # a post naming private people waits for the owner
        if field and isinstance(args.get(field), str):
            from . import sec_privacy
            private = [f["value"] for f in sec_privacy.findings(args[field], self.cfg, llm=self.p._for("service")) if f["sure"]]
            from .sec_mask import Pseudonymizer               # N64 phase 6: a user's name, a private value learnt or
            m = Pseudonymizer(self.cfg)                       # set, an address or an id: by code too, never published
            m.mask(args[field])                               # alone — the owner decides
            private += [v for v in m.to_ph if v not in private]
        from . import hom_safety                          # C536: lowering the house's security always waits for the owner
        lowers = hom_safety.call_lowers(self.host.get(plugin).manifest if self.host.get(plugin) else {}, tool, args,
                                        hom_safety.safe_entities(self.cfg))   # C879: the entities the owner tagged
        manifest = self.host.get(plugin).manifest if self.host.get(plugin) else {}
        carried = agt_asked.carries_out(self, manifest, args)   # C590: a way out after a network read
        held = bool(carried) or parent or (agt_asked.owner_decides(self, effect, tool, args) and tool not in (manifest.get("home_commands") or []))
        if held and not carried and not parent and field and isinstance(args.get(field), str):   # owner, 12 Nov:
            why_post = agt_asked.post_checked(self, self.cfg, f"{plugin}.{tool}", args[field],   # a post checked goes
                                              self.p._for("service"))                          # out by itself
            held = bool(why_post)
            if why_post:
                args["_purpose"] = (args.get("_purpose", "") + f" — {why_post}").strip(" —")
        home = not private and not lowers and not carried and not parent and self._home_free(plugin, tool, args)
        if home:
            emit("agent.home", {"plugin": plugin, "tool": tool, "asked": self.asked})
            self.notify("home.command", {"title": f"{plugin}.{tool}", "arguments": {k: v for k, v in args.items()
                                                                                 if k != "_purpose"}})
        if not home and (private or lowers or held or needs_owner(effect, self.cfg, f"{plugin}.{tool}")):
            if held:                                         # said to the owner, in the approval itself
                why = (f"destination not in your request nor in what was read: {carried[:120]}" if carried else
                       "a minor's profile: the parent decides (N197)" if parent else
                       "the run had read content from the network: not done alone")
                args["_purpose"] = (args.get("_purpose", "") + f" — {why}").strip(" —")
                emit("agent.held", {"plugin": plugin, "tool": tool, "why": why[:200]})
            if private:
                args["_purpose"] = (args.get("_purpose", "") + f" — privacy: {len(private)} sensitive "
                                    f"item(s) found, check before publishing").strip(" —")
            preview = {"plugin": plugin, "tool": tool, "arguments": args}
            if (plan := _firewall_plan(self.cfg, plugin, tool, args)):
                preview = {**preview, "plan": plan}          # C1099: the card shows what changes, not an id
            req = self.approvals.request("tool_call", effect, f"{plugin}.{tool}", args.pop("_purpose", ""),
                                         preview, {"plugin": plugin, "tool": tool, "arguments": args,
                                                   **({"parent": True} if parent else {})}, run_id)
            emit("approval.request", {"id": req["id"], "kind": "tool_call", "title": req["title"]})
            self.notify("approval.pending", {"id": req["id"], "kind": "tool_call", "title": req["title"]})
            if parent:                                       # N197 F3a: the parent is told, in their own feed
                from .sys_users import Users
                who = sys_context.user()
                with sys_context.acting_as(Users(self.cfg.base or self.cfg).admin_name()):
                    self.notify("approval.pending", {"id": req["id"], "kind": "tool_call", "family": who,
                                                     "title": f"👪 {who}: {req['title']}"})
            self.pending.append(req["title"])
            if not hasattr(self, "_held_ids"):
                self._held_ids = []
            self._held_ids.append(req["id"])                  # C1004: its result comes back if approved meanwhile
            return (f"WAITING: {effect} action, the owner decides (request {req['id']}). Go on without its result; "
                    "if the owner approves it while you work, its result comes with a later tool's answer.")
        purpose = args.pop("_purpose", "") if effect == "external" else ""
        from . import plg_shadow                             # the plugin's own small cache: read tools it declares
        keep = plg_shadow.ttl(self.host.get(plugin).manifest, tool, effect) if self.cfg["AURORA_PLUGIN_SHADOW"] else 0
        from . import sys_context
        keep = 0 if sys_context.anonymous_now() else keep    # 🕶️ nothing of an anonymous run kept on disk
        cached = plg_shadow.get(self.cfg, plugin, tool, args, keep)
        if cached is not None:
            emit("tool.cached", {"plugin": plugin, "tool": tool})
            r = {"ok": True, "text": cached}
        else:
            # C966: a sandbox's caged suite is started here, not in the self plugin's cage (a nested bwrap is refused)
            r = self._box_tests(args, emit) if (plugin, tool) == ("self", "run_tests") and args.get("sandbox_id") \
                else self.host.call(plugin, tool, args, run_id)
            if keep and r["ok"]:
                plg_shadow.put(self.cfg, plugin, tool, args, r["text"])
        if r["ok"] and plugin == "projects" and tool == "project_create" and args.get("name"):
            self.__dict__.setdefault("created_projects", set()).add(str(args["name"]))   # its own (prj_policy.bound)
        if not r["ok"] and "Connection closed" in r["text"]:   # the plugin died starting: its own last words say why
            r = {**r, "text": r["text"] + L.plugin_cause(self.cfg, plugin)}
        agt_asked.mark(self, plugin, tool, emit)             # C561: from here «asked» covers only what the goal names
        agt_asked.saw(self, plugin, tool, r["text"] if r["ok"] else "", args)
        if r["ok"]:                                          # from the network: tried on a decoy first (sec_detonate)
            from . import agt_logguard, sec_detonate
            if (blocked := sec_detonate.agent_gate(self, plugin, tool, args, r["text"], emit, run_id)):
                return blocked
            if (seen := agt_logguard.agent_gate(self, plugin, tool, r["text"], emit)) is not None:
                r = {**r, "text": seen}                      # C562: a log's lines are a stranger's words too
        if effect == "external":                             # done without the owner: recorded and told, never silent
            self.approvals.record_auto(f"{plugin}.{tool}", purpose, {"plugin": plugin, "tool": tool, "arguments": args},
                                       r["text"], run_id)
            text = args.get(field, "") if field else ""
            from . import sys_autonomy
            from .sys_approvals import auto_tools
            sys_autonomy.log(self.cfg, "social" if f"{plugin}.{tool}" in auto_tools(self.cfg) else "other",
                             f"{plugin}.{tool}: {str(text or purpose)[:180]}")    # the Autonomy panel's daily line
            if not r["ok"] or f"{plugin}.{tool}" in auto_tools(self.cfg):
                self.notify("social.auto" if r["ok"] else "approval.failed",
                            {"title": f"{plugin}.{tool}", "text": (text or r["text"])[:180]})
        out = (self.host.get(plugin).manifest.get("outputs") or {}).get(tool) if r["ok"] else None
        m = re.search(out["pattern"], r["text"]) if out else None
        if m:                                                # a file the owner can download (a PDF...)
            f = {"name": m.group(1), "url": out["url"].format(name=m.group(1)), "mime": out.get("mime", "")}
            self.produced.append(f)
            emit("agent.file", f)
        return ("" if r["ok"] else "ERROR: ") + r["text"]
