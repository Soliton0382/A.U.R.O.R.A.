# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🛡️ N195: the owner's «yes» to a package update that closes a known vulnerability (sys_cve found it and told).

    .venv/bin/python sys/core/script/sys_venv_cve.py             # prepare, try in a copy, install only if all passes
    .venv/bin/python sys/core/script/sys_venv_cve.py --plan      # only say what would change
    .venv/bin/python sys/core/script/sys_venv_cve.py --rollback  # back to the lock before the last update

1 ask OSV again (the lock's names and versions only); nothing found = nothing done.
2 keep requirements.txt and requirements.lock aside (~/.cache/aurora/venv-cve/), raise only the vulnerable packages
  (their pin in requirements.txt when pinned there) and make the lock again with uv and hashes (--upgrade-package).
3 a trial copy of the .venv in a temporary folder with that lock (uv: hardlinks from its cache), the full suite run
  with it (as publish does, the GPU tests apart).
4 the suite green: the real .venv brought to the new lock by sys_venv_sync (umask, hashes, modes); red or any step
  failed: the two files put back as they were, the reason said, the real .venv untouched.
Run as the owner (the .venv and the lock are the owner's code, C556). Then: restart the services when the GPU is free."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(os.environ.get("INSTALL_ROOT") or Path(__file__).resolve().parents[3])   # C1116: run from the copy
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aurora import sys_cve  # noqa: E402

KEEP = Path.home() / ".cache" / "aurora" / "venv-cve"
SUITE_S = 3600


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def bump(req_text: str, fixes: dict[str, str]) -> str:
    """requirements.txt with `name==old` → `name==fix` for the packages pinned there (others untouched)."""
    def one(m: re.Match) -> str:
        n = norm(m.group(1))
        return f"{m.group(1)}=={fixes[n]}" if n in fixes else m.group(0)
    return re.sub(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==([^\s;#]+)", one, req_text, flags=re.M)


def vpy(venv: Path) -> Path:
    """A venv's interpreter, the system's way (Scripts\\python.exe on Windows: the ports)."""
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def uv() -> str:
    found = shutil.which("uv") or str(Path.home() / ".local" / "bin" / "uv")
    if not Path(found).is_file():
        raise SystemExit("uv not found: it makes the lock with hashes (https://docs.astral.sh/uv/)")
    return found


def default_run(cmd: list[str], cwd: Path | None = None, timeout: float = 900, env: dict | None = None) -> int:
    print("  $", " ".join(cmd[:6]) + (" …" if len(cmd) > 6 else ""), flush=True)
    return subprocess.run(cmd, cwd=cwd, timeout=timeout, env=env).returncode


def update(root: Path, found: list[dict], run=default_run, keep: Path = KEEP) -> dict:
    """Steps 2–4 for `found` (sys_cve.scan's list); {"ok", "changed" | "why"}."""
    fixes = {f["name"]: f["fix"] for f in found if f.get("ready")}     # only a fix that can be downloaded now
    if not fixes:
        return {"ok": True, "changed": {}, "waiting": [f["name"] for f in found]}
    req, lock = root / "requirements.txt", root / "requirements.lock"
    keep.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    saved = {p: keep / f"{p.name}.{stamp}" for p in (req, lock)}
    for p, s in saved.items():
        shutil.copy2(p, s)
    (keep / "last.json").write_text(json.dumps({"stamp": stamp, "fixes": fixes}), encoding="utf-8")

    def back(why: str) -> dict:
        for p, s in saved.items():
            shutil.copy2(s, p)
        return {"ok": False, "why": why}

    py = vpy(root / ".venv")
    req.write_text(bump(req.read_text(encoding="utf-8"), fixes), encoding="utf-8")
    up = [a for n, v in fixes.items() for a in ("--upgrade-package", f"{n}=={v}")]
    if run([uv(), "pip", "compile", "requirements.txt", "--generate-hashes", "-o", "requirements.lock",
            "--python", str(py), *up], cwd=root) != 0:
        return back("the new lock could not be made (a conflict between packages)")
    now = sys_cve.pins(lock.read_text(encoding="utf-8"))
    short = [n for n, v in fixes.items() if sys_cve._version_key(now.get(n, "0")) < sys_cve._version_key(v)]
    if short:
        return back("the lock did not reach the fixed version for: " + ", ".join(short))
    before = sys_cve.pins(saved[lock].read_text(encoding="utf-8"))
    changed = {n: f"{before.get(n)} → {v}" for n, v in now.items() if before.get(n) != v}
    with tempfile.TemporaryDirectory(prefix="aurora-venv-cve-") as tmp:
        venv = Path(tmp) / "venv"
        tpy = vpy(venv)
        if run([uv(), "venv", str(venv), "--python", str(py)], cwd=root) != 0 or \
                run([uv(), "pip", "install", "--require-hashes", "-r", str(lock), "--python", str(tpy)], cwd=root,
                    timeout=3600) != 0:
            return back("the trial copy could not be installed")
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        if run([str(tpy), "-m", "pytest", "-q", "-p", "no:randomly", "tests", "--ignore=tests/test_models_gpu.py"],
               cwd=root / "sys" / "core", timeout=SUITE_S, env=env) != 0:
            return back("the full suite failed with the new packages (see above)")
    if run([str(py), str(root / "sys" / "core" / "script" / "sys_venv_sync.py")], cwd=root, timeout=3600) != 0:
        return back("the real .venv could not be brought to the new lock (sys_venv_sync)")
    return {"ok": True, "changed": changed, "waiting": [f["name"] for f in found if not f.get("ready")]}


def rollback(root: Path, run=default_run, keep: Path = KEEP) -> dict:
    try:
        stamp = json.loads((keep / "last.json").read_text(encoding="utf-8"))["stamp"]
    except (OSError, ValueError, KeyError):
        return {"ok": False, "why": "no previous update kept"}
    for name in ("requirements.txt", "requirements.lock"):
        shutil.copy2(keep / f"{name}.{stamp}", root / name)
    py = vpy(root / ".venv")
    ok = run([str(py), str(root / "sys" / "core" / "script" / "sys_venv_sync.py")], cwd=root, timeout=3600) == 0
    return {"ok": ok, "back_to": stamp}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--rollback", action="store_true")
    ap.add_argument("--waiting-ignores", action="store_true",
                    help="print pip-audit's --ignore-vuln for the vulnerabilities with no downloadable fix (publish)")
    a = ap.parse_args()
    if a.rollback:
        out = rollback(ROOT)
    else:
        import httpx
        found = sys_cve.scan((ROOT / "requirements.lock").read_text(encoding="utf-8"),
                             lambda u, j: httpx.post(u, json=j, timeout=30).raise_for_status().json(),
                             lambda u: httpx.get(u, timeout=30).raise_for_status().json())
        if a.waiting_ignores:                        # stdout is read by dev_publish.sh: the arguments only
            print(" ".join(sys_cve.waiting_ignores(found)))
            return 0
        if not found:
            print("✓ no known vulnerability in requirements.lock: nothing to do")
            return 0
        for f in found:
            how = f"→ {f['fix']}" if f["ready"] else (f"→ {f['fix']} announced, not downloadable yet" if f["fix"]
                                                      else "no fix published yet")
            print(f"  {f['name']} {f['version']} {how}  ({', '.join(f['ids'][:3])})"
                  + ("" if f["ready"] else "  — waits: checked again every day, nothing stopped"))
        if a.plan:
            return 0
        out = update(ROOT, found)
    print(("✓ " if out["ok"] else "✗ ") + json.dumps(out, ensure_ascii=False))
    if out["ok"]:
        print("  restart the services when the GPU is free, so they load the new packages")
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
