# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The agent's tools that make something — a proposed change of her own code, an interactive page, a picture — a part
of the Agent (agt_loop) kept apart: no monoliths."""
from __future__ import annotations

import re

import json
import time

from . import agt_change, sys_tests
from .sys_approvals import needs_owner

MAX_DIFF = 200_000       # characters, about 5,000 lines: shown whole in the approval; a longer change is refused (C573)
DRILL = "🎯 Esercitazione — "   # the self-repair benchmark's proposals, told apart from real ones in the Approvals


def drill_sandboxes(cfg) -> set[str]:
    """The sandboxes bench_repair made (its register in <STATUS>/bench, written by the benchmark, not by an agent):
    a proposal from one of them is a drill — its bug was planted there, the live code never had it."""
    f = cfg.path("AURORA_STATUS_DIR") / "bench" / "repair_sandboxes.json"
    try:
        return set(json.loads(f.read_text(encoding="utf-8")))
    except (OSError, ValueError, TypeError):
        return set()


class AgentMakers:
    """Mixed into agt_loop.Agent: uses its cfg, host, approvals, notify and produced."""

    def _propose(self, args: dict, emit, run_id: str) -> str:
        sid = str(args.get("sandbox_id", ""))
        box = self.cfg.path("AURORA_SANDBOX_DIR") / sid
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,63}", sid) or not box.is_dir():   # a name, never «../..» (C420)
            return f"ERROR: no sandbox {sid!r}"
        files = agt_change.changed_files(box, self.cfg.root)
        if not files:
            return "ERROR: the sandbox has no differences from the live code"
        prints = agt_change.fingerprint(box, files)     # C541: taken before the tests and the diff the owner reads
        if (stray := agt_change.strays(box, self.cfg.root)):   # C590: outside the diff, yet loaded by the tests
            return ("REFUSED: the sandbox has files outside sys/core that steer the tests and are not the live "
                    f"code's: {', '.join(stray[:10])}. Make a new sandbox and redo the change there.")
        from . import sys_ethics
        if (protected := [f for f in files if f in sys_ethics.PROTECTED]):
            return ("REFUSED: these files belong to the code of conduct and change only with the owner's own "
                    f"signature: {', '.join(protected)}. Report the need instead.")
        t = sys_tests.run_suite(box, caged=True)        # the agent's code: in the cage (C420)
        emit("change.tests.sandbox", {"ok": t["ok"], "summary": t["summary"]})
        if not t["ok"]:
            return f"REFUSED: the sandbox tests fail ({t['summary']}). Fix them first.\n{t['output'][-3000:]}"
        diff = self.host.call("self", "sandbox_diff", {"sandbox_id": sid}, run_id)["text"]
        if agt_change.changed_files(box, self.cfg.root) != files or agt_change.fingerprint(box, files) != prints:
            return "REFUSED: the sandbox changed while it was being tested: propose it again"
        if len(diff) > MAX_DIFF:
            # C573: it was shown cut at 60,000 characters and the whole of it applied — the owner approved what he
            # had not read. The whole diff, or no proposal
            return (f"REFUSED: the diff is {len(diff):,} characters, more than the {MAX_DIFF:,} the owner can be asked "
                    "to read in one approval. Split the change into smaller ones, each proposed by itself.")
        preview = {"sandbox_id": sid, "files": files, "diff": diff, "tests": t["summary"],
                   "services": agt_change.services_for(files)}
        from . import agt_asked                          # C590: after a network read, never applied by the run alone
        drill = sid in drill_sandboxes(self.cfg)         # a benchmark's planted bug: labelled, never on the phone
        if drill:
            preview["drill"] = True
        if drill or agt_asked.owner_decides(self, "code_change") or needs_owner("code_change", self.cfg):
            title = (DRILL if drill else "") + str(args.get("title", "change"))
            req = self.approvals.request("code_change", "code_change", title,
                                         args.get("purpose", ""), preview, {"sandbox_id": sid, "hashes": prints}, run_id)
            emit("approval.request", {"id": req["id"], "kind": "code_change", "title": req["title"], "files": files})
            if not drill:                               # the benchmark refuses its own at the end: nothing to tell
                self.notify("approval.pending", {"id": req["id"], "kind": "code_change", "title": req["title"]})
            return f"PROPOSED: waiting for the owner's approval (request {req['id']}). Tests: {t['summary']}."
        out = agt_change.apply(sid, emit, self.cfg, expect=prints)
        return f"APPLIED (self-change is set to «by herself»): {json.dumps(out, ensure_ascii=False)[:2000]}"

    def _box_tests(self, args: dict, emit) -> dict:
        """self.run_tests on a sandbox, answered here, in Aurora's process, with the projects' cage started at the first
        level (C966): the self plugin runs in a bwrap cage of its own, and on a kernel that restricts unprivileged user
        namespaces (Ubuntu's AppArmor «unpriv_bwrap») a bwrap started inside it is refused — since 9 Nov (C420) the
        agent saw «FAILED … No permissions to create a new namespace» and never proposed a repair. The same cage
        _propose and agt_change.apply use: no network, no home, no .env, no host sockets, the sandbox read only."""
        sid = str(args.get("sandbox_id", ""))
        box = self.cfg.path("AURORA_SANDBOX_DIR") / sid
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{2,63}", sid) or box.is_symlink() or not box.is_dir():   # never «../..»
            return {"ok": False, "text": f"no sandbox {sid!r}", "seconds": 0}
        t = sys_tests.run_suite(box, str(args.get("select", "") or ""), caged=True)
        emit("change.tests.sandbox", {"ok": t["ok"], "summary": t["summary"]})
        return {"ok": True, "seconds": t["seconds"],                      # the plugin's own wording, unchanged
                "text": f"{'PASSED' if t['ok'] else 'FAILED'} on sandbox {sid} in {t['seconds']} s: {t['summary']}\n"
                        + ("" if t["ok"] else t["output"])}

    def _artifact(self, args: dict, emit, run_id: str) -> str:
        """An interactive page (doc_artifact), kept with this turn and shown live in the conversation."""
        from . import doc_artifact
        try:
            f = doc_artifact.create(self.cfg, run_id, str(args.get("title", "")), str(args.get("html", "")))
        except ValueError as e:
            return f"ERROR: {e}"
        self.produced.append(f)
        emit("agent.file", f)
        return f"MADE: {f['name']}, shown live to the owner in the conversation (it has no network: data must be inline)"

    def _picture(self, args: dict, emit, run_id: str) -> str:
        """A new picture (mdl_image.paint, the dream painter), kept with this turn of the conversation."""
        from . import mdl_image, sys_features, sys_uploads
        try:
            sys_features.need(self.cfg, "dreams", "it")
        except sys_features.Missing as e:
            return f"ERROR: {e}"
        prompt, title = str(args.get("prompt", "")).strip()[:900], str(args.get("title", "immagine")).strip()[:80]
        if len(prompt) < 10:
            return "ERROR: describe the picture in English (subject, style, light)"
        name = f"aurora-{time.strftime('%Y%m%d-%H%M%S')}"
        from . import prj_policy
        # C711: the Models page may give pictures to a cloud provider: never in a run held to the local model (a
        # «models: local» project, a private plugin read) nor in one touching a «riservato» project — painted here
        local = bool(getattr(self, "local_only", False)) or bool(prj_policy.reserved_in(self))
        from . import sys_age_gate, sys_context              # N197 F3b: a minor's picture here, a kid's in their style
        local = local or sys_age_gate.pictures_local(self.cfg, sys_context.user())
        prompt = sys_age_gate.picture_prompt(self.cfg, sys_context.user(), prompt)
        try:
            out = mdl_image.paint(prompt, name, self.cfg, emit, title=title, local_only=local)
        except Exception as e:                           # a failed painting is said, never hidden
            return f"ERROR: the picture was not painted: {type(e).__name__}: {str(e)[:300]}"
        path = self.cfg.path("AURORA_IMAGE_DIR") / out["file"]
        # asked in a user's chat: theirs, sealed with the turn; the painter's plain copy goes (C458). A run's own (a
        # routine's post): Aurora's — the copy stays among her pictures, where the social plugins find it by its name
        # from their cage, with no key (C483)
        mine = bool(getattr(self, "asked", True))
        item = sys_uploads.public(sys_uploads.save(self.cfg, run_id, out["file"], "image/png", path.read_bytes(),
                                                   role="assistant", private=mine))
        if mine:
            path.unlink(missing_ok=True)
        f = {"name": out["file"], "url": item["url"], "mime": "image/png"}
        self.produced.append(f)
        emit("agent.file", f)
        return f"PAINTED: {out['file']} ({out.get('seconds', '?')} s), shown to the owner in the conversation"
