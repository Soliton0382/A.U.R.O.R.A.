# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🖨️ The slicer's updates, checked before any switch (N180 phase C; owner, 4 Dec: «aggiornamenti automatici con
verifica di compatibilità»).

Once a week (catching up after a night off: due when a week has passed since the last check, whenever asked):
  1. the release page (prt_release): a version newer than the one root installed (prt_slice.system)?
  2. its profile sources fetched, every file checked against the tag's git tree, and Aurora's presets built BESIDE the
     current ones (sys/runtime/<slicer>/aurora-profiles/<tag>/) — the presets' names and keys compared;
  3. its bundle fetched, its SHA-256 checked against the release page, installed for the services' account ONLY
     (`flatpak install --user`: the trial copy, beside the system's; nothing the printers use changes);
  4. the same fixed models (a cube, two parts on two filaments, a tall thin column: TRIAL, invented) sliced with the
     current and the new version, the statistics compared within TOLERANCE (frozen in docs/local/PRED_N180_C.md
     before anything was measured);
  5. they agree: an Approvals card to the admin (the numbers, the keys, the release notes); they do not: kept as it
     is, the reasons said. Never a switch before the admin's yes, and the switch itself is root's step with the
     version (`sudo aurora-root install slicer --version X`, a command card): the version root installs is the one
     the services print with. When root has switched, the version joins the list of the versions known to work and
     the trial copy is removed.
Mac and Windows: no Flatpak — the check says the new version and its notes; the program is updated by its installer.
"""
from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import prt_release, prt_slice, sys_config
from .sys_lang import say as _t   # the reader's language (C955)

WEEK_S = 7 * 86400
TRIAL_CMD = ("flatpak run --user --unshare=network --filesystem={work} --command=orca-slicer "
             f"{prt_release.APP}")
# frozen before the first measure (docs/local/PRED_N180_C.md): what «agree» means between two versions
TOLERANCE = {"time_rel": 0.10, "grams_rel": 0.05, "grams_abs": 0.20, "layers_abs": 1}
NOZZLE, PROCESS = "0.4", "0.20mm Standard @Elegoo CC2 0.4 nozzle"
PLA, PLA2 = "Elegoo PLA @ECC2", "Elegoo PLA Galaxy @ECC2"
TRIAL = (  # name, [(part, dx, dy, dz, x0)], filaments, filament of each part
    ("cube", [("cube", 20, 20, 20, 0)], [PLA], [1]),
    ("two_parts", [("bar", 30, 15, 10, 0), ("block", 20, 20, 20, 40)], [PLA, PLA2], [1, 2]),
    ("tall_thin", [("column", 5, 5, 60, 0)], [PLA], [1]),
)


def box(name: str, dx: float, dy: float, dz: float, x0: float = 0.0) -> str:
    """An ASCII STL box of 12 triangles from (x0, 0, 0) to (x0 + dx, dy, dz) (the trial's models; tests/data holds
    the same bytes)."""
    c = [(x0 + i * dx, j * dy, k * dz) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
    out = [f"solid {name}"]
    for a, b, cc, d in faces:
        for t in ((a, b, cc), (a, cc, d)):
            out += ["facet normal 0 0 0", "outer loop", *(f"vertex {c[v][0]} {c[v][1]} {c[v][2]}" for v in t),
                    "endloop", "endfacet"]
    return "\n".join(out + [f"endsolid {name}", ""])


def folder(cfg: sys_config.Config) -> Path:
    d = cfg.path("AURORA_STATUS_DIR") / "slicer"
    d.mkdir(parents=True, exist_ok=True)
    return d


def runtime(cfg: sys_config.Config) -> Path:
    return cfg.root / "sys" / "runtime" / "orcaslicer"


def load(cfg: sys_config.Config) -> dict:
    try:
        d = json.loads((folder(cfg) / "update.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(cfg: sys_config.Config, state: dict) -> None:
    f = folder(cfg) / "update.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, f)


def known_good(state: dict) -> list[str]:
    """The versions known to work: measured here (prt_release.KNOWN_GOOD) and every one root switched to after a
    trial that agreed."""
    return sorted(set(prt_release.KNOWN_GOOD) | set(state.get("known_good") or []),
                  key=lambda v: tuple(int(x) for x in v.split(".")))


def due(cfg: sys_config.Config, now: float | None = None) -> bool:
    return (now or time.time()) - float(load(cfg).get("checked") or 0) > WEEK_S


def keys_diff(old: Path, new: Path) -> dict:
    """The presets of two versions compared: names gone or new per nozzle, keys gone or new, values changed.
    «ok»: nothing Aurora offers today is gone (a preset, a key)."""
    def idx(d: Path) -> dict:
        try:
            return json.loads((d / "index.json").read_text(encoding="utf-8")).get("nozzles") or {}
        except (OSError, ValueError):
            return {}

    def keys(f: Path) -> dict:
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    a, b = idx(old), idx(new)
    out = {"gone": [], "new": [], "keys_gone": {}, "keys_new": 0, "values_changed": 0}
    for noz, row in a.items():
        brow = b.get(noz)
        if brow is None:
            out["gone"].append(f"{noz} mm nozzle")
            continue
        pairs = [("machine", old / noz / "machine.json", new / noz / "machine.json")]
        for kind in ("process", "filament"):
            have, got = set(row.get(kind) or []), set(brow.get(kind) or [])
            out["gone"] += [f"{noz}/{kind}/{n}" for n in sorted(have - got)]
            out["new"] += [f"{noz}/{kind}/{n}" for n in sorted(got - have)]
            pairs += [(f"{noz}/{kind}/{n}", old / noz / kind / f"{n}.json", new / noz / kind / f"{n}.json")
                      for n in sorted(have & got)]
        for name, fa, fb in pairs:
            ka, kb = keys(fa), keys(fb)
            if ka and kb:
                if set(ka) - set(kb):
                    out["keys_gone"][name if name != "machine" else f"{noz}/machine"] = sorted(set(ka) - set(kb))
                out["keys_new"] += len(set(kb) - set(ka))
                out["values_changed"] += sum(1 for k in set(ka) & set(kb) if ka[k] != kb[k])
    out["ok"] = not out["gone"] and not out["keys_gone"]
    return out


def _view(cfg: sys_config.Config, cmd: str, profiles: Path) -> sys_config.Config:
    """The configuration with another slicer command and presets (the trial's): nothing else changes."""
    if not dataclasses.is_dataclass(cfg):                        # the API's per-request view: the real one
        cfg = sys_config.get()
    return dataclasses.replace(cfg, values={**cfg.values, "AURORA_SLICER_CMD": cmd,
                                            "AURORA_SLICER_PROFILES": str(profiles)})


def run_trial(cfg: sys_config.Config, cmd: str, profiles: Path, work: Path) -> dict:
    """Every model of TRIAL sliced with one version: {case: stats} or {case: {"error": …}}."""
    view, out = _view(cfg, cmd, profiles), {}
    for name, parts, fils, ids in TRIAL:
        d = work / name
        d.mkdir(parents=True, exist_ok=True)
        models = []
        for part, dx, dy, dz, x0 in parts:
            (d / f"{part}.stl").write_text(box(part, dx, dy, dz, x0), encoding="ascii")
            models.append(d / f"{part}.stl")
        try:
            r = prt_slice.slice_models(view, models, NOZZLE, PROCESS, fils, ids=ids, out=d / "out")
            out[name] = r["plates"][0]["stats"]
        except (prt_slice.SliceError, prt_slice.Refused, OSError) as e:
            out[name] = {"error": str(e)[:300]}
    return out


def compare(old: dict, new: dict, tol: dict = TOLERANCE) -> list[str]:
    """Why two versions' statistics do not agree (empty: they agree)."""
    why = []
    for case in old:
        a, b = old[case], new.get(case) or {"error": "not sliced"}
        if "error" in a or "error" in b:
            why.append(f"{case}: {a.get('error') or b.get('error')}")
            continue
        if abs(b["time_s"] - a["time_s"]) > tol["time_rel"] * max(a["time_s"], 1.0):
            why.append(f"{case}: time {a['time_s']:g} → {b['time_s']:g} s")
        ga = {f["id"]: f["weight_g"] for f in a.get("filaments") or []}
        gb = {f["id"]: f["weight_g"] for f in b.get("filaments") or []}
        if set(ga) != set(gb):
            why.append(f"{case}: filaments {sorted(ga)} → {sorted(gb)}")
        for k in sorted(set(ga) & set(gb)) + ["all"]:
            x, y = (a["weight_g"], b["weight_g"]) if k == "all" else (ga[k], gb[k])
            if abs(y - x) > max(tol["grams_rel"] * x, tol["grams_abs"]):
                why.append(f"{case}: {'grams' if k == 'all' else f'filament {k}'} {x:g} → {y:g} g")
        if abs(b["layers"] - a["layers"]) > tol["layers_abs"]:
            why.append(f"{case}: layers {a['layers']} → {b['layers']}")
    return why


def _run(run, cmd: list[str], timeout: float = 1800) -> tuple[int, str]:
    try:
        r = run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.returncode, ((r.stdout or "") + (r.stderr or "")).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return -1, f"{type(e).__name__}: {e}"


def trial_install(cfg: sys_config.Config, rel: dict, fetch, run) -> str:
    """The candidate for the services' account only (--user), its bundle checked first; '' or why it failed."""
    cache = Path(tempfile.mkdtemp(prefix="trial-", dir=folder(cfg)))
    try:
        bundle = prt_release.download(rel["asset"], cache, fetch)
        code, said = _run(run, ["flatpak", "install", "--user", "--noninteractive", "-y", "--reinstall", "--bundle",
                                str(bundle)])
        if code != 0:
            return f"flatpak install --user: {said[-300:]}"
        code, said = _run(run, ["flatpak", "info", "--user", prt_release.APP], 60)
        got = next((ln.split(":", 1)[1].strip() for ln in said.splitlines() if ln.strip().startswith("Version:")), "")
        return "" if got == rel["version"] else f"the trial copy says version {got or 'none'}"
    except (prt_release.ReleaseError, OSError) as e:
        return str(e)[:300]
    finally:
        shutil.rmtree(cache, ignore_errors=True)


def prepare(cfg: sys_config.Config, rel: dict, fetch) -> Path:
    """The new version's presets beside the current ones (the services' runtime folder), sources checked."""
    from . import prt_profiles
    base = runtime(cfg)
    src = base / "profiles-src" / rel["tag"]
    prt_release.sources(rel["tag"], src, fetch, local=src if src.is_dir() else None)
    out = base / "aurora-profiles" / rel["tag"] / "cc2"
    prt_profiles.build(src / prt_release.VENDOR, prt_release.PRINTERS["cc2"], out)
    return out


def check(cfg: sys_config.Config, fetch=prt_release.get, run=subprocess.run, propose=None, tell=None,
          now: float | None = None, linux: bool | None = None) -> dict:
    """One check (see the module's text). `propose(state_candidate) -> approval id`, `tell(event, payload)`."""
    state, tell = load(cfg), tell or (lambda ev, p: None)
    state["checked"] = now or time.time()
    try:
        rel = prt_release.release(None, fetch)
    except (prt_release.ReleaseError, OSError) as e:
        state["error"] = str(e)[:300]
        save(cfg, state)
        return {"status": "unreachable", "why": state["error"]}
    state.pop("error", None)
    state["latest"] = {k: rel[k] for k in ("version", "tag", "notes", "published")}
    rec = prt_slice.system()
    cur = rec["active"] if rec else None
    cand = state.get("candidate") or {}
    if cur and cand.get("version") == cur:                       # root switched: known to work, the trial copy gone
        state["known_good"] = known_good({**state, "known_good": (state.get("known_good") or []) + [cur]})
        _run(run, ["flatpak", "uninstall", "--user", "--noninteractive", "-y", prt_release.APP], 600)
        state.pop("candidate", None)
        tell("slicer.switched", {"text": _t(f"Slicer {cur} attivo per i servizi (provato e approvato).",
                                            f"Slicer {cur} active for the services (tried and approved).")})
        cand = {}
    if cur is None:
        save(cfg, state)
        return {"status": "not_installed", "latest": rel["version"]}
    if not prt_release.newer(rel["version"], cur):
        save(cfg, state)
        return {"status": "up_to_date", "active": cur}
    if cand.get("version") == rel["version"] and cand.get("verdict") in ("agree", "disagree", "by_hand"):
        save(cfg, state)
        return {"status": "known", "candidate": cand}
    cand = {"version": rel["version"], "tag": rel["tag"], "notes": rel["notes"], "from": cur,
            "sha256": rel["asset"]["sha256"]}
    linux = (os.name == "posix" and shutil.which("flatpak") is not None) if linux is None else linux
    try:
        new_presets = prepare(cfg, rel, fetch)
        cand["presets"] = str(new_presets)
        cand["keys"] = keys_diff(prt_slice.root(cfg), new_presets)
    except Exception as e:                                       # noqa: BLE001 — said in the card, nothing switched
        cand.update(verdict="failed", why=[f"presets: {str(e)[:300]}"])
    if not cand.get("verdict") and not linux:
        cand.update(verdict="by_hand", why=["no Flatpak here: update the slicer with its own installer"])
    if not cand.get("verdict"):
        why = trial_install(cfg, rel, fetch, run)
        if why:
            cand.update(verdict="failed", why=[f"trial copy: {why}"])
    if not cand.get("verdict"):
        with tempfile.TemporaryDirectory(prefix="trial-", dir=folder(cfg)) as w:
            old = run_trial(cfg, prt_slice.command(cfg), prt_slice.root(cfg), Path(w) / "old")
            new = run_trial(cfg, TRIAL_CMD, new_presets, Path(w) / "new")
        why = compare(old, new)
        if not cand["keys"]["ok"]:
            why.append(f"presets: {len(cand['keys']['gone'])} gone, keys gone in {len(cand['keys']['keys_gone'])}")
        cand.update(old=old, new=new, verdict="disagree" if why else "agree", why=why)
    cand["checked"] = time.strftime("%Y-%m-%d")
    if cand["verdict"] == "agree" and propose is not None:
        cand["approval"] = propose(cand)
    elif cand["verdict"] != "agree":
        tell("slicer.kept", {"text": f"Slicer {rel['version']}: tengo {cur} — " + "; ".join(cand["why"])[:300],
                             "notes": rel["notes"]})
    state["candidate"] = cand
    save(cfg, state)
    return {"status": cand["verdict"], "candidate": cand}


def proposal(cand: dict) -> tuple[str, str, dict, dict]:
    """The Approvals card's title, text, preview and action for a trial that agreed."""
    rows = {c: {"old": cand["old"][c], "new": cand["new"][c]} for c in cand.get("old") or {}}
    tol = (f"±{TOLERANCE['time_rel']:.0%}", f"±{TOLERANCE['grams_rel']:.0%}", f"±{TOLERANCE['layers_abs']}")
    new, changed = len(cand['keys']['new']), cand['keys']['values_changed']
    text = _t(f"Lo slicer {cand['version']} ha dato gli stessi risultati di {cand['from']} sui modelli di prova "
              f"(tempo {tol[0]}, grammi {tol[1]}, strati {tol[2]}); i preset: {new} nuovi, "
              f"{changed} valori cambiati, nessuno tolto. Approvando, ti do il comando per "
              "installarlo per i servizi (root); fino ad allora si stampa con la versione di ora.",
              f"The slicer {cand['version']} gave the same results as {cand['from']} on the test models "
              f"(time {tol[0]}, grams {tol[1]}, layers {tol[2]}); the presets: {new} new, "
              f"{changed} values changed, none removed. If you approve, I give you the command to "
              "install it for the services (root); until then printing uses the version of now.")
    return (f"🖨️ Slicer {cand['from']} → {cand['version']}", text,
            {"notes": cand["notes"], "trial": rows, "keys": cand["keys"], "known_good": cand.get("known_good")},
            {"version": cand["version"], "sha256": cand["sha256"]})


INSTALL = "sudo aurora-root install slicer"


def command_for(version: str) -> str:
    return f"{INSTALL} --version {version}"


def install_hint() -> str:
    """How the slicer gets installed for the services here: root's step on Linux, the program's installer elsewhere."""
    return INSTALL if sys.platform.startswith("linux") else "the slicer's own installer, then AURORA_SLICER_CMD"


def approved(cfg: sys_config.Config, action: dict) -> dict:
    """The admin's yes (the Approvals' executor): the switch is root's — the command, kept on a command card."""
    state = load(cfg)
    cand = state.get("candidate") or {}
    if cand.get("version") != action.get("version") or cand.get("sha256") != action.get("sha256"):
        return {"ok": False, "error": "the trial was for another version: wait for the next check"}
    cand["approved"] = time.strftime("%Y-%m-%d")
    state["candidate"] = cand
    save(cfg, state)
    return {"ok": True, "command": command_for(cand["version"]), "text": _t("lancia il comando da un terminale", "run the command from a terminal")}


def pending_switch(cfg: sys_config.Config) -> dict | None:
    """An approved version root has not installed yet (the command card's), or None."""
    cand = load(cfg).get("candidate") or {}
    rec = prt_slice.system()
    if cand.get("approved") and (rec is None or rec["active"] != cand.get("version")):
        return cand
    return None


def status(cfg: sys_config.Config) -> dict:
    """The printers page's and health's: which version prints for the services, the latest, the trial."""
    rec, st = prt_slice.system(), load(cfg)
    av = prt_slice.available(cfg)
    return {"active": rec["active"] if rec else "", "ok": av["ok"], "why": av["why"], "account": av["account"],
            "install": install_hint(),
            "notes": ((rec or {}).get("versions") or {}).get((rec or {}).get("active"), {}).get("notes", ""),
            "latest": st.get("latest") or {}, "candidate": {k: v for k, v in (st.get("candidate") or {}).items()
                                                            if k not in ("old", "new")},
            "known_good": known_good(st), "checked": st.get("checked")}


def health_line(cfg: sys_config.Config, t=lambda it, en: it) -> tuple[str, str, str]:
    """(level, text, detail) for the health page; `t(it, en)` picks the language."""
    s = status(cfg)
    if s["ok"] and s["active"]:
        return "ok", t(f"{s['active']} di sistema, per l'account «{s['account']}»",
                       f"{s['active']} system-wide, for the account «{s['account']}»"), s["notes"]
    if s["ok"]:
        return "ok", t(f"gira per «{s['account']}» (comando delle impostazioni)",
                       f"runs for «{s['account']}» (the settings' command)"), "AURORA_SLICER_CMD"
    if s["active"]:                                    # root installed it and it does not run: a real problem
        return "warn", t(f"{s['active']} installato ma non gira per il servizio: {s['why'][:160]}",
                         f"{s['active']} installed but it does not run for the service: {s['why'][:160]}"), s["install"]
    return "ok", t("non installato per il servizio", "not installed for the service"), s["install"]


if __name__ == "__main__":                              # the ports: the presets of a version, built by hand
    if len(sys.argv) != 3 or sys.argv[1] != "presets":
        sys.exit("python -m aurora.prt_update presets X.Y.Z   (Aurora's presets of that slicer version, in sys/runtime)")
    print(prepare(sys_config.get(), prt_release.release(sys.argv[2]), prt_release.get))
