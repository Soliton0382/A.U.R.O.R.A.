# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📦 A project packaged for publishing with one button (N148; owner, 20 Nov: «un pulsante che esegue tutto fino al
bundle in automatico… molto meglio che i comandi da terminale»).

The steps of the guide (prj_gitguide) run for the user, in the project's cage (prj_run.cage: no network, only the
project's folder writable, its .git too — C675 — while Aurora runs no git on projects, C674): a repository made if
there is none, the author set if the user gives one (or none is set yet), every change committed with the user's
message, and the whole history written to aurora.bundle — data only, no configuration, no hooks — which the page
offers to download. The push is the user's, from their own computer, after reviewing it. Aurora's GitHub token is
never involved, and nothing runs on the host but bubblewrap.
"""
from __future__ import annotations

import os
import stat
import subprocess
import threading
from pathlib import Path

from . import prj_gitguide, prj_run, prj_safeio, sys_config

BUNDLE = prj_gitguide.BUNDLE
TIMEOUT_S = 180
# C1190 (31 Dec, a disk at 99 %: rimbalzo-lqc/.git had grown to 26 GB of resume checkpoints, tables and video montages,
# all taken by `git add -A`): a file larger than this stays on disk and out of the history (the page is told which);
# the largest file a project needs in its history, a published package zip, measured at 114 MB.
MAX_FILE_B = 150 * 1024 * 1024
# resume states never enter a project's history (.git/info/exclude: Aurora's own, not the user's .gitignore);
# a checkpoint's name contains «ckpt» by the physics rules (REV-073-13); ledgers (.jsonl, .json) stay in
EXCLUDE = ("*ckpt*.pkl", "*ckpt*.pkl.tmp", "*ckpt*.npz", "*ckpt*.npy", "*ckpt*.pt", "*_ckpt_state/")
# loose objects past this count: the history is repacked after the save, outside the save's 180 s, so an
# automatic gc is never killed halfway (24 974 loose objects, 13.5 GiB, were found)
GC_LOOSE = 2000
GC_TIMEOUT_S = 3600
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


class PackageError(Exception):
    pass


# The script run in the cage. Values come through the environment (never into the command line): AUR_MSG, AUR_NAME,
# AUR_EMAIL (the user's, may be empty), AUR_DEF_NAME, AUR_DEF_EMAIL (used only when the repository has no author yet).
# The bundle is written under a temporary name and renamed: a download never sees half a file. The bundle files are
# never committed, whatever .gitignore says.
# C692: the system's git and bash by absolute path, and a PATH without the project's .venv (a wheel's «git» there ran
# as the user's commit): nothing the agent installed runs in the user's own publishing.
GIT, BASH, MV, WC = "/usr/bin/git", "/bin/bash", "/bin/mv", "/usr/bin/wc"
USER_PATH = "/usr/bin:/bin"
_PREPARE = r"""set -e
G=/usr/bin/git
[ -d .git ] || $G init -q -b main
[ -z "$AUR_NAME" ] || $G config user.name "$AUR_NAME"
[ -z "$AUR_EMAIL" ] || $G config user.email "$AUR_EMAIL"
$G config user.name >/dev/null || $G config user.name "$AUR_DEF_NAME"
$G config user.email >/dev/null || $G config user.email "$AUR_DEF_EMAIL"
$G config gc.auto 0
/bin/mkdir -p .git/info
for p in $AUR_EXCLUDE; do /bin/grep -qxF -- "$p" .git/info/exclude 2>/dev/null || echo "$p" >> .git/info/exclude; done
$G add -A
$G rm --cached -q --ignore-unmatch -- aurora.bundle aurora.bundle.part
$G diff --cached --name-only -z --diff-filter=AM | while IFS= read -r -d '' f; do
  s=$(/usr/bin/stat -c %s -- "$f" 2>/dev/null || echo 0)
  [ "$s" -gt "$AUR_MAXB" ] || continue
  if $G rev-parse -q --verify HEAD >/dev/null; then $G reset -q -- "$f"; else $G rm --cached -q -- "$f"; fi
  echo "@@big $s $f"
done
if $G diff --cached --quiet; then echo "@@nochange"; else $G commit -q -m "$AUR_MSG"; echo "@@commit"; fi
$G rev-parse -q --verify HEAD >/dev/null || { echo "@@empty"; exit 3; }
echo "@@loose $($G count-objects | /usr/bin/cut -d' ' -f1)"
[ -n "$AUR_BUNDLE" ] || exit 0
$G bundle create -q aurora.bundle.part --branches
/bin/mv -f aurora.bundle.part aurora.bundle
"""

_STATUS = r"""[ -d .git ] || { echo "@@norepo"; exit 0; }
G=/usr/bin/git
echo "@@name $($G config user.name || true)"
echo "@@email $($G config user.email || true)"
$G log --branches -8 --format='@@log %h %cs %s' 2>/dev/null || true
echo "@@dirty $($G status --porcelain -- . ':(exclude)aurora.bundle' ':(exclude)aurora.bundle.part' 2>/dev/null | /usr/bin/wc -l)"
"""


def user_cage(args: list[str]) -> list[str]:
    """A cage of prj_run made the user's (C692): PATH without the project's .venv (nor Aurora's), bash by its path."""
    args = list(args)
    i = args.index("PATH") + 1
    args[i] = USER_PATH
    if len(args) >= 4 and args[-4] == "--" and args[-3] == "bash":
        args[-3] = BASH
    return args


def _run(cfg: sys_config.Config, project: Path, script: str, env: dict[str, str], writable: bool) -> tuple[int, str]:
    args = user_cage(prj_run.cage(cfg, project, script, readonly=not writable, git_writable=writable))
    extra: list[str] = []
    for k, v in env.items():
        extra += ["--setenv", k, v]
    args = args[:-4] + extra + args[-4:]                  # before «-- bash -c script»
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise PackageError(f"git took more than {TIMEOUT_S} s: stopped") from None
    return r.returncode, (r.stdout + ("\n" + r.stderr if r.stderr else ""))


def _bundle_info(project: Path) -> dict | None:
    """Size and modification time of the project's aurora.bundle, opened without following a link; None if absent."""
    try:
        fd = prj_safeio.open_in(project, BUNDLE, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except (OSError, ValueError):
        return None
    try:
        st = os.fstat(fd)
        return {"size": st.st_size, "mtime": int(st.st_mtime)} if stat.S_ISREG(st.st_mode) else None
    finally:
        os.close(fd)


def status(cfg: sys_config.Config, name: str) -> dict:
    """What the page shows: the author git will sign with, the last commits, uncommitted changes, the bundle."""
    project = prj_run.project_dir(cfg, name)
    out = {"repo": False, "name": "", "email": "", "commits": [], "dirty": 0, "bundle": _bundle_info(project),
           "enabled": True}
    code, text = _run(cfg, project, _STATUS, {}, writable=False)
    for line in text.splitlines():
        if line.startswith("@@name "):
            out["repo"], out["name"] = True, line[7:].strip()
        elif line.startswith("@@email "):
            out["email"] = line[8:].strip()
        elif line.startswith("@@log "):
            out["commits"].append(line[6:].strip())
        elif line.startswith("@@dirty "):
            out["dirty"] = int(line[8:].strip() or 0)
    return out


def _key(project) -> str:
    """C713: one key for a project's folder, however it is named (prj_longrun.start and prj_run use it resolved)."""
    try:
        return str(Path(project).resolve())
    except OSError:
        return str(project)


def making(project) -> bool:
    """C709: whether a package (or «Salva») of this project is being made now: its lock held."""
    with _guard:
        lock = _locks.get(_key(project))
    return bool(lock and lock.locked())


def _check_owner(project) -> None:
    """C1021: git refuses a repository whose folder belongs to another account («dubious ownership»), and then answers
    «not in a git directory» — said plainly before anything runs (a folder made outside Aurora, by a person's shell)."""
    getuid = getattr(os, "getuid", None)                # the ports: no uids on Windows
    try:
        uid = os.stat(project).st_uid
    except OSError:
        return
    if getuid is not None and uid != getuid():
        raise PackageError("this project's folder belongs to another account, and git refuses to save it there (C1021): "
                           "give the folder to Aurora's account (sudo chown -R aurora <the project's folder>), then save again")


def prepare(cfg: sys_config.Config, name: str, user: str | None, message: str, author: str = "",
            email: str = "", bundle: bool = True) -> dict:
    """Commit the project's changes and write aurora.bundle (`bundle`; without it the page's «Salva»), in its cage. ValueError for bad input; PackageError when
    git fails (its own words)."""
    message = str(message or "").strip()
    if not 1 <= len(message) <= 500:
        raise ValueError("a commit message of 1 to 500 characters")
    author, email = str(author or "").strip(), str(email or "").strip()
    for v in (author, email):
        if len(v) > 200 or any(c in v for c in "\n\r\0<>"):
            raise ValueError("author and email: one line, at most 200 characters, no < >")
    if email and "@" not in email:
        raise ValueError("the email needs an @")
    project = prj_run.project_dir(cfg, name)
    _check_owner(project)
    sources = None
    if bundle:                                            # N206: a research project's package needs its source audit
        from . import kno_sources_gate
        sources = kno_sources_gate.gate(cfg, name)
        if (refused := kno_sources_gate.refusal(sources)):
            raise PackageError(refused)
    who = user or "aurora-user"
    with _guard:
        lock = _locks.setdefault(_key(project), threading.Lock())
    if not lock.acquire(blocking=False):
        raise PackageError("a package of this project is being made: wait for it")
    try:
        from . import prj_longrun                         # C692: a run's finish could set the new .git aside
        with prj_longrun._lock:                           # C709: checked where run_in_project checks «making»
            if prj_longrun.busy(cfg, name):
                raise PackageError("a long run of this project is going: the package is made once it has ended "
                                   "(stop it, or wait for it, then press the button again)")
            if prj_run.going(project):
                raise PackageError("a command of Aurora's agent is running on this project: press the button again "
                                   "in a moment (its end sets aside a .git it did not find, C709)")
        try:
            prj_gitguide.ensure(project)                  # the guide, and the bundle kept out of .gitignore'd commits
        except (OSError, ValueError):
            pass
        code, text = _run(cfg, project, _PREPARE, {"AUR_MSG": message, "AUR_NAME": author, "AUR_EMAIL": email,
                                                   "AUR_DEF_NAME": who, "AUR_DEF_EMAIL": f"{who}@users.aurora.invalid",
                                                   "AUR_BUNDLE": "1" if bundle else "",
                                                   "AUR_MAXB": str(MAX_FILE_B), "AUR_EXCLUDE": " ".join(EXCLUDE)},
                          writable=True)
    finally:
        lock.release()
    if "@@empty" in text:
        raise PackageError("the project has no file to commit yet")
    if code != 0:
        raise PackageError("git: " + "\n".join(l for l in text.splitlines() if not l.startswith("@@"))[-1500:].strip())
    out = status(cfg, name)
    out["committed"] = "@@commit" in text
    if sources is not None:
        out["sources_audit"] = sources                    # N206: its 🔴 🟠 ⚪ said with the package, never refused
    out["skipped_big"] = big_files(text)
    loose = [int(l.split()[1]) for l in text.splitlines() if l.startswith("@@loose ") and l.split()[1].isdigit()]
    if loose and loose[0] > GC_LOOSE:
        repack_later(cfg, project)
    return out


def big_files(text: str) -> list[dict]:
    """The files kept out of this commit for their size (C1190), from the cage's «@@big size path» lines."""
    out = []
    for l in text.splitlines():
        if l.startswith("@@big "):
            parts = l.split(" ", 2)
            if len(parts) == 3 and parts[1].isdigit():
                out.append({"path": parts[2], "size": int(parts[1])})
    return out


# C1191: «git gc» rewrote the whole history into ONE pack; past the user cage's 16 GiB file limit it died (SIGXFSZ)
# and left a 16 GiB tmp_pack at every save (three in rimbalzo-lqc, 48 GiB). Now: an orphan tmp_pack older than 30 min
# is dropped (under the save's lock no gc of ours is running), only the loose objects are packed, in packs of at most
# 4 GiB, and the old packs are never rewritten (peak extra disk = the loose objects, not the whole history).
# Lowest CPU and I/O priority and 2 threads: the first run took 7 cores and froze the owner's desktop and VM.
_GC = r"""set -e
P=.git/objects/pack
/usr/bin/find "$P" -maxdepth 1 -type f -name 'tmp_pack_*' -mmin +30 -delete
/usr/bin/nice -n 19 /usr/bin/ionice -c3 /usr/bin/git -c pack.packSizeLimit=4g -c pack.threads=2 repack -d -q
"""


def repack_later(cfg: sys_config.Config, project: Path) -> None:
    """The history repacked in the background, in the same cage, with its own time (C1190): one at a time per
    project, under the save's lock so a save never meets a half-done gc."""
    key = _key(project)
    with _guard:
        lock = _locks.setdefault(key, threading.Lock())

    def run():
        if not lock.acquire(blocking=False):
            return
        try:
            args = user_cage(prj_run.cage(cfg, project, _GC, readonly=False, git_writable=True))
            subprocess.run(args, capture_output=True, text=True, timeout=GC_TIMEOUT_S)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            pass
        finally:
            lock.release()
    threading.Thread(target=run, name=f"prj-gc-{project.name}", daemon=True).start()


def open_bundle(cfg: sys_config.Config, name: str) -> tuple[int, int]:
    """(file descriptor, size) of the project's aurora.bundle, opened without following a link; FileNotFoundError."""
    project = prj_run.project_dir(cfg, name)
    try:
        fd = prj_safeio.open_in(project, BUNDLE, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
    except (OSError, ValueError):
        raise FileNotFoundError(BUNDLE) from None
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise FileNotFoundError(BUNDLE)
    return fd, st.st_size
