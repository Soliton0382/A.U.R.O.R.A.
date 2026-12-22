# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N178 step 5: the verifier's free plans (🔐, root) — split from desk/verifier.py (module size), mixed into Verifier.

table_put (the runner's uid) → table_id;  plan_request (aurora: table_id + plan text) → plan_r signed, for the phone;
plan_answer (the phone's signature on plan_r) → plan_record signed;  plan_decline (signed «no») → a 10 minute pause.
Design: docs/local/autopilota_passo5_design.md v2 (F1, F3, F4, F5, F9, F10). Refused lives here (desk.verifier re-exports it);
ALLOWED, EXPIRY_S and RECORD_S are read from desk.verifier at call time: this module is imported by it.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

# N178 step 5 (docs/local/autopilota_passo5_design.md v2, F1–F10): a free plan, written by Aurora's model in the
# command vocabulary, on a table the RUNNER read and gave root; root parses and classifies it with its own signed code
PLAN_MAX_BYTES = 8 * 1024                               # F10: sizes before any parse
TABLE_MAX_BYTES = 256 * 1024
TABLE_TTL_S = 300                                       # a table older than this is not planned on
TABLES_KEPT = 4
PLAN_PER_HOUR = 6                                       # F9
PLAN_PAUSE_S = 600                                      # F9: after a «no» on the phone
PLAN_RUN_S = 120                                        # F10: the whole run, told to the runner in the record
OPEN_S = 180                                            # a plan session: open this long at most, then closed
# F3: version 1 had the virtual desktop alone; owner, 18 Dec: «collega il bersaglio desktop vero», after the review's
# nine controls (docs/local/autopilota_desktop_reale_review.md). «desktop» passes the same gate as N157's real runs
# (brake heartbeat and shortcut) and must be on in verifier.json's targets.
PLAN_TARGETS = ("virtual", "desktop")


class Refused(Exception):
    """Every refusal of the verifier (desk.verifier re-exports it: one class, plans and procedures alike)."""


def _machine_id() -> str:
    """This computer, short and not the raw id: sha256 of /etc/machine-id, 16 hex (in R: a plan approved for one PC is
    not valid on another, N177)."""
    try:
        return hashlib.sha256(Path("/etc/machine-id").read_bytes().strip()).hexdigest()[:16]
    except OSError:
        return "unknown"


def _proc_info(pid: int) -> tuple[str, int]:
    """(executable, uid) of a process, read by root from /proc — never what the asker says (F4, F5)."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        raise Refused("not a process")
    try:
        uid = os.stat(f"/proc/{pid}").st_uid
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        raise Refused("no such process") from None
    return exe, uid


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


class PlanMixin:
    # ---- N178 step 5: free plans ---------------------------------------------------------------------------------
    # table_put (runner) → table_id;  plan_request (aurora: table_id + plan text) → plan_r signed, for the phone;
    # plan_answer (the phone's signature on plan_r) → plan_record signed, for the runner;  plan_decline → a pause.
    # Never a trusted branch (F3: free plans stay out of the trust list); version 1 on the virtual desktop alone.

    def session_open(self, uid: int, exe: str, pointer: bool = False, target: str = "virtual") -> dict:
        """Aurora asks to read an app on the virtual desktop: a signed «plan_open» for the runner (the app root allows,
        never what Aurora would like to start). One session at a time is the hub's (busy); here the F9 pause and cap."""
        with self.lock:
            from desk import verifier as V
            now = self.clock()
            try:
                if uid != self.uid:
                    raise Refused("only Aurora's user asks")
                if not isinstance(exe, str) or exe not in self.plan_apps:
                    raise Refused("app not allowed for free plans")
                if not isinstance(pointer, bool):
                    raise Refused("pointer: yes or no")
                if now < self.plan_pause_until:
                    raise Refused(f"paused after a «no» on the phone, {int(self.plan_pause_until - now)} s left")
                self.plan_times = [t for t in self.plan_times if now - t < 3600]
                if len(self.plan_times) >= PLAN_PER_HOUR:
                    raise Refused(f"at most {PLAN_PER_HOUR} plans an hour")
                if target not in PLAN_TARGETS:
                    raise Refused(f"target {str(target)[:20]!r}: unknown")
                if target not in self.targets:
                    raise Refused(f"target {target} is off on this computer")
                if self.gate is not None and (why := self.gate(target)):
                    raise Refused(why)
            except Refused as e:
                self._log("refused", what_for="plan open", uid=uid, why=str(e))
                return {"status": "refused", "why": str(e)}
            self.number += 1
            rec = {"type": "plan_open", "session": self.number, "exe": exe, "pc": self.machine,
                   "owner_uid": self.runner_uid, "target": target, "open_s": OPEN_S, "pointer": pointer,
                   "nonce": secrets.token_hex(16), "expires": round(now + V.RECORD_S, 3)}
            rb = _canon(rec)
            self.plan_session_n = self.number           # C1019: its own session is not «busy» for its plans
            self.plan_pointer = pointer                 # review 18 Dec #6: signed in the session, each plan and the phone
            self.plan_target = target
            self._log("plan open", session=self.number, exe=exe, pointer=pointer)
            return {"status": "open", "session": self.number, "record": (rb, self.key.sign(rb, ec.ECDSA(hashes.SHA256())))}

    def table_put(self, uid: int, pid: int, frame, raw, expect_exe: str | None = None) -> dict:
        with self.lock:
            return self._table_put(uid, pid, frame, raw, expect_exe)

    def _table_put(self, uid: int, pid: int, frame, raw, expect_exe: str | None = None) -> dict:
        from desk import element_table
        try:
            if self.runner_uid is None or uid != self.runner_uid:
                raise Refused("only the runner gives a table")
            if not self.plan_apps:
                raise Refused("no app allowed for free plans on this computer (verifier.json «plan_apps»)")
            if len(_canon(raw)) > TABLE_MAX_BYTES:                       # F10: before building anything from it
                raise Refused("table too large")
            exe, owner = self.proc_info(pid)                              # root reads it; the runner only names the pid
            if owner != self.runner_uid:
                raise Refused("the window's process is not the owner's")
            if exe not in self.plan_apps or (expect_exe is not None and exe != expect_exe):   # F5: by executable
                raise Refused(f"app not allowed: {Path(exe).name[:40]}")
            try:
                table = element_table.build(Path(exe).name, pid, tuple(frame), raw)
            except (ValueError, TypeError) as err:
                raise Refused(f"invalid table: {str(err)[:80]}") from None
        except Refused as e:
            self._log("refused", what_for="table", uid=uid, why=str(e))
            return {"status": "refused", "why": str(e)}
        now = self.clock()
        self.tables = {k: v for k, v in self.tables.items() if now - v["at"] <= TABLE_TTL_S}
        while len(self.tables) >= TABLES_KEPT:
            self.tables.pop(min(self.tables, key=lambda k: self.tables[k]["at"]))
        sha = element_table.digest(exe, pid, table)                     # the runner checks the same
        tid = secrets.token_hex(8)
        self.tables[tid] = {"table": table, "exe": exe, "pid": pid, "sha": sha, "at": now}
        self._log("table", table_id=tid, exe=exe, elements=len(table), sha256=sha)
        return {"status": "ok", "table_id": tid, "sha256": sha, "lines": table.lines()}

    def plan_request(self, uid: int, table_id: str, plan: str, target: str | None = None) -> dict:
        with self.lock:
            return self._plan_request(uid, table_id, plan, target)

    def _plan_request(self, uid: int, table_id: str, plan: str, target: str) -> dict:
        from desk import act_commands, act_risk, element_table, plan_summary, verifier as V
        now = self.clock()
        try:
            if uid != self.uid:
                raise Refused("only Aurora's user asks")
            if now < self.plan_pause_until:                               # F9
                raise Refused(f"paused after a «no» on the phone, {int(self.plan_pause_until - now)} s left")
            if self.plan_open and now <= json.loads(self.plan_open["r"])["expires"]:
                raise Refused("one plan at a time: another waits for the phone")
            self.plan_times = [t for t in self.plan_times if now - t < 3600]
            if len(self.plan_times) >= PLAN_PER_HOUR:
                raise Refused(f"at most {PLAN_PER_HOUR} plans an hour")
            session_target = getattr(self, "plan_target", "virtual")
            target = session_target if target is None else target
            if target != session_target:                                  # a plan acts where its session reads
                raise Refused(f"the open session is on {session_target}, not {str(target)[:20]}")
            if target not in PLAN_TARGETS:
                raise Refused(f"target {str(target)[:20]!r}: unknown")
            if target not in self.targets:
                raise Refused(f"target {target} is off on this computer")
            if self.gate is not None and (why := self.gate(target, own=getattr(self, "plan_session_n", None))):
                raise Refused(why)
            if not isinstance(plan, str) or len(plan.encode("utf-8", "replace")) > PLAN_MAX_BYTES:
                raise Refused("plan not text, or too long")
            t = self.tables.get(table_id) if isinstance(table_id, str) else None
            if t is None or now - t["at"] > TABLE_TTL_S:
                raise Refused("no such table (unknown or too old): read the window again")
            cmds = act_commands.parse(plan)
            if not cmds:
                raise Refused("an empty plan")
            if why := act_risk.v1_plan_refusal(cmds, t["table"]):        # root's own code, never Aurora's labels
                raise Refused(why[:300])
            top, each = act_risk.plan_class(cmds, t["table"])
            if top not in V.ALLOWED:
                raise Refused(f"class {top}: not in this version")
        except Refused as e:
            self._log("refused", what_for="plan", uid=uid, table_id=str(table_id)[:20], why=str(e))
            return {"status": "refused", "why": str(e)}
        table = t["table"]
        lines = []
        for c, (cls, _why) in zip(cmds, each):
            el = table.get(c.element) if c.element is not None else None
            lines.append({"cmd": plan_summary.canonical(c), "class": cls,
                          "element": c.element, "identity": list(element_table.identity(el)) if el else None})
        self.plan_times.append(now)
        self.number += 1
        pointer = bool(getattr(self, "plan_pointer", False))
        r = {"type": "plan_r", "number": self.number, "pc": self.machine, "owner_uid": self.runner_uid,
             "app": {"exe": t["exe"], "pid": t["pid"]}, "table_id": table_id, "table_sha256": t["sha"],
             "lines": lines, "class": top, "target": target, "pointer": pointer,
             "summary": plan_summary.summary(cmds, table, self.machine, Path(t["exe"]).name, pointer=pointer,
                                             target=target),
             "nonce": secrets.token_hex(16), "expires": round(now + V.EXPIRY_S, 3)}
        rb = _canon(r)
        sig = self.key.sign(rb, ec.ECDSA(hashes.SHA256()))
        self.plan_open = {"number": self.number, "r": rb, "lines": lines, "table_id": table_id, "target": target,
                          "app": r["app"], "table_sha256": t["sha"], "pointer": pointer}
        self._log("plan asked", number=self.number, table_id=table_id, lines=len(lines), plan_class=top,
                  plan=hashlib.sha256(plan.encode("utf-8", "replace")).hexdigest())
        return {"status": "approve", "r": rb, "sig": sig}

    def plan_answer(self, uid: int, number: int, rho: bytes) -> dict:
        with self.lock:
            return self._plan_answer(uid, number, rho, decline=False)

    def plan_decline(self, uid: int, number: int, rho: bytes) -> dict:
        """The phone's «no», signed on b"decline:" + R: the plan goes, and no new one for PLAN_PAUSE_S (F9)."""
        with self.lock:
            return self._plan_answer(uid, number, rho, decline=True)

    def _plan_answer(self, uid: int, number: int, rho: bytes, decline: bool) -> dict:
        from desk import verifier as V
        try:
            if uid != self.uid:
                raise Refused("only Aurora's user answers")
            if number in self.used:
                raise Refused("answered already")
            e = self.plan_open
            if e is None or e["number"] != number:
                raise Refused("no open plan with that number")
            if self.clock() > json.loads(e["r"])["expires"]:
                raise Refused("expired")
            if self.app_key is None:
                raise Refused("no phone paired")
            if not decline:
                if e["target"] not in self.targets or e["target"] not in PLAN_TARGETS:
                    raise Refused("target off")
                if self.gate is not None and (why := self.gate(e["target"], own=getattr(self, "plan_session_n", None))):
                    raise Refused(why)
            try:
                self.app_key.verify(rho, (b"decline:" + e["r"]) if decline else e["r"], ec.ECDSA(hashes.SHA256()))
            except InvalidSignature:
                raise Refused("the phone's answer is not for this plan") from None
        except Refused as err:
            self._log("refused", what_for="plan answer", number=number, uid=uid, why=str(err))
            return {"status": "refused", "why": str(err)}
        self.used.add(number)
        self.plan_open = None
        if decline:
            self.plan_pause_until = self.clock() + PLAN_PAUSE_S
            self._log("plan declined", number=number, pause_s=PLAN_PAUSE_S)
            return {"status": "declined", "number": number}
        self.tables.pop(e["table_id"], None)                              # one plan per table read
        rec = {"type": "plan_record", "number": number, "pc": self.machine, "owner_uid": self.runner_uid,
               "app": e["app"], "table_id": e["table_id"], "table_sha256": e["table_sha256"], "lines": e["lines"],
               "target": e["target"], "pointer": e.get("pointer", False), "run_s": PLAN_RUN_S, "nonce": secrets.token_hex(16),
               "expires": round(self.clock() + V.RECORD_S, 3)}
        rb = _canon(rec)
        self._log("plan approved", number=number)
        return {"status": "run", "number": number, "record": (rb, self.key.sign(rb, ec.ECDSA(hashes.SHA256())))}
