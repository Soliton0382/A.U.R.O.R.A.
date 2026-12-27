# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📐 The OpenSCAD side of «Progetta da foto» (ROADMAP N189 F1; prt_design keeps the designs and their versions).

    check(code)                 the code refused when it reads files (include, use, import, surface) or is too long
    params(code)                its named dimensions: top-level lines `name = number; // what it is`
    with_params(code, values)   the same code with some of those numbers changed (no model involved)
    build(code, folder, cfg)    model.scad → model.stl with OpenSCAD in a cage of its own (bwrap: no network, the
                                homes and Aurora's folders hidden, only `folder` writable), a time limit, a memory
                                limit, no core dump,
                                then preview.png (prt_thumb: Aurora's own drawing, no display) and the size in mm
    design(llm, …)              the designer: the user's measures and what the photos show → assumptions + code;
                                one repair round when OpenSCAD refuses the code; always from the measures, the
                                corrections given as words (C1149)
    verify(stl, code)           the designer's `// CHECK …` lines against the mesh (prt_design_check: the size, each
                                hole's and slot's opening and measures, each pocket's depth — F2)
    designed(designers, base)   tries until the checks hold: the local model up to 3 times, then the cloud's
                                (masked; never a photo) — C1149

The code is written by the local model, so it is run as untrusted: OpenSCAD has no way to run a program, but it can
read files (include/use/import/surface) — refused before it runs, and the run caged (where bwrap starts) with a
minimal environment. The photos are read by the local model only (a picture cannot be masked: mdl_router).
"""
from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from .prt_design_check import checks, verify   # noqa: F401 — the checks live there (F2)

MOST_CODE = 40_000                      # characters of OpenSCAD (the two cases done by hand: under 6 000)
TIMEOUT = 180                           # seconds for one OpenSCAD run (CGAL on a hull/minkowski can be slow)
MEMORY = 3 * 2**30                      # bytes of address space for that run
PREVIEW = 512                           # px of the preview's side
FILES = re.compile(r"\b(?:include|use)\s*<|\b(?:import|surface)\s*\(")
BARE = re.compile(r"\b(?:include|use)\s*<|\b(?:import|surface)\b")   # on the code without its comments (C1151)
MOST_OUTPUT = 64 * 2**20                # bytes of any file OpenSCAD writes: the STL, its messages (C1152, C1153)
_builds = threading.BoundedSemaphore(2)   # OpenSCAD runs at once on the machine (C1153)
PARAM = re.compile(r"^([A-Za-z_]\w{0,40})\s*=\s*(-?\d+(?:\.\d+)?)\s*;[ \t]*(?://[ \t]*(.*))?$")
BLOCK = re.compile(r"```(?:openscad|scad)?[ \t]*\n(.*?)```", re.S)


class Refused(ValueError):
    """The code cannot be built: it reads files, is too long or empty, or OpenSCAD refused it."""


def check(code: str) -> str:
    code = str(code or "").replace("\r\n", "\n").strip()
    if not code:
        raise Refused("no OpenSCAD code")
    if len(code) > MOST_CODE:
        raise Refused(f"OpenSCAD code of at most {MOST_CODE} characters")
    hit = FILES.search(code) or BARE.search(_bare(code))
    if hit:
        raise Refused(f"the code reads files ({hit.group(0).strip()}…): include, use, import and surface are not "
                      "allowed")
    return code + "\n"


def _bare(code: str) -> str:
    """The code without its comments, strings kept (C1151: OpenSCAD reads `import/**/("…")` as an import; a comment
    marker inside a string is not a comment)."""
    out, i, n = [], 0, len(code)
    while i < n:
        ch = code[i]
        if ch == '"':
            j = i + 1
            while j < n and code[j] != '"':
                j += 2 if code[j] == "\\" else 1
            out.append(code[i:j + 1])
            i = j + 1
        elif code.startswith("//", i):
            j = code.find("\n", i)
            i = n if j < 0 else j
            out.append(" ")
        elif code.startswith("/*", i):
            j = code.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def params(code: str) -> list[dict]:
    """The named dimensions: lines at the top level (no indent) `name = number;`, with their comment."""
    out, seen = [], set()
    for ln in str(code or "").splitlines():
        m = PARAM.match(ln)
        if m and m.group(1) not in seen and not m.group(1).startswith("$"):
            seen.add(m.group(1))
            out.append({"name": m.group(1), "value": float(m.group(2)), "note": (m.group(3) or "").strip()[:160]})
    return out


def with_params(code: str, values: dict) -> str:
    """The code with those dimensions changed, each in its own line; an unknown name or a bad number refused."""
    known = {p["name"] for p in params(code)}
    clean = {}
    for k, v in (values or {}).items():
        if k not in known:
            raise Refused(f"no dimension named {k}")
        try:
            f = float(v)
        except (TypeError, ValueError):
            raise Refused(f"{k}: a number") from None
        if not math.isfinite(f) or abs(f) > 10_000:
            raise Refused(f"{k}: a number between -10000 and 10000")
        clean[k] = f
    lines, done = [], set()
    for ln in code.splitlines():
        m = PARAM.match(ln)
        if m and m.group(1) in clean and m.group(1) not in done:
            done.add(m.group(1))
            note = f" // {m.group(3).strip()}" if m.group(3) else ""
            ln = f"{m.group(1)} = {clean[m.group(1)]:g};{note}"
        lines.append(ln)
    return "\n".join(lines) + "\n"


def openscad() -> str:
    found = shutil.which("openscad")
    if not found:
        raise Refused("OpenSCAD is not installed on this machine (apt install openscad · brew install openscad)")
    return found


def _limits() -> None:
    """In the child: no core dump, a memory ceiling (C858: a crash never reaches the desktop's crash reporter)."""
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MOST_OUTPUT, MOST_OUTPUT))   # C1152/C1153: no file past it
    import signal                                       # C1167: past it a write error, not SIGXFSZ (a «crash» on the
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)       # desktop); OpenSCAD fails and says so


_CODE_ROOT = Path(__file__).resolve().parents[3]
_cage_ok: dict[str, bool] = {}


def _cage(folder: Path, cfg=None) -> list[str] | None:
    """A cage of its own, like prj_browse's for git: no network, the homes, Aurora's code, folder and state hidden,
    only the version's folder writable. None where no cage starts (a port, a container): then the check above and
    the limits alone."""
    from . import plg_sandbox, prj_run
    bwrap = plg_sandbox.bwrap()
    if not bwrap or os.name == "nt":
        return None
    args = [bwrap, "--die-with-parent", "--new-session", "--unshare-all", "--ro-bind", "/", "/", "--dev", "/dev",
            "--proc", "/proc", "--tmpfs", "/tmp"]
    hide = ["/home", "/root", "/mnt", "/media", "/srv", "/run", "/etc/aurora", "/sys/fs/cgroup", str(_CODE_ROOT)]
    if cfg is not None:
        hide += [str((cfg.base or cfg).root), str(cfg.path("AURORA_STATUS_DIR"))]
    for hidden in dict.fromkeys(hide):
        if hidden != "/" and Path(hidden).is_dir():
            args += ["--tmpfs", hidden]
    args += prj_run.group_hiding((_CODE_ROOT.resolve(), folder.resolve()))
    args += ["--bind", str(folder), str(folder), "--clearenv", "--setenv", "PATH", "/usr/bin:/bin",
             "--setenv", "HOME", "/tmp", "--setenv", "LANG", "C.UTF-8", "--chdir", str(folder), "--"]
    if "ok" not in _cage_ok:                              # once per process: does a cage start here at all
        try:
            _cage_ok["ok"] = subprocess.run([*args, openscad(), "--version"], capture_output=True,
                                            timeout=20).returncode == 0
        except (OSError, subprocess.SubprocessError):
            _cage_ok["ok"] = False
    return args if _cage_ok["ok"] else None


def build(code: str, folder: Path, cfg=None, trusted: bool = False) -> dict:
    """model.scad, model.stl and preview.png in `folder`; the size and the triangles. Refused: OpenSCAD's errors.
    `cfg`: the installation, whose folder and state the cage hides too. `trusted`: Aurora's own code (prt_design_fit's
    slice, which imports the version's STL from `folder`), never the model's."""
    from . import prt_thumb                             # its logger reads the configuration: imported late
    code = (str(code).strip() + "\n") if trusted else check(code)
    folder.mkdir(parents=True, exist_ok=True)
    scad, stl = folder / "model.scad", folder / "model.stl"
    scad.write_text(code, encoding="utf-8")
    stl.unlink(missing_ok=True)
    posix = os.name != "nt"
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(folder), "LANG": "C.UTF-8"}
    cage = _cage(folder, cfg) or []
    import tempfile
    # C1152: its messages into a file (the size limit holds there too), only the tail read — never an endless pipe
    with _builds, tempfile.TemporaryFile() as err:
        try:
            # C1167: a binary STL, about a fifth of the text one: the 64 MB ceiling holds 1.3 M triangles
            r = subprocess.run([*cage, openscad(), "--export-format", "binstl", "-o", stl.name, scad.name],
                               cwd=folder, env=env,
                               stdout=subprocess.DEVNULL, stderr=err, timeout=TIMEOUT, stdin=subprocess.DEVNULL,
                               preexec_fn=_limits if posix else None)
        except subprocess.TimeoutExpired:
            raise Refused(f"OpenSCAD took more than {TIMEOUT} s: simplify the shape (fewer hull/minkowski, lower "
                          "$fn)") from None
        told = err.seek(0, 2)
        err.seek(max(0, told - 65536))
        said = err.read().decode("utf-8", "replace").splitlines()
    # C1169: with SIGXFSZ ignored (C1167) a flood of messages no longer kills OpenSCAD — its writes past the ceiling
    # just fail and the build may end «well»: the messages' file at the ceiling is the sign
    if told >= MOST_OUTPUT:
        raise Refused(f"OpenSCAD wrote {MOST_OUTPUT // 2**20} MB of messages or more (echo in a loop?): stopped")
    if stl.is_file() and stl.stat().st_size >= MOST_OUTPUT:
        raise Refused(f"the part is too detailed (an STL of {MOST_OUTPUT // 2**20} MB or more): lower $fn or "
                      "simplify")
    errors = [ln for ln in said if "ERROR" in ln]
    if r.returncode or errors or not stl.is_file() or stl.stat().st_size < 100:
        raise Refused("OpenSCAD: " + " | ".join(errors or said[-3:] or ["no geometry"])[:800])
    tris = prt_thumb.triangles(stl)
    lo, hi = tris.reshape(-1, 3).min(0), tris.reshape(-1, 3).max(0)
    (folder / "preview.png").write_bytes(prt_thumb.draw(tris, PREVIEW))
    warnings = [ln.strip()[:200] for ln in said if "WARNING" in ln][:5]
    return {"size_mm": [round(float(v), 1) for v in hi - lo], "triangles": int(len(tris)), "warnings": warnings,
            "caged": bool(cage)}


READ = """These photos show an object to reproduce or a part to design for 3D printing, often with a caliper or a
ruler on it. For each photo: what it shows, and every measure you can READ on the caliper, ruler or tape (the number
and what it measures). Never guess a number you cannot read: say «not readable». Plain list, in {lang}."""

DESIGN = """You design one part for FDM 3D printing, in OpenSCAD, from the user's own measures.
Rules:
1. Start the file with every dimension as a named parameter, one per line at the top level, exactly
   `name = number; // what it is (mm)` — the numbers from the user's measures; a dimension they did not give is
   a reasonable value with `// ASSUMED` in its comment.
2. Then the modules and the part, in mm, built only from those parameters; $fn = 64 for round shapes; the part
   placed to print: its largest flat face on z = 0, no overhang above 50° when it can be avoided.
3. Only OpenSCAD's own shapes and operations (cube, cylinder, sphere, polygon, linear_extrude, rotate_extrude,
   hull, minkowski, offset, union, difference, intersection, translate, rotate, mirror, for). NEVER include, use,
   import or surface: no files.
4. Holes and fits: a hole, slot or pocket is SUBTRACTED — difference() {{ body; holes; }} with each cutter 1 mm
   longer on both sides (translate z -1, height + 2) — never left beside the body in a union; +0.3 mm clearance
   on a diameter unless the user says otherwise; walls at least 1.2 mm. Exactly ONE top-level object.
5. End the file with what Aurora must find in the printed geometry, numbers only (C1149: she checks them on the mesh):
   `// CHECK size X Y Z` — the part's overall size in mm, as placed to print (one line, always);
   `// CHECK hole D AXIS X Y Z` — one line per through hole: D its diameter with the clearance, AXIS the direction
   it goes through (z = vertical, as placed to print), X Y Z a point of its centre line in the printed position;
   `// CHECK slot W L AXIS X Y Z` — one line per through slot closed on every side: W × L its size across the axis,
   X Y Z a point of its centre line;
   `// CHECK pocket DEPTH X Y` — one line per blind pocket open at the top: its depth from the part's top, X Y a
   point of its floor. Aurora measures every one: give the real numbers of YOUR file.
Reply with: the assumptions you made, as a short list in {lang}; then the whole file in ONE ```openscad block."""

LANGS = {"it": "Italian", "en": "English"}
MOST_TRIES = 3                          # the local designer's tries before the cloud's (C1149)


def language(lang: str) -> str:
    """C1148: the name, never the code — «in it» was read as a pronoun and the notes came back in English."""
    return LANGS.get(str(lang or "").lower()[:2], "English")


def reply(text: str) -> tuple[str, str]:
    """(notes, code) out of the designer's answer: the last ```openscad block and the words before it."""
    text = str(text or "")
    blocks = list(BLOCK.finditer(text))
    if not blocks:
        raise Refused("the designer gave no ```openscad block")
    last = blocks[-1]
    return text[:last.start()].strip()[:3000], last.group(1)


def read_photos(llm, photos: list[tuple[str, bytes]], lang: str) -> str:
    """What the photos show and the measures readable on them; '' with no photo."""
    if not photos:
        return ""
    return llm.see_many(photos, READ.format(lang=language(lang)), max_tokens=1600).strip()[:4000]


def design(llm, folder: Path, *, measures: str, reading: str, lang: str, request: str = "", feedback: str = "",
           cfg=None) -> dict:
    """The designer's file built in `folder`: {notes, code, size_mm, …}; one repair round on OpenSCAD's refusal.
    Always from the measures (C1149: from the old file the local model kept the wrong body beside the new one):
    `request` holds the corrections and the last version's values, `feedback` what Aurora's check found wrong."""
    system = DESIGN.format(lang=language(lang))
    user = f"## The user's measures and description\n{measures.strip() or '(none written)'}\n"
    if reading:
        user += f"\n## What the photos show (read by a vision model: trust the user's written measures first)\n{reading}\n"
    if request.strip():
        user += f"\n## Also asked\n{request.strip()}\n"
    if feedback.strip():
        user += f"\n## Your last try was built and checked: wrong\n{feedback.strip()}\nWrite the file again.\n"
    notes, code = reply(llm.complete(system, user, 6000).answer)
    try:
        built = build(code, folder, cfg)
    except Refused as e:
        fix = (f"{user}\n## Your file\n```openscad\n{code}```\n\n## OpenSCAD refused it\n{e}\n"
               "Correct the file; reply in the same form.")
        notes, code = reply(llm.complete(system, fix, 6000).answer)
        built = build(code, folder, cfg)
        built["repaired"] = str(e)[:400]
    return {"notes": notes, "code": check(code), **built}


def required_checks(code: str, required: list[str]) -> str:
    """C1157: the CHECK lines Aurora holds the part to — `required` first (a lightened version keeps its base's:
    the designer dropped a slot and a pocket with their lines and passed), then the designer's own not already there."""
    have = {" ".join(r.split()).lower() for r in required}
    own = [ln for ln in code.splitlines() if ln.strip().upper().startswith("// CHECK")
           and " ".join(ln.split()).lower() not in have]
    return "\n".join([*required, *own]) + "\n"


def designed(designers: list[tuple[str, object]], base: Path, required: list[str] | None = None, extra=None,
             **kw) -> dict:
    """C1149: tries until the CHECKs hold — each designer (name, model) in turn; the first whose part passes wins,
    else the try with the fewest failures, marked not verified. The tries are built beside `base` (base.try<k>);
    the kept one becomes `base`, the others go. C1157: `required` CHECK lines held whatever the designer writes;
    `extra(folder)` more checks of Aurora's own (a lighter part: its weight)."""
    tries, feedback, made = [], "", 0
    for k, (name, llm) in enumerate(designers, 1):
        made = k
        folder = base.with_name(f"{base.name}.try{k}")
        try:
            got = design(llm, folder, feedback=feedback, **kw)
        except Refused as e:
            feedback = f"OpenSCAD refused it: {e}"
            shutil.rmtree(folder, ignore_errors=True)
            continue
        got["checks"] = verify(folder / "model.stl", required_checks(got["code"], required or []))
        if extra is not None:
            got["checks"] += extra(folder)
        got |= {"designer": name, "folder": folder}
        tries.append(got)
        bad = [c for c in got["checks"] if not c["ok"]]
        if not bad:
            break
        feedback = "\n".join(f"- {c['what']}: {c['said']}" for c in bad)
    if not tries:
        raise Refused(f"no try could be built ({feedback})")
    best = min(tries, key=lambda t: sum(not c["ok"] for c in t["checks"]))
    for t in tries:
        if t is not best:
            shutil.rmtree(t["folder"], ignore_errors=True)
    shutil.rmtree(base, ignore_errors=True)
    os.replace(best.pop("folder"), base)
    best |= {"verified": all(c["ok"] for c in best["checks"]), "tries": made}
    return best
