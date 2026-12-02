# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part B (PRED_N179_B 8ee13660): a model reads a manual one section at a time and says how the program is used.

Not an ingest of every page (the owner, 2 Dec: «che non fagociti tutto ma che capisca come si utilizza il
programma»): per section a JSON of tasks, shortcuts, commands and cautions, then kept only where the section says it
literally (kno_manual_anchor). The model is the admin's choice: «cloud» for a public manual (the system's handbooks;
the owner, 2 Dec), «local» for one made in-house — a local choice never reaches a cloud model (U6).
"""
from __future__ import annotations

import json
import re
import time

from . import kno_manual_anchor, sys_config, sys_log

PROMPT = """You read one section of the manual of the program «{program}» and say ONLY how the program is used.
Answer with one JSON object and nothing else:
{{"tasks": [{{"task": "what a person wants to do, in the manual's language, short (e.g. «calcolare la radice quadrata»)",
             "how": ["each step as the manual says it: menu › item, a key combination, a button's name"]}}],
 "shortcuts": [{{"keys": "Ctrl+K", "does": "what it does"}}],
 "commands": [{{"cmd": "a command line exactly as written", "does": "what it does"}}],
 "cautions": [{{"what": "something that loses data or cannot be undone", "why": "..."}}]}}
Rules: copy key combinations, menu paths and commands exactly as the section writes them (write menu paths with
«›»); never add one the section does not contain; a section that does not say how to use the program (history,
credits, installation) gives empty lists.

Section «{title}» ({path}):
{text}"""
MAX_SECTION = 12000                     # characters of a section given at once; a longer one in parts
MAX_TOKENS = 1500


class Refused(ValueError):
    """Said to the admin; nothing asked to a model."""


def model_for(where: str, local, cfg: sys_config.Config | None = None):
    """«local»: the local model (never a cloud one, even on a cloud-only machine: then None, and the admin is told);
    «cloud»: the configured cloud provider, masked like every cloud call."""
    from . import mdl_router
    cfg = cfg or sys_config.get()
    if where == "local":
        m = mdl_router.private_model(local, cfg)
        if m is None:
            raise Refused("no local model on this machine: a manual made in-house is not sent to the cloud")
        return m
    if where != "cloud":
        raise Refused("local or cloud")
    provider = str(cfg["AURORA_CLOUD_PROVIDER"])
    inner = mdl_router.cloud_client(provider, str(cfg["AURORA_CLOUD_MODEL"] or ""), cfg) \
        if provider in mdl_router.PROVIDERS and mdl_router.configured(provider, cfg) else None
    if inner is None:
        from . import mdl_cloud
        inner = mdl_cloud.ClaudeCodeLLM(cfg, "sonnet")
    return mdl_router.MaskedLLM(inner, "manual_extract", cfg)


def _json(text: str) -> dict | None:
    m = re.search(r"\{.*\}", text or "", re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _parts(text: str) -> list[str]:
    if len(text) <= MAX_SECTION:
        return [text]
    out, cur = [], ""
    for para in text.split("\n"):
        if len(cur) + len(para) > MAX_SECTION and cur:
            out.append(cur)
            cur = ""
        cur += para + "\n"
    return out + ([cur] if cur.strip() else [])


def section(model, program: str, sec) -> dict:
    """One section: what the model said, anchored; with what was dropped and why."""
    kept_all = {"tasks": [], "shortcuts": [], "commands": [], "cautions": []}
    dropped_all: list[str] = []
    for part in _parts(sec.text):
        out = model.complete("", PROMPT.format(program=program, title=sec.title, path=" › ".join(sec.path),
                                               text=part), MAX_TOKENS)
        answer = _json(out if isinstance(out, str) else getattr(out, "answer", ""))
        if answer is None:
            dropped_all.append("the answer was not JSON")
            continue
        kept, dropped = kno_manual_anchor.anchor(answer, part)
        for k in kept_all:
            kept_all[k] += kept[k]
        dropped_all += dropped
    return {"section": " › ".join(sec.path), "sid": sec.sid, **kept_all, "dropped": dropped_all}


def manual(model, program: str, sections: list, progress=None, workers: int = 1) -> dict:
    """The card of a program: every section «of use» read (`workers` at once: 1 for the local model, a few for a
    cloud one), the anchored lines kept with their section, in the manual's order."""
    from concurrent.futures import ThreadPoolExecutor
    log = sys_log.get_logger("manuals")
    t0, card = time.monotonic(), {"program": program, "sections": [], "dropped": 0, "asked": 0}
    use = [s for s in sections if s.use and s.text.strip()]
    count = [0]

    def one(s):
        try:
            r = section(model, program, s)
        except Exception as e:                          # noqa: BLE001 — one section failing never loses the others
            log.warning("manual %s, section %s: %s", program, s.title, e)
            r = {"section": " › ".join(s.path), "sid": s.sid, "tasks": [], "shortcuts": [], "commands": [],
                 "cautions": [], "dropped": [f"failed: {type(e).__name__}"]}
        count[0] += 1
        if progress:
            progress(count[0], len(use), s.title)
        return r
    with ThreadPoolExecutor(max_workers=max(1, min(workers, 8))) as pool:
        results = list(pool.map(one, use))
    for r in results:
        card["asked"] += 1
        card["dropped"] += len(r["dropped"])
        if any(r[k] for k in ("tasks", "shortcuts", "commands", "cautions")):
            card["sections"].append(r)
    card["seconds"] = round(time.monotonic() - t0, 1)
    card["tasks"] = sum(len(r["tasks"]) for r in card["sections"])
    log.info("manual %s: %d sections asked, %d tasks kept, %d lines dropped, %.0f s", program, card["asked"],
             card["tasks"], card["dropped"], card["seconds"])
    return card
