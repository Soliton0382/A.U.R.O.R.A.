# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Is Aurora well? Every service, checked two ways, plus disk and GPU memory.

 service      systemd state (is-active) and a real check: its HTTP health, or for the daemons
              without a port a recent line in their own log
 disk         free space where the installation lives
 gpu          memory used on each GPU
Levels: ok (green), warn (yellow: degraded, keeps working), down (red: something does not work).
The overall level is the worst one; each problem has a sentence that says what is wrong.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from datetime import datetime

import httpx

from . import sys_config, sys_metrics
from .sys_lang import say as _t   # a check is told by its name; its words follow the reader (C526)

LEVEL = {"ok": 0, "warn": 1, "down": 2}


def _unit(name: str) -> str:
    try:
        return subprocess.run(["systemctl", "is-active", name], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _http(url: str) -> tuple[bool, str]:
    try:
        r = httpx.get(url, timeout=4)
        return r.status_code < 500, f"HTTP {r.status_code}"
    except httpx.HTTPError as e:
        return False, type(e).__name__


def _https(domain: str, port: int) -> tuple[bool, str]:
    """A real HTTPS request to the public name, answered by this machine (SNI and certificate checked)."""
    try:
        r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "5",
                            "--resolve", f"{domain}:{port}:127.0.0.1", f"https://{domain}:{port}/health"],
                           capture_output=True, text=True, timeout=10)
        out = r.stdout.strip()
        if r.returncode in (60, 35, 77):              # the certificate, not the service (the colleague's «HTTP 000», 9 Oct)
            return False, _t("certificato non riconosciuto da questo computer: sudo caddy trust", "certificate not recognised by this computer: sudo caddy trust")
        if r.returncode == 7:
            return False, _t(f"nessuno ascolta sulla porta {port}", f"nobody listens on port {port}")
        return out.isdigit() and 0 < int(out) < 500, f"HTTP {out or '-'}"
    except (OSError, subprocess.SubprocessError) as e:
        return False, type(e).__name__


SYSLOG_SILENT_MIN = 30
# C1005: root's venv checked at most every 5 minutes (~1 s idle, up to 10 s under load, for every health poll before);
# it only changes when the owner signs (aurora-root sign), and a sign restarts the services anyway
VENV_EVERY_S = 300
_venv_cache: dict = {}


def venv_line_cached(cfg, now: float | None = None):
    """plg_rootvenv.health_line, kept VENV_EVERY_S per root and language."""
    from . import plg_rootvenv
    now = time.time() if now is None else now
    key = (str(getattr(cfg, "root", "")), _t("it", "en"))
    hit = _venv_cache.get(key)
    if hit and now - hit[0] < VENV_EVERY_S:
        return hit[1]
    line = plg_rootvenv.health_line(cfg)
    _venv_cache[key] = (now, line)
    return line


def syslog_silence(cfg, now: float | None = None) -> tuple[str, str] | None:
    """The sentinel alive but nothing from the firewall for SYSLOG_SILENT_MIN: Aurora is blind and must say so (the
    owner, 10 Oct: a rule removed from this machine's firewall, no line for 8 hours, and not a word). Only where the
    firewall has spoken before (its log exists)."""
    import time
    f = cfg.path("AURORA_LOG_DIR") / "firewall" / "firewall.log"
    if not f.exists() or not cfg["AURORA_SENTINEL_ALLOW"]:
        return None
    age = ((now or time.time()) - f.stat().st_mtime) / 60
    if age < SYSLOG_SILENT_MIN:
        return None
    port = str(cfg["AURORA_SENTINEL_BIND"]).rsplit(":", 1)[-1]
    who = ", ".join(cfg["AURORA_SENTINEL_ALLOW"])
    return _t((f"nessuna riga dal firewall da {age:.0f} min: Aurora non vede la rete",
            f"controlla il firewall di questa macchina (ufw: sudo ufw allow from {who} to any port {port} proto udp) "
            f"e il server syslog sul firewall"), (f"no line from the firewall for {age:.0f} min: Aurora does not see the network",
            f"check this machine's firewall (ufw: sudo ufw allow from {who} to any port {port} proto udp) "
            f"and the syslog server on the firewall"))


def heartbeat(cfg, name: str) -> None:
    """Daemons without a port say they are alive by touching this file (checked by check())."""
    f = cfg.path("AURORA_STATUS_DIR") / "heartbeat" / name
    f.parent.mkdir(parents=True, exist_ok=True)
    f.touch()


def _beat_age_min(cfg, name: str) -> float | None:
    f = cfg.path("AURORA_STATUS_DIR") / "heartbeat" / name
    return (time.time() - f.stat().st_mtime) / 60 if f.exists() else None


def health_change(items: list[dict], before: set[str]) -> tuple[str, str] | None:
    """(event, text) when a check went down since `before` (the names down then), or all came back; else None."""
    down = {i["name"]: i for i in items if i["level"] == "down"}
    new = [down[n] for n in down if n not in before]
    if new:
        return "health.down", "; ".join(f"{i['name']}: {i['text']}" for i in new)[:300]
    if before and not down:
        return "health.up", ", ".join(sorted(before))
    return None


def gpu_job(cfg: sys_config.Config) -> str:
    """What keeps the GPU now: a job holding the lock, or Aurora asleep (N183: the GPUs lent to something else)."""
    from . import sys_sleep
    s = sys_sleep.state(cfg)
    if s:
        return f"asleep since {time.strftime('%H:%M:%S', time.localtime(float(s.get('since') or time.time())))}"
    return lock_holder(cfg)


def lock_holder(cfg: sys_config.Config) -> str:
    """What holds the GPU lock now (mdl_image.gpu_lock: a painting, an edit, a video), "" when nobody does."""
    import fcntl
    f = cfg.path("AURORA_STATUS_DIR") / "gpu.lock"
    if not f.exists():
        return ""
    with open(f, encoding="utf-8") as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_SH | fcntl.LOCK_NB)
            fcntl.flock(fh, fcntl.LOCK_UN)
            return ""
        except BlockingIOError:
            return fh.read().strip() or "a GPU job"


# C676: the first pip with none of the advisories known on 20 Nov 2026 (PYSEC-2026-196, -1795, -1796, -2875, -2876,
# -3721). The .venv is the owner's (C556): the services never upgrade it, so the check tells him the one command.
PIP_FLOOR = (26, 2)


def pip_line(version: str | None = None) -> tuple[str, str, str]:
    """(level, text, detail) for the pip of Aurora's own environment."""
    if version is None:
        from importlib import metadata
        try:
            version = metadata.version("pip")
        except metadata.PackageNotFoundError:
            return "ok", _t("pip non installato nell'ambiente", "pip not installed in the environment"), ""
    parts = tuple(int(x) if x.isdigit() else 0 for x in version.split(".")[:3])
    if parts[:2] >= PIP_FLOOR:
        return "ok", f"pip {version}", ""
    return ("warn", _t(f"pip {version} ha vulnerabilità note: aggiornalo", f"pip {version} has known vulnerabilities: upgrade it"),
            "(umask 022; .venv/bin/python -m pip install --upgrade pip) (C676, C876)")


_venv_seen: dict[str, tuple[float, tuple[str, str, str]]] = {}


def plugins_core_line(cfg, launcher=None) -> tuple[str, str, str] | None:
    """C901 (N176, C849): where aurora-root is installed, the plugins import root's signed copy of the core; the
    tree's (the services' account writes it) is a warning. None where there is no root's launcher (ports, Docker)."""
    from pathlib import Path
    from . import plg_sandbox
    if not Path(launcher or "/usr/local/sbin/aurora-root").exists():
        return None
    if plg_sandbox.core_path(cfg)[0] == str(plg_sandbox.LIB_CORE):
        return ("ok", _t("i plugin importano la copia firmata di root", "the plugins import root's signed copy"), "")
    return ("warn", _t("i plugin importano il nucleo dall'albero, che l'account dei servizi scrive: manca la copia di "
                       "root", "the plugins import the core from the tree, which the services' account writes: root's "
                       "copy is missing"), "sudo aurora-root sign (C901)")


def venv_line(venv: Path, now: float | None = None) -> tuple[str, str, str]:
    """C876 (N176 H1): red when a file of the .venv is group- or world-writable (the services could change the code the
    owner runs); walked at most every 10 minutes (47 thousand entries)."""
    from . import sys_venv_modes
    now = time.time() if now is None else now
    seen = _venv_seen.get(str(venv))
    if seen and now - seen[0] < 600:
        return seen[1]
    n, first = sys_venv_modes.problems(venv)
    if not n:
        out = ("ok", _t(".venv: nessun file scrivibile dal gruppo o da tutti", ".venv: no file writable by the group or by all"), "")
    else:
        ex = ", ".join(first[:3])
        out = ("down", _t(f".venv: {n} file scrivibili dal gruppo o da tutti (es. {ex}): i servizi potrebbero cambiare il "
                          "codice che il proprietario esegue", f".venv: {n} files writable by the group or by all (e.g. {ex}): "
                          "the services could change the code the owner runs"), f"{sys_venv_modes.hint(os.path.dirname(os.path.abspath(venv)))} (C876, C1064)")
    _venv_seen[str(venv)] = (now, out)
    return out


# C981 (C958): the Italian names a check keeps as its key (the alerts', C526), shown in the reader's language
LABELS = {"disco": ("disco", "disk"), "funzioni": ("funzioni", "features"),
          "configurazione": ("configurazione", "configuration"), "firma del codice": ("firma del codice", "code signature")}


def check(cfg: sys_config.Config | None = None) -> dict:
    cfg = cfg or sys_config.get()
    items = []

    def add(name, level, text, detail=""):            # C981: the name stays the alerts' key, the label is the reader's
        label = _t(*LABELS[name]) if name in LABELS else name
        items.append({"name": name, "label": label, "level": level, "text": text, "detail": detail})

    web = [("aurora-api", f"http://{cfg['AURORA_API_HOST']}:{cfg['AURORA_API_PORT']}/health"),
           ("aurora-models", f"http://{cfg['AURORA_MODELS_HOST']}:{cfg['AURORA_MODELS_PORT']}/health"),
           ("aurora-llm", f"http://{cfg['AURORA_LLM_HOST']}:{cfg['AURORA_LLM_PORT']}/health")]
    if str(cfg["AURORA_LLM_BACKEND"]) == "cloud":      # no local reasoner: the cloud default, checked without a call
        from . import mdl_router
        web = web[:2]
        why = mdl_router.CloudBase(cfg).problem()
        add("cloud", "down" if why else "ok", why or _t("ragionatore cloud", "cloud reasoner") + f": {cfg['AURORA_CLOUD_PROVIDER']} "
            f"{cfg['AURORA_CLOUD_MODEL'] or ''}".strip(), "AURORA_LLM_BACKEND=cloud")
    from . import sys_sleep
    nap = sys_sleep.state(cfg)                        # 😴 N183: units stopped on purpose to lend the GPUs
    for unit, url in web:
        state = _unit(unit)
        ok, how = _http(url)
        if state == "active" and ok:
            add(unit, "ok", _t("attivo e risponde", "active and answering"), how)
        elif ok:
            add(unit, "warn", _t(f"risponde ma systemd dice {state!r}", f"answers, but systemd says {state!r}"), how)
        elif nap and unit in nap.get("units", []):
            add(unit, "ok", _t("a nanna: GPU lasciate libere", "asleep: the GPUs left free") + ("" if state == "inactive" else f" (systemd: {state})"),
                _t("si sveglia da 📊 Stato → 😴 Nanna (N183)", "woken from 📊 Status → 😴 Sleep (N183)"))
        elif unit == "aurora-llm" and (job := gpu_job(cfg)):
            # stopped on purpose for a GPU job (a dream, a song, a video), in every state of the swap: stopping, off,
            # starting again and loading — the job holds the lock until the reasoner answers again (C157, C409)
            add(unit, "ok", _t(f"in pausa per un lavoro sulla GPU: {job}", f"paused for a job on the GPU: {job}") + ("" if state == "inactive" else f" (systemd: {state})"),
                _t("si riaccende alla fine (C157)", "it starts again at the end (C157)"))
        else:
            add(unit, "down", _t(f"non risponde ({how}), systemd: {state}", f"does not answer ({how}), systemd: {state}"), url)

    state = _unit("aurora-https")
    ok, how = _https(cfg["AURORA_DOMAIN"], cfg["AURORA_HTTPS_PORT"])
    add("aurora-https", "ok" if state == "active" and ok else "down",
        _t("HTTPS attivo" if state == "active" and ok else f"HTTPS non risponde ({how}), systemd: {state}", "HTTPS active" if state == "active" and ok else f"HTTPS does not answer ({how}), systemd: {state}"), how)

    for unit, beat, limit_min in (("aurora-rem", "rem", 3 * cfg["AURORA_REM_TICK_S"] / 60 + 2), ("aurora-harvester", "harvester", 5),
                                  ("aurora-sentinel", "sentinel", 5)):
        state, age = _unit(unit), _beat_age_min(cfg, beat)
        if state != "active":
            add(unit, "down", _t(f"fermo (systemd: {state})", f"stopped (systemd: {state})"))
        elif age is None or age > limit_min:
            add(unit, "warn", _t(f"attivo ma senza battito da {age:.0f} min" if age is not None else "attivo, nessun battito", f"active but no heartbeat for {age:.0f} min" if age is not None else "active, no heartbeat"),
                _t(f"atteso ogni {limit_min:.0f} min", f"expected every {limit_min:.0f} min"))
        else:
            add(unit, "ok", _t("attivo", "active"), _t(f"battito {age * 60:.0f} s fa", f"heartbeat {age * 60:.0f} s ago"))
    silent = syslog_silence(cfg)
    if silent:
        add("syslog firewall", "down", silent[0], silent[1])          # blind: an alert, as a service down is

    du = shutil.disk_usage(cfg.root)
    free = du.free / du.total
    add("disco", "down" if free < 0.03 else "warn" if free < 0.10 else "ok",
        _t(f"{du.free / 2**30:.0f} GB liberi ({free:.0%})", f"{du.free / 2**30:.0f} GB free ({free:.0%})"))
    for g in sys_metrics.sample()["gpus"]:
        used = g["used_mib"] / g["total_mib"]
        add(f"GPU{g['index']}", "warn" if used > 0.97 else "ok",
            f"VRAM {g['used_mib'] / 1024:.1f}/{g['total_mib'] / 1024:.1f} GB · {_t('carico', 'load')} {g['util_pct']}% · {g['temp_c']} °C")

    from . import sys_features                           # what this installation can do, and what contradicts itself
    feats = sys_features.report(cfg)
    for name, f in feats.items():
        if f["required"] and not f["ok"]:
            add(name, "down", _t(f"manca {', '.join(f['missing'])}", f"missing: {', '.join(f['missing'])}"), " / ".join(f["fix"]))
    off = [f["label"][_t("it", "en")] for f in feats.values() if not f["required"] and not f["ok"]]
    add("funzioni", "ok", f"{sum(f['ok'] for f in feats.values())}/{len(feats)} " + _t("disponibili", "available")
        + (_t("; non installate: ", "; not installed: ") + ", ".join(off) if off else ""))
    for p in sys_features.config_problems(cfg):
        add("configurazione", "warn", p)

    from . import mdl_budget                             # a cloud provider stopped by today's ceiling
    for prov in mdl_budget.today(cfg).get("stopped", []):
        add("cloud", "warn", _t(f"{prov}: tetto giornaliero di token raggiunto, passaggi in locale fino a domani", f"{prov}: the daily ceiling of tokens is reached, steps run locally until tomorrow"),
            "AURORA_CLOUD_DAILY_TOKENS")

    from . import sys_backup                             # the owner's data: copied, and recently
    b = sys_backup.status(cfg)
    last = b.get("last") or {}
    age_h = (time.time() - last["at"]) / 3600 if last.get("at") else None
    fail = (b.get("failure") or {}).get("why")           # owner, 4 Dec: the reason, and which backup (not Evidentia's)
    why = _t(f"; ultimo tentativo fallito: {fail}", f"; the last attempt failed: {fail}") if fail else ""
    name = "backup aurora"
    if not b["configured"] and age_h is not None and age_h <= 30:      # the NAS asleep now, the last copy recent
        add(name, "warn", _t(f"ultimo {age_h:.0f} h fa; ora il NAS non risponde", f"the last {age_h:.0f} h ago; the NAS does not answer now"), b["problem"])
    elif not b["configured"]:
        add(name, "warn", _t(f"nessun backup: {b['problem']}", f"no backup: {b['problem']}"), "AURORA_BACKUP_DIR + svc_backup.py init")
    elif age_h is None or age_h > 30:
        add(name, "warn", _t("nessun backup riuscito" + (f" da {age_h:.0f} ore" if age_h else " ancora"), "no backup succeeded" + (f" for {age_h:.0f} hours" if age_h else " yet")) + why, b.get("dest", ""))
    elif fail:
        add(name, "warn", _t(f"ultimo tentativo fallito: {fail}", f"the last attempt failed: {fail}"), b.get("dest", ""))
    else:
        add(name, "ok", _t(f"ultimo {age_h:.0f} h fa: {last.get('files')} file, {last.get('bytes', 0) / 1e9:.1f} GB, "
            f"{len(b['snapshots'])} copie", f"the last {age_h:.0f} h ago: {last.get('files')} files, {last.get('bytes', 0) / 1e9:.1f} GB, "
            f"{len(b['snapshots'])} copies"), b.get("dest", ""))

    from . import sys_addons                             # the installed add-ons' own lines (Evidentia: service, backup)
    for name in sys_addons.installed():
        try:
            for line in getattr(sys_addons.module(name), "health", lambda c: [])(cfg):
                add(*line)
        except Exception as e:                          # noqa: BLE001 — a line of its own, never a broken page
            add(name, "warn", _t(f"controllo non riuscito: {type(e).__name__}", f"check failed: {type(e).__name__}"))

    try:                                                 # this installation's own lines (aurora/local), if any
        from . import local
        for line in getattr(local, "health", lambda c: [])(cfg):
            add(*line)
    except ImportError:
        pass

    try:                                                 # N180 C: the slicer the services print with (or the command)
        from . import prt_update
        add("slicer", *prt_update.health_line(cfg, _t))
    except Exception as e:                               # noqa: BLE001 — a line of its own, never a broken page
        add("slicer", "warn", _t(f"controllo non riuscito: {type(e).__name__}", f"check failed: {type(e).__name__}"))
    add("pip", *pip_line())                              # C676: Aurora runs pip for the projects
    add(".venv", *venv_line(cfg.root / ".venv"))       # C876: the owner's Python, never the services' to write
    if (line := plugins_core_line(cfg)) is not None:
        add("plugin: core", *line)                       # C901: the core the plugins import
    if (line := venv_line_cached(cfg)) is not None:       # C849: the venv they run on — root's, or the .venv and why
        add("plugin: venv", *line)

    from . import sys_ethics                             # the code as the owner signed it (second tier)
    drift = sys_ethics.drift_summary(sys_ethics.code_drift(cfg.root))
    add("firma del codice", "warn" if drift else "ok", drift or _t("ogni file come firmato dal proprietario", "every file as the owner signed it"))

    worst = max((LEVEL[i["level"]] for i in items), default=0)
    return {"level": [k for k, v in LEVEL.items() if v == worst][0], "items": items,
            "problems": [f"{i['name']}: {i['text']}" for i in items if i["level"] != "ok"],
            "checked": datetime.now().astimezone().isoformat(timespec="seconds")}
