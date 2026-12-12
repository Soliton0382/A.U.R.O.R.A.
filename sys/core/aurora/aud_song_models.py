# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Which ACE-Step models sing (owner, 2026-12-12: the XL turbo DiT, 4B, and the 4B planner, downloaded by him into
AURORA_SONG_MODELS): the choice made explicit, each overridable by a setting, and recorded with the song.

The DiT: AURORA_SONG_DIT «auto» takes acestep-v15-xl-turbo when its folder is there, else acestep-v15-turbo (ACE-Step's
own default). The planner (5 Hz LM): AURORA_SONG_LM «auto» takes the 4B when it is there AND the GPU has at least
LM_4B_MIN_GB, else the 1.7B, else the 0.6B. Why the VRAM test: ACE-Step's API server (acestep/api/startup_llm_init.py
with gpu_config.py, tier6a = 16-20 GB) refuses the 4B under 20 GB and falls back to a bare «acestep-5Hz-lm-1.7B»
looked for in its own checkpoints/ folder, not in AURORA_SONG_MODELS — the planner would then fail to load
(llm_inference.initialize: «5Hz LM model not found»). So below that line Aurora picks the 1.7B itself, by its whole
path, even when the 4B is asked for by the setting, and says so in the song's notes.

Memory: ACE-Step offloads by itself on a GPU under 20 GB (VAE and text encoder kept on the CPU between uses,
ACESTEP_OFFLOAD_TO_CPU). With the XL DiT (about 9 GB in bf16, gpu_config.MODEL_VRAM) next to a planner on a 16 GB card
that is not enough on paper, so for the XL the DiT also leaves the GPU while the planner works
(ACESTEP_OFFLOAD_DIT_TO_CPU). Not measured here: whether XL + 1.7B fits a 16 GB RTX 5060 Ti, and how much slower the
offload makes a song (the weights were not downloaded when this was written).
"""
from __future__ import annotations

import subprocess
from pathlib import Path

DITS = ("acestep-v15-xl-turbo", "acestep-v15-turbo")                       # preferred first
LMS = ("acestep-5Hz-lm-4B", "acestep-5Hz-lm-1.7B", "acestep-5Hz-lm-0.6B")
XL = "acestep-v15-xl-turbo"
LM_4B = "acestep-5Hz-lm-4B"
LM_4B_MIN_GB = 20.0                     # ACE-Step's VRAM_AUTO_OFFLOAD_THRESHOLD_GB: tier6b and up list the 4B


def _there(models: Path, name: str) -> bool:
    """A model downloaded whole: its config.json and at least one weights file (a folder half copied is not chosen)."""
    d = models / name
    return (d / "config.json").is_file() and any(d.glob("*.safetensors"))


def vram_gb() -> float | None:
    """The smallest GPU's memory in GiB (as torch counts it, the unit ACE-Step's tiers use); None without nvidia-smi."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout
        sizes = [int(x.strip()) / 1024 for x in out.splitlines() if x.strip().isdigit()]
    except (OSError, subprocess.SubprocessError):
        return None
    return min(sizes) if sizes else None


def choose(cfg, vram: float | None = -1.0) -> dict:
    """{"dit", "lm", "lm_path", "env", "notes"}: the models to sing with and the environment ACE-Step needs for them.
    `vram` in GiB; -1 asks nvidia-smi (only when the 4B is a candidate), None means unknown (no 4B)."""
    models = Path(cfg.path("AURORA_SONG_MODELS"))
    want_dit, want_lm = str(cfg["AURORA_SONG_DIT"] or "auto"), str(cfg["AURORA_SONG_LM"] or "auto")
    notes: list[str] = []
    if want_dit != "auto" and _there(models, want_dit):
        dit = want_dit
    else:
        if want_dit != "auto":
            notes.append(f"{want_dit} asked but not downloaded: auto")
        dit = next((d for d in DITS if _there(models, d)), "")
    present = [m for m in LMS if _there(models, m)]
    if want_lm != "auto" and want_lm in present:
        order = [want_lm] + [m for m in present if m != want_lm]
    else:
        if want_lm != "auto":
            notes.append(f"{want_lm} asked but not downloaded: auto")
        order = present
    lm = order[0] if order else ""
    if lm == LM_4B and len(order) > 1:
        gb = vram_gb() if vram == -1.0 else vram
        if gb is None or gb < LM_4B_MIN_GB:
            lm = order[1]
            notes.append(f"{LM_4B} needs {LM_4B_MIN_GB:.0f} GB in ACE-Step's API (GPU: "
                         f"{'unknown' if gb is None else f'{gb:.1f} GB'}): {lm} instead")
    env = {"ACESTEP_CHECKPOINTS_DIR": str(models)}
    if dit:
        env["ACESTEP_CONFIG_PATH"] = dit             # a name: ACE-Step joins it to ACESTEP_CHECKPOINTS_DIR
    if lm:
        env["ACESTEP_LM_MODEL_PATH"] = str(models / lm)   # its whole path: the planner is joined to its own checkpoints/
    if dit == XL:                                    # 9 GB of DiT beside a planner on a 16 GB card: one at a time
        env.update(ACESTEP_OFFLOAD_TO_CPU="1", ACESTEP_OFFLOAD_DIT_TO_CPU="1")
    if lm == LM_4B:                                  # only on 20 GB and up (see above): the planner leaves after planning
        env.update(ACESTEP_OFFLOAD_TO_CPU="1", ACESTEP_LM_OFFLOAD_TO_CPU="1")
    return {"dit": dit or "acestep-v15-turbo (ACE-Step's default)", "lm": lm, "lm_path": env.get("ACESTEP_LM_MODEL_PATH", ""),
            "env": env, "notes": notes}


def record(pick: dict) -> dict:
    """What goes into the song's .song.json: the models, the offloads asked, the notes (no paths of the machine)."""
    return {"dit": pick["dit"], "lm": pick["lm"] or "none",
            "offload": sorted(k for k, v in pick["env"].items() if "OFFLOAD" in k and v == "1"),
            **({"notes": pick["notes"]} if pick["notes"] else {})}

