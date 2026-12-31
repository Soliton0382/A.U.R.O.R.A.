# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔎 The source integrity audit (ROADMAP N206; owner, 1 Jan 2027: «quello che vorrei evitare è che noi facciamo
lavori e magari abbiamo le ali tarpate perché cose non tornano ma vengono comprate con dati inventati… subito in
produzione così i prossimi progetti partono blindati»).

Before a project relies on an external result, and before any publication, every source it cites is checked:
  1. the references are read from the project's own files (kno_sources_refs: .bib, \\cite keys, \\bibitem, DOIs and
     arXiv ids in TeX and markdown, a docs/sources list);
  2. each one is asked of the public indexes by its identifier (and, for the erratum search, by the title Crossref
     itself returned for it — never the project's text) (kno_sources_net: Crossref with the Retraction
     Watch data, DataCite, OpenAlex, arXiv; PubPeer has no documented public API and is not asked);
  3. each one gets a class:
       🔴 red       retracted, withdrawn or removed (Crossref updated-by/update-to, OpenAlex is_retracted, arXiv's
                    withdrawal notice) — never build on it;
       🟠 orange    an expression of concern, a partial retraction, a correction/erratum/addendum (it may touch the
                    cited result: a human reads it), a suspected hijacked venue, a DOI no index knows (wrong or
                    invented?), an arXiv version newer than the one cited, the cited DOI being itself a notice;
       🟡 yellow    cited only: not re-derived nor reproduced in the project (independent replication is NOT searched
                    by this audit: a human's or the referee's work);
       🟢 green     re-derived or reproduced in the project (the ledger says so AND names an evidence file that exists
                    in the project), or marked «standard» (a textbook, an established result) in the ledger;
       ⚪ not checked  it has an identifier but no index answered (offline, a «riservato» project, rate limited) —
                    never taken for clean.
     A source with no DOI nor arXiv id cannot be checked online: 🟡 or 🟢 by the ledger, said so.
  4. the ledger, sources.json in the project: per source its status (cited, rederived, reproduced, standard), the
     claims of the project that depend on it and the evidence files. Seeded by Aurora as «cited»; a human's (or the
     agent's) edits are never overwritten: Aurora only adds sources it did not list yet; an invalid file is left as
     it is and said.
  5. the report: docs/AUDIT_FONTI_<date>.md and .json in the project (kno_sources_report), created exclusively.
A project marked «riservato» (prj_policy) sends NO query: every source with an identifier is NOT CHECKED, said why.
"""
from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

from . import kno_sources_gate as GATE
from . import kno_sources_net as NET
from . import kno_sources_refs as REFS
from . import prj_safeio

NAME = "audit_sources"
LEDGER = "sources.json"
STATUSES = ("cited", "rederived", "reproduced", "standard")
CLASSES = ("red", "orange", "yellow", "green", "not_checked")
ICON = {"red": "🔴", "orange": "🟠", "yellow": "🟡", "green": "🟢", "not_checked": "⚪"}
RED_TYPES = {"retraction", "withdrawal", "removal"}
NOTE_TYPES = {"new_version", "new_edition"}            # every other update type (and an unknown one): orange
NOTICE_TYPES_OA = {"retraction", "erratum"}            # OpenAlex work types of a notice, not of a paper
LEDGER_MAX = 5_000_000
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()

TOOL = {"name": NAME, "description": "Check the integrity of every source the project cites (its .bib, \\cite keys, "
        "DOIs and arXiv ids): retracted or withdrawn (🔴, never build on it), expression of concern or correction "
        "(🟠, a human reads it), cited only (🟡, list it in the paper's limitations), re-derived or reproduced in "
        "the project (🟢). Only identifiers and the cited works' public titles leave the machine; none for a «riservato» project. Writes the report "
        "docs/AUDIT_FONTI_<date>.md and seeds the ledger sources.json (status and dependent claims per source).",
        "inputSchema": {"type": "object", "properties": {
            "paths": {"type": "array", "items": {"type": "string"},
                      "description": "folders or files of the project to read (default: the whole project)"}}}}


# ---- one source's facts --------------------------------------------------------------------------------------
def facts_of(net: NET.Net, ref: dict, ax: dict, ax_failed: dict) -> dict:
    """What the indexes said of one source: {crossref, openalex, arxiv, published, failed: {index: why}}."""
    out: dict = {"failed": {}}
    if ref.get("arxiv"):
        if ref["arxiv"] in ax:
            out["arxiv"] = ax[ref["arxiv"]]
        else:
            out["failed"]["arxiv"] = ax_failed.get(ref["arxiv"], "no answer")
    doi = ref.get("doi") or ""
    pub = (out.get("arxiv") or {}).get("doi") or ""
    for label, d in (("crossref", doi), ("published", pub if pub and pub != doi else "")):
        if d:
            try:
                out[label] = {"doi": d, **NET.crossref(net, d)}
            except NET.Offline as e:
                out["failed"][label] = str(e)
    for label in ("crossref", "published"):              # HEURISTIC: an erratum never linked in the metadata
        cr = out.get(label) or {}
        if cr.get("found") and cr.get("agency") == "crossref":
            try:
                linked = {u["doi"] for u in (cr.get("updated_by") or [])}
                guess = [g for g in NET.erratum_search(net, cr["doi"], cr.get("title", ""), cr.get("issn") or [],
                                                       cr.get("first_author", "")) if g["doi"] not in linked]
                if guess:
                    out.setdefault("erratum_guess", []).extend({**g, "which": label} for g in guess)
            except NET.Offline as e:
                out["failed"]["erratum_search"] = str(e)
    oa_doi = doi or (f"10.48550/arxiv.{ref['arxiv']}" if ref.get("arxiv") else "")
    if oa_doi:
        try:
            out["openalex"] = NET.openalex(net, oa_doi)
        except NET.Offline as e:
            out["failed"]["openalex"] = str(e)
    return out


def _r(level: str, code: str, **args) -> dict:
    return {"level": level, "code": code, "args": {k: str(v)[:300] for k, v in args.items()}}


def _crossref_reasons(cr: dict, cited: str, which: str) -> list[dict]:
    out = []
    for u in cr.get("updated_by") or []:
        t = u["type"]
        lvl = "red" if t in RED_TYPES else "note" if t in NOTE_TYPES else "orange"
        out.append(_r(lvl, "cr_updated_by", type=t, notice=u["doi"], source=u["source"], year=u["year"], which=which))
    for u in cr.get("update_to") or []:
        t = u["type"]
        if u["doi"] == cited:                           # a notice deposited on the work itself
            lvl = "red" if t in RED_TYPES else "note" if t in NOTE_TYPES else "orange"
            out.append(_r(lvl, "cr_self_notice", type=t, source=u["source"], year=u["year"], which=which))
        elif t not in NOTE_TYPES:
            out.append(_r("orange", "cr_notice_of", type=t, target=u["doi"], which=which))
    if re.match(r"\s*(retracted|withdrawn)\b", cr.get("title") or "", re.I):
        out.append(_r("red", "cr_title", title=cr["title"][:120], which=which))
    rel = cr.get("relation") or {}
    if rel.get("is-replaced-by"):
        out.append(_r("note", "cr_replaced", which=which))
    if rel.get("has-comment"):
        out.append(_r("note", "cr_comments", n=rel["has-comment"], which=which))
    if cr.get("agency") == "datacite":
        out.append(_r("note", "datacite", state=cr.get("datacite_state", ""), which=which))
    return out


def classify(ref: dict, facts: dict, entry: dict | None, root: Path, reserved: str = "") -> dict:
    """The class of one source, with its reasons (each {level, code, args}) and whether it was checked."""
    reasons: list[dict] = []
    has_id = bool(ref.get("doi") or ref.get("arxiv"))
    answered = [k for k in ("crossref", "openalex", "arxiv", "published") if k in facts]
    if has_id and reserved:
        reasons.append(_r("info", "reserved", why=reserved))
    for k, why in (facts.get("failed") or {}).items():
        reasons.append(_r("info", "failed", index=k, why=why))
    cr = facts.get("crossref")
    if cr:
        reasons += _crossref_reasons(cr, ref.get("doi", ""), "doi")
    if facts.get("published"):
        reasons += _crossref_reasons(facts["published"], facts["published"]["doi"], "published")
    for g in facts.get("erratum_guess") or []:
        reasons.append(_r("orange", "cr_erratum_guess", doi=g["doi"], title=g["title"][:160], which=g.get("which", "")))
    oa = facts.get("openalex") or {}
    if oa.get("is_retracted"):
        reasons.append(_r("red", "oa_retracted"))
    if oa.get("venue_hijacked"):
        reasons.append(_r("orange", "oa_hijacked", venue=oa.get("venue", "")))
    if oa.get("type") in NOTICE_TYPES_OA:
        reasons.append(_r("orange", "oa_notice", type=oa["type"]))
    if ref.get("doi") and cr is not None and not cr.get("found") and "openalex" in facts and not oa.get("found"):
        reasons.append(_r("orange", "doi_unknown", doi=ref["doi"]))
    ax = facts.get("arxiv")
    if ax is not None:
        if not ax.get("found"):
            reasons.append(_r("orange", "ax_unknown", id=ref["arxiv"]))
        else:
            w = NET.withdrawn(ax)
            if w == "yes":
                reasons.append(_r("red", "ax_withdrawn", comment=ax.get("comment") or ax.get("summary_head", "")[:120]))
            elif w == "maybe":
                reasons.append(_r("orange", "ax_withdraw_maybe", comment=ax.get("comment", "")[:160]))
            cited, latest = ref.get("arxiv_version"), ax.get("latest")
            if cited and latest and latest > cited:
                reasons.append(_r("orange", "ax_replaced", cited=cited, latest=latest))
            elif not cited and latest:                   # earlier versions stay readable: which one was read?
                reasons.append(_r("info", "ax_no_version", latest=latest))
            if ax.get("journal_ref") and not facts.get("published"):
                reasons.append(_r("note", "ax_journal", ref=ax["journal_ref"]))
    # the ledger: what the project did with the source
    st, ev_ok, ev = _ledger_status(entry, root)
    if entry and st != (entry.get("status") or "cited"):
        reasons.append(_r("info", "ledger_bad_status", status=entry.get("status")))
    levels = {x["level"] for x in reasons}
    if "red" in levels:
        cls = "red"
    elif "orange" in levels:
        cls = "orange"
    elif has_id and not answered:
        cls = "not_checked"
    elif st == "standard" or (st in ("rederived", "reproduced") and ev_ok):
        cls = "green"
        reasons.append(_r("info", "ledger_green", status=st, evidence=", ".join(ev_ok)))
    else:
        cls = "yellow"
        if st in ("rederived", "reproduced"):
            reasons.append(_r("info", "ledger_no_evidence", status=st, evidence=", ".join(ev) or "-"))
    if not has_id:
        reasons.append(_r("info", "no_id"))
    return {"class": cls, "reasons": reasons, "checked": bool(answered), "ledger_status": st,
            "claims": [str(c)[:300] for c in ((entry or {}).get("claims") or []) if isinstance(c, (str, int, float))][:20]
            if isinstance((entry or {}).get("claims"), list) else []}


def _ledger_status(entry: dict | None, root: Path) -> tuple[str, list[str], list[str]]:
    """(status, evidence files that exist, evidence named); a status not known is «cited»."""
    if not isinstance(entry, dict):
        return "cited", [], []
    st = entry.get("status") if entry.get("status") in STATUSES else "cited"
    ev = entry.get("evidence") or []
    ev = [ev] if isinstance(ev, str) else [str(x) for x in ev if isinstance(x, str)] if isinstance(ev, list) else []
    ok = []
    for p in ev[:20]:
        try:
            if prj_safeio.is_file(root, prj_safeio.norm(p, root)):
                ok.append(p)
        except ValueError:
            continue
    return st, ok, ev


# ---- the ledger ----------------------------------------------------------------------------------------------
def ledger_merge(root: Path, refs: list[dict], write: bool, today: str) -> tuple[dict, dict]:
    """(the ledger's sources, info): the sources not listed yet added as «cited»; nothing else changed. An invalid
    file is left untouched and said (info["error"])."""
    info = {"file": LEDGER, "added": 0, "kept": 0, "absent": [], "error": "", "written": False}
    data = {"version": 1, "about": ("Aurora's source ledger (N206). Per source: status = cited | rederived | "
                                    "reproduced | standard; claims = the project's results that depend on it; "
                                    "evidence = files of the project that re-derive or reproduce it (needed for "
                                    "🟢). Aurora only adds sources it did not list yet: edit freely."),
            "sources": {}}
    if prj_safeio.is_file(root, LEDGER):
        raw = prj_safeio.read_small(root, LEDGER, LEDGER_MAX)
        try:
            data = json.loads(raw)
            if not isinstance(data, dict) or not isinstance(data.get("sources", {}), dict):
                raise ValueError("not an object with «sources»")
        except ValueError as e:
            info["error"] = f"{LEDGER} is not valid ({str(e)[:120]}): left as it is, every source read as «cited»"
            return {}, info
        data.setdefault("sources", {})
    src = data["sources"]
    keys = {r["key"] for r in refs}
    for r in refs:
        if r["key"] in src:
            info["kept"] += 1
            continue
        src[r["key"]] = {"status": "cited", "claims": [], "evidence": [], "note": "", "doi": r.get("doi", ""),
                         "arxiv": r.get("arxiv", ""), "title": (r.get("title") or "")[:200], "added": today}
        info["added"] += 1
    info["absent"] = sorted(k for k in src if k not in keys)[:50]
    if write and info["added"]:
        prj_safeio.write_text(root, LEDGER, json.dumps(data, ensure_ascii=False, indent=1) + "\n")
        info["written"] = True
    return src, info


# ---- the audit -----------------------------------------------------------------------------------------------
def _lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def audit_dir(root: Path, *, project: str = "", paths: list[str] | None = None, net: NET.Net | None = None,
              reserved: str = "", write: bool = True, today: str | None = None, roles=None) -> dict:
    """The audit of the project's folder `root` (see the module's docstring). `reserved`: why no query may leave.
    `roles`: refs → kno_sources_roles.classify's result (the brick/context reading by the local model), or None."""
    from . import kno_sources_report as REP
    t0 = time.time()
    today = today or time.strftime("%Y-%m-%d")
    root = Path(root)
    paths = [prj_safeio.norm(p, root) for p in (paths or []) if str(p).strip()] or None
    net = net or NET.Net(None)
    if reserved:
        net.offline = True
    with _lock(str(root.resolve())):
        ex = REFS.extract(root, paths)
        refs = ex["refs"]
        ledger, linfo = ledger_merge(root, refs, write, today)
        ax_ids = [] if reserved else [r["arxiv"] for r in refs if r.get("arxiv")]   # reserved: not even the cache
        try:
            ax, ax_failed = NET.arxiv_many(net, ax_ids) if ax_ids else ({}, {})
            rows = []
            for r in refs:
                f = (facts_of(net, r, ax, ax_failed) if (r.get("doi") or r.get("arxiv")) and not reserved
                     else {"failed": {}})
                c = classify(r, f, ledger.get(r["key"]), root, reserved)
                rows.append({**{k: r.get(k) for k in ("key", "title", "doi", "arxiv", "arxiv_version", "type", "year",
                                                      "venue", "bib", "cited", "places")},
                             **c, "icon": ICON[c["class"]], "facts": _brief(f)})
        finally:
            net.close()
        rinfo = None
        if roles is not None:
            try:
                rinfo = roles(refs)
            except Exception as e:  # noqa: BLE001 — the reading is an aid: the audit stands without it, said
                rinfo = {"roles": {}, "errors": [f"{type(e).__name__}: {str(e)[:160]}"]}
            for x in rows:
                x["role"] = rinfo.get("roles", {}).get(x["key"], "")
            rinfo = {k: v for k, v in rinfo.items() if k != "roles"}
        order = {c: i for i, c in enumerate(CLASSES)}
        rows.sort(key=lambda x: (order[x["class"]], x["key"].lower()))
        counts = {c: sum(1 for x in rows if x["class"] == c) for c in CLASSES}
        r = {"status": "done" if rows else "no_sources", "project": project, "date": today, "scope": paths or ["."],
             "counts": counts, "total": len(rows), "sources": rows, "reserved": bool(reserved),
             "reserved_why": reserved, "unresolved_cites": ex["unresolved_cites"], "truncated": ex["truncated"],
             "files_read": ex["files"], "bib_files": ex["bib_files"], "ledger": linfo,
             "fingerprint": GATE.fingerprint(refs),
             "network": {"calls": net.calls, "cached": net.cached, "failed": dict(net.failed)}, "roles": rinfo,
             "seconds": round(time.time() - t0, 1)}
        if write:
            r.update(REP.write(root, r))
    return r


def _brief(f: dict) -> dict:
    """The facts kept in the JSON report (what the classes were read from)."""
    out = {"failed": f.get("failed") or {}}
    for k in ("crossref", "published"):
        if f.get(k):
            out[k] = {x: f[k].get(x) for x in ("doi", "found", "agency", "type", "updated_by", "update_to", "relation",
                                               "datacite_state")}
    if f.get("openalex"):
        out["openalex"] = f["openalex"]
    if f.get("erratum_guess"):
        out["erratum_guess"] = f["erratum_guess"]
    if f.get("arxiv"):
        out["arxiv"] = {x: f["arxiv"].get(x) for x in ("found", "latest", "comment", "doi", "journal_ref")}
    return out


def cache_dir(cfg) -> Path:
    from . import sys_users_layout as L
    return L.place(cfg, "state", cfg.user) / "sources_audit" / "cache"


def audit(cfg, project: str, paths: list[str] | None = None, write: bool = True, get=None,
          withhold: str = "", pipeline=None) -> dict:
    """A project's audit: its folder, its policy («riservato»: no query), the user's cache. `get`: the tests'.
    `pipeline`: its local model reads each source's role (brick or context), the cloud only for a source too long
    for the local window and only when the project allows it (kno_sources_roles); None: no reading."""
    from . import kno_sources_roles as ROLES, prj_policy, prj_run
    root = prj_run.project_dir(cfg, project)
    reserved = withhold or ("the project is marked «riservato»: no query leaves the machine (prj_policy)"
                            if prj_policy.load(cfg, project).get("riservato") else "")
    net = NET.Net(cache_dir(cfg), get=get)
    roles = None
    if pipeline is not None:
        m = ROLES.models_for(cfg, project, pipeline)
        if withhold:                                     # a run touching a «riservato» project: never the cloud
            m.update(cloud=None, allow_cloud=False, why_no_cloud=withhold)

        def roles(refs):
            return ROLES.classify(refs, m["local"], m["cloud"], m["window"], m["allow_cloud"], m["why_no_cloud"])
    return audit_dir(root, project=project, paths=paths, net=net, reserved=reserved, write=write, roles=roles)


def last(cfg, project: str) -> dict | None:
    from . import kno_sources_report as REP, prj_run
    return REP.last(prj_run.project_dir(cfg, project))


# ---- the agent's tool ----------------------------------------------------------------------------------------
def offered(cfg, goal: str) -> list[dict]:
    """Offered to a run whose goal is a project's research phase (it freezes predictions or checks novelty) or names
    the tool (the method's rule does, N203)."""
    if not any(w in (goal or "") for w in (NAME, "freeze_predictions", "novelty_check")):
        return []
    s = json.loads(json.dumps(TOOL["inputSchema"]))
    s["properties"] = {"project": {"type": "string", "description": "the project's name"}, **s["properties"]}
    s["required"] = ["project"]
    return [{"name": NAME, "description": TOOL["description"], "input_schema": s}]


def args(a: dict) -> dict:
    p = a.get("paths")
    p = [p] if isinstance(p, str) else p if isinstance(p, list) else []
    return {"paths": [str(x) for x in p if str(x).strip()][:20] or None}


def agent_call(agent, a: dict) -> str:
    """The project required; the run's policy (builtin_guard: bound to its project, «local» made local); a run that
    touches a «riservato» project sends no query, whatever project is named (as novelty_check, C690)."""
    from . import kno_sources_report as REP, prj_policy
    project = str(a.get("project") or a.get("name") or "")
    if not project:
        return "REFUSED: name the project («project»): its policy decides whether a query may leave the machine"
    if (refused := prj_policy.builtin_guard(agent, NAME, {"project": project}, lambda *_: None)):
        return refused
    reserved = prj_policy.reserved_in(agent, project)
    why = (f"this run touches the project {reserved}, marked «riservato»: no query leaves the machine (prj_policy, "
           "C690)") if reserved else ""
    try:
        r = audit(agent.cfg, project, withhold=why, pipeline=getattr(agent, "p", None), **args(a))
    except (ValueError, OSError) as e:
        return f"ERROR: {e}"
    if isinstance(getattr(agent, "projects", None), set):
        agent.projects.add(project)
    return REP.text(r)


def text_of(r: dict) -> str:
    """The result for a model (kno_sources_report.text)."""
    from . import kno_sources_report as REP
    return REP.text(r)
