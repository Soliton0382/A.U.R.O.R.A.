# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔎 The source audit before a research project is published (ROADMAP N206; owner, 1 Jan 2027: «per un paper
scientifico, un teorema, la verifica empirica di attendibilità credo debba essere sempre fatta»).

gate(cfg, project) → whether the project may be packaged for publishing (prj_package.prepare with the bundle, the
page's «📦 Pubblica»): for a project of the «research» profile (prj_method) the package needs a source audit report
(docs/AUDIT_FONTI_*.json, kno_sources_audit) made on the references the project cites NOW: the report keeps the
fingerprint of the references it read (fingerprint: every key with its DOI, arXiv id and version), and the gate reads
them again with the same scope — a new, removed or changed reference makes it stale, an edit of the prose does not.
A report without a fingerprint (an older or hand-made one) is compared by date with the .bib and .tex files
and a docs/sources list. No bibliography at all (no .bib, .tex, docs/sources): nothing to audit, allowed. The report's 🔴, 🟠 and ⚪ sources are WARNINGS given with
the package, never a refusal (citing a retracted paper as such is legitimate; reading it is a human's call). Other
profiles: never refused, the state only reported. The page's «Salva» (a commit without the bundle) is never gated."""
from __future__ import annotations

import os
import re
from pathlib import Path, PurePosixPath

from . import kno_sources_refs as REFS
from . import prj_safeio

SOURCES_LIST = re.compile(r"^sources?(?:[._-].*)?\.(?:md|txt|rst)$", re.I)


def bib_files(root: Path) -> list[tuple[str, float]]:
    """(path, mtime) of the files the bibliography lives in, links never followed."""
    out = []
    for rel, is_dir, _ in prj_safeio.walk(root, ".", skip=REFS.SKIP_DIRS, limit=REFS.WALK_MAX):
        p = PurePosixPath(rel)
        if is_dir or REFS.SKIP_NAME.match(p.name):
            continue
        if p.suffix.lower() in (".bib", ".tex") or (p.parts[:1] == ("docs",) and SOURCES_LIST.match(p.name)):
            try:
                out.append((rel, os.lstat(Path(root) / rel).st_mtime))
            except OSError:
                continue
    return out


def fingerprint(refs: list[dict]) -> str:
    import hashlib
    import json
    rows = sorted([r["key"], r.get("doi") or "", r.get("arxiv") or "", r.get("arxiv_version") or 0] for r in refs)
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def gate(cfg, project: str) -> dict:
    """{required, ok, why, warn, last: {date, counts, report} | None, changed: the newest bibliography file}."""
    from . import kno_sources_report as REP, prj_method, prj_run
    root = prj_run.project_dir(cfg, project)
    required = prj_method.load(cfg, project)["profile"] == "research"
    files = bib_files(root)
    rep = REP.last(root)
    out = {"required": required, "ok": True, "why": "", "warn": "", "changed": "",
           "last": {k: rep.get(k) for k in ("date", "counts", "report", "json", "scope")} if rep else None}
    if not files:
        out["why"] = "no bibliography (.bib, .tex, docs/sources): nothing to audit"
        return out
    newest, t_bib = max(files, key=lambda x: x[1])
    out["changed"] = newest
    t_rep = 0.0
    if rep and rep.get("json"):
        try:
            t_rep = os.lstat(Path(root) / rep["json"]).st_mtime
        except OSError:
            t_rep = 0.0
    if not rep:
        out.update(ok=False, why="no source audit yet (🔎 Verifica fonti, or the agent's audit_sources)")
    elif rep.get("fingerprint"):
        now = fingerprint(REFS.extract(root, [p for p in rep.get("scope") or [] if p != "."] or None)["refs"])
        if now != rep["fingerprint"]:
            out.update(ok=False, why="the references changed after the last source audit (a source added, removed "
                                     "or with another identifier): run it again")
    elif t_rep < t_bib:
        out.update(ok=False, why=f"the bibliography changed after the last source audit ({newest}): run it again")
    if rep:
        c = rep.get("counts") or {}
        bits = [f"{REP.ICON[k]} {c[k]}" for k in ("red", "orange", "not_checked") if c.get(k)]
        if bits:
            out["warn"] = "the last source audit has " + ", ".join(bits) + f" (see {rep.get('report') or 'docs/'})"
    if not required:
        out["ok"] = True                                 # other profiles: reported, never refused
    return out


def refusal(g: dict) -> str:
    """The words of a refused package ("" when it may go on)."""
    if g.get("ok"):
        return ""
    return (f"research project: the publication package needs a source audit newer than its bibliography — {g['why']}. "
            "Press «🔎 Verifica fonti» on the project's page, then the package again.")
