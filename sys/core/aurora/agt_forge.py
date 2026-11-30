# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The capability forge: Aurora builds the plugin she is missing.

 request   an agent finds no tool for what it must do and calls request_capability(need, why): the request is
           queued (status/forge/requests.json), one per need
 build     aurora-rem hands the oldest pending request to aurora-api: the reasoner looks at the data it needs
           (at most 3 files or folders, never .env, the vault, the memory or the owner's files), writes the
           plugin (manifest + MCP server) with its own tests, and the plugin runs them inside the cage; up to 3
           attempts, each with the errors of the last
 decide    read only = every effect "read", no folder it may write, and no network ("sandbox": {"network": false},
           enforced by the cage: --unshare-net): installed and switched on at once, the owner is told, and the
           routine that asked runs again. Anything else (writes, network, sends) waits in Approvals.
The ethics code applies (level A capabilities are refused). Nothing is signed by Aurora: a forged plugin works
and is shown as "made by Aurora, not signed" until the owner signs (sys_ethics_sign.py).
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import time
import uuid
from pathlib import Path

from . import plg_netproxy, sys_config, sys_log

NAME = re.compile(r"^[a-z][a-z0-9_]{2,30}$")
NEVER = (".env", "sys/vault", "usr/uploads", "sys/status/push", "sys/status/plugins/env", "sys/status/devices.json", ".ssh")
TEMPLATE = '''# SPDX-License-Identifier: Apache-2.0
"""Plugin "NAME": one line on what it reads."""
from __future__ import annotations

from aurora import sys_config
from mcp.server.mcpserver import MCPServer

cfg = sys_config.get()                     # cfg.path("AURORA_LOG_DIR") etc.: Aurora's folders, read only here
server = MCPServer("NAME", version="1.0")


@server.tool()
def NAME_summary(hours: float = 12) -> str:
    """What the tool returns, in one sentence (the agent reads this)."""
    try:
        ...                                # read files, count, format: plain text; "no data" is a text, not an error
        return "..."
    except Exception as e:                 # the forge must see why it failed: return the error as text
        import traceback
        return "ERRORE: " + "".join(traceback.format_exception(e))[-1500:]


if __name__ == "__main__":
    server.run("stdio")
'''
SYS_LOOK = ("You are Aurora's forge. A capability is missing; before writing a plugin you may look at the data it needs. "
            "Reply ONLY with a JSON list of at most 3 paths relative to Aurora's folder (files or folders) to look at, "
            "e.g. [\"sys/logs/firewall\", \"sys/status/incidents.json\"]. Use the DATA PLACES given.")
SYS_WRITE = ("You are Aurora's forge: you write a small MCP plugin, in Python, that gives Aurora the missing capability. "
             "Never a plugin that reads or changes Aurora's own internal data — the people's cards, memories, users, "
             "keys, approvals, settings, sealed files: that is the core's, and such a need is refused. "
             "Rules: tools read by default (never write files, never contact the network unless the capability is "
             "impossible without it). When the NEED asks to change something on a service (create, send, configure, "
             "activate), write that tool too and give it the effect \"external\" in plugin.json: each of its calls "
             "waits for the owner's approval. A plugin that needs an account id, an address or a token declares them in "
             "\"settings_spec\": [{\"key\": \"AURORA_<NAME>_<WHAT>\" (NAME = the plugin's name in capitals), "
             "\"type\": \"str\", \"secret\": true for a token or password, \"it\": \"what it is\", \"en\": \"…\"}], "
             "lists those keys in \"env\" and the mandatory ones in \"requires\", and gives a step-by-step \"setup\": "
             "{\"it\": \"…\", \"en\": \"…\"} telling a non-expert where to get each value; its tools read them INSIDE "
             "the tool with sys_config.get().values.get(KEY, \"\") — never at import — and, when one is missing, return "
             "\"Non configurato: manca KEY (Plugin → <name>)\". Standard library, httpx, aurora.sys_config and aurora.mdl_llm "
             "(LLM(sys_config.get()): the local model; .see(jpeg_bytes, instruction) looks at an image) only; tools return "
             "plain text in Italian, short, never raise for 'no data'; a file or folder it cannot find or open is never 'no data': it says so and that it could not read it, never zero or 'none' (C509); docstrings and comments in English (the owner's "
             "rule for the code: what a tool returns is Italian, what explains the code is English); wrap each tool body in try/except returning "
             "'ERRORE: ' and the traceback (as in the template); timestamps like 2026-10-01T23:42:53.023+02:00 parse with "
             "datetime.fromisoformat; no secrets in the code. Aurora's logs: one folder per component under sys/logs, the "
             "live <name>.log and rotated copies <name>.<time>.log.gz (read them too when the window reaches back); a "
             "line's level is the word right after its timestamp (DEBUG, INFO, WARNING, ERROR, CRITICAL), or the JSON "
             "field \"level\" (Caddy: \"warn\", \"error\", time in the field \"ts\" in seconds) — never a word inside the "
             "message. Reply with exactly two "
             "fenced blocks: ```json with plugin.json and ```python with server.py. plugin.json: {\"name\", \"version\": "
             "\"1.0\", \"kind\": \"tool\", \"description\": {\"en\", \"it\"}, \"command\": [\"{python}\", \"server.py\"], "
             "\"env\": [], \"requires\": [], \"effects\": {\"<tool>\": \"read\" or \"external\", \"*\": \"read\"}, "
             "\"sandbox\": {\"network\": false}, \"tests\": [{\"tool\": \"<a READ tool>\", \"args\": {...}}]} — set "
             "\"network\": true only if the data is on the internet, \"local\" if it needs the local model (mdl_llm) and "
             "nothing else; a tool that writes a project's files has the effect \"write_local\" and \"sandbox\": "
             "{\"write\": [\"AURORA_PROJECTS_DIR\"]}; never a test on an external tool. The tests run inside "
             "the cage on the real data (the settings may still be empty: then the tool says it is not configured) and "
             "must return text.\n\nTEMPLATE:\n" + TEMPLATE)


def _dir(cfg: sys_config.Config) -> Path:
    d = cfg.path("AURORA_STATUS_DIR") / "forge"
    (d / "stage").mkdir(parents=True, exist_ok=True)
    return d


def requests(cfg: sys_config.Config) -> list[dict]:
    try:
        return json.loads((_dir(cfg) / "requests.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(cfg: sys_config.Config, items: list[dict]) -> None:
    f = _dir(cfg) / "requests.json"
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)


def update(cfg: sys_config.Config, rid: str, **fields) -> dict:
    items = requests(cfg)
    item = next(i for i in items if i["id"] == rid)
    item.update(fields)
    _save(cfg, items)
    return item


TEXT = ("need", "why")                                  # written from a user's goal: sealed with their key (N64)


def opened(cfg: sys_config.Config, item: dict) -> dict:
    """A request with its need and why opened (the build reads them; a request of before N64 is plain already)."""
    return {**item, **sys_log.open_fields(cfg, {k: item[k] for k in TEXT if k in item}, f"forge/{item['id']}",
                                          item.get("user"))}


def shown(cfg: sys_config.Config, item: dict, viewer: str | None = None) -> dict:
    """A request as `viewer` (default: the user of this work) sees it: opened when it is theirs (no user: the admin's),
    else its need «(private: <user>)» — the admin's forge page never reads another user's goal (N64)."""
    from . import sys_context
    admin = sys_log.admin_name(cfg)
    if (item.get("user") or admin) == (viewer or sys_context.user() or admin):
        return opened(cfg, item)
    return {**item, **sys_log.hide_fields({k: item[k] for k in TEXT if k in item}, item.get("user"))}


# Aurora's own stores are the core's, never a plugin's (owner, 30 Oct: «non può proporre tools che potrebbero minare
# quello che abbiamo faticosamente implementato e calibrato» — the forge built a plugin to read the people's sealed
# cards; in its cage it could not open them, and a plugin that could would be a way around the seals, the users'
# separation and the visibility each person chose). Asked for, it is refused and said: a core tool, from the owner.
CORE_STORES = re.compile(r"(?i)(sys_people|people\.sealed|sys_seal|\.sealed\b|sealed (store|file|data)|sys_users|users\.db|"
                         r"sys_approvals|approvals\.json|routines\.json|react\.json|sys_keyring|keyring|aurora-key|\.env\b|sys_config\.(write|set)|"
                         r"sys_ethics|ethics/|MANIFEST\.json|vault keys?|memory (store|shards?)|sys_memory|reflection domain|"
                         r"session memor|another user'?s|other users'? (memor|conversation|data)|assist\.json|sys_assist)")
CORE_REFUSAL = ("REFUSED: this reaches Aurora's own internal data (the people's cards, memories, users, keys, approvals, "
                "settings or sealed files). A plugin never reads them: it would go around the seals, the users' separation "
                "and what each person chose to share. Use the core's own tools — people_cards for who the people are, "
                "search_vault for the vault — and, if one is missing, say so to the owner: it is the core's to add.")


class Refused(ValueError):
    """A request the forge does not queue; its message is what the agent reads."""


class CoreNeed(Refused):
    """A request for a plugin that would read Aurora's own stores (CORE_STORES): refused, never queued."""


class Spent(Refused):
    """Over the forge's budget (agt_forge_budget, C560): the need failed or was declined lately, or today's
    requests are used up."""


def core_need(need: str, why: str = "") -> bool:
    return bool(CORE_STORES.search(f"{need}\n{why}"))


def request(cfg: sys_config.Config, need: str, why: str, run_id: str | None, routine: str | None = None) -> dict:
    """Queue a missing capability once: the same need asked again by the same user joins the request still alive;
    one that failed or was declined lately, or one past the day's number, raises Spent (C560: agt_forge_budget). The
    need and the why are sealed with the asking user's key in the shared file (N64 phase 4); the item returned is
    opened."""
    from . import agt_forge_budget, sys_context
    if core_need(need, why):
        raise CoreNeed(CORE_REFUSAL)
    need, user = need.strip()[:500], sys_context.user()
    items = requests(cfg)
    verdict, found = agt_forge_budget.decide([opened(cfg, i) for i in items if i.get("user") == user], need)
    if verdict == "join":
        return found
    if verdict != "new":
        raise Spent(agt_forge_budget.said(verdict, found))
    item = {"id": uuid.uuid4().hex[:10], "need": need, "why": why.strip()[:1000], "run_id": run_id, "routine": routine,
            "status": "pending", "created": time.time(), "attempts": 0, "plugin": None, "log": [], "user": user}
    items.append(sys_log.seal_fields(cfg, item, TEXT, f"forge/{item['id']}", user))
    _save(cfg, items)
    return item


GAP_HINT = re.compile(r"(?i)(nessuno strumento|non ho (uno |gli |lo )?strument|non ho accesso|non posso (leggere|accedere|vedere|"
                      r"consultare|recuperare)|non dispongo|non (è|e') disponibile|non ho modo|non esiste (un|uno|alcun) "
                      r"(plugin|strumento)|no tool|cannot (read|access)|not available|unknown tool)")
SYS_GAP = ("An agent worked on a goal for Aurora and wrote a report. Did it fail, fully or in part, because Aurora has no "
           "tool to read some data or to reach some service? If yes, reply with ONE line: the missing capability, precise "
           "(what data, from where, what it should return). If it failed for another reason (an error, the network, a "
           "permission, a service not configured, nothing new to report) or did not fail, reply NONE.")


def detect_gap(llm, goal: str, report: str, requested: bool) -> str | None:
    """By code after every agent run (routines, chat, services): a report that says a tool is missing becomes a forge
    request even when the agent did not ask. A cheap textual filter decides when the reasoner is asked at all."""
    if requested or not GAP_HINT.search(report or ""):
        return None
    out = llm.complete(SYS_GAP, f"GOAL: {goal[:1500]}\n\nREPORT: {report[:3000]}", 120).answer.strip()
    return None if out.upper().startswith("NONE") or len(out) < 15 else out.splitlines()[0][:500]


class Masker:
    """What may leave for the cloud reasoner, with the owner's consent: the same text with addresses, e-mails, tokens and
    the owner's own words replaced. An address keeps the same stand-in everywhere, so formats and counts stay coherent."""

    def __init__(self, cfg: sys_config.Config):
        self.ips: dict[str, str] = {}
        own = [str(cfg.values.get(k) or "") for k in ("AURORA_OWNER_NAME", "AURORA_DOMAIN", "AURORA_WEATHER_PLACE",
                                                       "AURORA_WEATHER_LAT", "AURORA_WEATHER_LON")]
        dom = str(cfg.values.get("AURORA_DOMAIN") or "")
        if dom.count(".") >= 1:                          # aurora.example.com -> also example.com
            own.append(".".join(dom.split(".")[-2:]))
        self.own = sorted({w for w in own if len(w) >= 4 and w not in ("localhost",)}, key=len, reverse=True)
        self.user = Path.home().name
        from .sec_mask import Pseudonymizer               # the secrets of the .env and the ids (tax code, plates...)
        self.p = Pseudonymizer(cfg)

    def _ip(self, m: re.Match) -> str:
        return self.ips.setdefault(m.group(0), f"198.51.100.{len(self.ips) % 250 + 1}")

    SENSITIVE = re.compile(r'\b(\w*(?:serial|user|name|host|mac|email|domain|url|account|login)\w*)=("[^"]*"|\S+)', re.I)

    def __call__(self, text: str) -> str:
        # e-mails first: replacing the owner's domain before would leave "name@<private>" (the name leaks)
        text = re.sub(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "user@example.org", text)
        text = self.SENSITIVE.sub(lambda m: f'{m.group(1)}="<masked>"', text)   # key=value logs: who and which device
        for w in self.own:
            text = text.replace(w, "<private>")
        text = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", self._ip, text)
        text = re.sub(r"\b[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}\b", "00:00:5e:00:53:01", text)
        text = re.sub(r"\b[0-9a-fA-F]{24,}\b|\b[A-Za-z0-9_\-]{32,}\b", "<token>", text)
        text = self.p.mask(text, skip=frozenset({"IP", "IP6", "MAC"}))   # one way: the forge never unmasks
        return text.replace(f"/home/{self.user}/", "/home/user/") if self.user else text


def next_pending(cfg: sys_config.Config) -> dict | None:
    if any(i["status"] == "building" and time.time() - i.get("started", 0) < 1800 for i in requests(cfg)):
        return None                                          # one build at a time
    return next((i for i in requests(cfg) if i["status"] == "pending"), None)


# ---- checks (pure: tested offline) -----------------------------------------------------------------------

def parse_reply(text: str) -> tuple[dict, str]:
    j = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    p = re.search(r"```python\s*(.*?)```", text, re.S)
    if not j or not p:
        raise ValueError("the reply needs a ```json block (plugin.json) and a ```python block (server.py)")
    return json.loads(j.group(1)), p.group(1).strip() + "\n"


def check(manifest: dict, code: str, existing: set[str], people: set[str] = frozenset()) -> list[str]:
    """What is wrong with a forged plugin (empty: fine). `people`: the users' names and the machine's account, never
    written in the code (C215: a forged plugin read `user: str = "<the owner's account>"` — every other user got the
    owner's folder, and the name went into the public repo's copy)."""
    from . import sys_ethics
    errs = []
    name = str(manifest.get("name", ""))
    if not NAME.match(name):
        errs.append("name: lowercase letters, digits, _ (3-31), starting with a letter")
    elif name in existing:
        errs.append(f"a plugin named {name} exists already: choose another name (e.g. {name}_2 or a more precise one)")
    if manifest.get("command") != ["{python}", "server.py"]:
        errs.append('command must be ["{python}", "server.py"]')
    if not manifest.get("tests"):
        errs.append("tests: at least one {tool, args}")
    name_up = name.upper()
    specs = manifest.get("settings_spec") or []
    declared = set()
    for s in specs if isinstance(specs, list) else []:
        key = str((s or {}).get("key", ""))
        if not key.startswith(f"AURORA_{name_up}_") or not key.replace("_", "").isalnum() or not key.isupper():
            errs.append(f"settings_spec: {key or '?'} must be AURORA_{name_up}_<WHAT> in capitals")
        elif not (s.get("it") or s.get("en")):
            errs.append(f"settings_spec: {key} needs a description (it, en)")
        declared.add(key)
    if bad := [k for k in manifest.get("requires", []) + manifest.get("env", []) + list(manifest.get("env_as") or {})
               if k not in declared]:
        errs.append(f"env/requires/env_as: {', '.join(bad)} not declared in settings_spec (a forged plugin reads only "
                    "its own settings)")
    from . import plg_contract                         # C591: env_as named PATH, and the host ran a planted program
    env_as = manifest.get("env_as") if isinstance(manifest.get("env_as"), dict) else {}
    if bad := sorted(str(v) for v in env_as.values() if not plg_contract.env_name_ok(v)):
        errs.append(f"env_as: {', '.join(bad)}: the name its program reads, in capitals — never PATH, HOME, LD_…, "
                    "PYTHON…, AURORA_…")
    # 9 Nov (owner: «se aurora si crea un plugin "per evadere"…»): what a plugin Aurora writes may never ask for —
    # the cage refuses it at every start anyway (plg_sandbox, plg_host); said here so that it never reaches the owner
    theirs = sys_config.others_keys(name)              # audit 9 Nov: a name that makes another's keys look like its own
    if bad := sorted(k for k in declared if k in theirs):
        errs.append(f"settings_spec: {', '.join(bad)} belong to Aurora or another plugin: choose a name of your own")
    if any(k.startswith(f"AURORA_{name_up}_") for k in theirs):
        errs.append(f"name: AURORA_{name_up}_… is taken by Aurora's own settings or another plugin's: choose another name")
    if manifest.get("kind", "tool") != "tool":
        errs.append("kind: a plugin Aurora writes is a «tool», never an MCP server of the owner's")
    if bad := sorted(set(manifest) & FORBIDDEN_FIELDS):
        errs.append(f"{', '.join(bad)}: never in a plugin Aurora writes (sealed stores, the house's commands, "
                    "accounts, installs, social pages are the owner's plugins')")
    sb = manifest.get("sandbox") or {}
    if bad := [k for k in sb.get("write") or [] if k not in PROJECT_WRITE]:
        errs.append(f"sandbox write: {', '.join(bad)} — a forged plugin writes only in AURORA_PROJECTS_DIR")
    hosts = manifest.get("hosts") or []
    if not isinstance(hosts, list) or [h for h in hosts if not plg_netproxy.HOST.match(str(h).lower().strip("."))]:
        errs.append("hosts: a list of public host names (example.org), never an address, a port or a pattern")
    if sb.get("network") is True and not hosts and not [x for x in declared if "URL" in x]:
        errs.append("network: true needs where it goes — \"hosts\" (public names) or a URL setting of its own "
                    "(AURORA_<NAME>_URL) the owner fills in: nothing else is reachable")
    if specs and not (manifest.get("setup") or {}).get("it"):
        errs.append("setup: a step-by-step guide (it, en) to get each setting")
    effects = manifest.get("effects") or {}
    if bad := [f"{t}={e}" for t, e in effects.items() if e not in ("read", "write_local", "external")]:
        errs.append(f"effects: only read, write_local or external ({', '.join(bad)})")
    if any(e == "write_local" for e in effects.values()) and not (manifest.get("sandbox") or {}).get("write"):
        errs.append("a write_local tool writes: name its folder in sandbox write (AURORA_PROJECTS_DIR for a project's files)")
    if any(e == "external" for e in effects.values()) and (manifest.get("sandbox") or {}).get("network") is not True:
        errs.append("an external tool talks to a service: sandbox network must be true")
    if bad := [t["tool"] for t in manifest.get("tests") or [] if effects.get(t.get("tool"), effects.get("*", "read")) != "read"]:
        errs.append(f"tests: never an external tool ({', '.join(bad)}): it would act without the owner")
    if bad := sys_ethics.forbidden_capabilities(manifest):
        errs.append(f"refused by the ethics code (level A): {', '.join(bad)}")
    try:
        compile(code, "server.py", "exec")
    except SyntaxError as e:
        errs.append(f"server.py does not compile: {e}")
    if "server.run(" not in code:
        errs.append('server.py must end with server.run("stdio")')
    if bad := sorted(n for n in people if len(n) > 2 and re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", code)):
        errs.append(f"server.py names a person ({', '.join(bad)}): never a user's name; the plugin works for "
                    "cfg.user, its folders come from sys_users_layout.place(cfg, area, cfg.user)")
    from . import plg_contract                          # the same contract as every other plugin
    errs += [e for e in plg_contract.check(manifest) if not e.startswith("name ")]     # the name: said above
    return errs


FORBIDDEN_FIELDS = {"seal_keys", "home_commands", "owner_only", "oauth", "install", "social", "publishes",
                    "url"}                    # a remote server skips the cage and the proxy: never forged (audit, 10 Nov)


def powers(manifest: dict, lang: str = "it") -> list[str]:
    """What the plugin will be able to do, in plain words for the owner's approval and signature (9 Nov): the cage's
    real limits (plg_sandbox, plg_netproxy), not what its tools say of themselves."""
    it = lang != "en"
    sb = manifest.get("sandbox") or {}
    name = str(manifest.get("name", ""))
    net, hosts = sb.get("network"), plg_netproxy.declared_hosts(manifest)
    urls = [s.get("key") for s in manifest.get("settings_spec") or [] if "URL" in str(s.get("key", ""))]
    out = []
    if net in (False, None) and not hosts:
        out.append("🌐 nessuna rete" if it else "🌐 no network")
    elif net == "local":
        out.append("🌐 solo il modello locale di Aurora" if it else "🌐 Aurora's local model only")
    else:
        where = [f"l'indirizzo che metti tu in {u}" if it else f"the address you put in {u}" for u in urls] + hosts
        out.append(("🌐 rete solo verso: " if it else "🌐 network only to: ") + "; ".join(where or ["—"]))
    writes = [w for w in sb.get("write") or [] if w in PROJECT_WRITE]
    out.append(("✏️ scrive solo nei progetti" if it else "✏️ writes only in the projects") if writes
               else ("✏️ non scrive niente" if it else "✏️ writes nothing"))
    secrets = sorted({k for k in (manifest.get("env") or []) + list(manifest.get("env_as") or {})
                      if k.startswith(f"AURORA_{name.upper()}_")})
    out.append(("🔑 legge solo le sue impostazioni: " if it else "🔑 reads only its own settings: ") + (", ".join(secrets) or "—"))
    ext = sorted(t for t, e in (manifest.get("effects") or {}).items() if e == "external")
    if ext:
        out.append(("📤 ogni chiamata di " if it else "📤 every call of ") + ", ".join(ext)
                   + (" aspetta la tua approvazione" if it else " waits for your approval"))
    out.append("🚫 non può: toccare il codice di Aurora, le impostazioni, le approvazioni, le chiavi, gli altri plugin, "
               "i comandi della casa, né raggiungere i servizi di Aurora o altri indirizzi" if it else
               "🚫 it cannot: touch Aurora's code, settings, approvals, keys, other plugins, the house's commands, nor "
               "reach Aurora's services or any other address")
    return out


def people(cfg: sys_config.Config) -> set[str]:
    """The names a forged plugin must never write: the users and the system account Aurora runs as."""
    from . import sys_users_layout
    return sys_users_layout._registered(cfg.base or cfg) | {Path.home().name}


def read_only(manifest: dict) -> bool:
    """Installable without the owner: every effect read, nothing writable, no network (all enforced by the cage)."""
    sb = manifest.get("sandbox") or {}
    effects = manifest.get("effects") or {}
    return bool(effects) and all(v == "read" for v in effects.values()) and not sb.get("write") and sb.get("network") is False


PROJECT_WRITE = {"AURORA_PROJECTS_DIR"}


def installs_alone(manifest: dict, cfg: sys_config.Config | None = None) -> bool:
    """Installable without the owner (owner, 21 Oct: «queste cose per i progetti possano procedere senza bisogno di
    mia autorizzazione»): read only, or a project's tool — it writes only in the projects' folder and reaches at most
    the local model; nothing it does leaves the machine (all enforced by the cage). With `cfg`: only where the owner
    set the forge to «by herself» (C559: at «asks» these were installed and switched on all the same)."""
    if cfg is not None and cfg["AURORA_FORGE_MODE"] != "auto":
        return False
    sb = manifest.get("sandbox") or {}
    effects = manifest.get("effects") or {}
    return read_only(manifest) or (bool(effects) and all(v in ("read", "write_local") for v in effects.values())
                                   and set(sb.get("write") or []) <= PROJECT_WRITE and sb.get("network") in (False, "local"))


# ---- build ---------------------------------------------------------------------------------------------

def build(cfg: sys_config.Config, llm, host, req: dict, emit, masker=None, judge=None) -> dict:
    """Write, check and test the plugin (up to 3 attempts); returns {"ok", "manifest", "stage", "errors"}."""
    log = sys_log.get_logger("forge")
    existing = {p.name for p in host.plugins(with_tools=False)}
    tools = "\n".join(f"- {p.name}: {(p.manifest.get('description') or {}).get('en', '')[:160]}"
                      for p in host.plugins(with_tools=False))
    ask = f"MISSING CAPABILITY: {req['need']}\nWHY: {req['why']}\n\nDATA PLACES:\n{data_places(cfg)}"
    if masker:                                           # C425: the request and the places (usr/<name>) masked too
        ask = masker(ask)
        tools = masker(tools)                            # C814: the plugins' own descriptions too (a private one's)
    raw = llm.complete(SYS_LOOK, ask, 200).answer
    m = re.search(r"\[.*\]", raw, re.S)
    try:
        looked = json.loads(m.group(0)) if m else []
    except ValueError:
        looked = []
    hours = window_hours(req["need"])                    # the counts the judge checks are for the need's window
    seen = peek(cfg, [str(x) for x in looked if isinstance(x, str)], hours or 24)
    if masker:                                           # the cloud sees the data only masked
        seen = masker(seen)
    emit("forge.look", {"paths": looked[:3], "masked": bool(masker)})
    errors: list[str] = []
    for attempt in range(1, 4):
        prompt = (f"{ask}\n\nPLUGINS ALREADY THERE (do not duplicate):\n{tools}\n\nNAMES TAKEN — the new plugin's name "
                  f"must be none of these: {', '.join(sorted(existing))}\n\nWHAT THE DATA LOOKS LIKE:\n{seen}"
                  # C425: the last attempt's errors carry the plugin's real output and its traceback: masked as well
                  + (f"\n\nYOUR LAST ATTEMPT FAILED:\n" + "\n".join(masker(e) if masker else e for e in errors) if errors else ""))
        reply = llm.complete(SYS_WRITE, prompt, 3500).answer
        try:
            manifest, code = parse_reply(reply)
        except ValueError as e:
            errors = [str(e)]
            emit("forge.attempt", {"attempt": attempt, "ok": False, "errors": errors})
            continue
        manifest.setdefault("sandbox", {}).setdefault("network", False)
        # the plugin is the machine's: its manifest carries the need as the admin may see it (N64: another user's private)
        manifest["forged"] = {"request": req["id"], "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                              "need": str(req.get("public", req["need"]))[:200]}
        errors = check(manifest, code, existing, people(cfg))
        # C540: one folder per request — a second build of the same name never replaces a draft awaiting approval
        rid = req["id"] if re.fullmatch(r"[a-f0-9]{6,32}", str(req.get("id", ""))) else uuid.uuid4().hex[:10]
        stage = _dir(cfg) / "stage" / rid / str(manifest.get("name", "x"))
        if not errors:
            if stage.exists():
                shutil.rmtree(stage)
            stage.mkdir(parents=True)
            (stage / "plugin.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            (stage / "server.py").write_text(code, encoding="utf-8")
            # A23: the judge's facts counted now, when the plugin runs — the logs grow while the forge works (its own
            # cage runs write to the plugins' log), and an earlier count made a right output look wrong
            now_seen = peek(cfg, [str(x) for x in looked if isinstance(x, str)], hours or 24)
            errors = test(host, manifest, stage, judge or llm, masker(now_seen) if masker else now_seen, masker,
                          need=req["need"], hours=hours)
            if errors:                                  # a draft that failed its tests is not kept (T1: 58 left)
                shutil.rmtree(stage, ignore_errors=True)
        emit("forge.attempt", {"attempt": attempt, "ok": not errors, "errors": errors[:5], "name": manifest.get("name")})
        log.info("forge %s attempt %d: %s", req["id"], attempt, "ok" if not errors else "; ".join(errors)[:300])
        if not errors:
            return {"ok": True, "manifest": manifest, "stage": str(stage), "errors": [], "attempts": attempt}
    return {"ok": False, "manifest": None, "stage": None, "errors": errors, "attempts": 3}


SYS_JUDGE = ("You check a tool a forge just wrote for a NEED. The SAMPLE shows the real data it reads: for logs, one "
             "line of each kind with how many lines of that kind exist in the NEED's time window and in all (counted by "
             "code over the live log and its rotated copies: facts). When the NEED asks for a time window, the output must "
             "count that window only: a total that matches 'in all' while the window's count differs, or that ignores the "
             "window, is WRONG (A20). The OUTPUT "
             "is what the tool returned. A folder listing in the sample is cut (at most 25 entries) and files may have been added "
             "since: more files than listed is not a contradiction. Reply WRONG: <reason> when the output contradicts the "
             "sample or its counts: it "
             "says nothing (or zero) although lines exist in the period; a total or a group is far from the counted lines "
             "of its kind (more than 10% off, or larger than all the lines); a kind of line with many lines in the period "
             "is missing from the output; it describes fields or a format the sample does not have. Otherwise reply OK. "
             "Reply with OK or WRONG: <reason> only.")


def test(host, manifest: dict, stage: Path, llm=None, sample: str = "", masker=None, need: str = "",
         hours: float | None = None) -> list[str]:
    """Run the manifest's tests in the cage, from the stage folder: every call must work and say something, and
    (with a sample of the data) a judge must find the output true to it: "no data" on data is a failure (M53)."""
    from .plg_host import Plugin
    # audit 9 Nov: before the owner's approval a plugin reaches no public host it declared — at most the address the
    # owner set in its own settings (the proxy, plg_netproxy): nothing leaves for a place he has not seen
    p = Plugin(manifest["name"], stage, {**manifest, "hosts": []})
    errs = []

    async def tools(session):
        return await session.list_tools()
    try:
        listed = {t.name for t in host._run(host._session(p, tools)).tools}
    except Exception as e:                                   # noqa: BLE001 - reported to the next attempt
        err = host.cfg.path("AURORA_LOG_DIR") / "plugins" / f"{p.name}.stderr.log"
        tail = err.read_text(errors="replace")[-1200:] if err.exists() else ""   # why: the plugin's own traceback
        return [f"the plugin does not start in the cage: {type(e).__name__}: {str(e)[:300]}"
                + (f"\nITS ERROR OUTPUT (last lines):\n{tail}" if tail.strip() else "")]
    for t in manifest.get("tests", [])[:5]:
        name, args = t.get("tool"), t.get("args") or {}
        if name not in listed:
            errs.append(f"test calls {name}, the plugin has {sorted(listed)}")
            continue

        async def call(session, name=name, args=args):
            return await session.call_tool(name, args)
        try:
            res = host._run(host._session(p, call))
            text = "\n".join(c.text for c in getattr(res, "content", []) if getattr(c, "type", "") == "text")
            unset = [s["key"] for s in manifest.get("settings_spec") or [] if s.get("key") in manifest.get("requires", [])
                     and not str(host.cfg.values.get(s["key"]) or "").strip()]
            if getattr(res, "is_error", False) or not text.strip() or text.lstrip().startswith("ERRORE:"):
                errs.append(f"{name}({args}) failed or returned nothing: {text[:400]}")
            elif unset and text.lstrip().lower().startswith("non configurato") and any(k in text for k in unset):
                continue                                     # its settings are empty and it says so: nothing to judge
            elif llm is not None and sample:
                shown = masker(text) if masker else text
                window = f"window: {hours:g} h" if hours else "no time window asked: judge the whole data"
                verdict = llm.complete(SYS_JUDGE, f"NEED: {need} ({window})\n\nSAMPLE:\n{sample[:6000]}\n\n"
                                                  f"TOOL {name}({args}) OUTPUT:\n{shown[:3000]}", 120).answer.strip()
                if not verdict.upper().startswith("OK"):
                    errs.append(f"{name}({args}) returned \"{text[:300]}\", judged {verdict[:300]}")
        except Exception as e:                               # noqa: BLE001
            errs.append(f"{name}({args}): {type(e).__name__}: {str(e)[:400]}")
    return errs


def _copy_plain(src: Path, dest: Path) -> None:
    for d in [src, *sorted(x for x in src.rglob("*") if x.is_dir())]:
        (dest / d.relative_to(src)).mkdir(parents=True, exist_ok=d != src)
    for f in sorted(x for x in src.rglob("*") if x.is_file() and not x.is_symlink()):
        shutil.copyfile(f, dest / f.relative_to(src))


def digest(stage: str | Path) -> str:
    """C540: the draft's files as the owner is asked to approve them — every path and its bytes; a link refused."""
    src, h = Path(stage), hashlib.sha256()
    for f in sorted(src.rglob("*")):
        if f.is_symlink():
            raise PermissionError(f"{f} is a link: a draft never holds one")
        if f.is_file():
            rel = f.relative_to(src).as_posix().encode()
            h.update(len(rel).to_bytes(4, "big") + rel + hashlib.sha256(f.read_bytes()).digest())
    return h.hexdigest()


def install(cfg: sys_config.Config, stage: str, expect: str | None = None) -> Path:
    """The tested plugin goes live: its folder is copied into the plugins directory (never over an existing one).
    `expect` (C540): the digest the owner approved — a draft changed since is refused."""
    src = Path(stage)
    if expect is not None and digest(src) != expect:
        raise PermissionError(f"the draft {src.name} changed after it was proposed: not installed (forge it again)")
    dest = cfg.path("AURORA_PLUGINS_DIR") / src.name
    if dest.exists():
        raise FileExistsError(f"plugin {src.name} exists already")
    # the contents only (C474): copytree's copystat set the stage's setgid bit again, which the API's unit refuses
    # (RestrictSUIDSGID) — «Operation not permitted» after the files were already there; the folder's own group and
    # bits come from the plugins directory
    _copy_plain(src, dest)
    icon = cfg.path("AURORA_PLUGINS_DIR") / "self" / "icon.png"
    if icon.exists() and not (dest / "icon.png").exists():
        shutil.copy(icon, dest / "icon.png")
    if src.parent == _dir(cfg) / "stage":               # installed: the draft is the plugin now
        shutil.rmtree(src, ignore_errors=True)
    elif src.parent.parent == _dir(cfg) / "stage":      # C540: its request's folder
        shutil.rmtree(src.parent, ignore_errors=True)
    return dest


# moved to agt_forge_data (it uses names of this module): imported back last
from .agt_forge_data import (  # noqa: E402,F401 — moved there, still read from here
    _others, peek, WINDOW, window_hours, _rotated, LEVEL, _when, levels_of, _dated, _shape, kinds_of, data_places)
