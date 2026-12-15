# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""3D scenes for Aurora's science videos (N184, step 3; owner, 13 Dec: «troppe poche animazioni»), rendered by Blender.

Step 2 (kno_story_anim) decides WHAT a scene may show — choose() keeps only numbers, relations, terms and steps that
are in the scene's source — and draws it flat with Pillow. This module draws the same validated plan as a real 3D
scene: Blender (an optional runtime in sys/runtime/blender) runs script/story_3d_scene.py on a job file holding the
plan and nothing else, writes PNG frames, and here they get a soft glow, the video's size and the step 2 badge and
source line, then ffmpeg (kno_story_anim._encode). The kinds (the script's docstring): figures, equation, terms, steps,
and «picture» in place of Ken Burns (her painting as a relief with dust and a light sweep), so that even a scene with
nothing computable moves in depth.

One GPU, one job: AURORA_STORY_3D «cpu» (recommended) renders on the CPU with half the cores, small (540×960, 8
samples, scaled up); «gpu» uses a GPU only when none is busy (mdl_image.gpu_busy: no GPU job, Aurora not asleep), one has
the memory free and the GPU lock is taken at once, else the CPU; «sleep» (step 3b, owner 13 Dec: «l'agente può mettere
a nanna aurora e riattivarla una volta creato il video») puts Aurora to sleep to free a GPU for all the scenes of a
video, only in the scheduled routine and when nobody is using her (kno_story_sleep), else the CPU; «off» = step 2
only. Any failure (no Blender, a timeout, a crash, frames missing) returns None with the reason: the caller falls back
to step 2 for that scene and writes why in script.json. Never raises.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import kno_story_anim, sys_log

MODES = ("off", "cpu", "gpu", "sleep")
SCENE = Path(__file__).resolve().parents[1] / "script" / "story_3d_scene.py"
KIND_3D = {"figures": "figures", "equation": "equation", "terms": "terms", "steps": "steps", "kenburns": "picture"}
PROFILE = {"cpu": {"size": (540, 960), "samples": 8}, "gpu": {"size": (1080, 1920), "samples": 32}}
TIMEOUT_BASE_S, TIMEOUT_PER_FRAME_S = 60, 1.5      # measured ~0.2-0.35 s per frame on 8 CPU threads (M465): ≥ 4× room
GPU_NEED_GB = 2.0                                    # these scenes are small (emission only); the GPU's free memory
GLOW = 0.45                                          # the bloom's share, added on top (the look of the theorem video)


def blender(root: Path) -> Path | None:
    """sys/runtime/blender/blender when it is there and runnable, else None (the optional runtime is missing)."""
    b = Path(root) / "sys" / "runtime" / "blender" / "blender"
    return b if b.is_file() and os.access(b, os.X_OK) else None


def mode(cfg) -> str:
    """AURORA_STORY_3D; «off» when the setting is not there (a test's config) or not understood."""
    try:
        m = str(cfg["AURORA_STORY_3D"]).strip().lower()
    except (KeyError, TypeError):
        return "off"
    return m if m in MODES else "off"


def _said_at(label: str, say: str, seconds: float) -> float | None:
    """When the voice says `label` (its place in the scene's words, read at an even pace); None when not there."""
    low, lab = say.lower(), label.lower()
    i = low.find(lab)
    if i < 0:
        words = sorted((w for w in re.findall(r"\w{4,}", lab)), key=len, reverse=True)
        i = next((low.find(w) for w in words if low.find(w) >= 0), -1)
    if i < 0 or not say:
        return None
    return 0.3 + i / len(say) * max(0.5, seconds - 1.2)


def times(plan: dict, say: str, seconds: float) -> list[float]:
    """Reveal time of each item: when the voice says it, else evenly (as step 2), in order, never too close."""
    kind = plan.get("kind")
    items = {"figures": plan.get("figures"), "terms": plan.get("terms"), "steps": plan.get("steps")}.get(kind)
    if kind == "equation":
        return [0.3]
    if not items:
        return []
    labels = [f["token"] if isinstance(f, dict) else str(f) for f in items]
    step = min(1.2, max(0.4, seconds * 0.6 / max(1, len(labels))))
    out = []
    for i, lab in enumerate(labels):
        t = _said_at(lab, say, seconds)
        t = 0.4 + i * step if t is None else t
        if out:
            t = max(t, out[-1] + 0.6)
        out.append(round(min(t, max(0.4, seconds - 0.8)), 2))
    return out


def job(plan: dict, picture: Path | None, seconds: float, say: str, seed: int, prof: dict, device: str,
        threads: int, out: Path, fps: int = kno_story_anim.FPS) -> dict:
    """What Blender is told: the validated plan's content only (no text of the scene beyond it)."""
    kind = KIND_3D.get(plan.get("kind"), "picture")
    if kind == "figures":
        items = [{"token": kno_story_anim._pretty(f["token"]), "unit": f.get("unit", ""), "context": f.get("context", "")}
                 for f in plan["figures"]]
    elif kind == "equation":
        items = [plan["equation"]]
    elif kind in ("terms", "steps"):
        items = list(plan[kind])
    else:
        items = []
    return {"kind": kind, "items": items, "times": times(plan, say, seconds) if items else [],
            "picture": str(picture) if picture and Path(picture).is_file() else None,
            "fps": fps, "frames": max(1, int(round(seconds * fps))), "size": list(prof["size"]),
            "samples": prof["samples"], "denoise": False, "threads": threads, "device": device, "seed": seed,
            "font": kno_story_anim.FONT_BOLD, "out": str(out)}


def _gpu_choice(cfg) -> int | None:
    """A GPU index for this scene, only when no GPU job runs, Aurora is awake and one has the memory free."""
    from . import mdl_image
    try:
        if mdl_image.gpu_busy(cfg):
            return None
        for i in range(8):
            if mdl_image.free_gb(i) >= GPU_NEED_GB:
                return i
    except Exception:                                # no nvidia tools, no GPU, a GPU index past the last
        return None
    return None


def _post(frame: Image.Image, size: tuple[int, int], layer: Image.Image, vignette: np.ndarray) -> Image.Image:
    """The glow (a blurred copy of the bright parts, added), the video's size, the badge and the source line."""
    small = frame.resize((frame.width // 4, frame.height // 4), Image.BILINEAR).filter(ImageFilter.GaussianBlur(3))
    glow = np.asarray(small.resize(frame.size, Image.BILINEAR), dtype=np.float32)
    base = np.asarray(frame, dtype=np.float32)
    img = 255 - (255 - base) * (1 - GLOW * np.clip(glow - 40, 0, 255) / 255)     # screen blend of the bright glow
    img = Image.fromarray(np.clip(img * vignette, 0, 255).astype(np.uint8))
    img = img.resize(size, Image.BICUBIC) if img.size != size else img
    img.paste(layer, (0, 0), layer)
    return img


def _vignette(w: int, h: int) -> np.ndarray:
    y, x = np.ogrid[-1:1:complex(0, h), -1:1:complex(0, w)]
    return (1 - 0.28 * np.clip(x * x * 0.6 + y * y * 0.5, 0, 1))[..., None].astype(np.float32)


def render(plan: dict, picture: Path | None, seconds: float, out: Path, root: Path, cfg=None, badge: str = "",
           line: str = "", say: str = "", seed: int = 0, size: tuple[int, int] = (kno_story_anim.W, kno_story_anim.H),
           fps: int = kno_story_anim.FPS, gpu: int | None = None, limit_s: float | None = None) -> tuple[dict | None, str]:
    """The scene's silent clip in 3D: ({"kind", "frames", "render_s", "blender_s", "device"}, "") or (None, why).
    `gpu`: a GPU the caller chose and whose lock it holds (kno_story_sleep: Aurora asleep for it); `limit_s`: the most
    Blender may take for this scene (what is left of the sleep's time cap)."""
    t0 = time.time()
    m = mode(cfg) if cfg is not None else "cpu"
    if m == "off":
        return None, "3D off (AURORA_STORY_3D)"
    exe = blender(root)
    if not exe:
        return None, "Blender not installed (sys/runtime/blender)"
    if not SCENE.is_file():
        return None, "the 3D scene script is missing"
    lock_here = gpu is None                           # the caller's GPU comes with its lock already taken
    if gpu is None:
        gpu = _gpu_choice(cfg) if m == "gpu" and cfg is not None else None
    device = "GPU" if gpu is not None else "CPU"
    prof = PROFILE["gpu" if gpu is not None else "cpu"]
    threads = max(2, (os.cpu_count() or 4) // 2)
    work = Path(tempfile.mkdtemp(prefix=".3d-", dir=out.parent))
    try:
        j = job(plan, picture, seconds, say, seed, prof, device, threads, work / "frames", fps)
        (work / "job.json").write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(work), "PYTHONDONTWRITEBYTECODE": "1",
               "CUDA_VISIBLE_DEVICES": str(gpu) if gpu is not None else "", "LANG": "C.UTF-8"}
        timeout = TIMEOUT_BASE_S + TIMEOUT_PER_FRAME_S * j["frames"]
        timeout = min(timeout, limit_s) if limit_s is not None else timeout
        tb = time.time()
        lock = contextlib.nullcontext()
        if gpu is not None and lock_here:
            from . import mdl_image
            lock = mdl_image.gpu_lock(cfg, 0, "video: 3D scene")     # taken at once or not at all
        try:
            with lock:
                r = subprocess.run([str(exe), "-b", "--factory-startup", "-noaudio", "--python-exit-code", "1",
                                    "-t", str(threads), "--python", str(SCENE), "--", str(work / "job.json")],
                                   capture_output=True, text=True, timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return None, f"Blender timed out after {timeout:.0f} s"
        except (RuntimeError, OSError) as e:          # the GPU lock refused (busy, asleep), or Blender would not start
            return None, f"Blender not run: {str(e)[:200]}"
        blender_s = time.time() - tb
        names = sorted((work / "frames").glob("f_*.png")) if (work / "frames").is_dir() else []
        if r.returncode != 0 or len(names) != j["frames"]:
            tail = (r.stdout or "")[-300:] + (r.stderr or "")[-300:]
            return None, f"Blender failed (exit {r.returncode}, {len(names)} of {j['frames']} frames): {tail.strip()[-400:]}"
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        if badge or line:
            kno_story_anim._badge(ImageDraw.Draw(layer), badge, line, size[0])
        vig = _vignette(*j["size"])
        n = kno_story_anim._encode((_post(Image.open(p).convert("RGB"), size, layer, vig) for p in names), out, size, fps)
        seen = re.search(r"^DEVICE (\w+)", r.stdout or "", re.M)        # what Cycles really used (the scene says)
        device = "CPU" if seen and seen.group(1) == "CPU" else device
        return {"kind": j["kind"], "frames": n, "render_s": round(time.time() - t0, 2),
                "blender_s": round(blender_s, 2), "device": device, **({"backend": seen.group(1)} if seen else {})}, ""
    except Exception as e:                            # never the video's end: step 2 draws this scene instead
        sys_log.get_logger("image").warning("3D scene failed: %s", e)
        return None, f"3D scene failed: {type(e).__name__}: {str(e)[:200]}"
    finally:
        shutil.rmtree(work, ignore_errors=True)
