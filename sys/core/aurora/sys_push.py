# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Web Push to the owner's browsers (VAPID): Aurora speaks up even when the WebUI is closed.

The VAPID key pair is made on first use in <AURORA_STATUS_DIR>/push (0600) and never leaves the
machine; browsers subscribe from the bell in the top bar (a registered device is required).
Which events notify, and where (push on the devices, a toast in the WebUI), is the owner's choice in the
Notifications page, kept in <AURORA_STATUS_DIR>/push/prefs.json and read at every event (no restart);
AURORA_PUSH_EVENTS is only the starting point. Subscriptions the push service reports gone (404/410)
are dropped. Payloads carry a title, a short text and the page to open, nothing more. A kind the user marks 🙈 in the
Notifications page ("masked", owner, 30 Oct: «tutte in chiaro con possibilità… di decidere se averle in chiaro o
mascherate e in modo granulare») shows only «Aurora ha qualcosa per te» under the event's title, which never quotes
anything: what it is about is read in Aurora, not on a locked screen (the push service never reads a payload: Web Push
encrypts it for the device, RFC 8291). AURORA_PUSH_PRIVATE is the starting point: every kind masked until chosen, and
a line with no kind (the app's). The history keeps the real text, sealed with the user's key.
"""
from __future__ import annotations

import base64
import json
import os
import threading
import time
from pathlib import Path

from . import sys_config, sys_log, sys_seal

_lock = threading.Lock()

TEXTS = {   # event -> (kind the owner chooses, view to open, {lang: title})
    "incident": ("incident", "security", {"it": "🛡️ Incidente di sicurezza", "en": "🛡️ Security incident"}),
    "desk.done": ("desk", "status", {"it": "🖥️ Aurora sul PC", "en": "🖥️ Aurora on the PC"}),
    "desk.roots_changed": ("incident", "security", {"it": "🔑 Radici dell'attestazione Android cambiate: serve la tua firma",
                                                    "en": "🔑 Android attestation roots changed: your signature is needed"}),
    "desk.phone_revoked": ("incident", "security", {"it": "🔑 La chiave del telefono non è più affidabile",
                                                    "en": "🔑 The phone's key is no longer trustworthy"}),
    "defence.block": ("incident", "security", {"it": "🛡️ Aurora ha bloccato un attacco", "en": "🛡️ Aurora blocked an attack"}),
    "defence.failed": ("incident", "security", {"it": "⚠️ Blocco non riuscito", "en": "⚠️ Block failed"}),
    "defence.release": ("incident", "security", {"it": "🛡️ Blocco scaduto e tolto", "en": "🛡️ Block expired and lifted"}),
    "security.honeypot": ("incident", "security", {"it": "🍯 Tentativo di prompt injection fermato", "en": "🍯 Prompt injection stopped"}),
    "security.filecheck": ("incident", "security", {"it": "🦠 File malevolo rifiutato", "en": "🦠 Malicious file refused"}),
    "security.avscan": ("incident", "security", {"it": "🦠 L'antivirus ha rifiutato un file", "en": "🦠 The antivirus refused a file"}),
    "security.antivirus": ("incident", "security", {"it": "🦠 L'antivirus ha trovato qualcosa", "en": "🦠 The antivirus found something"}),
    "shared.denied": ("incident", "security", {"it": "☁️ Traffico già rifiutato da una rete condivisa", "en": "☁️ Shared network's traffic, already refused"}),
    "quiet.propose": ("incident", "security", {"it": "🔇 Silenzio questo allarme su questo dispositivo?", "en": "🔇 Quiet this alert on this device?"}),
    "egress.learnt": ("incident", "security", {"it": "🌐 Aurora ha imparato una nuova uscita", "en": "🌐 Aurora learnt a new way out"}),
    "egress.denied": ("incident", "security", {"it": "🚫 Aurora ha messo una rete in blacklist", "en": "🚫 Aurora put a network on the deny list"}),
    "quiet.auto": ("incident", "security", {"it": "🔇 Aurora ha silenziato un allarme su un dispositivo", "en": "🔇 Aurora quieted an alert on one device"}),
    "quiet.woke": ("incident", "security", {"it": "🔔 Tipo di allarme riattivato", "en": "🔔 Kind of alert awake again"}),
    "security.action": ("incident", "security", {"it": "🛡️ Firewall", "en": "🛡️ Firewall"}),
    "auth.lockout": ("incident", "security", {"it": "🔐 Troppi accessi falliti", "en": "🔐 Too many failed logins"}),
    "family.risk": ("incident", "status", {"it": "🆘 Qualcuno in casa ha bisogno di te",
                                           "en": "🆘 Someone at home needs you"}),
    "approval.pending": ("approval", "approvals", {"it": "🛎️ Aurora aspetta la tua approvazione",
                                                   "en": "🛎️ Aurora is waiting for your approval"}),
    "rem.dream": ("dream", "chat", {"it": "🌙 Aurora ha sognato", "en": "🌙 Aurora had a dream"}),
    "rem.morning": ("morning", "chat", {"it": "☀️ Il buongiorno di Aurora", "en": "☀️ Aurora's good morning"}),
    "rem.review": ("review", "chat", {"it": "🔁 Aurora ci ha ripensato", "en": "🔁 Aurora thought it over"}),
    "rem.thought": ("thought", "diary", {"it": "💭 Un pensiero di Aurora", "en": "💭 A thought from Aurora"}),
    "rem.self_review": ("self_review", "diary", {"it": "🩺 Autodiagnosi di Aurora", "en": "🩺 Aurora's self-review"}),
    "vault.audit": ("self_review", "harvester", {"it": "🧹 Il vault ha bisogno di una sistemata",
                                                 "en": "🧹 The vault needs tidying"}),
    "react.done": ("self_review", "approvals", {"it": "🛠️ Aurora ha analizzato subito un errore",
                                                "en": "🛠️ Aurora looked into an error at once"}),
    "social.auto": ("social", "social", {"it": "📣 Aurora ha pubblicato un post", "en": "📣 Aurora published a post"}),
    "approval.failed": ("approval", "approvals", {"it": "⚠️ Un'azione approvata non è riuscita",
                                                  "en": "⚠️ An approved action failed"}),
    # N180 D3: a new model in the user's 3d_models folder; the proposal opens the printers page (the print itself
    # still needs the Approvals card)
    "printer.model": ("approval", "printers", {"it": "📥 Nuovo modello 3D: preparo e stampo?",
                                               "en": "📥 New 3D model: shall I prepare and print it?"}),
    # N194: the camera saw a print going wrong (told, and paused when that printer's mode says so)
    "printer.problem": ("printer", "printers", {"it": "🍝 Stampa 3D: qualcosa non va", "en": "🍝 3D print: something is wrong"}),
    "printer.maintenance": ("printer", "printers", {"it": "🔧 Stampante: è ora di una manutenzione", "en": "🔧 Printer: maintenance due"}),
    "update.available": ("update", "approvals", {"it": "⬆️ Aggiornamento di Aurora disponibile", "en": "⬆️ Aurora update available"}),
    # N195: a pinned package with a known vulnerability; the text carries the one command (sys_venv_cve.py)
    "update.cve": ("update", "status", {"it": "🛡️ Pacchetto con vulnerabilità: aggiornamento pronto da provare",
                                        "en": "🛡️ Package with a vulnerability: update ready to try"}),
    "update.done": ("update", "status", {"it": "⬆️ Aggiornamento di Aurora", "en": "⬆️ Aurora update"}),
    # N193: the reasoner's engine (llama.cpp) tried, switched, kept out or switched back by herself
    "engine.updated": ("update", "status", {"it": "🦙 Motore del ragionatore aggiornato", "en": "🦙 Reasoner's engine updated"}),
    "engine.kept": ("update", "status", {"it": "🦙 Versione nuova del motore scartata", "en": "🦙 New engine version kept out"}),
    "engine.rolled_back": ("update", "status", {"it": "🦙 Motore nuovo tolto: tornata alla versione di prima",
                                                "en": "🦙 New engine removed: back to the previous version"}),
    "harvest.batch_end": ("harvest", "harvester", {"it": "🌾 Batch di paper scaricato", "en": "🌾 Batch of papers downloaded"}),
    "harvest.end": ("harvest", "harvester", {"it": "🌾 Giro dell'harvester finito", "en": "🌾 Harvester round finished"}),
    "routine.done": ("routine", "routines", {"it": "🔁 Routine di Aurora", "en": "🔁 Aurora's routine"}),
    "routine.failed": ("routine", "routines", {"it": "⚠️ Una routine non è riuscita", "en": "⚠️ A routine failed"}),
    # C1000: a video made by the routine opens the Social page, where it is (not Routines)
    "story.made": ("routine", "social", {"it": "🎬 Video pronto", "en": "🎬 Video ready"}),
    "weather.daily": ("weather", "routines", {"it": "☀️ Il meteo di oggi", "en": "☀️ Today's weather"}),
    "weather.alert": ("weather", "routines", {"it": "⛈️ Allerta meteo", "en": "⛈️ Weather alert"}),
    "forge.installed": ("plugin", "plugins", {"it": "🔨 Aurora si è costruita un plugin", "en": "🔨 Aurora built herself a plugin"}),
    "forge.alone": ("plugin", "plugins", {"it": "🔨 Aurora ha installato da sola un plugin, rivisto",
                                          "en": "🔨 Aurora installed a reviewed plugin by herself"}),
    "forge.failed": ("plugin", "plugins", {"it": "🔨 Una capacità non è riuscita", "en": "🔨 A capability could not be built"}),
    "tunnel.done": ("plugin", "plugins", {"it": "🌐 Accesso da fuori casa (Cloudflare)", "en": "🌐 Access from away (Cloudflare)"}),
    "tunnel.failed": ("plugin", "plugins", {"it": "🌐 Accesso Cloudflare: qualcosa non è riuscito", "en": "🌐 Cloudflare access: something failed"}),
    "plugin.ready": ("plugin", "routines", {"it": "🧩 Nuovo plugin pronto", "en": "🧩 New plugin ready"}),
    "project.progress": ("project", "projects", {"it": "🧪 Un progetto avanza: i test passano", "en": "🧪 A project moves on: the tests pass"}),
    "project.size_warn": ("project", "projects", {"it": "📦 Un progetto sta crescendo molto", "en": "📦 A project is growing large"}),
    "project.update": ("project", "projects", {"it": "📁 Lavoro su un progetto concluso", "en": "📁 Work on a project done"}),
    "dj.done": ("creation", "dj", {"it": "🎧 Il tuo mix è pronto", "en": "🎧 Your mix is ready"}),
    "dj.failed": ("creation", "dj", {"it": "🎧 Il mix non è riuscito", "en": "🎧 The mix failed"}),
    "dj.learned": ("creation", "dj", {"it": "🎓 Il DJ ha imparato uno stile", "en": "🎓 The DJ learnt a style"}),
    "dj.learn_failed": ("creation", "dj", {"it": "🎓 Lo stile non si è potuto imparare", "en": "🎓 The style could not be learnt"}),
    "diet.meal": ("diet", "chat", {"it": "🍽️ È ora di mangiare", "en": "🍽️ Time to eat"}),
    "calendar.alert": ("calendar", "chat", {"it": "📅 Promemoria", "en": "📅 Reminder"}),
    "people.proposals": ("access", "people", {"it": "🪪 Frasi per la tua scheda", "en": "🪪 Lines for your card"}),
    "people.relation": ("access", "people", {"it": "🪪 Una relazione da confermare", "en": "🪪 A relation to confirm"}),
    "people.relation_answer": ("access", "people", {"it": "🪪 Relazione confermata o no", "en": "🪪 A relation answered"}),
    "calendar.invite": ("calendar", "calendar", {"it": "👥 Nuovo invito", "en": "👥 New invitation"}),
    "calendar.moved": ("calendar", "calendar", {"it": "🔁 Appuntamento spostato", "en": "🔁 Appointment moved"}),
    "calendar.rsvp": ("calendar", "calendar", {"it": "👥 Risposta a un invito", "en": "👥 An invitation answered"}),
    "video.done": ("creation", "chat", {"it": "🎬 Il tuo video è pronto", "en": "🎬 Your video is ready"}),
    "video.failed": ("creation", "chat", {"it": "🎬 Il video non è riuscito", "en": "🎬 The video failed"}),
    "backup.failed": ("backup", "status", {"it": "💾 Il backup non è riuscito", "en": "💾 The backup failed"}),
    "backup.done": ("backup_ok", "status", {"it": "💾 Backup fatto", "en": "💾 Backup done"}),
    "cloud.budget": ("cloud", "models", {"it": "💶 Tetto cloud di oggi raggiunto: si torna in locale",
                                         "en": "💶 Today's cloud ceiling reached: back to local"}),
    "cloud.user_budget": ("cloud", "users", {"it": "💶 Un utente ha finito il suo cloud di oggi",
                                             "en": "💶 A user spent their cloud for today"}),
    "cloud.my_budget": ("my_cloud", "usage", {"it": "💶 Il tuo cloud di oggi è finito: risponde il modello locale fino a domani",
                                             "en": "💶 Your cloud for today is spent: the local model answers until tomorrow"}),
    "cloud.fallback": ("cloud", "models", {"it": "↩️ Provider cloud in errore: risposte dal modello locale",
                                           "en": "↩️ Cloud provider failing: answers from the local model"}),
    "plugin.refused": ("plugin", "plugins", {"it": "🚫 Un plugin è stato fermato (provava a usare un segreto)",
                                             "en": "🚫 A plugin was stopped (it tried to use a secret)"}),
    "harvest.waiting": ("harvest", "harvester", {"it": "🌾 L'harvester è in attesa", "en": "🌾 The harvester is waiting"}),
    "health.down": ("health", "status", {"it": "🚨 Aurora non sta bene", "en": "🚨 Aurora is not well"}),
    "health.up": ("health", "status", {"it": "✅ Aurora è tornata a posto", "en": "✅ Aurora is fine again"}),
    "assist.begin": ("access", "users", {"it": "🛟 Assistenza iniziata", "en": "🛟 Assistance began"}),
    "assist.end": ("access", "users", {"it": "🛟 Assistenza finita", "en": "🛟 Assistance ended"}),
    "device.new": ("access", "settings", {"it": "🔐 Nuovo accesso al tuo account", "en": "🔐 A new sign-in to your account"}),
    "forge.request": ("plugin", "plugins", {"it": "🔨 Aurora chiede una nuova capacità", "en": "🔨 Aurora asks for a new capability"}),
    "devices.new": ("home", "home", {"it": "🏠 Nuovo dispositivo in casa", "en": "🏠 A new device at home"}),
    "test": ("test", "chat", {"it": "🔔 Notifiche attive", "en": "🔔 Notifications on"}),
}
KINDS = {   # what the owner chooses from, in the Notifications page
    "incident": {"it": "Incidenti di sicurezza", "en": "Security incidents"},
    "approval": {"it": "Approvazioni in attesa", "en": "Approvals waiting"},
    "desk": {"it": "Azioni sul PC", "en": "Actions on the PC"},                # N157 4a: what Aurora did on the desktop
    "update": {"it": "Aggiornamenti di Aurora", "en": "Aurora updates"},
    "dream": {"it": "Sogni", "en": "Dreams"},
    "morning": {"it": "Buongiorno (cosa ha fatto e imparato stanotte)", "en": "Good morning (what she did and learned overnight)"},
    "self_review": {"it": "Autodiagnosi", "en": "Self-reviews"},
    "thought": {"it": "Pensieri", "en": "Thoughts"},
    "review": {"it": "Ripensamenti (una risposta passata migliorata)", "en": "Second thoughts (a past answer improved)"},
    "harvest": {"it": "Harvester (paper scaricati)", "en": "Harvester (papers downloaded)"},
    "routine": {"it": "Routine (controlli periodici)", "en": "Routines (periodic checks)"},
    "weather": {"it": "Meteo (bollettino e allerte)", "en": "Weather (report and alerts)"},
    "plugin": {"it": "Plugin appena collegati", "en": "Newly connected plugins"},
    "creation": {"it": "Creazioni pronte (video)", "en": "Creations ready (videos)"},
    "backup": {"it": "Backup non riuscito", "en": "Backup failed"},
    "backup_ok": {"it": "Backup riuscito (ogni notte)", "en": "Backup done (every night)"},
    "cloud": {"it": "Cloud (tetto raggiunto, provider in errore)", "en": "Cloud (ceiling reached, provider failing)"},
    "my_cloud": {"it": "Il mio tetto cloud di oggi raggiunto", "en": "My cloud ceiling for today reached"},
    "health": {"it": "Salute di Aurora (un servizio fermo, disco quasi pieno, e quando torna a posto)",
               "en": "Aurora's health (a service down, the disk nearly full, and when it is fine again)"},
    "access": {"it": "Nuovi accessi e dispositivi sul tuo account", "en": "New sign-ins and devices on your account"},
    "social": {"it": "Post pubblicati da Aurora", "en": "Posts Aurora published"},
    "project": {"it": "Progetti (avanzamento e resoconti)", "en": "Projects (progress and reports)"},
    "diet": {"it": "Pasti (il piatto consigliato dal piano alimentare, se i promemoria sono accesi)",
             "en": "Meals (the dish the diet plan proposes, when the reminders are on)"},
    "calendar": {"it": "Calendario (appuntamenti e promemoria di Aurora)", "en": "Calendar (Aurora's appointments and reminders)"},
    "home": {"it": "Casa (dispositivi nuovi e i loro eventi)", "en": "Home (new devices and their events)"},
    "printer": {"it": "Stampa 3D (un problema visto dalla telecamera)", "en": "3D printing (a problem seen by the camera)"},
}
# the machine's: only the admin chooses them (a user is not told of the backup or the firewall)
MACHINE = {"incident", "update", "self_review", "harvest", "plugin", "backup", "backup_ok", "cloud", "health"}
PRESETS = {"suggested": ["incident", "approval", "update", "dream", "review", "self_review", "routine", "weather", "plugin", "creation", "backup",
                         "cloud", "health", "access", "social", "project", "diet", "calendar", "home", "my_cloud", "printer"],
           "all": list(KINDS), "none": []}
KNOWN_BEFORE = ["incident", "approval", "update", "dream", "self_review", "thought", "harvest"]   # prefs saved without "known"
CHANNELS = ("push", "webui", "chat")
# 💬 said in the chat as Aurora's own message (owner, 9 Nov: «messaggi proattivi»): findings, incidents, finished work.
# The events whose page is the chat already (dreams, good morning, second thoughts, meals, reminders) have their own
# bubble there and are never said twice.
CHAT_SUGGESTED = ["incident", "approval", "self_review", "plugin", "project", "creation", "backup", "health", "cloud", "my_cloud",
                  "printer"]


def prefs(cfg: sys_config.Config) -> dict:
    """{"push": [kinds], "webui": [kinds], "masked": [kinds]}: the saved choice, else the suggested one (push from
    AURORA_PUSH_EVENTS; masked: every kind with AURORA_PUSH_PRIVATE, none without)."""
    f = _mine(cfg) / "prefs.json"
    start = list(KINDS) if cfg["AURORA_PUSH_PRIVATE"] else []
    try:
        p = json.loads(f.read_text(encoding="utf-8"))
        # a kind added after the owner chose is on when suggested; the kinds he saw keep his choice
        new = [k for k in PRESETS["suggested"] if k not in p.get("known", KNOWN_BEFORE)]
        out = {c: [k for k in KINDS if k in p.get(c, []) or k in new] for c in CHANNELS}
        if "chat" not in p:                            # a choice saved before the chat channel: its suggestion
            out["chat"] = list(CHAT_SUGGESTED)
        else:
            out["chat"] = [k for k in KINDS if k in p["chat"] or (k in new and k in CHAT_SUGGESTED)]
        return {**out, "masked": [k for k in KINDS if k in p.get("masked", start)]}
    except (OSError, ValueError):
        # never chosen: AURORA_PUSH_EVENTS, plus the suggested kinds that setting predates (routines, weather, plugins)
        push = [k.strip() for k in cfg["AURORA_PUSH_EVENTS"].split(",") if k.strip() in KINDS]
        push += [k for k in PRESETS["suggested"] if k not in KNOWN_BEFORE and k not in push]
        return {"push": push, "webui": list(PRESETS["suggested"]), "chat": list(CHAT_SUGGESTED), "masked": start}


def set_prefs(cfg: sys_config.Config, choice: dict) -> dict:
    p = {c: [k for k in KINDS if k in set(choice.get(c, []))] for c in CHANNELS + ("masked",)}
    _write_private(_mine(cfg) / "prefs.json", json.dumps({**p, "known": list(KINDS)}, indent=1).encode())
    return p


def _dir(cfg: sys_config.Config) -> Path:
    d = cfg.path("AURORA_STATUS_DIR") / "push"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _mine(cfg: sys_config.Config) -> Path:
    """The user's subscriptions and choices (the admin's after the migration: U3); the VAPID key stays the machine's."""
    from . import sys_users_layout
    d = sys_users_layout.place(cfg, "state", cfg.user) / "push"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_private(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def _vapid_pem(cfg: sys_config.Config) -> Path:
    pem = _dir(cfg) / "vapid_private.pem"
    with _lock:
        if not pem.exists():
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import ec
            key = ec.generate_private_key(ec.SECP256R1())
            _write_private(pem, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                  serialization.NoEncryption()))
        elif pem.stat().st_mode & 0o077:              # found 660 (C463, N69 d): the service's alone again
            try:
                os.chmod(pem, 0o600)
            except PermissionError:                   # another account's copy (a person's shell): left as it is
                pass
    return pem


def public_key(cfg: sys_config.Config) -> str:
    """The applicationServerKey: the uncompressed P-256 point, base64url without padding."""
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_pem_private_key(_vapid_pem(cfg).read_bytes(), password=None)
    raw = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _load(cfg: sys_config.Config) -> list[dict]:
    f = _mine(cfg) / "subscriptions.json"
    return json.loads(f.read_text()) if f.exists() else []


def _save(cfg: sys_config.Config, subs: list[dict]) -> None:
    _write_private(_mine(cfg) / "subscriptions.json", json.dumps(subs, indent=1).encode())


# C1090 (audit 26 Dec): the endpoint is where the server POSTs — any https URL made Aurora a door to the LAN (the
# router's page, the printer, the API itself through its name). Only the browsers' push services are reached.
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com")
PUSH_SUFFIXES = (".notify.windows.com", ".push.apple.com", ".push.services.mozilla.com")


def push_host(endpoint: str) -> bool:
    from urllib.parse import urlparse
    u = urlparse(str(endpoint or ""))
    h = (u.hostname or "").lower()
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
        return False
    return h in PUSH_HOSTS or any(h.endswith(x) for x in PUSH_SUFFIXES)


def subscribe(sub: dict, device: str | None, cfg: sys_config.Config) -> int:
    if not (isinstance(sub, dict) and str(sub.get("endpoint", "")).startswith("https://")
            and {"p256dh", "auth"} <= set(sub.get("keys") or {})):
        raise ValueError("not a push subscription")
    if not push_host(sub["endpoint"]):
        raise ValueError("not a browser's push service: refused")
    with _lock:
        subs = [s for s in _load(cfg) if s["endpoint"] != sub["endpoint"]]
        subs.append({"endpoint": sub["endpoint"], "keys": {k: sub["keys"][k] for k in ("p256dh", "auth")}, "device": device})
        _save(cfg, subs)
    return len(subs)


def unsubscribe(endpoint: str, cfg: sys_config.Config) -> int:
    with _lock:
        subs = [s for s in _load(cfg) if s["endpoint"] != endpoint]
        _save(cfg, subs)
    return len(subs)


def count(cfg: sys_config.Config) -> int:
    return len(_load(cfg))


def user_lang(cfg: sys_config.Config) -> str:
    """"it" or "en": the language the person chose in the WebUI (ui_prefs.json, kept per person since 9 Nov), else the
    installation's (AURORA_LANG_DEFAULT): a notification in the language of whoever reads it."""
    from . import sys_lang                          # one place for every sentence the server builds (C526)
    return sys_lang.reader(cfg)


# said in the chat whatever the Notifications page says (N149, owner 1 Dec: «auto, ma lo dice almeno in chat»)
ALWAYS_CHAT = frozenset({"forge.alone", "desk.roots_changed", "desk.phone_revoked", "desk.done"})
ALWAYS = frozenset({"family.risk"})          # N197 F4d: a person at risk, on every channel, never switched off


def message(event: str, payload: dict, cfg: sys_config.Config, channel: str = "push") -> dict | None:
    """The notification for an activity event on a channel, or None when the owner did not ask for it."""
    if event not in TEXTS:
        return None
    kind, view, titles = TEXTS[event]
    if channel == "chat" and (view == "chat" or kind == "test"):     # said in the chat by its own bubble already
        return None
    if (kind != "test" and kind not in prefs(cfg)[channel] and not (channel == "chat" and event in ALWAYS_CHAT)
            and event not in ALWAYS):
        return None
    lang = user_lang(cfg)
    body = str(payload.get("text") or payload.get("title") or "").strip()
    body = body if len(body) <= 180 else body[:177].rsplit(" ", 1)[0] + "…"
    # two alerts of the calendar at the same minute: each its own notification, not the second over the first
    tag = f"aurora-{kind}" + (f"-{payload['key']}" if kind == "calendar" and payload.get("key") else "")
    return {"title": titles[lang], "body": body, "view": view, "tag": tag}


PRIVATE_BODY = {"it": "Aurora ha qualcosa per te", "en": "Aurora has something for you"}


def _kind(tag: str) -> str:
    """The kind of a notification from its tag (message(): "aurora-<kind>", the calendar's "aurora-calendar-<key>")."""
    rest = tag[len("aurora-"):] if tag.startswith("aurora-") else ""
    return next((k for k in KINDS if rest == k or rest.startswith(k + "-")), "")


def outgoing(msg: dict, cfg: sys_config.Config) -> dict:
    """What leaves for a phone (push, the app's line): a kind the user masked, a neutral line in the user's language
    instead of the text (N64); a line with no kind, AURORA_PUSH_PRIVATE says. The title is the event's own, generic
    already. Calls, acks: no body, as they are."""
    if not msg.get("body"):
        return msg
    kind = _kind(str(msg.get("tag", "")))
    if not (kind in prefs(cfg)["masked"] if kind else cfg["AURORA_PUSH_PRIVATE"]):
        return msg
    lang = user_lang(cfg)
    return {**msg, "body": PRIVATE_BODY[lang]}


HISTORY_MAX = 500


def remember(msg: dict, event: str, channels: list[str], cfg: sys_config.Config) -> None:
    """Every notification Aurora made, for the Notifications page's history (owner, 2026-10-05): the user's own, the
    last HISTORY_MAX, in their state folder. The text sealed with the user's key, one line each (N64); when, which
    event, the generic title and the page stay plain for the list."""
    f = _mine(cfg) / "history.jsonl"
    body = msg.get("body", "")
    line = json.dumps({"at": time.time(), "event": event, "title": msg.get("title", ""),
                       "body": sys_seal.seal_text(cfg, body, "history.jsonl", cfg.user, "push") if body else "",
                       "view": msg.get("view", ""), "channels": channels}, ensure_ascii=False)
    with _lock:
        old = f.read_text(encoding="utf-8").splitlines()[-(HISTORY_MAX - 1):] if f.exists() else []
        _write_private(f, ("\n".join(old + [line]) + "\n").encode())


def history(cfg: sys_config.Config, n: int = 200) -> list[dict]:
    f = _mine(cfg) / "history.jsonl"
    out = []
    for line in (f.read_text(encoding="utf-8").splitlines() if f.exists() else [])[-n:]:
        try:
            ev = json.loads(line)
            ev["body"] = sys_seal.open_text(cfg, ev.get("body", ""), "history.jsonl", cfg.user, "push")  # rotated too   # a line of before: as it is
        except ValueError:
            continue
        out.append(ev)
    return out[::-1]


# ---- delivery: the device says it received a push (its service worker posts the push's id back) ----------------
ACK_WINDOW = 48 * 3600                                 # a push the device got later than this is counted lost


def _ledger(cfg: sys_config.Config, kind: str, row: dict) -> None:
    with _lock, open(_dir(cfg) / "delivery.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"kind": kind, "at": round(time.time(), 1), **row}) + "\n")


def _rows(cfg: sys_config.Config, since: float) -> list[dict]:
    f = _dir(cfg) / "delivery.jsonl"
    out = []
    for line in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if r.get("at", 0) >= since:
            out.append(r)
    return out


def ack(push_id: str, endpoint: str, cfg: sys_config.Config) -> bool:
    """A device received push `push_id`: counted once per device, only for a push really sent in the last 48 h — the id
    is random, so only who received the push knows it."""
    import hashlib
    if not (isinstance(push_id, str) and len(push_id) == 16 and push_id.isalnum()):
        return False
    dev = hashlib.sha256(str(endpoint).encode()).hexdigest()[:12]
    rows = _rows(cfg, time.time() - ACK_WINDOW)
    if not any(r["kind"] == "sent" and r["id"] == push_id for r in rows) or \
            any(r["kind"] == "ack" and r["id"] == push_id and r.get("dev") == dev for r in rows):
        return False
    _ledger(cfg, "ack", {"id": push_id, "dev": dev})
    return True


def delivery(cfg: sys_config.Config, days: float = 7) -> dict:
    """Pushes accepted by the push services and pushes the devices confirmed, over the last `days` (pushes younger
    than the ack window are still on their way and not counted)."""
    now = time.time()
    rows = _rows(cfg, now - days * 86400 - ACK_WINDOW)
    sent = [r for r in rows if r["kind"] == "sent" and now - days * 86400 <= r["at"] <= now - 60]
    ids = {r["id"] for r in sent}
    acks = {(r["id"], r.get("dev")) for r in rows if r["kind"] == "ack" and r["id"] in ids}
    expected = sum(r.get("sent", 0) for r in sent)
    return {"days": days, "pushes": len(sent), "accepted": expected, "confirmed": len(acks),
            "rate": round(len(acks) / expected, 3) if expected else None}


def send(msg: dict, cfg: sys_config.Config) -> dict:
    """Deliver to every subscription; returns {"sent", "dropped", "failed"}."""
    import secrets
    from pywebpush import WebPushException, webpush
    log = sys_log.get_logger("push")
    pem = str(_vapid_pem(cfg))
    msg = {**outgoing(msg, cfg), "id": secrets.token_hex(8)}   # the device posts it back: delivery measured (M101)
    sent, dropped, failed = 0, [], 0
    for s in _load(cfg):
        if not push_host(s.get("endpoint", "")):       # C1090: one kept from before the check is never reached
            failed += 1
            continue
        try:
            webpush({"endpoint": s["endpoint"], "keys": s["keys"]}, json.dumps(msg), vapid_private_key=pem,
                    vapid_claims={"sub": cfg["AURORA_PUSH_SUBJECT"]}, ttl=12 * 3600, timeout=20,
                    # every push of Aurora's shows a notification: "high", or Android in Doze holds it for hours
                    # (6 October: 38 of 97 never confirmed, 12 of them around 17:00)
                    headers={"Urgency": "high"})
            sent += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):
                dropped.append(s["endpoint"])
            else:
                failed += 1
                log.warning("push to %s… failed: %s", s["endpoint"][:40], str(e)[:200])
        except Exception as e:                           # network: the next event tries again
            failed += 1
            log.warning("push to %s… failed: %s", s["endpoint"][:40], str(e)[:200])
    for ep in dropped:
        unsubscribe(ep, cfg)
    log.info("push %s: sent %d, dropped %d, failed %d", msg.get("tag"), sent, len(dropped), failed)
    if sent:
        _ledger(cfg, "sent", {"id": msg["id"], "sent": sent, "tag": msg.get("tag")})
    return {"sent": sent, "dropped": len(dropped), "failed": failed}
