# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🧪 A project's profile and verification method, chosen when it is made (ROADMAP N203; owner, 1 Jan: «quando si
crea un progetto, selezioniamo il tipo di profilo del progetto e la metodologia di verifica… un set già pronto»).

    policy.json (beside prj_policy's keys): {"profile": "research" | "software" | "engineering" | "writing" | "free",
                                              "method": {"rules": [rule id, …], "extra": "the owner's own words"},
                                              "atlas": true | false}

A profile gives a preset (PRESETS): the rules Aurora applies by herself to every agent run bound to the project. The
owner may tick rules off or on and add words of their own. What each rule does:
  in the instructions  every rule's text goes into the system prompt of an agent run bound to the project
                       (agt_loop._prompt, for_agent) and of the conductor's CLI run (prj_act._work, rule).
  in code              «frozen»: a command in the project waits until predictions were frozen in the same run
                       (prj_prereg.strict_refusal, as AURORA_PREREG_MODE=strict, for this project only; never when the
                       mode is off: then the freezing tools are not offered). «reviewer»: a plan step whose command
                       passed is «done» only with a reviewer's ACCEPT or MINOR REVISION (prj_plan.record, step_review);
                       a MAJOR or a REJECT is a failed try; no verdict (referee off, local project, failed) → the step
                       waits for the owner.
                       «source_audit» (N206): the rule is in the instructions; what is enforced is the profile's — a
                       «research» project's publication package (prj_package.prepare with the bundle) is refused
                       without a source audit of its current references (kno_sources_gate), rule ticked or not.
A rule added to a preset later (ADDED) reaches the projects already made with that profile at load, unless their
method was saved knowing it (policy.json «method_known»): a rule the owner ticked off stays off.
The default («free», no rule) is the way before N203: nothing added, nothing enforced."""
from __future__ import annotations

import json
import re

from . import sys_config

PROFILES = ("research", "software", "engineering", "writing", "free")
DEFAULT_PROFILE = "free"
EXTRA_CHARS = 2000

# each rule as the agent reads it (English: the system prompt's language); the page shows its own words (i18n)
RULES = {
    "frozen": ("Before any computation whose result will be reported, write the numbered predictions and the code "
               "that tests them and freeze them with freeze_predictions (SHA-256); close them with close_predictions "
               "after the run. A prediction written after the result is not a prediction."),
    "thresholds": ("A threshold, a tolerance or a pass criterion is fixed before the results and never moved after "
                   "them. If one was wrong, say so as a retraction; do not change it silently."),
    "literature": ("Before the work, check the literature and what is already known (novelty_check when it is "
                   "available; otherwise say the check was NOT DONE), and reuse what this project and its related "
                   "projects already computed (their docs, reviews and the atlas index) instead of computing it again."),
    "reviewer": ("Every result of yours goes to a strict, independent reviewer before it counts (the project's severe "
                 "referee, reviews/REV_NNN.md), and so does anything before publication. A step is not «done» without "
                 "a reviewer verdict: never call it done yourself."),
    "retractions": ("An error found, in your work or in earlier work, is declared aloud and numbered (R1, R2, …) with "
                    "what it changes; never corrected silently."),
    "not_measured": "End every report with a «Not measured» list: what you did not compute, run or check.",
    "measured_only": ("Write a number only if it was measured or computed in this project (say by which file or "
                      "command); otherwise write «not measured»."),
    "tests_first": ("A step is done only when its tests pass; write or update the tests before the code, and run "
                    "them before saying it works."),
    "diff_review": ("Before a change counts, a reviewer reads its diff (the project's referee, or the owner): say what "
                    "changed and why, file by file."),
    "dimensions": ("Every dimension, tolerance and material comes from a measurement, a datasheet or the drawing, "
                   "said with its source; check the model (fits, clearances, printability) before anything is "
                   "printed or built."),
    "sources": ("Every fact, quote and figure has its source next to it; nothing invented, no quote made up."),
    # N206: «sources» above is the writing profile's rule (a source next to every fact); this one audits them
    "source_audit": ("As soon as the project has its first references (a .bib, a \\cite, a DOI or an arXiv id), and "
                     "again before relying on an external result and before any publication, run audit_sources; "
                     "never build on a 🔴 source; a 🟠 source needs a human read; list 🟡 dependencies in the "
                     "paper's limitations. The publication package of a research project is refused without an "
                     "audit of its current references."),
}
# N206: rules added to a preset after projects were made with it. A stored method of that profile gets the rule at
# load unless it was saved knowing the rule (policy.json «method_known»: the rules that existed when the method was
# last saved) — so a rule the owner ticked off stays off, and an older project gets the new one.
ADDED = {"source_audit": ("research",)}
PRESETS = {
    "research": ["frozen", "thresholds", "literature", "source_audit", "reviewer", "retractions", "not_measured",
                 "measured_only"],
    "software": ["tests_first", "diff_review", "retractions", "not_measured"],
    "engineering": ["dimensions", "measured_only", "reviewer", "retractions", "not_measured"],
    "writing": ["sources", "reviewer"],
    "free": [],
}
ATLAS_DEFAULT = {"research": True}          # the atlas suggested by default for research projects only
OK_VERDICT = re.compile(r"VERDICT:\s*(ACCEPT|MINOR REVISION)\b", re.I)
_YES, _NO = ("1", "true", "yes", "on", "si", "sì"), ("0", "false", "no", "off", "")


def catalog() -> dict:
    """What the page needs to build its form: the profiles, every rule, each profile's preset and atlas default."""
    return {"profiles": list(PROFILES), "rules": dict(RULES), "presets": {k: list(v) for k, v in PRESETS.items()},
            "atlas_default": {p: ATLAS_DEFAULT.get(p, False) for p in PROFILES}, "default": DEFAULT_PROFILE}


def _flag(v, default: bool) -> bool:
    if v is None:
        return default
    if isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    if s in _YES:
        return True
    if s in _NO:
        return False
    raise ValueError(f"atlas: yes or no expected, not {str(v)[:40]!r}")


def _method(raw, profile: str) -> dict:
    if raw is None:
        return {"rules": list(PRESETS[profile]), "extra": ""}
    if isinstance(raw, list):                           # a bare list of rules
        raw = {"rules": raw}
    if not isinstance(raw, dict):
        raise ValueError("method: an object {rules, extra} expected")
    rules = raw.get("rules", PRESETS[profile])
    if not isinstance(rules, list) or not all(isinstance(r, str) for r in rules):
        raise ValueError("method.rules: a list of rule names expected")
    unknown = [r for r in rules if r not in RULES]
    if unknown:
        raise ValueError(f"method.rules: unknown rule(s) {', '.join(sorted(set(unknown)))[:200]}")
    extra = raw.get("extra", "")
    if not isinstance(extra, str):
        raise ValueError("method.extra: text expected")
    if len(extra) > EXTRA_CHARS:
        raise ValueError(f"method.extra: at most {EXTRA_CHARS} characters")
    return {"rules": list(dict.fromkeys(rules)), "extra": extra.strip()}          # its order, once each


def parse(body: dict, current: dict | None = None) -> dict:
    """A creation form's (or a page's) fields → {profile, method, atlas}; ValueError for a wrong one. Absent: the
    profile «free» (or the current one); the method, the profile's preset when the profile is given or changed, else
    the current; the atlas, the profile's default (or the current)."""
    body = body if isinstance(body, dict) else {}
    cur = current or {}
    profile = body.get("profile")
    if profile in (None, ""):
        profile = cur.get("profile", DEFAULT_PROFILE)
        changed = False
    else:
        profile = str(profile).strip().lower()
        if profile not in PROFILES:
            raise ValueError(f"profile: one of {', '.join(PROFILES)}")
        changed = profile != cur.get("profile")
    raw = body.get("method")
    if raw is None and cur and not changed:
        method = dict(cur.get("method") or {"rules": [], "extra": ""})
    else:
        method = _method(raw, profile)
    default_atlas = cur["atlas"] if cur and not changed else ATLAS_DEFAULT.get(profile, False)
    return {"profile": profile, "method": method, "atlas": _flag(body.get("atlas"), default_atlas)}


def _file(cfg: sys_config.Config, project: str):
    from . import prj_policy
    return prj_policy._file(cfg, project)


def _raw(cfg: sys_config.Config, project: str) -> dict:
    try:
        d = json.loads(_file(cfg, project).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def load(cfg: sys_config.Config, project: str) -> dict:
    """The project's profile, method and atlas flag; the default (free, no rule, no atlas) when none was chosen."""
    from . import prj_policy
    if not prj_policy.NAME.fullmatch(project or ""):
        return {"profile": DEFAULT_PROFILE, "method": {"rules": [], "extra": ""}, "atlas": False}
    d = _raw(cfg, project)
    profile = d.get("profile") if d.get("profile") in PROFILES else DEFAULT_PROFILE
    m = d.get("method") if isinstance(d.get("method"), dict) else {}
    rules = list(dict.fromkeys(x for x in m.get("rules") or [] if isinstance(x, str) and x in RULES))
    known = d.get("method_known") if isinstance(d.get("method_known"), list) else []
    if "profile" in d:                                   # N206: a rule added to its preset since, not refused by the owner
        rules += [r for r, profiles in ADDED.items() if profile in profiles and r not in rules and r not in known]
    extra = m.get("extra") if isinstance(m.get("extra"), str) else ""
    return {"profile": profile, "method": {"rules": rules, "extra": extra[:EXTRA_CHARS]}, "atlas": d.get("atlas") is True}


def save(cfg: sys_config.Config, project: str, spec: dict) -> dict:
    """Kept in the project's policy.json beside models, publish and riservato (never touching them)."""
    from . import prj_policy
    if not prj_policy.NAME.fullmatch(project or ""):
        raise ValueError("a project's name")
    d = _raw(cfg, project)
    spec = parse(spec, load(cfg, project) if "profile" in d else None)     # a page's change: only what it names
    d.update({"profile": spec["profile"], "method": spec["method"], "atlas": bool(spec["atlas"]),
              "method_known": sorted(RULES)})             # N206: what the owner saw when choosing (ADDED)
    f = _file(cfg, project)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d), encoding="utf-8")
    return load(cfg, project)


def has(cfg: sys_config.Config, project: str, rule: str) -> bool:
    return rule in load(cfg, project)["method"]["rules"]


def text(cfg: sys_config.Config, project: str) -> str:
    """The method as the agent reads it; "" for a project with no rule and no words of the owner."""
    m = load(cfg, project)
    rules, extra = m["method"]["rules"], m["method"]["extra"]
    if not rules and not extra:
        return ""
    lines = [f"# The verification method of the project {project} (profile: {m['profile']})",
             "The owner chose this method when the project was made. Apply it to everything you do in this project, "
             "by yourself, without being asked; the owner stays as a second check above it."]
    lines += [f"{i}. {RULES[r]}" for i, r in enumerate(rules, 1)]
    if "source_audit" in rules and not _audited(cfg, project):      # N206: suggested from the first references
        lines.append("This project has no source audit yet: run audit_sources as soon as it cites its first "
                     "references.")
    if extra:
        lines.append("The owner's own words on the method (follow them as part of it):\n" + extra)
    return "\n".join(lines)


def _audited(cfg: sys_config.Config, project: str) -> bool:
    """Whether the project has a source audit report (docs/AUDIT_FONTI_*.json): a name looked up, nothing walked."""
    from . import prj_run
    try:
        d = prj_run.project_dir(cfg, project) / "docs"
        return d.is_dir() and any(p.name.startswith("AUDIT_FONTI_") and p.suffix == ".json" for p in d.iterdir())
    except (OSError, ValueError):
        return False


def rule(cfg: sys_config.Config, project: str) -> str:
    """For the conductor's prompt (prj_act._work): the method, or ""."""
    try:
        return text(cfg, project)
    except (OSError, ValueError):
        return ""


def for_agent(agent) -> str:
    """The method of every project the run is bound to (prj_policy.bound), for its system prompt; "" for a run of
    no project, or of projects with no method."""
    from . import prj_policy
    cfg = getattr(agent, "cfg", None)
    if cfg is None:
        return ""
    parts = [rule(cfg, n) for n in sorted(prj_policy.bound(agent)) if prj_policy.NAME.fullmatch(n or "")]
    parts = [p for p in parts if p]
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


def verdict_ok(verdict: str) -> bool:
    return bool(OK_VERDICT.search(str(verdict or "")))


def step_review(cfg: sys_config.Config, project: str, goal: str, since: float | None, pipeline,
                lang: str = "it") -> dict | None:
    """A plan step's command passed in a project whose method wants a reviewer: the severe referee on what the step
    did (prj_referee.phase) → {status, verdict, summary, file}; None when the method wants none."""
    if not has(cfg, project, "reviewer"):
        return None
    from . import prj_referee
    try:
        out = prj_referee.phase(cfg, project, goal, since, pipeline, lang)
    except Exception as e:                               # noqa: BLE001 — the step waits, said
        out = {"status": "failed", "summary": f"{type(e).__name__}: {str(e)[:200]}"}
    if out is None:
        out = {"status": "skipped", "summary": "the severe referee is off (AURORA_REFEREE_ENABLED)"}
    return {"status": out.get("status", ""), "verdict": out.get("verdict", ""), "summary": out.get("summary", ""),
            "file": out.get("file", "")}
