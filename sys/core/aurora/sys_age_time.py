# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F5b: a minor's hours — the quiet hours, the school nights' earlier ones, the minutes per day — set by the
parent in 👪 Family (docs/AGE_PROFILES.md).

- The rules, per user id: status/age_time.json {"quiet": "HH:MM-HH:MM" | "", "school": "HH:MM-HH:MM" | "",
  "minutes": 0 (no limit) …}; a band's default until the parent writes them (kids and pre-teen: quiet hours, no limit).
- The minutes: one per minute in which the minor's Aurora is open (any request of theirs), per day, in
  status/age_minutes.json — written once a minute, never per request.
- The door (api/core.auth, every request of a user who is not the admin): out of hours or out of minutes, every path
  is refused but the few that say who one is and the questions — a question is answered by sec_minor with «time to
  rest», no model asked, and the risk detector still reads it (decision 8: a child afraid at night reaches the parent).
- A school night: the evening before Monday–Friday (Sunday to Thursday); the window's morning part belongs to the
  evening before. Holidays are not known (the parent widens the rule)."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading

from . import sys_age

DEFAULT = {"kids": {"quiet": "20:30-07:00", "school": "", "minutes": 0},
           "preteen": {"quiet": "21:30-07:00", "school": "", "minutes": 0},
           "teen": {"quiet": "", "school": "", "minutes": 0}}
WINDOW = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)-([01]\d|2[0-3]):([0-5]\d)$")
MAX_MINUTES = 24 * 60
# C1139 (security audit 27 Dec): whole paths, not prefixes — «/v1/aurora/me» let /me/models, /memory/reset… through
OPEN = ("/v1/aurora/me", "/v1/aurora/logout", "/v1/aurora/ask", "/v1/aurora/health", "/v1/aurora/family/login",
        "/v1/aurora/family/profiles")
OPEN_UNDER = ("/v1/aurora/runs",)                     # a question's run and its events: /runs/<id>/…


def is_open(path: str) -> bool:
    """A path a minor out of time still reaches: exactly one of OPEN, or under one of OPEN_UNDER."""
    return path in OPEN or any(path == p or path.startswith(p + "/") for p in OPEN_UNDER)
_lock = threading.Lock()
_minutes: dict | None = None


def _write(path, text: str) -> None:
    """A store of the minors' hours, 0600 like the other family records (audit 27 Dec)."""
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        out.write(text)
    os.replace(tmp, path)


def _status(base):
    return (getattr(base, "base", None) or base).path("AURORA_STATUS_DIR")


def _read(path) -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def check(rules) -> dict:
    """The rules cleaned; ValueError on a wrong window or minutes."""
    if not isinstance(rules, dict):
        raise ValueError("a JSON object")
    out = {}
    for k in ("quiet", "school"):
        w = str(rules.get(k, "") or "").replace(" ", "")
        if w and not WINDOW.match(w):
            raise ValueError(f"{k}: HH:MM-HH:MM or empty")
        out[k] = w
    m = rules.get("minutes", 0)
    if isinstance(m, bool) or not isinstance(m, int) or not 0 <= m <= MAX_MINUTES:
        raise ValueError(f"minutes: a whole number 0–{MAX_MINUTES} (0: no limit)")
    out["minutes"] = m
    return out


def rules_of(base, user: dict) -> dict:
    """A user's rules: the parent's, else the band's default; {} for an adult."""
    b = sys_age.band(user.get("birth", ""), user.get("band_floor", ""))
    if b == "adult":
        return {}
    own = _read(_status(base) / "age_time.json").get(user["id"])
    return check(own) if isinstance(own, dict) else dict(DEFAULT[b])


def set_rules(base, user: dict, rules: dict) -> dict:
    ok = check(rules)
    path = _status(base) / "age_time.json"
    with _lock:
        d = _read(path)
        d[user["id"]] = ok
        _write(path, json.dumps(d, indent=1))
    return ok


def _inside(window: str, t: dt.time) -> tuple[bool, bool]:
    """(inside the window, in its morning part — the evening before is the one that counts)."""
    if not window:
        return False, False
    a, b = window.split("-")
    start, end = dt.time.fromisoformat(a), dt.time.fromisoformat(b)
    if start <= end:
        return start <= t < end, False
    return (t >= start or t < end), t < end


def quiet(rules: dict, now: dt.datetime) -> bool:
    t = now.time()
    q, _ = _inside(rules.get("quiet", ""), t)
    if q:
        return True
    s, morning = _inside(rules.get("school", ""), t)
    if not s:
        return False
    evening = (now - dt.timedelta(days=1)) if morning else now
    return evening.weekday() in (6, 0, 1, 2, 3)          # Sunday to Thursday: school tomorrow


def _minutes_store(base) -> dict:
    global _minutes
    if _minutes is None:
        _minutes = _read(_status(base) / "age_minutes.json")
    return _minutes


def used(base, name: str, now: dt.datetime | None = None) -> int:
    now = now or dt.datetime.now()
    rec = _minutes_store(base).get(name) or {}
    return int(rec.get("n", 0)) if rec.get("day") == now.date().isoformat() else 0


def count(base, name: str, now: dt.datetime | None = None) -> int:
    """This minute counted once for the user; today's minutes."""
    now = now or dt.datetime.now()
    day, minute = now.date().isoformat(), now.strftime("%H:%M")
    with _lock:
        store = _minutes_store(base)
        rec = store.get(name) or {}
        if rec.get("day") != day:
            rec = {"day": day, "n": 0, "last": ""}
        if rec.get("last") != minute:
            rec = {"day": day, "n": int(rec["n"]) + 1, "last": minute}
            store[name] = rec
            path = _status(base) / "age_minutes.json"
            _write(path, json.dumps(store))
        return int(rec["n"])


def state(base, user: dict, now: dt.datetime | None = None) -> dict:
    """{"rules", "used", "left" (None: no limit), "up": "" | "quiet" | "minutes"}."""
    now = now or dt.datetime.now()
    rules = rules_of(base, user)
    if not rules:
        return {"rules": {}, "used": 0, "left": None, "up": ""}
    n = used(base, user["name"], now)
    left = max(0, rules["minutes"] - n) if rules["minutes"] else None
    up = "quiet" if quiet(rules, now) else "minutes" if left == 0 else ""
    return {"rules": rules, "used": n, "left": left, "up": up}


def up_for(base, name: str | None) -> str:
    """'' or why a minor's time is up now (sec_minor: the question answered with «time to rest»)."""
    from .sys_users import Users
    b = getattr(base, "base", None) or base
    if not name or not hasattr(b, "path") or not _status(b).joinpath("users.db").exists():
        return ""
    u = Users(b).by_name(name)
    if u is None or u.get("role") == "admin":
        return ""
    return state(b, u)["up"]


def door(base, name: str, path: str) -> None:
    """api/core.auth for a user who is not the admin: the minute counted; out of time, a refusal but for OPEN paths."""
    from fastapi import HTTPException
    from .sys_users import Users
    b = getattr(base, "base", None) or base
    if not _status(b).joinpath("users.db").exists():
        return
    u = Users(b).by_name(name)
    if u is None or not rules_of(b, u):
        return
    count(b, name)
    up = state(b, u)["up"]
    if up and not is_open(path):
        raise HTTPException(status_code=403, detail=rest_text(up))


def rest_text(up: str) -> str:
    from .sys_lang import say
    if up == "quiet":
        return say("🌙 Adesso è ora di riposare: ci sentiamo più tardi! Se hai paura o ti serve qualcosa, vai da mamma "
                   "o papà.", "🌙 It's time to rest now: talk to you later! If you're scared or need something, go "
                   "to mum or dad.")
    return say("⏳ Per oggi il tempo con Aurora è finito: ci sentiamo domani! Se ti serve qualcosa, vai da mamma o papà.",
               "⏳ Your time with Aurora is over for today: talk to you tomorrow! If you need something, go to mum or "
               "dad.")
