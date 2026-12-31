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

31 Dec (owner: the XL SFT, downloaded by him; C1194, C1195): the SFT DiT first when present. It is not distilled: its
steps and its own guidance (CFG) act, chosen by the page's «detail» and «adherence» (knobs); a turbo takes 8 steps and
no guidance whatever is asked. With two GPUs the DiT is on «cuda» (card 0: ACE-Step keeps bf16 only for that exact
name) and the planner on cuda:1. Measured: an SFT song of 215 s at 50 steps, about 4 min of work, card 0 at 10.7 GB.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

# owner, 31 Dec: «a me serve un modello che generi buona musica»: the XL SFT (not distilled, 50 steps, guidance 7,
# ACE-Step's «very high quality» DiT) first when downloaded; the turbo DiTs clamp any step count above 8 to 8
# (service_generate_request: is_turbo), so the «fine» 14 steps asked of them were 8 in fact.
DITS = ("acestep-v15-xl-sft", "acestep-v15-xl-turbo", "acestep-v15-turbo")  # preferred first
LMS = ("acestep-5Hz-lm-4B", "acestep-5Hz-lm-1.7B", "acestep-5Hz-lm-0.6B")
XL = "acestep-v15-xl-turbo"
XLS = ("acestep-v15-xl-sft", "acestep-v15-xl-turbo")                          # the 4B DiTs, about 9 GB in bf16
SFT_STEPS = 50                          # ACE-Step's recommended steps for the SFT DiT (guidance 7 and shift 3: defaults)
# 31 Dec review (owner: «con il nuovo modello cambiano alcune cose»): the page's «detail» and «adherence» per DiT.
# A turbo is distilled: 8 steps whatever is asked (ACE-Step clamps above 8) and no guidance of its own. The SFT has
# both: «detail» picks its steps, «adherence» also its guidance (CFG) beside the planner's. Values chosen around
# ACE-Step's recommended 50 steps and guidance 7; not yet compared by ear.
TURBO_STEPS = 8
SFT_STEPS_BY = {"standard": 30, "fine": 50, "max": 70}
SFT_GUIDANCE_BY = {"loose": 5.0, "normal": 7.0, "strict": 9.0}


def is_sft(dit: str) -> bool:
    return str(dit).endswith("-sft")


def knobs(dit: str, style: dict | None) -> dict:
    """The DiT's own fields for a song: its steps, and for the SFT its guidance, from the dress's «steps»/«adherence»."""
    s = style or {}
    if not is_sft(dit):
        return {"inference_steps": TURBO_STEPS}
    return {"inference_steps": SFT_STEPS_BY.get(s.get("steps"), SFT_STEPS),
            "guidance_scale": SFT_GUIDANCE_BY.get(s.get("adherence"), 7.0)}
LM_4B = "acestep-5Hz-lm-4B"
LM_4B_MIN_GB = 20.0                     # ACE-Step's VRAM_AUTO_OFFLOAD_THRESHOLD_GB: tier6b and up list the 4B


def _there(models: Path, name: str) -> bool:
    """A model downloaded whole: its config.json and at least one weights file (a folder half copied is not chosen)."""
    d = models / name
    return (d / "config.json").is_file() and any(d.glob("*.safetensors"))


def gpu_count() -> int:
    """How many NVIDIA GPUs nvidia-smi lists (0 without it)."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=index", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return 0
    return sum(1 for x in out.splitlines() if x.strip().isdigit())


def vram_gb() -> float | None:
    """The smallest GPU's memory in GiB (as torch counts it, the unit ACE-Step's tiers use); None without nvidia-smi."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=5).stdout
        sizes = [int(x.strip()) / 1024 for x in out.splitlines() if x.strip().isdigit()]
    except (OSError, subprocess.SubprocessError):
        return None
    return min(sizes) if sizes else None


def choose(cfg, vram: float | None = -1.0, gpus: int = -1) -> dict:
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
    n = 0 if dit not in XLS else (gpu_count() if vram == -1.0 else 1) if gpus == -1 else gpus   # a vram given: one card
    if dit in XLS and lm and n >= 2:                 # owner, 31 Dec: the DiT on one card, the planner on the other,
        # «cuda», not «cuda:0»: ACE-Step picks bf16 only for a device equal to "cuda" (init_service_orchestrator),
        # anything else falls to float32 — the 19 GB DiT of both OOMs on the first card (C1194). «cuda» is card 0.
        env.update(ACESTEP_DEVICE="cuda", ACESTEP_LM_DEVICE="cuda:1")
        # C1194 (first try, OOM on cuda:0): the XL weights load in fp32 (19 GB) and ACE-Step's persistent placement does
        # .to(device) BEFORE .to(bf16); with the DiT offload it converts on the CPU first (about 9.5 GB reach the card)
        env.update(ACESTEP_OFFLOAD_TO_CPU="1", ACESTEP_OFFLOAD_DIT_TO_CPU="1")
        notes.append("DiT on cuda (card 0), planner on cuda:1")
    elif dit in XLS:                                 # 9 GB of DiT beside a planner on a 16 GB card: one at a time
        env.update(ACESTEP_OFFLOAD_TO_CPU="1", ACESTEP_OFFLOAD_DIT_TO_CPU="1")
    if lm == LM_4B:                                  # only on 20 GB and up (see above): the planner leaves after planning
        env.update(ACESTEP_OFFLOAD_TO_CPU="1", ACESTEP_LM_OFFLOAD_TO_CPU="1")
    steps = SFT_STEPS if is_sft(dit) else None
    return {"dit": dit or "acestep-v15-turbo (ACE-Step's default)", "lm": lm, "steps": steps, "lm_path": env.get("ACESTEP_LM_MODEL_PATH", ""),
            "env": env, "notes": notes}


def record(pick: dict) -> dict:
    """What goes into the song's .song.json: the models, the offloads asked, the notes (no paths of the machine)."""
    return {"dit": pick["dit"], "lm": pick["lm"] or "none",
            "offload": sorted(k for k, v in pick["env"].items() if "OFFLOAD" in k and v == "1"),
            "sft": is_sft(pick["dit"]),
            **({"notes": pick["notes"]} if pick["notes"] else {})}

