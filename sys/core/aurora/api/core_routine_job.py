# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A routine's run: what the job does for one routine (moved out of api/routines.py: the module size rule)."""
from __future__ import annotations

import re

from .core import cfg, log, note, pipeline, plugin_host


def _routine_job(r: dict):
    from aurora import sys_routines
    from aurora.kno_answer import Answer

    def job(q, emit, run_id):
        ok, text, files = True, "", []
        kept_out: list[str] = []                             # set by an agent's run that used a memory: false server
        reads = ""                                           # N154: what an agent's reading tools gave back
        event = r.get("event", "routine.done")
        if r["kind"] == "story":                             # Aurora's videos on a schedule (kno_story_auto)
            from aurora import kno_story_auto
            try:
                if r.get("action") == "publish":
                    text = kno_story_auto.publish(cfg, plugin_host(), emit, run_id, str(r.get("format") or ""), pipeline().llm)
                    ok = not text.startswith("Video «")
                else:
                    # N184 3b: she may sleep for the 3D scenes (AURORA_STORY_3D «sleep»); questions meanwhile wait
                    out = kno_story_auto.make(pipeline(), cfg, plugin_host(), emit, may_sleep=True)
                    text = _t("🎬 Video pronto: ", "🎬 Video ready: ") + f"«{out['topic']}» ({out['length_s']:.0f} s, {out['video']})" + (
                        _t("\nScartati: ", "\nDiscarded: ") + " · ".join(out["tried"]) if out["tried"] else "")
                    # C1000: what happens next, and a notification that opens the Social page where the video is
                    text += "\n" + kno_story_auto.after_make(cfg, sys_routines.all_routines(cfg))
                    if (out.get("sleep_3d") or {}).get("still_asleep"):     # never left asleep without a word
                        text += "\n" + _t("⚠️ Non sono riuscita a svegliarmi dopo il video: svegliami da 📊 Stato → 😴 Nanna.",
                                          "⚠️ I could not wake up after the video: wake me from 📊 Status → 😴 Sleep.")
                    event = "story.made"
            except Exception as e:                       # noqa: BLE001 - a failed video is recorded and said
                log.exception("routine %s (video) failed", r["id"])
                ok, text = False, f"{type(e).__name__}: {str(e)[:300]}"
            ans = Answer(run_id, q, text, False, mode="agent")
        elif r["kind"] == "firewall":                         # the firewall restarted on a schedule (sec_fwpower)
            from aurora import sec_fwpower
            try:
                out = sec_fwpower.restart(cfg)
                ok = out["ok"]
                text = (_t(f"🔥 Firewall riavviato: di nuovo raggiungibile dopo {out['away_s']} s", f"🔥 Firewall restarted: reachable again after {out['away_s']} s") if ok else
                        _t(f"⚠️ Firewall riavviato ma la sua API non risponde dopo {out['away_s']} s: controllalo", f"⚠️ Firewall restarted but its API does not answer after {out['away_s']} s: check it"))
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
            ans = Answer(run_id, q, text or _t("Niente da segnalare.", "Nothing to report."), False, mode="agent")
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
            note("routine", event if ok else "routine.failed",
                 {"routine": r["id"], "title": routine.get("title", ""), "run_id": run_id,
                  "text": (f"{routine.get('title', '')}: " if event == "routine.done" else "") + text})
        return ans
    return job


from .agents import _gap_check, react  # noqa: E402  (as in routines.py: after the module, the cycle unchanged)
from .routines import _t  # noqa: E402
