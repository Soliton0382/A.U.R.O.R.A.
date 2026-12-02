# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""discover_law's result said in words — what «discovered» means, the simulation's caveat, where the data came
from (moved out of prj_discover.py: the module size rule; pure)."""
from __future__ import annotations


MEANING = ("DISCOVERED means: a formula of the grammar, frozen before it saw them, predicted the held-out rows at "
           "least 10 % better than the constant, the linear and the zero law, as well as its training residuals promised. "
           "It is evidence, not a proof that the law is true.")


SIMULATED = ("Do not call this law discovered: the table is the output of your own simulation; the law shows what that "
             "code computes (the search recovered it), not something found in data from outside.")
SOURCES = {"owner": "brought in by the owner",
           "none": "no record that the owner brought it in (see «not claimable»)",
           "agent": "written by Aurora's agent (see «not claimable»)",
           "unknown": "who wrote it is not known (see «not claimable»)"}


def cv_said(r: dict) -> str:
    """The cross-validated error in the metric the search chose, named (C719: «RMSE 0.04938» was the absolute
    cv_rmse in seconds while the relative error, the one scored, was 0.0203)."""
    if r.get("metric") == "relative":
        return f"cross-validated relative error {r.get('cv_error', r.get('cv_rmse', 0)):.4g}"
    return f"cross-validated RMSE {r.get('cv_error', r.get('cv_rmse', 0)):.4g}"


def text(r: dict) -> str:
    """A result for a model: the status first, then the numbers behind it."""
    head = {"discovered": "DISCOVERED", "not_confirmed": "NOT CONFIRMED", "nothing": "NOTHING FOUND",
            "passed_not_frozen": "PASSED, NOT FROZEN", "passed_not_claimable": "PASSED, NOT CLAIMABLE",
            "passed_on_simulation": "PASSED ON THE AGENT'S OWN SIMULATION",
            "refused": "REFUSED", "error": "ERROR"}[r["status"]]
    out = [f"{head}: {r.get('target')} from {r.get('data')} ({r['seconds']} s)"]
    if r.get("law"):
        out.append(f"law: {r['law']} (complexity {r.get('complexity')}, {cv_said(r)})")
        if r.get("constants"):                              # C719: the fitted constants with their figures
            out.append("fitted constants: " + ", ".join(f"{c:.8g}" for c in r["constants"]))
    if "heldout_rmse" in r:
        out.append(f"held-out {r.get('metric')} RMSE {r['heldout_rmse']:.4g} vs the better baseline ({r.get('baseline')}) "
                   f"{r.get('baseline_law')}: {r['baseline_heldout_rmse']:.4g}; D1 {r.get('D1', '-')}, D2 {r.get('D2', '-')}")
    if r.get("origin"):                                     # C686: where the numbers came from, always said
        own = r["origin"] == "owner" and r.get("provenance")            # C697: the owner's row, said as it is
        out.append("data: " + (own or SOURCES.get(r["origin"]) or r.get("provenance") or r["origin"]))
    if r.get("why"):
        out.append(r["why"])
    if r.get("caveats"):
        out.append("not claimable: " + "; ".join(r["caveats"]))
    if r.get("frozen"):
        out.append(f"frozen entries: {', '.join(r['frozen'])}; report {r.get('report')}; ledger {r.get('integrity')}; "
                   "these held-out rows are now spent")
    out += r.get("errors") or []
    if r["status"] == "discovered":
        out.append(MEANING)
    elif r["status"] == "passed_on_simulation":
        out.append(SIMULATED)
    elif r["status"] not in ("refused", "error"):
        out.append("Do not call this law discovered.")
    return "\n".join(out)
