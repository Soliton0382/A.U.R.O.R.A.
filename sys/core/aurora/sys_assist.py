# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🛟 Assistance: the admin enters a user's account, when the user lets them (owner, 29 Oct: «Accesso completo come
Exchange… il consenso è implicito all'atto di attivazione (basta un disclaimer nella pagina assistenza)»).

- The user opens a window of WINDOWS hours from their account page (the disclaimer beside the button is the consent);
  they close it when they like, and it closes by itself when it ends.
- While it is open the admin's device can enter the account ("Entra come…" on the Users page): every request of that
  device is the user's — the same pages, the same data, a banner with the way out — until the admin leaves, the user
  revokes or the window ends.
- Never, whoever asks: the password, the Authenticator, the API keys, the devices (sessions), the logout of the
  admin's own device while inside, the user's first-run screens marked seen (NEVER, refused by the API before the
  route); the WebUI inside sends none of the person's look up (style.adopt) nor shows the first run.
- Inside, the admin reads everything of the account and works in it — a question, a file, a project, the calendar,
  the records, a switch of the home — and nothing else is changed (C535, security audit of 9 Nov: a list of what was
  refused let every new route through, so the assistance could leave what outlives it — a setting, an address of a
  service, a routine, a subscription to the notifications, a cloud account). WRITES is the list of what may change.
- Every step (the method and the path, no body) goes into the user's log (assist_log.jsonl, each line sealed with the
  user's key), shown on their page; the user is told when the admin enters and when the assistance ends (api.assist).

N197 F5c, decision 2 (owner, 24 Dec): for a minor the assistance is «parental control» — on by default, without an
end, not opened nor closed by the minor; the admin turns it off per profile (set_parental). The minor is told when
the parent enters and leaves, every step is in their log, NEVER stays closed, as for anyone.

The grants and the sessions are the machine's (<AURORA_STATUS_DIR>/assist.json, 0600): the admin's process reads
them at every request."""
from __future__ import annotations

import contextvars
import json
import os
import threading
import time
from pathlib import Path

from . import sys_config, sys_seal

WINDOWS = (8, 16, 24, 48, 72)                          # hours a user can open it for
NEVER = ("/v1/aurora/me/password", "/v1/aurora/me/totp", "/v1/aurora/me/keys", "/v1/aurora/devices",
         "/v1/aurora/logout", "/v1/aurora/login", "/v1/aurora/assist/grant", "/v1/aurora/assist/revoke",
         "/v1/aurora/me/welcomed")                     # the first run's screens: the person's own to see
# C535: what the admin may change inside a user's account — the person's work, nothing that stays as a setting
READS = ("GET", "HEAD", "OPTIONS")
WRITES = ("/v1/aurora/ask", "/v1/aurora/acquire", "/v1/aurora/agent", "/v1/aurora/chat/anon", "/v1/chat/completions",
          "/v1/aurora/artifacts", "/v1/aurora/interpret", "/v1/aurora/tts", "/v1/aurora/uploads", "/v1/aurora/documents",
          "/v1/aurora/deductions", "/v1/aurora/projects", "/v1/aurora/calendar", "/v1/aurora/care", "/v1/aurora/diet",
          "/v1/aurora/health", "/v1/aurora/expenses", "/v1/aurora/dj", "/v1/aurora/dj-song", "/v1/aurora/radio",
          "/v1/aurora/ideas", "/v1/aurora/trash", "/v1/aurora/astro/files", "/v1/aurora/astro/sky",
          "/v1/aurora/astro/collimation", "/v1/aurora/home/service", "/v1/aurora/home/look", "/v1/aurora/home/scenes",
          "/v1/aurora/approvals", "/v1/aurora/social/draft", "/v1/aurora/social/check", "/v1/aurora/assist/leave")
STEP_GAP_S = 60                                        # the same page read again within a minute: one step, not many
LOG_MAX = 3000
_lock = threading.Lock()
_last_step: dict[tuple, float] = {}


def _file(base: sys_config.Config) -> Path:
    return base.path("AURORA_STATUS_DIR") / "assist.json"


def _load(base: sys_config.Config) -> dict:
    try:
        d = json.loads(_file(base).read_text(encoding="utf-8"))
        return {"grants": dict(d.get("grants", {})), "sessions": dict(d.get("sessions", {})),
                "parental_off": dict(d.get("parental_off", {})), "parental_on": dict(d.get("parental_on", {}))}
    except (OSError, ValueError):
        return {"grants": {}, "sessions": {}, "parental_off": {}, "parental_on": {}}


def _save(base: sys_config.Config, d: dict) -> None:
    f = _file(base)
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(d, out)
    os.replace(tmp, f)


# the request's assistance (api.core._assisting sets it): a run started inside knows the words are the admin's (C1135)
INSIDE: contextvars.ContextVar[dict | None] = contextvars.ContextVar("assist_inside", default=None)


def inside_as(session: dict) -> dict:
    """The request is the admin's inside a user's account: told to the context (and the runs it starts)."""
    INSIDE.set(session)
    return session


PARENTAL_SPAN = 86400                                  # a parental grant's «until»: always a day ahead (it has no end)


def by_default(base: sys_config.Config) -> bool:
    """F7, decision 6: parental control on by default in a family's Aurora; at a school or a company the admin turns
    it on per profile (the people there are not their children)."""
    try:
        return str(base["AURORA_INSTALL_KIND"] or "family") == "family"
    except (KeyError, TypeError):
        return True


def parental(base: sys_config.Config, user: str, d: dict | None = None) -> bool:
    """Whether the parental control is on for this user: a minor, by the install kind's default unless the admin
    chose for this profile. A users' store that cannot be read: off (never an entry by a guess)."""
    from . import sys_age
    d = d if d is not None else _load(base)
    if user in d.get("parental_off", {}):
        return False
    if user not in d.get("parental_on", {}) and not by_default(base):
        return False
    try:
        return bool(sys_age.of(base, user)["minor"])
    except Exception:                                  # noqa: BLE001 — the store unreadable: no entry
        return False


def _live(base: sys_config.Config, d: dict, user: str, now: float) -> dict | None:
    """The user's open window: the one they opened, or the parental control's (no end)."""
    g = d["grants"].get(user)
    if g and g["until"] > now:
        return g
    if parental(base, user, d):
        return {"user": user, "at": None, "until": now + PARENTAL_SPAN, "hours": 0, "parental": True}
    return None


def set_parental(base: sys_config.Config, user: str, on: bool, now: float | None = None) -> list[str]:
    """The admin turns a minor's parental control on or off. Off: the admin's devices inside leave, unless the minor
    opened a window of their own. → the devices that left."""
    now = now or time.time()
    with _lock:
        d = _load(base)
        if on:
            d["parental_off"].pop(user, None)
            d["parental_on"][user] = now
            out = []
        else:
            d["parental_on"].pop(user, None)
            d["parental_off"][user] = now
            g = d["grants"].get(user)
            out = [] if g and g["until"] > now else [dev for dev, s in d["sessions"].items() if s["user"] == user]
            for dev in out:
                d["sessions"].pop(dev)
        _save(base, d)
    return out


def grant(base: sys_config.Config, user: str, hours: int, now: float | None = None) -> dict:
    """The user opens the window: {"user", "at", "until", "hours"} (a window open already: started again)."""
    if hours not in WINDOWS:
        raise ValueError(f"hours: one of {', '.join(map(str, WINDOWS))}")
    now = now or time.time()
    g = {"user": user, "at": now, "until": now + hours * 3600, "hours": hours}
    with _lock:
        d = _load(base)
        d["grants"][user] = g
        _save(base, d)
    return g


def granted(base: sys_config.Config, user: str, now: float | None = None) -> dict | None:
    return _live(base, _load(base), user, now or time.time())


def revoke(base: sys_config.Config, user: str) -> list[str]:
    """The user closes the window: it and the admin's sessions in it end. → the devices that were inside."""
    with _lock:
        d = _load(base)
        d["grants"].pop(user, None)
        out = [dev for dev, s in d["sessions"].items() if s["user"] == user]
        for dev in out:
            d["sessions"].pop(dev)
        _save(base, d)
    return out


def enter(base: sys_config.Config, device: str, user: str, now: float | None = None) -> dict:
    """The admin's device enters the user's account; only while the user's window is open."""
    now = now or time.time()
    with _lock:
        d = _load(base)
        g = _live(base, d, user, now)
        if not g:
            raise PermissionError(f"{user} has not opened the assistance")
        s = {"user": user, "at": now, "until": g["until"]}
        d["sessions"][device] = s
        _save(base, d)
    return s


def leave(base: sys_config.Config, device: str) -> dict | None:
    with _lock:
        d = _load(base)
        s = d["sessions"].pop(device, None)
        if s:
            _save(base, d)
    return s


def acting(base: sys_config.Config, device: str, now: float | None = None) -> dict | None:
    """The session of this device inside a user's account, or None (none, or its window ended: expire() tells)."""
    d = _load(base)
    s = d["sessions"].get(device)
    if not s:
        return None
    g = _live(base, d, s["user"], now or time.time())
    return {**s, "until": g["until"], "parental": bool(g.get("parental"))} if g else None


def expire(base: sys_config.Config, now: float | None = None) -> list[dict]:
    """The windows ended by their time, dropped with their sessions: [{"user", "inside": bool}] to tell each user."""
    now = now or time.time()
    with _lock:
        d = _load(base)
        ended = [u for u, g in d["grants"].items() if g["until"] <= now]
        if not ended:
            return []
        out = []
        for u in ended:
            d["grants"].pop(u)
            if parental(base, u, d):                   # F5c: the window ends, the parental control goes on
                continue
            devs = [dev for dev, s in d["sessions"].items() if s["user"] == u]
            for dev in devs:
                d["sessions"].pop(dev)
            out.append({"user": u, "inside": bool(devs)})
        _save(base, d)
    return out


def inside(base: sys_config.Config, user: str) -> bool:
    """Whether the admin is in the user's account now."""
    return any(s["user"] == user for s in _load(base)["sessions"].values())


def _under(path: str, prefixes) -> bool:
    return any(path == p or path.startswith(p + "/") for p in prefixes)


# the owner's choice (12 Nov, as on 29 Oct): the assistance is full access — everything but NEVER. WRITES stays the
# list of the person's own work, for the day the owner wants the narrower assistance (FULL = False)
FULL = True


def allowed(path: str, method: str = "GET") -> bool:
    """What the admin may do inside a user's account: anything but the account's keys and sessions (NEVER); with
    FULL off, changes only in WRITES (C535)."""
    if _under(path, NEVER):
        return False
    return FULL or method.upper() in READS or _under(path, WRITES)


# ---- the user's log --------------------------------------------------------------------------------------------------
def _log_file(ucfg: sys_config.Config) -> Path:
    from . import sys_users_layout
    d = sys_users_layout.place(ucfg, "state", ucfg.user)
    d.mkdir(parents=True, exist_ok=True)
    return d / "assist_log.jsonl"


def step(ucfg: sys_config.Config, by: str, what: str, path: str = "", now: float | None = None) -> bool:
    """One step into the user's log: what ("GET", "POST"… or "enter", "leave", "grant", "revoke", "end"), the path.
    A GET of the same path within STEP_GAP_S is not written again (a page polls). → whether it was written."""
    now = now or time.time()
    key = (ucfg.user, what, path)
    if what == "GET" and key in _last_step and now - _last_step[key] < STEP_GAP_S:
        return False
    if len(_last_step) > 10000:                        # audit 27 Dec: never a store that only grows
        _last_step.clear()
    _last_step[key] = now
    line = sys_seal.seal_text(ucfg, json.dumps({"at": round(now, 1), "by": by, "what": what, "path": path}),
                              "assist_log.jsonl", ucfg.user)
    f = _log_file(ucfg)
    with _lock:
        if f.exists() and f.stat().st_size > LOG_MAX * 400:
            keep = f.read_text(encoding="utf-8").splitlines()[-(LOG_MAX // 2):]
            f.write_text("\n".join(keep) + "\n", encoding="utf-8")
        fd = os.open(f, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as out:
            out.write(line + "\n")
    return True


def log(ucfg: sys_config.Config, n: int = 200) -> list[dict]:
    """The user's log, newest first."""
    f = _log_file(ucfg)
    out = []
    for line in (f.read_text(encoding="utf-8").splitlines() if f.exists() else [])[-n:]:
        try:
            out.append(json.loads(sys_seal.open_text(ucfg, line, "assist_log.jsonl", ucfg.user)))
        except ValueError:
            continue
    return out[::-1]
