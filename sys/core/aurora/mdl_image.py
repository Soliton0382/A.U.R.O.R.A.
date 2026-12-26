# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora paints: one image per request, on a GPU shared with the reasoner.

SDXL-Lightning needs ~6.2 GB (M27). When AURORA_IMAGE_GPU has less free memory and
AURORA_IMAGE_SWAP_LLM is on, the reasoner (aurora-llm) is stopped, the image is painted by a
separate process (img_paint.py, which exits and gives all its memory back), and the reasoner is
started again, whatever happened. The image gets the AI disclosure (sys_disclosure.mark_image)
and is saved in AURORA_IMAGE_DIR. One GPU job at a time: the swap is the only way both fit.
"""
from __future__ import annotations

import contextlib
import fcntl
import io
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

from . import sys_config, sys_disclosure, sys_log

SCRIPT = Path(__file__).resolve().parents[1] / "script" / "img_paint.py"
LLM_UNIT = "aurora-llm"
# How long a swap waits for what the reasoner is writing (C486): the longest local call in 34 days of trace lasted 261.5 s
# (6,898 calls, p99 38.3 s, 3 Nov). Past it the swap goes on, and says so.
SWAP_WAIT_S = 300


def gpu_busy(cfg: sys_config.Config) -> bool:
    """A GPU job holds the lock now (a picture, an edit, a video), or Aurora is asleep (N183): asked without waiting."""
    from . import sys_sleep
    if sys_sleep.asleep(cfg):
        return True
    f = cfg.path("AURORA_STATUS_DIR") / "gpu.lock"
    if not f.is_file():
        return False
    with open(f, "a+", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        fcntl.flock(fh, fcntl.LOCK_UN)
        return False


def free_gb(gpu: int) -> float:
    out = subprocess.run(["nvidia-smi", "-i", str(gpu), "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                         capture_output=True, text=True, check=True, timeout=30).stdout
    return float(out.strip()) / 1024


@contextlib.contextmanager
def gpu_lock(cfg: sys_config.Config, wait_s: float, what: str, asleep_ok: bool = False):
    """One GPU job at a time across processes (the API's edits and videos, the REM's dreams): a file lock in the
    status folder, waited for at most `wait_s` seconds. The holder writes what it is doing, for the error message.
    While Aurora is asleep (N183: the GPUs lent to something else) every job is refused, with the reason; `asleep_ok`:
    the job that put her to sleep itself to have the GPU (N184 step 3b, kno_story_sleep), the only one let through."""
    from . import sys_sleep
    if sys_sleep.asleep(cfg) and not asleep_ok:
        raise sys_sleep.Asleep(cfg)
    f = cfg.path("AURORA_STATUS_DIR") / "gpu.lock"
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "a+", encoding="utf-8") as fh:
        end = time.time() + wait_s
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.time() >= end:
                    fh.seek(0)
                    raise RuntimeError(f"the GPU is busy with another job: {fh.read().strip() or 'unknown'}") from None
                time.sleep(2)
        fh.seek(0)
        fh.truncate()
        fh.write(f"{what} since {time.strftime('%H:%M:%S')}")
        fh.flush()
        from . import sys_context                     # whose job (C992): only they see its title
        with contextlib.suppress(OSError):
            who_file(cfg).write_text(sys_context.user() or "", encoding="utf-8")
        _hold_off(cfg)                                # one left by a holder that died
        from . import mdl_tts
        mdl_tts.release()                             # the natural voice gives its GPU memory back first
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def who_file(cfg: sys_config.Config) -> Path:
    """The user whose job holds the GPU lock now ("" = the installation's own work: the admin's)."""
    return cfg.path("AURORA_STATUS_DIR") / "gpu.lock.who"


def _unit(verb: str, unit: str) -> None:
    subprocess.run(["systemctl", verb, unit], check=True, timeout=120)       # polkit rule 50-aurora.rules


def _hold_file(cfg: sys_config.Config) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "llm_swap"


def _hold_off(cfg: sys_config.Config) -> None:
    with contextlib.suppress(OSError):
        _hold_file(cfg).unlink(missing_ok=True)


def _slots_idle(cfg: sys_config.Config) -> bool:
    """Nothing being written. A reasoner that does not answer has nothing to lose."""
    try:
        slots = httpx.get(f"http://127.0.0.1:{cfg['AURORA_LLM_PORT']}/slots", timeout=5).json()
    except (httpx.HTTPError, ValueError):
        return True
    return not (isinstance(slots, list) and any(s.get("is_processing") for s in slots))


def reasoner_out(cfg: sys_config.Config) -> None:
    """The reasoner stopped for a GPU job, with the GPU lock held, without cutting an answer (C486): new local calls
    wait (swap_wait), what it is writing ends, then the stop. The caller's reasoner_back ends the wait."""
    with contextlib.suppress(OSError):
        _hold_file(cfg).parent.mkdir(parents=True, exist_ok=True)
        _hold_file(cfg).write_text(f"{time.time():.0f}", encoding="utf-8")
    if not _wait(lambda: _slots_idle(cfg), SWAP_WAIT_S, 1):
        sys_log.get_logger("image").warning("planned swap: the reasoner still writing after %d s, stopped anyway", SWAP_WAIT_S)
    _unit("stop", LLM_UNIT)


def reasoner_back(cfg: sys_config.Config, limit_s: float) -> bool:
    """Started again after a GPU job, and the local calls let go once it answers. Whether it is healthy."""
    try:
        _unit("start", LLM_UNIT)
        return _wait(lambda: _llm_ok(cfg), limit_s, 3)
    finally:
        _hold_off(cfg)


def swap_wait(cfg: sys_config.Config, limit_s: float) -> None:
    """A local call asked during a swap waits for the reasoner instead of failing at once (C486). The hold counts only
    while its holder has the GPU lock: a holder that died holds nobody. Asleep (N183): Asleep raised, no wait."""
    from . import sys_sleep
    sys_sleep.local_call(cfg, limit_s)
    f = _hold_file(cfg)
    with contextlib.suppress(OSError):
        if f.is_file():
            _wait(lambda: not f.is_file() or not gpu_busy(cfg), limit_s, 1)


def _active(unit: str) -> bool:
    return subprocess.run(["systemctl", "is-active", "--quiet", unit], timeout=30).returncode == 0


def _wait(cond, limit_s: float, step: float = 2.0) -> bool:
    end = time.time() + limit_s
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


def paint(prompt: str, name: str, cfg: sys_config.Config | None = None, emit=None, title: str = "",
          local_only: bool = False) -> dict:
    """Paint `prompt` into AURORA_IMAGE_DIR/<name>.png. Returns {"file", "seconds", "swap", ...}. `local_only`: never
    a provider, whatever the Models page says (a person's avatar: their words stay home)."""
    cfg = cfg or sys_config.get()
    log = sys_log.get_logger("image")
    ev = emit or (lambda e, d: None)
    cloud = None if local_only else _cloud(cfg, "image", prompt, None, log)   # the Models page may give it a provider
    if cloud is not None:
        from PIL import Image
        out_dir = cfg.path("AURORA_IMAGE_DIR")
        out_dir.mkdir(parents=True, exist_ok=True)
        with Image.open(io.BytesIO(cloud[0])) as img:
            data = sys_disclosure.mark_image(img.convert("RGB"), title, "it", cfg)
        target = out_dir / f"{name}.png"
        target.write_bytes(data)
        result = {"file": target.name, "swap": False, **cloud[1]}
        ev("image.painted", result)
        return result
    gpu, need = cfg["AURORA_IMAGE_GPU"], cfg["AURORA_IMAGE_MIN_FREE_GB"]
    out_dir = cfg.path("AURORA_IMAGE_DIR")
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    swapped = False
    lock = gpu_lock(cfg, cfg["AURORA_IMAGE_TIMEOUT_S"], f"dream {name}")
    lock.__enter__()
    free = free_gb(gpu)
    try:
        if free < need:
            if not (cfg["AURORA_IMAGE_SWAP_LLM"] and _active(LLM_UNIT)):
                raise RuntimeError(f"GPU {gpu}: {free:.1f} GB free, {need} GB needed, and the reasoner may not be swapped")
            log.info("planned swap: stopping %s to paint on GPU %d (%.1f GB free, %.1f needed)", LLM_UNIT, gpu, free, need)
            ev("image.swap", {"stop": LLM_UNIT})
            reasoner_out(cfg)
            swapped = True
            if not _wait(lambda: free_gb(gpu) >= need, 90):
                raise RuntimeError(f"GPU {gpu} still has {free_gb(gpu):.1f} GB free after stopping {LLM_UNIT}")
        with tempfile.TemporaryDirectory() as tmp:
            pf, raw = Path(tmp) / "prompt.txt", Path(tmp) / "raw.png"
            pf.write_text(prompt, encoding="utf-8")
            r = subprocess.run([sys.executable, str(SCRIPT), "--prompt-file", str(pf), "--out", str(raw), "--gpu", str(gpu),
                                "--size", cfg["AURORA_IMAGE_SIZE"]], capture_output=True, text=True,
                               timeout=cfg["AURORA_IMAGE_TIMEOUT_S"])
            if r.returncode != 0 or not raw.exists():
                raise RuntimeError(f"img_paint failed ({r.returncode}): {r.stderr.strip()[-600:]}")
            stats = json.loads(r.stdout.strip().splitlines()[-1])
            from PIL import Image
            with Image.open(raw) as img:
                data = sys_disclosure.mark_image(img, title, "it", cfg)
        target = out_dir / f"{name}.png"
        target.write_bytes(data)
    finally:
        if swapped:
            up = reasoner_back(cfg, cfg["AURORA_IMAGE_TIMEOUT_S"])
            log.info("planned swap: %s started again (%s)", LLM_UNIT, "healthy" if up else "NOT healthy yet")
            ev("image.swap", {"start": LLM_UNIT, "healthy": up})
        lock.__exit__(None, None, None)
    result = {"file": target.name, "seconds": round(time.time() - t0, 1), "swap": swapped, **stats}
    log.info("painted %s: %s", target.name, result)
    ev("image.painted", result)
    return result



def paint_many(prompts: list[str], out_dir: Path, cfg: sys_config.Config | None = None, emit=None,
               size: str | None = None, title: str = "") -> dict:
    """Many pictures on this machine (never the cloud: no cost), the model loaded once and the reasoner swapped out
    once — a video's scenes. Files out_dir/scene-<n>.png, each with the AI disclosure. Returns {"files", "seconds", ...}."""
    cfg = cfg or sys_config.get()
    log = sys_log.get_logger("image")
    ev = emit or (lambda e, d: None)
    gpu, need, t0, swapped = cfg["AURORA_IMAGE_GPU"], cfg["AURORA_IMAGE_MIN_FREE_GB"], time.time(), False
    out_dir.mkdir(parents=True, exist_ok=True)
    timeout = cfg["AURORA_IMAGE_TIMEOUT_S"] * max(1, len(prompts))
    with gpu_lock(cfg, cfg["AURORA_IMAGE_TIMEOUT_S"], f"{len(prompts)} pictures"):
        try:
            if free_gb(gpu) < need:
                if not (cfg["AURORA_IMAGE_SWAP_LLM"] and _active(LLM_UNIT)):
                    raise RuntimeError(f"GPU {gpu}: {free_gb(gpu):.1f} GB free, {need} GB needed, and the reasoner may not be swapped")
                log.info("planned swap: stopping %s to paint %d pictures", LLM_UNIT, len(prompts))
                ev("image.swap", {"stop": LLM_UNIT})
                reasoner_out(cfg)
                swapped = True
                if not _wait(lambda: free_gb(gpu) >= need, 90):
                    raise RuntimeError(f"GPU {gpu} still has {free_gb(gpu):.1f} GB free after stopping {LLM_UNIT}")
            with tempfile.TemporaryDirectory() as tmp:
                jobs = [{"prompt": p, "out": str(Path(tmp) / f"raw-{i}.png")} for i, p in enumerate(prompts, 1)]
                (Path(tmp) / "batch.json").write_text(json.dumps(jobs, ensure_ascii=False), encoding="utf-8")
                ev("image.batch", {"pictures": len(jobs)})
                r = subprocess.run([sys.executable, str(SCRIPT), "--batch-file", str(Path(tmp) / "batch.json"), "--gpu", str(gpu),
                                    "--size", size or cfg["AURORA_IMAGE_SIZE"]], capture_output=True, text=True, timeout=timeout)
                if r.returncode != 0:
                    raise RuntimeError(f"img_paint failed ({r.returncode}): {r.stderr.strip()[-600:]}")
                stats = json.loads(r.stdout.strip().splitlines()[-1])
                from PIL import Image
                files = []
                for i, job in enumerate(jobs, 1):
                    with Image.open(job["out"]) as img:
                        target = out_dir / f"scene-{i}.png"
                        target.write_bytes(sys_disclosure.mark_image(img, title, "it", cfg))
                        files.append(target)
        finally:
            if swapped:
                up = reasoner_back(cfg, cfg["AURORA_IMAGE_TIMEOUT_S"])
                log.info("planned swap: %s started again (%s)", LLM_UNIT, "healthy" if up else "NOT healthy yet")
                ev("image.swap", {"start": LLM_UNIT, "healthy": up})
    result = {"files": files, "seconds": round(time.time() - t0, 1), "swap": swapped, **stats}
    log.info("painted %d pictures: %s", len(files), {k: v for k, v in result.items() if k != "files"})
    return result

AI_SCRIPT = Path(__file__).resolve().parents[1] / "script" / "img_ai.py"


def _cloud(cfg: sys_config.Config, task: str, prompt: str, src: bytes | None, log) -> tuple[bytes, dict] | None:
    """The picture from the provider the Models page chose for `task`, as PNG, or None: local, or the cloud failed
    or refused (a photo on an installation not exempted) — then the local model does it, and the trace says why."""
    from . import mdl_media, sys_age_gate, sys_context
    if mdl_media.provider(cfg, task)[0] == "local":
        return None
    if sys_age_gate.pictures_local(cfg, sys_context.user()):   # N197 F3b: a minor's picture is painted here
        return None
    try:
        data, st = mdl_media.picture(cfg, task, prompt, src)
        from PIL import Image
        with Image.open(io.BytesIO(data)) as img:
            buf = io.BytesIO()
            img.save(buf, "PNG")
        return buf.getvalue(), st
    except Exception as e:                                # noqa: BLE001 — the local model is the fallback
        log.warning("cloud %s failed, local instead: %s", task, e)
        sys_log.trace("llm_client", "cloud.fallback", {"role": task, "provider": mdl_media.provider(cfg, task)[0],
                                                       "error": str(e)[:300]})
        return None


def gpu_job(task: str, src: bytes, cfg: sys_config.Config | None = None, emit=None, need_gb: float = 0.0,
            prompt: str = "", scale: int = 4) -> tuple[bytes, dict]:
    """A picture job of img_ai.py (edit, upscale, cutout) on AURORA_IMAGE_GPU, in its own process. When the GPU has
    less than `need_gb` free, the reasoner is stopped for the job and started again whatever happens (as for dreams).
    need_gb 0 runs on the CPU. Returns (PNG bytes, measures)."""
    cfg = cfg or sys_config.get()
    log = sys_log.get_logger("image")
    ev = emit or (lambda e, d: None)
    if task == "creative":                                   # a creative edit may go to a provider (Models page)
        cloud = _cloud(cfg, "edit", prompt, src, log)
        if cloud is not None:
            return cloud
    gpu, swapped, t0 = cfg["AURORA_IMAGE_GPU"], False, time.time()
    lock = gpu_lock(cfg, cfg["AURORA_IMAGE_TIMEOUT_S"], f"picture {task}")
    lock.__enter__()
    try:
        if need_gb and free_gb(gpu) < need_gb:
            if not (cfg["AURORA_IMAGE_SWAP_LLM"] and _active(LLM_UNIT)):
                raise RuntimeError(f"GPU {gpu}: {free_gb(gpu):.1f} GB free, {need_gb} GB needed, and the reasoner may not be swapped")
            log.info("planned swap for %s: stopping %s", task, LLM_UNIT)
            ev("image.swap", {"stop": LLM_UNIT, "task": task})
            reasoner_out(cfg)
            swapped = True
            if not _wait(lambda: free_gb(gpu) >= need_gb, 90):
                raise RuntimeError(f"GPU {gpu} still has {free_gb(gpu):.1f} GB free after stopping {LLM_UNIT}")
        with tempfile.TemporaryDirectory() as tmp:
            inp, out, pf = Path(tmp) / "in.png", Path(tmp) / "out.png", Path(tmp) / "prompt.txt"
            inp.write_bytes(src)
            pf.write_text(prompt, encoding="utf-8")
            cmd = [sys.executable, str(AI_SCRIPT), "--task", task, "--in", str(inp), "--out", str(out),
                   "--gpu", str(gpu if need_gb else -1), "--prompt-file", str(pf), "--scale", str(scale)]
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=cfg["AURORA_IMAGE_TIMEOUT_S"])
            if r.returncode != 0 or not out.exists():
                raise RuntimeError(f"img_ai {task} failed ({r.returncode}): {r.stderr.strip()[-600:]}")
            stats = json.loads(r.stdout.strip().splitlines()[-1])
            data = out.read_bytes()
    finally:
        if swapped:
            up = reasoner_back(cfg, cfg["AURORA_IMAGE_TIMEOUT_S"])
            log.info("planned swap: %s started again (%s)", LLM_UNIT, "healthy" if up else "NOT healthy yet")
            ev("image.swap", {"start": LLM_UNIT, "healthy": up})
        lock.__exit__(None, None, None)
    stats.update(total_seconds=round(time.time() - t0, 1), swap=swapped)
    log.info("%s done: %s", task, stats)
    return data, stats


def _llm_ok(cfg: sys_config.Config) -> bool:
    try:
        return httpx.get(f"http://127.0.0.1:{cfg['AURORA_LLM_PORT']}/health", timeout=5).status_code == 200
    except httpx.HTTPError:
        return False
