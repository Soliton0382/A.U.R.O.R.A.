# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🦙 llama.cpp kept up to date without breaking anything (N193; owner, 21 Dec: «llama.cpp lo teniamo aggiornato con la
sicurezza di non rompere niente»).

Once a week (N139: Aurora is off at night, so «due» is a week since the last check, caught up whenever she is on —
aurora-rem asks at every tick, POST /v1/aurora/llama/update/check?if_due=true):
  1 fetch      ggml-org's default branch into sys/runtime/llama.cpp-src (the services' own checkout; git's ownership check
               passed with `-c safe.directory`, never by changing a config); no new commit = nothing else.
  2 build      the new commit in a separate build folder (<src>/build-trial), the flags of sys_nvidia.sh's «llama»
               phase (CUDA, the GPUs' own arch, --fresh, rpath $ORIGIN), at low priority with JOBS jobs; the result
               copied into sys/runtime/llama.cpp-trial/bin. The production bin is not touched.
  3 trial      only when nothing would be lost (sys_fresh.why_not: no GPU job, no open run, the reasoner's slots idle,
               no person's question in the last 10 minutes — C609, C262 — no backup) and she is not asleep for
               someone else: Aurora put to sleep the official way (sys_sleep, «by» BY), the GPU lock held, the current
               engine and the candidate measured the same way (sys_llama_trial).
  4 promote    only when the candidate starts, answers right and is not slower beyond the tolerance: bin becomes a
               dated copy (bin.YYYY-MM-DD), the candidate becomes bin. Then the wake (always, in a `finally`) and the
               check that Aurora answers; if not, the dated copy goes back to bin by itself, and she is woken again.
  5 tell       the owner told the before and the after (commits, tokens/s), or why the candidate was kept out.
  6 tidy       the last KEEP dated copies kept, the older ones to the services' trash (`gio trash`, never deleted).
A «noisy» trial (the repeats spread more than the tolerance) decides nothing: tried again at the next quiet moment, at
most MAX_ATTEMPTS times. The state is <AURORA_STATUS_DIR>/llama_update.json.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import sys_config, sys_llama_trial as trial, sys_log

WEEK_S = 7 * 86400
KEEP = 2                                   # dated copies kept (owner, 21 Dec)
MAX_ATTEMPTS = 3                           # noisy or interrupted trials of one candidate before it is set aside
JOBS = max(1, min(8, (os.cpu_count() or 2) // 2))   # the build leaves half the cores (and RAM for nvcc) to the rest
BUILD_LIMIT_S = 3 * 3600
SLEEP_WAIT_S = 60                          # answers still going when she falls asleep: waited for this long
BY = "llama.cpp update (N193)"             # the sleep's «by»: only a sleep with it is woken here
DOING = ("provare una versione nuova del motore", "trying a new version of the engine")   # said to a question (sys_busy)
NVCC = "/usr/local/cuda/bin/nvcc"
MARK = "BUILD_COMMIT"                      # written into a promoted bin: which commit it is
DATED = re.compile(r"^bin\.\d{4}-\d{2}-\d{2}(-\d+)?$")
_run = subprocess.run                      # hooks the tests replace (no real git, cmake, gio)
_lock = threading.Lock()                   # one check at a time in this process
_building = False                          # a build going in this process (a «building» state left by a restart is not)


def _t(it: str, en: str) -> str:
    from .sys_lang import say
    return say(it, en)


def src(cfg: sys_config.Config) -> Path:
    return cfg.root / "sys" / "runtime" / "llama.cpp-src"


def prod(cfg: sys_config.Config) -> Path:
    return cfg.path("AURORA_LLAMACPP_DIR")


def trial_root(cfg: sys_config.Config) -> Path:
    return prod(cfg).parent / f"{prod(cfg).name}-trial"


def _file(cfg: sys_config.Config) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "llama_update.json"


def load(cfg: sys_config.Config) -> dict:
    try:
        d = json.loads(_file(cfg).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(cfg: sys_config.Config, st: dict) -> None:
    f = _file(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f".{f.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def tolerance(cfg: sys_config.Config) -> float:
    return float(cfg["AURORA_LLAMA_UPDATE_TOLERANCE_PCT"]) / 100


def due(st: dict, now: float | None = None) -> bool:
    return (now or time.time()) - float(st.get("checked") or 0) > WEEK_S


def wanted(cfg: sys_config.Config, now: float | None = None) -> bool:
    """Something to do now (aurora-rem's tick asks often: a file read, nothing more)."""
    if not cfg["AURORA_LLAMA_UPDATE"]:
        return False
    st = load(cfg)
    return due(st, now) or (st.get("candidate") or {}).get("phase") in ("built", "building")


def missing(cfg: sys_config.Config) -> str:
    """What this machine lacks for a build ('' = nothing): the source checkout, cmake, CUDA's compiler, Linux."""
    if not sys.platform.startswith("linux"):
        return "Linux only (the other systems take llama.cpp's own releases)"
    if not (src(cfg) / ".git").is_dir():
        return f"no source checkout in {src(cfg)} (sys_nvidia.sh llama makes it)"
    if not shutil.which("cmake"):
        return "cmake not installed"
    if not os.access(NVCC, os.X_OK):
        return f"no {NVCC} (sys_nvidia.sh toolkit)"
    return ""


def _cmd(argv: list[str], cwd: Path | None = None, timeout: float = 600, env: dict | None = None) -> tuple[int, str]:
    try:
        r = _run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, cwd=cwd, env=env)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return -1, f"{type(e).__name__}: {e}"


def _git(cfg: sys_config.Config, *args: str, timeout: float = 600) -> tuple[int, str]:
    s = str(src(cfg))
    return _cmd(["git", "-c", f"safe.directory={s}", "-C", s, *args], timeout=timeout)


RELEASE = re.compile(r"b\d{3,6}")
SOAK_S = 48 * 3600          # C1113: a release this old at least — a bad one is usually pulled within hours


def fetch(cfg: sys_config.Config) -> tuple[str, str]:
    """(the newest RELEASE of ggml-org at least SOAK_S old — its tag bNNNN's commit — and its date), or OSError.
    C1113 (audit 26 Dec): it built the default branch's newest commit, whatever was pushed a minute before, and promoted
    it into the production server; now only a published release tag, aged two days."""
    code, said = _git(cfg, "fetch", "--quiet", "--no-tags", "origin", "+refs/tags/b*:refs/tags/b*")
    if code != 0:
        raise OSError(f"git fetch: {said[-300:]}")
    code, tags = _git(cfg, "for-each-ref", "--sort=-creatordate", "--format=%(refname:short) %(*objectname)%(objectname) "
                      "%(creatordate:unix)", "refs/tags/b*")
    if code != 0:
        raise OSError(f"git for-each-ref: {tags[-200:]}")
    now = time.time()
    for line in tags.splitlines():
        parts = line.split()
        if len(parts) != 3 or not RELEASE.fullmatch(parts[0]) or not parts[2].isdigit():
            continue
        if now - int(parts[2]) < SOAK_S:
            continue
        code, sha = _git(cfg, "rev-parse", f"refs/tags/{parts[0]}^{{commit}}")
        if code != 0 or not re.fullmatch(r"[0-9a-f]{40}", sha.strip()):
            raise OSError(f"git rev-parse: {sha[-200:]}")
        _, date = _git(cfg, "log", "-1", "--format=%cs", sha.strip())
        return sha.strip(), date.strip()
    raise OSError("no release of ggml-org older than two days")


def marked(cfg: sys_config.Config) -> str:
    """The commit a promotion wrote into the production bin ('' for a bin built by hand)."""
    try:
        return (prod(cfg) / "bin" / MARK).read_text(encoding="ascii").strip()
    except OSError:
        return ""


def current(cfg: sys_config.Config, st: dict) -> str:
    """The commit production runs: the mark a promotion wrote, else the one recorded, else (the first check, before
    any build moved the checkout) the source's HEAD — the commit the bin was built from by hand."""
    if (m := marked(cfg)):
        return m
    if (st.get("current") or {}).get("commit"):
        return st["current"]["commit"]
    code, sha = _git(cfg, "rev-parse", "HEAD")
    return sha.strip() if code == 0 else ""


def _same(a: str, b: str) -> bool:
    return bool(a and b) and (a.startswith(b) or b.startswith(a))


def _arch() -> str:
    """The GPUs' compute capability («12.0» → «120»), from the hardware profile (sys/core/script/sys_profile.py)."""
    script = Path(__file__).resolve().parents[1] / "script"
    if str(script) not in sys.path:
        sys.path.insert(0, str(script))
    import sys_profile
    caps = sorted({g["compute_cap"].replace(".", "") for g in sys_profile.gpus() if g.get("compute_cap")})
    return ";".join(caps)


def build(cfg: sys_config.Config, sha: str) -> str:
    """The commit built in <src>/build-trial and copied into <trial>/bin ('' when done, else why). The production bin
    is not touched. Besides llama-server, every other llama-* tool production has (the owner's conversions)."""
    global _building
    arch = _arch()
    if not arch:
        return "no GPU found to build for"
    s, out = src(cfg), src(cfg) / "build-trial"
    code, said = _git(cfg, "checkout", "--quiet", "--detach", sha)
    if code != 0:
        return f"git checkout: {said[-300:]}"
    # cmake embeds the commit with git: the same ownership check, passed through the environment (no config changed)
    env = dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory", GIT_CONFIG_VALUE_0=str(s))
    low = ["nice", "-n", "19", "ionice", "-c", "3"]
    _building = True
    try:
        code, said = _cmd([*low, "cmake", "--fresh", "-S", str(s), "-B", str(out), "-DGGML_CUDA=ON",
                           f"-DCMAKE_CUDA_ARCHITECTURES={arch}", f"-DCMAKE_CUDA_COMPILER={NVCC}", "-DLLAMA_CURL=OFF",
                           "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_INSTALL_RPATH=$ORIGIN",
                           "-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON"], env=env, timeout=1800)
        if code != 0:
            return f"cmake: {said[-300:]}"
        code, said = _cmd([*low, "cmake", "--build", str(out), "-j", str(JOBS), "--target", "llama-server"],
                          env=env, timeout=BUILD_LIMIT_S)
        if code != 0:
            return f"build: {said[-300:]}"
        have = prod(cfg) / "bin"
        extra = sorted(p.name for p in have.glob("llama-*") if p.is_file() and os.access(p, os.X_OK)
                       and p.name != "llama-server") if have.is_dir() else []
        for name in extra:                             # a tool that no longer builds is said, not fatal
            code, said = _cmd([*low, "cmake", "--build", str(out), "-j", str(JOBS), "--target", name],
                              env=env, timeout=BUILD_LIMIT_S)
            if code != 0:
                sys_log.get_logger("llama").warning("llama update: %s did not build: %s", name, said[-200:])
    finally:
        _building = False
    if not (out / "bin" / "llama-server").is_file():
        return "build: no llama-server produced"
    t = trial_root(cfg)
    t.mkdir(parents=True, exist_ok=True)
    for old in (t / "bin", t / "bin.new"):
        if old.exists():
            why = trash(old)
            if why:                                    # C1063: a leftover that did not go stops here, said
                return why
    try:                                           # a copy that fails is said (build_failed), not raised: a raise left the
        _copy_bin(out / "bin", t / "bin.new")      # phase «building» and the next tick built again
        (t / "bin.new" / MARK).write_text(sha + "\n", encoding="ascii")
        os.replace(t / "bin.new", t / "bin")
    except OSError as e:                           # shutil.Error is an OSError
        return f"copy into {t.name}: {type(e).__name__}: {str(e)[-300:]}"
    return ""


def _copy_bin(src_dir: Path, dst: Path) -> None:
    """C1063: the built bin copied file by file — contents and permission bits, links as links — without the folder's
    own metadata: shutil.copytree's copystat put back the setgid bit (2770), which the API's RestrictSUIDSGID=yes
    refuses («Operation not permitted»); the new folder takes the group from its setgid parent by itself."""
    dst.mkdir()
    for p in sorted(src_dir.iterdir()):
        q = dst / p.name
        if p.is_symlink():
            os.symlink(os.readlink(p), q)
        elif p.is_file():
            shutil.copyfile(p, q)
            shutil.copymode(p, q)


def trash(path: Path) -> str:
    """To the services' trash (FreeDesktop, `gio trash`): never deleted. '' when done, else why (the folder stays)."""
    code, said = _cmd(["gio", "trash", str(path)], timeout=600)
    return "" if code == 0 else f"gio trash {path.name}: {said[-200:]}"


def _dated_name(base: Path, day: str) -> Path:
    p, n = base.parent / f"bin.{day}", 1
    while p.exists():
        n += 1
        p = base.parent / f"bin.{day}-{n}"
    return p


def promote(cfg: sys_config.Config, today: str) -> Path:
    """bin → bin.<today>, the candidate → bin. Returns the dated copy (the way back)."""
    live, cand = prod(cfg) / "bin", trial_root(cfg) / "bin"
    copy = _dated_name(live, today)
    os.rename(live, copy)
    try:
        os.rename(cand, live)
    except OSError:
        os.rename(copy, live)                          # the candidate could not move: production as it was
        raise
    return copy


def roll_back(cfg: sys_config.Config, copy: Path, today: str) -> str:
    """The promoted bin set aside (bin.rejected-…, then the trash), the dated copy back as bin. '' or why."""
    live = prod(cfg) / "bin"
    rejected = live.parent / f"bin.rejected-{today}"
    n = 1
    while rejected.exists():
        n += 1
        rejected = live.parent / f"bin.rejected-{today}-{n}"
    try:
        os.rename(live, rejected)
        os.rename(copy, live)
    except OSError as e:
        return f"{type(e).__name__}: {e}"
    trash(rejected)
    return ""


def tidy(cfg: sys_config.Config) -> list[str]:
    """The last KEEP dated copies kept, the older ones to the trash: what was moved (bin.previous is not dated)."""
    base = prod(cfg)
    dated = sorted(p for p in base.iterdir() if p.is_dir() and DATED.match(p.name)) if base.is_dir() else []
    moved = []
    for p in dated[:-KEEP] if len(dated) > KEEP else []:
        why = trash(p)
        if why:
            sys_log.get_logger("llama").warning("llama update: %s", why)
        else:
            moved.append(p.name)
    return moved


def status(cfg: sys_config.Config) -> dict:
    st = load(cfg)
    return {"enabled": bool(cfg["AURORA_LLAMA_UPDATE"]), "tolerance_pct": float(cfg["AURORA_LLAMA_UPDATE_TOLERANCE_PCT"]),
            "checked": st.get("checked"), "current": st.get("current") or {}, "latest": st.get("latest") or {},
            "candidate": st.get("candidate") or {}, "last": st.get("last") or {}, "missing": missing(cfg),
            "dated": sorted(p.name for p in prod(cfg).iterdir() if DATED.match(p.name)) if prod(cfg).is_dir() else []}


def tick(cfg: sys_config.Config, busy=lambda: None, tell=None, now: float | None = None, force: bool = False) -> dict:
    """One look (see the module's text). `busy()`: why a trial now would lose something (None = it may run);
    `tell(event, payload)`: the owner's notification."""
    if not cfg["AURORA_LLAMA_UPDATE"]:
        return {"status": "off"}
    if not _lock.acquire(blocking=False):
        return {"status": "running"}
    try:
        return _tick(cfg, busy, tell or (lambda ev, p: None), now or time.time(), force)
    finally:
        _lock.release()


def _tick(cfg, busy, tell, now: float, force: bool) -> dict:
    st = load(cfg)
    cand = st.get("candidate") or {}
    if cand.get("phase") == "building" and not _building:      # a restart cut the build: built again below
        cand["phase"], force = "interrupted", True
    if cand.get("phase") == "built":
        from . import sys_llama_swap
        return sys_llama_swap.attempt(cfg, st, busy, tell, now)
    if not (force or due(st, now)):
        return {"status": "not_due"}
    why = missing(cfg)
    st["checked"] = now
    if why:
        st["error"] = why
        save(cfg, st)
        return {"status": "not_possible", "why": why}
    cur = current(cfg, st)                                     # before any checkout moves HEAD
    if cur and not (st.get("current") or {}).get("commit"):
        st["current"] = {"commit": cur}
    try:
        sha, date = fetch(cfg)
    except OSError as e:
        st["error"] = str(e)[:300]
        save(cfg, st)
        return {"status": "unreachable", "why": st["error"]}
    st.pop("error", None)
    st["latest"] = {"commit": sha, "date": date}
    if _same(cur, sha):
        save(cfg, st)
        return {"status": "up_to_date", "commit": sha[:9]}
    # C1063: a commit kept out stays out; one that failed to build is tried again only when asked by hand (force: the
    # owner's check), never by the periodic tick — a fault of Aurora's own (the copy) must not bar a release for good
    if cand.get("commit") == sha and (cand.get("phase") == "kept" or (cand.get("phase") == "failed" and not force)):
        save(cfg, st)
        return {"status": "known", "candidate": cand}
    cand = {"commit": sha, "date": date, "from": cur, "phase": "building", "started": now, "attempts": 0}
    st["candidate"] = cand
    save(cfg, st)
    log = sys_log.get_logger("llama")
    log.info("llama update: building %s (current %s), %d jobs, low priority", sha[:9], cur[:9] or "?", JOBS)
    t0 = time.time()
    try:
        why = build(cfg, sha)
    except Exception as e:                             # noqa: BLE001 — C1063: whatever breaks, the candidate ends
        why = f"{type(e).__name__}: {str(e)[-300:]}"   # as failed, so the next minute does not build it again
    cand["build_s"] = round(time.time() - t0)
    if why:
        cand.update(phase="failed", why=[why])
        st["last"] = {"at": now, "verdict": "build_failed", "commit": sha, "why": [why]}
        save(cfg, st)
        log.warning("llama update: %s not built: %s", sha[:9], why)
        tell("engine.kept", {"text": _t(f"llama.cpp {sha[:9]}: compilazione non riuscita, resta {cur[:9]} — {why}",
                                        f"llama.cpp {sha[:9]}: build failed, {cur[:9]} stays — {why}")[:300]})
        return {"status": "build_failed", "why": why}
    cand["phase"] = "built"
    save(cfg, st)
    log.info("llama update: %s built in %d s; the trial waits for a quiet moment", sha[:9], cand["build_s"])
    from . import sys_llama_swap
    return sys_llama_swap.attempt(cfg, st, busy, tell, now)


if __name__ == "__main__":                                     # python -m aurora.sys_llama_update: the state
    print(json.dumps(status(sys_config.get()), indent=1, ensure_ascii=False))
