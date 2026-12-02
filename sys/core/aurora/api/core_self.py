# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's own state for her answers about herself (moved out of api/core.py: the module size rule; shared code,
no routes)."""
from __future__ import annotations

import time


def self_facts() -> dict:
    """Aurora's state as measured by the API now: services, uptime, GPU memory."""
    from . import core                                # read at the call: core's names as they are now
    STARTED, _runs, cfg, health_all = core.STARTED, core._runs, core.cfg, core.health_all
    import subprocess
    import httpx
    facts = {"api_uptime_minutes": round((time.time() - STARTED) / 60), "runs_served": len(_runs)}
    from aurora import kno_mood                        # 💗 how she feels, measured at the REM's last look (roadmap 52)
    facts["my_emotions_measured"] = kno_mood.compact(kno_mood.with_anger(cfg, kno_mood.last(cfg)))
    try:
        from aurora import sys_health
        h = health_all()
        facts["health"] = {"level": h["level"], "problems": h["problems"] or "none"}
    except Exception as e:                            # never break an answer for a health check
        facts["health"] = f"not measured ({type(e).__name__})"
    for name, url in (("models_service", f"http://{cfg['AURORA_MODELS_HOST']}:{cfg['AURORA_MODELS_PORT']}/health"),
                      ("reasoner_service", f"http://{cfg['AURORA_LLM_HOST']}:{cfg['AURORA_LLM_PORT']}/health")):
        if name == "reasoner_service" and str(cfg["AURORA_LLM_BACKEND"]) == "cloud":
            facts[name] = f"none: cloud reasoner {cfg['AURORA_CLOUD_PROVIDER']} {cfg['AURORA_CLOUD_MODEL'] or ''}".strip()
            continue
        try:
            facts[name] = httpx.get(url, timeout=2).json().get("status", "?")
        except httpx.HTTPError:
            facts[name] = "down"
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=index,memory.used,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout
        facts["gpu_memory_mib"] = {f"gpu{i.strip()}": f"{u.strip()}/{t.strip()}" for i, u, t in
                                   (l.split(",") for l in out.strip().splitlines())}
    except (OSError, subprocess.SubprocessError, ValueError):
        facts["gpu_memory_mib"] = "not measured"
    return facts
