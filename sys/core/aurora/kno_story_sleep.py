# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora asleep for her own video's 3D scenes (N184 step 3b; owner, 13 Dec: «l'agente può mettere a nanna aurora e
riattivarla una volta creato il video»).

The two GPUs are held by the local reasoner and aurora-models (~14.8 + 13.1 of 16 GB), so AURORA_STORY_3D «gpu» never
finds one free. With «sleep», once the plan, the sources, the pictures and every voice are ready (they need the
models), the scenes go to Blender all together:

  1 why not   only the admin's work (the scheduled routine, a video the admin asks from Social: the GPUs are the
              machine's, as the WebUI's 😴), never when she is asleep already (the GPUs lent to someone else), not
              without Blender. Any reason: the CPU path (kno_story_3d «cpu»). Owner, 13 Dec: it may run at any time —
              «poi Aurora risponde se sto usando la chat quando ritorna attiva»: a question asked meanwhile waits in the
              run queue (the video holds the run lock) and is answered once she is awake; the chat is told why it
              waits (sys_busy.teller, from api/core.start_run; the sleep's «doing» names the job).
  2 sleep     the official way (sys_sleep.sleep, the WebUI's 😴, signed «by» BY): a GPU already free is used without it.
  3 render    every scene on the freed GPU (the GPU profile: full size, more samples), under the GPU lock (one GPU,
              one job), within CAP_S in all; a scene left out or failed goes to the CPU after the wake.
  4 wake      in a `finally`: always, also after a Blender failure, a timeout or an exception — and only a sleep that
              is ours (another sleep is the owner's: the GPUs stay lent, nothing is rendered on them). Tried again
              while another wake is going; if she is still asleep after it, an error line in the log and in the
              routine's message.

render_all() returns the scenes' results (as kno_story_3d.render) and what happened («night»: slept, the reason why
not, sleep_s, render_s, wake_s, the wake's health), written in script.json.
"""
from __future__ import annotations

import time

from . import kno_story_3d, sys_log

CAP_S = 1200              # the most she stays asleep for one video's scenes: ~4× the CPU path's 305 s (4 scenes, 13 Dec)
MIN_SCENE_S = 30          # less than this left of the cap: the scene goes to the CPU after the wake
SLEEP_WAIT_S = 60         # answers or a GPU job still going when she falls asleep: waited for this long
BY = "video (N184)"       # the sleep's «by»: only a sleep with it is woken here
DOING = ("disegnare le scene 3D di un video", "drawing the 3D scenes of a video")   # what a question is told (sys_busy)


def why_not(cfg, root, may_sleep: bool) -> str:
    """Why she must not sleep for these scenes now ('' = she may)."""
    from . import sys_sleep
    if not may_sleep:
        return "only the admin's videos put her to sleep"
    if not kno_story_3d.blender(root):
        return "Blender not installed (sys/runtime/blender)"
    if sys_sleep.asleep(cfg):
        return "asleep already: the GPUs are lent to something else"
    return ""


def _free_gpu() -> int | None:
    """The GPU with the most memory free, when it has at least kno_story_3d.GPU_NEED_GB."""
    from . import sys_sleep
    try:
        gpus = sorted(sys_sleep._gpus(), key=lambda g: g["free_mib"], reverse=True)
    except Exception:                                 # noqa: BLE001 — no nvidia tools: no GPU
        return None
    return gpus[0]["index"] if gpus and gpus[0]["free_mib"] >= kno_story_3d.GPU_NEED_GB * 1024 else None


def _sleep(cfg, night: dict) -> bool:
    """Put her to sleep; True when the sleep on disk is ours (then it must be woken, whatever happened)."""
    from . import sys_sleep
    t = time.time()
    try:
        sys_sleep.check_start(cfg)
        from .sys_lang import say
        sys_sleep.sleep(cfg, by=BY, wait_s=SLEEP_WAIT_S, doing=say(*DOING),
                        until=time.time() + CAP_S + sys_sleep.WAKE_LIMIT_S)     # a cap, not an estimate
    except Exception as e:                            # noqa: BLE001 — refused or broken: the CPU path, said
        night["why"] = f"not asleep: {type(e).__name__}: {str(e)[:200]}"
    s = sys_sleep.state(cfg) or {}
    ours = s.get("by") == BY
    night["sleep_s"] = round(time.time() - t, 1)
    if ours:
        night.update(slept=True, stopped=s.get("stopped", []), sleep_errors=s.get("errors", []))
    elif s and "why" not in night:
        night["why"] = "another sleep is going on (not this video's): the GPUs stay lent"
    return ours


def _wake(cfg, night: dict, log) -> None:
    """Wake her: tried again while another wake (the owner's button) is going; never left asleep without a word."""
    from . import sys_sleep
    t = time.time()
    for _ in range(3):
        try:
            out = sys_sleep.wake(cfg)
            last = out.get("last_wake") or {}
            night["wake"] = {k: last.get(k) for k in ("started", "errors", "healthy")}
        except Exception as e:                        # noqa: BLE001 — another wake going: waited for, then looked at
            night.setdefault("wake_errors", []).append(f"{type(e).__name__}: {str(e)[:200]}")
            end = time.time() + sys_sleep.WAKE_LIMIT_S
            while time.time() < end and sys_sleep.status(cfg).get("working"):
                time.sleep(2)
        if not sys_sleep.asleep(cfg):
            break
    night["wake_s"] = round(time.time() - t, 1)
    if sys_sleep.asleep(cfg):
        night["still_asleep"] = True
        log.error("audit: ⚠️ the video's sleep could not be ended: she is STILL ASLEEP — wake her from Status → Sleep")
    elif not (night.get("wake") or {}).get("healthy", True):
        log.warning("video: awake again but the reasoner is not answering yet")
    else:
        log.info("audit: 🌅 awake again after the video's 3D scenes (%.0f s asleep)", time.time() - night["t0"])


def _on_gpu(jobs: list[dict], cfg, root, results: list, emit) -> dict:
    """Every scene on a GPU (freed by a sleep when none is free), within CAP_S; the wake always."""
    from . import mdl_image
    log = sys_log.get_logger("image")
    night: dict = {"slept": False, "t0": time.time()}
    ours = False
    try:
        gpu = kno_story_3d._gpu_choice(cfg)           # a GPU already free (no job, enough memory): no sleep needed
        if gpu is None:
            emit("story.sleep", {"phase": "falling"})
            ours = _sleep(cfg, night)
            if not ours:
                return night
            gpu = _free_gpu()
            if gpu is None:
                night["why"] = f"asleep, but no GPU with {kno_story_3d.GPU_NEED_GB} GB free"
                return night
        night["gpu"] = gpu
        tr = time.time()
        with mdl_image.gpu_lock(cfg, 0, "video: 3D scenes", asleep_ok=ours):
            for i, j in enumerate(jobs):
                left = CAP_S - (time.time() - night["t0"])
                if left < MIN_SCENE_S:
                    night["over_cap"] = len(jobs) - i
                    break
                results[i] = kno_story_3d.render(cfg=cfg, root=root, gpu=gpu, limit_s=left, **j)
        night["render_s"] = round(time.time() - tr, 1)
    except Exception as e:                            # noqa: BLE001 — the scenes left go to the CPU; the wake follows
        night["why"] = f"{type(e).__name__}: {str(e)[:200]}"
        log.warning("video: 3D scenes on the GPU failed: %s", e)
    finally:
        if ours:
            emit("story.sleep", {"phase": "waking"})
            _wake(cfg, night, log)
    return night


def render_all(jobs: list[dict], cfg, root, may_sleep: bool = False, emit=None) -> tuple[list[tuple[dict | None, str]], dict | None]:
    """Each job (kno_story_3d.render's arguments but cfg and root) rendered: [(done, why)], and the night (None when
    the mode is not «sleep»). A scene the GPU did not make is made on the CPU, with Aurora awake."""
    emit = emit or (lambda *a: None)
    if kno_story_3d.mode(cfg) != "sleep" or not jobs:
        return [kno_story_3d.render(cfg=cfg, root=root, **j) for j in jobs], None
    results: list = [None] * len(jobs)
    why = why_not(cfg, root, may_sleep)
    night = {"slept": False, "why": why} if why else _on_gpu(jobs, cfg, root, results, emit)
    night.pop("t0", None)
    gpu_said = []
    for i, j in enumerate(jobs):
        if results[i] is None or results[i][0] is None:
            if results[i] is not None:
                gpu_said.append(f"scene {i + 1}: {results[i][1][:120]}")
            results[i] = kno_story_3d.render(cfg=cfg, root=root, **j)        # «sleep» without a GPU: the CPU path
    if gpu_said:
        night["gpu_failed"] = gpu_said
    sys_log.get_logger("image").info("video 3D night: %s", night)
    emit("story.sleep", {"phase": "done", **{k: v for k, v in night.items() if k != "gpu_failed"}})
    return results, night
