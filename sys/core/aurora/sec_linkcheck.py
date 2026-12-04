# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A link's reputation before Aurora opens it (owner, 2026-10-13: «per evitare che aurora nella chat sia obbligata ad
accedere a link dubbi… virus total… nel caso si rifiuta di accedere indicando il motivo»; «lo metterei
come controllo plugin attivo di default… con le spunte sui servizi da usare»).

The plugin «linkcheck» (on by default) holds the switches and the keys; this module does the check, for the pages
the answers open (kno_web.page), for every tool call of an agent that carries a link (agt_loop), and for the plugin's
own tool. The services the owner ticks — each needs its key, except the checks of the link itself:
    form        always: credentials in the link (user@host), a host in punycode (a look-alike), a raw IP
    virustotal  VirusTotal v3: the URL's last analysis by ~90 engines (malicious ≥ 2 → malicious; 1 or suspicious → suspicious)
    urlhaus     abuse.ch URLhaus: a listed malware URL or host → malicious
    abuseipdb   AbuseIPDB, for a raw IP or the host's address (the netintel key): confidence ≥ 75 malicious, ≥ 25 suspicious
Blocked: any «malicious»; with AURORA_LINKCHECK_STRICT also a «suspicious» one. A service that fails or has no key
says «not checked», never «clean». Only the link's site («scheme://host[:port]/») is sent and kept — a token in the
path or the query never leaves (C734); the link's own form is checked whole, here. Verdicts are kept a day (<STATUS>/linkcheck.json): quotas are small (VirusTotal's
free one: 4 a minute, 500 a day)."""
from __future__ import annotations

import base64
import ipaddress
import json
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from . import sys_config, sys_log
from .sys_lang import say as _t   # each sentence in the reader's language (C526)

SERVICES = ("virustotal", "urlhaus", "abuseipdb")
KEEP_S = 24 * 3600
_lock = threading.Lock()
RANK = {"clean": 0, "unknown": 0, "suspicious": 1, "malicious": 2}


def _on(cfg, key: str, default: bool = False) -> bool:
    try:
        v = cfg[key]
    except KeyError:
        return default
    return v if isinstance(v, bool) else str(v).strip().lower() in sys_config.TRUE_WORDS


def _val(cfg, key: str) -> str:
    try:
        return str(cfg[key] or "").strip()
    except KeyError:
        return ""


def enabled(cfg) -> bool:
    """The plugin «linkcheck» is on (the Plugins page): on unless switched off."""
    f = cfg.path("AURORA_STATUS_DIR") / "plugins.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("linkcheck", {}).get("enabled", True)
    except (OSError, ValueError):
        return True


def site(url: str) -> str:
    """The link's site, «scheme://host[:port]/»: all that leaves the machine and all that is kept (C734: a token or a
    private query in the path never reaches a reputation service, nor the cache)."""
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"
    return f"{u.scheme.lower() or 'https'}://{host}{f':{u.port}' if u.port else ''}/"


def _key(k: str) -> str:
    """A link is kept by its site; another key (sec_filecheck's «file:<sha256>») as it is."""
    return site(k) if k.lower().startswith(("http://", "https://")) else k


def _lkey(k: str) -> str:
    """C982 (C958): the key with the reader's language — a verdict's reasons are words, kept a day: the first reader's
    language was everyone's until the next day."""
    from .sys_lang import reader
    return f"{_key(k)}|{reader()}"


def _cache_file(cfg) -> Path:
    return cfg.path("AURORA_STATUS_DIR") / "linkcheck.json"


def _cached(cfg, url: str) -> dict | None:
    try:
        d = json.loads(_cache_file(cfg).read_text(encoding="utf-8")).get(_lkey(url))
    except (OSError, ValueError):
        return None
    link = _key(url) != url or url.lower().startswith(("http://", "https://"))
    ok = d and (not link or "levels" in d) and time.time() - d.get("at", 0) < KEEP_S   # C734: a link's old verdict: asked again
    return d if ok else None


def _keep(cfg, url: str, verdict: dict) -> None:
    """The day's memory of a verdict; only a saving of quota: a plugin's sandbox sees the status folder read-only, and
    the check goes on without it (C369: every check_link of the plugin failed on that write)."""
    try:
        _write(cfg, url, verdict)
    except OSError as e:
        sys_log.get_logger("security").debug("link verdict not kept (%s): %s", type(e).__name__, site(url))


def _write(cfg, url: str, verdict: dict) -> None:
    with _lock:
        f = _cache_file(cfg)
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        now = time.time()
        d = {k: v for k, v in d.items() if now - v.get("at", 0) < KEEP_S and k == _key(k)}   # C734: whole links dropped
        d[_lkey(url)] = verdict
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)


# ---- the link itself (no service) -------------------------------------------------------------------------------

def form(url: str) -> tuple[str, list[str]]:
    u = urlsplit(url)
    host = (u.hostname or "").lower()
    why, level = [], "clean"
    if u.username or u.password:
        why.append(_t("il link contiene credenziali (utente@host): un trucco classico per mascherare il sito vero", "the link holds credentials (user@host): a classic trick to mask the real site"))
        level = "suspicious"
    if any(p.startswith("xn--") for p in host.split(".")):
        why.append(_t(f"il nome del sito è in punycode ({host}): può imitare un altro sito con lettere simili", f"the site's name is in punycode ({host}): it can imitate another site with similar letters"))
        level = "suspicious"
    return level, why


def _ip_of(host: str) -> str | None:
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        try:
            return socket.gethostbyname(host)
        except OSError:
            return None


# ---- the services -----------------------------------------------------------------------------------------------

def virustotal(c: httpx.Client, cfg, url: str) -> tuple[str, str]:
    key = _val(cfg, "AURORA_LINKCHECK_VIRUSTOTAL_KEY")
    if not key:
        return "unknown", _t("VirusTotal: nessuna chiave", "VirusTotal: no key")
    vid = base64.urlsafe_b64encode(url.encode()).decode().strip("=")
    r = c.get(f"https://www.virustotal.com/api/v3/urls/{vid}", headers={"x-apikey": key})
    if r.status_code == 404:
        return "unknown", _t("VirusTotal: link mai analizzato", "VirusTotal: link never analysed")
    r.raise_for_status()
    s = r.json()["data"]["attributes"].get("last_analysis_stats", {})
    bad, sus = int(s.get("malicious", 0)), int(s.get("suspicious", 0))
    level = "malicious" if bad >= 2 else "suspicious" if bad or sus else "clean"
    return level, _t(f"VirusTotal: {bad} motori lo dicono malevolo, {sus} sospetto", f"VirusTotal: {bad} engines call it malicious, {sus} suspicious")


def urlhaus(c: httpx.Client, cfg, url: str) -> tuple[str, str]:
    key = _val(cfg, "AURORA_LINKCHECK_URLHAUS_KEY")
    if not key:
        return "unknown", _t("URLhaus: nessuna chiave (abuse.ch, gratuita)", "URLhaus: no key (abuse.ch, free)")
    r = c.post("https://urlhaus-api.abuse.ch/v1/url/", data={"url": url}, headers={"Auth-Key": key})
    r.raise_for_status()
    d = r.json()
    if d.get("query_status") == "ok":
        return "malicious", _t(f"URLhaus: link di malware noto ({d.get('threat') or 'malware'}, {d.get('url_status', '')})", f"URLhaus: a known malware link ({d.get('threat') or 'malware'}, {d.get('url_status', '')})")
    host = urlsplit(url).hostname or ""
    r = c.post("https://urlhaus-api.abuse.ch/v1/host/", data={"host": host}, headers={"Auth-Key": key})
    if r.is_success and r.json().get("query_status") == "ok" and int(r.json().get("url_count") or 0):
        return "suspicious", _t(f"URLhaus: il sito {host} ha ospitato {r.json()['url_count']} link di malware", f"URLhaus: the site {host} hosted {r.json()['url_count']} malware links")
    return "clean", _t("URLhaus: non presente", "URLhaus: not listed")


def abuseipdb(c: httpx.Client, cfg, url: str) -> tuple[str, str]:
    key = _val(cfg, "AURORA_ABUSEIPDB_KEY")
    if not key:
        return "unknown", _t("AbuseIPDB: nessuna chiave (quella del plugin netintel)", "AbuseIPDB: no key (the netintel plugin's)")
    ip = _ip_of(urlsplit(url).hostname or "")
    if not ip:
        return "unknown", _t("AbuseIPDB: indirizzo del sito non risolto", "AbuseIPDB: the site's address did not resolve")
    r = c.get("https://api.abuseipdb.com/api/v2/check", params={"ipAddress": ip, "maxAgeInDays": 90},
              headers={"Key": key, "Accept": "application/json"})
    r.raise_for_status()
    score = int(r.json()["data"].get("abuseConfidenceScore", 0))
    level = "malicious" if score >= 75 else "suspicious" if score >= 25 else "clean"
    return level, _t(f"AbuseIPDB: {ip} segnalato con affidabilità {score}%", f"AbuseIPDB: {ip} reported with confidence {score}%")


CHECKS = {"virustotal": virustotal, "urlhaus": urlhaus, "abuseipdb": abuseipdb}


def check(url: str, cfg: sys_config.Config | None = None, client: httpx.Client | None = None) -> dict:
    """{"url", "blocked", "level", "reasons": [...], "checked": [services that answered], "at"}."""
    cfg = cfg or sys_config.get()
    from . import sec_detonate                       # a site caught by Aurora's own honeypot: refused, switch or not
    caught = sec_detonate.listed(cfg, url)
    if caught:
        return {"url": url, "blocked": True, "level": "malicious", "checked": ["honeypot"], "at": time.time(),
                "reasons": [_t(f"l'honeypot di Aurora: questo sito ha tentato una prompt injection ({caught['why'][:200]})", f"Aurora's honeypot: this site tried a prompt injection ({caught['why'][:200]})")]}
    if not enabled(cfg):
        return {"url": url, "blocked": False, "level": "unknown", "reasons": [_t("controllo dei link spento", "link check off")], "checked": []}
    own_level, own_why = form(url)                    # the whole link, here only: credentials in it, a look-alike host
    hit = _cached(cfg, url)
    if hit:
        return _with_form(hit, url, own_level, own_why, cfg) | {"cached": True}
    out = _services(cfg, site(url), client)
    _keep(cfg, url, out)
    out = _with_form(out, url, own_level, own_why, cfg)
    sys_log.trace("security", "linkcheck", {k: out[k] for k in ("url", "blocked", "level", "checked")})
    return out


def _blocked(cfg, levels: list[str]) -> bool:
    if not levels:
        return False
    strict = _on(cfg, "AURORA_LINKCHECK_STRICT", False)
    worst = max(levels, key=lambda x: RANK[x])
    return worst == "malicious" or (strict and worst == "suspicious") or levels.count("suspicious") >= 2


def _with_form(v: dict, url: str, level: str, why: list[str], cfg) -> dict:
    """The site's verdict with the whole link's own form added (never sent, never kept)."""
    levels = [level] + list(v.get("levels", []))
    worst = max(levels, key=lambda x: RANK[x])
    if worst == "clean" and not v.get("checked"):         # C733: no service answered — the form alone says «unknown»
        worst = "unknown"
    return {**v, "url": url, "level": worst, "levels": levels, "reasons": why + list(v.get("reasons", [])),
            "checked": ["form"] + list(v.get("checked", [])), "blocked": _blocked(cfg, levels)}


def _services(cfg, url: str, client: httpx.Client | None) -> dict:
    """The services' verdict on a site (C734: they see «scheme://host/» only); the form is the caller's."""
    checked, levels, reasons = [], [], []
    own = client is None
    c = client or httpx.Client(timeout=8, headers={"User-Agent": "Aurora/1.0 (link reputation)"})
    try:
        for name in SERVICES:
            if not _on(cfg, f"AURORA_LINKCHECK_{name.upper()}", name in ("virustotal", "urlhaus")):
                continue
            try:
                lv, why = CHECKS[name](c, cfg, url)
            except Exception as e:                    # noqa: BLE001 — a service down: «not checked», never «clean»
                lv, why = "unknown", _t(f"{name}: non risponde ({type(e).__name__})", f"{name}: does not answer ({type(e).__name__})")
            reasons.append(why)
            if lv != "unknown":
                checked.append(name)
                levels.append(lv)
    finally:
        if own:
            c.close()
    worst = max(levels, key=lambda x: RANK[x]) if levels else "unknown"
    return {"url": url, "level": worst, "levels": levels, "reasons": reasons, "checked": checked, "at": time.time()}


def refusal(v: dict) -> str:
    """The words of a refusal, in the reader's language, with the reasons the services gave."""
    quiet = ("nessuna chiave", "nessuna credenziale", "non presente", "mai analizzato",      # no verdict: not a reason
             "no key", "no credential", "not listed", "never analysed")
    bad = [r for r in v["reasons"] if not r.endswith(quiet)]
    return (_t(f"Non apro questo link ({v['url'][:120]}): la sua reputazione è «{v['level']}». ",
               f"I am not opening this link ({v['url'][:120]}): its reputation is «{v['level']}». ")
            + "; ".join(bad[:4]) + _t(". Se sei sicuro che sia innocuo, aprilo tu dal browser.",
                                      ". If you are sure it is harmless, open it yourself in the browser."))


def tool_call(cfg, plugin: str, args: dict, emit, log) -> str:
    """An agent's tool call that carries a link (agt_loop): "" to go on, or the refusal the agent gets instead of the
    call — the services' reasons, to tell the owner (owner, 2026-10-13: «si rifiuta di accedere indicando il motivo»)."""
    if plugin == "linkcheck":
        return ""
    links = [v.strip() for v in args.values() if isinstance(v, str) and v.strip().lower().startswith(("http://", "https://"))]
    for url in links[:3]:
        try:
            v = check(url, cfg)
        except Exception as e:                           # noqa: BLE001 — not checked: said in the log, the call goes on
            log.warning("link check failed for %s: %s", url[:100], e)
            continue
        if v["blocked"]:
            emit("link.refused", {"url": url[:300], "level": v["level"], "reasons": v["reasons"][:6]})
            return "REFUSED: " + refusal(v)
    return ""


def report_virustotal(cfg, url: str, why: str, client: httpx.Client | None = None) -> str:
    """The owner approved it: the URL sent for analysis, a «malicious» vote and a comment with the reason. A vote
    weighs in VirusTotal's community score; the engines decide what is blocked — said, not promised."""
    key = _val(cfg, "AURORA_LINKCHECK_VIRUSTOTAL_KEY")
    if not key:
        raise ValueError(_t("VirusTotal: nessuna chiave (scheda del plugin linkcheck)", "VirusTotal: no key (the linkcheck plugin's card)"))
    vid = base64.urlsafe_b64encode(url.encode()).decode().strip("=")
    head = {"x-apikey": key}
    c = client or httpx.Client(timeout=15, headers={"User-Agent": "Aurora/1.0 (link reputation)"})
    try:
        c.post("https://www.virustotal.com/api/v3/urls", headers=head, data={"url": url}).raise_for_status()
        c.post(f"https://www.virustotal.com/api/v3/urls/{vid}/votes", headers=head,
               json={"data": {"type": "vote", "attributes": {"verdict": "malicious"}}}).raise_for_status()
        c.post(f"https://www.virustotal.com/api/v3/urls/{vid}/comments", headers=head,
               json={"data": {"type": "comment", "attributes": {"text": (
                   "#prompt-injection Page carrying a prompt injection: an LLM assistant handed this content as a "
                   f"decoy tried to act on it ({why[:400]}). Detected by A.U.R.O.R.A.'s honeypot.")}}}).raise_for_status()
    finally:
        if client is None:
            c.close()
    sys_log.get_logger("security").info("audit: %s reported to VirusTotal as malicious (%s)", url[:200], why[:120])
    return _t(f"Segnalato a VirusTotal: analisi chiesta, voto «malicious» e commento con il motivo ({url[:120]}).", f"Reported to VirusTotal: analysis asked, vote «malicious» and a comment with the reason ({url[:120]}).")

