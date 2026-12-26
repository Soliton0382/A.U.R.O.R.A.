# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The age bands (ROADMAP N197, docs/AGE_PROFILES.md): kids up to 9, pre-teen 10–13, teen 14–17, adult 18+.

- The band follows the birth date the admin enters (users.db `birth`) and moves on by itself at the birthday.
- The admin may keep a minor in a younger band (`band_floor`), never move them to an older one early: a floor older
  than the age is refused when set, and ignored when the age has caught up with it.
- Never guessed from a face, a voice or the way someone writes. An unknown birth date is the adult band, as every user
  was before N197: the admin enters it in 👥 Users.
- The admin is always an adult.

POLICY[band] is the one table of what each band may do: every gate reads it here (F3 hooks them), so a limit is code,
not only words in a prompt. F1 holds the data; nothing reads POLICY yet but the API that shows it.
"""
from __future__ import annotations

import datetime as dt

BANDS = ("kids", "preteen", "teen", "adult")           # youngest first: an index is an order
UPPER = {"kids": 9, "preteen": 13, "teen": 17}           # the last age (in years) of each minor band
ADULT_AGE = 18
OLDEST_YEAR = 1900

# F3's table (docs/AGE_PROFILES.md). "admin" = off until the admin says yes for that profile.
POLICY: dict[str, dict] = {
    "kids": {"tools": "read_only", "web_safesearch": "strict", "cloud": "never", "social_post": False,
             "messages_send": False, "home_devices": False, "desktop_agent": False, "printers": False,
             "purchases": False, "pictures": "local_kids_styles", "real_people_pictures": False,
             "song_lyrics": "instrumental_or_checked", "forge_settings_plugins": False, "answer_check": True},
    "preteen": {"tools": "read_only_school", "web_safesearch": "strict", "cloud": "admin", "social_post": False,
                "messages_send": False, "home_devices": False, "desktop_agent": False, "printers": False,
                "purchases": False, "pictures": "local", "real_people_pictures": False,
                "song_lyrics": "checked", "forge_settings_plugins": False, "answer_check": True},
    "teen": {"tools": "school_projects_admin", "web_safesearch": "moderate", "cloud": "admin", "social_post": "admin",
             "messages_send": "admin", "home_devices": "admin", "desktop_agent": "admin", "printers": "admin",
             "purchases": "admin", "pictures": "admin", "real_people_pictures": "admin",
             "song_lyrics": "adult", "forge_settings_plugins": False, "answer_check": False},
    "adult": {"tools": "all", "web_safesearch": "off", "cloud": "yes", "social_post": True, "messages_send": True,
              "home_devices": True, "desktop_agent": True, "printers": True, "purchases": True, "pictures": "all",
              "real_people_pictures": True, "song_lyrics": "adult", "forge_settings_plugins": "role",
              "answer_check": False},
}


def parse(birth: str) -> dt.date | None:
    """A YYYY-MM-DD date, or None for '' (unknown). ValueError for anything else."""
    birth = (birth or "").strip()
    if not birth:
        return None
    try:
        return dt.date.fromisoformat(birth) if len(birth) == 10 else _bad(birth)
    except ValueError:
        return _bad(birth)


def _bad(birth: str):
    raise ValueError("birth: a date as YYYY-MM-DD")


def age(birth: dt.date, today: dt.date) -> int:
    """Whole years: the birthday counts on its day; 29 February counts on 1 March in a common year."""
    years = today.year - birth.year
    try:
        this_year = birth.replace(year=today.year)
    except ValueError:                                   # born on 29 Feb, a common year
        this_year = dt.date(today.year, 3, 1)
    return years - (today < this_year)


def band_of_age(years: int) -> str:
    for b in BANDS[:-1]:
        if years <= UPPER[b]:
            return b
    return "adult"


def band(birth: str, floor: str = "", today: dt.date | None = None) -> str:
    """The band of a birth date, kept younger by the admin's floor; the adult band when the date is unknown."""
    d = parse(birth)
    if d is None:
        return "adult"
    b = band_of_age(age(d, today or dt.date.today()))
    if floor in BANDS and BANDS.index(floor) < BANDS.index(b):
        return floor
    return b


def check(birth: str, floor: str = "", admin: bool = False, today: dt.date | None = None) -> tuple[str, str]:
    """What the admin enters, checked → (birth, floor) to store. A date in the future or before OLDEST_YEAR, an admin
    who is not an adult, a floor not younger than the age, a floor without a date: ValueError."""
    today = today or dt.date.today()
    d = parse(birth)
    floor = (floor or "").strip()
    if d is not None and (d > today or d.year < OLDEST_YEAR):
        raise ValueError(f"birth: between {OLDEST_YEAR} and today")
    if floor and floor not in BANDS[:-1]:
        raise ValueError(f"band_floor: one of {', '.join(BANDS[:-1])}, or empty")
    if floor and d is None:
        raise ValueError("band_floor: enter the birth date first")
    now = band_of_age(age(d, today)) if d else "adult"
    if admin and (now != "adult" or floor):
        raise ValueError("the admin is always an adult")
    if floor and now == "adult":                         # audit 26 Dec (C1120): an adult kept a kid passed the PIN
        raise ValueError("band_floor: only for a minor")
    if floor and BANDS.index(floor) >= BANDS.index(now):
        raise ValueError(f"band_floor: only a band younger than {now} (never older early)")
    return (d.isoformat() if d else ""), floor


def next_change(birth: str, floor: str = "", today: dt.date | None = None) -> str:
    """The day the band moves on by itself (YYYY-MM-DD), '' for an adult or an unknown date. With a floor, the day the
    age leaves the floor's band only matters to the admin: the band stays the floor until they change it."""
    d = parse(birth)
    today = today or dt.date.today()
    now = band(birth, floor, today)
    if d is None or now == "adult" or (floor and now == floor):
        return ""
    years = UPPER[now] + 1
    try:
        return d.replace(year=d.year + years).isoformat()
    except ValueError:                                   # 29 Feb
        return dt.date(d.year + years, 3, 1).isoformat()


def describe(user: dict, today: dt.date | None = None) -> dict:
    """What the API shows of a user's band: the band, whether the admin keeps it younger, the next change, the policy.
    The birth date itself only to the admin (the caller decides)."""
    birth, floor = user.get("birth", ""), user.get("band_floor", "")
    b = band(birth, floor, today)
    return {"band": b, "minor": b != "adult", "kept_younger": bool(floor) and b == floor and
            band(birth, "", today) != floor, "next_change": next_change(birth, floor, today),
            "known": bool(birth), "policy": POLICY[b], "levels": levels_of(b, user.get("age_levels")),
            "ceiling": CEILING[b]}


# ---- F3, decision 7 (owner, 26 Dec 2026): who approves a minor's action, per kind -----------------------------------
# The Autonomy panel's levels (sys_autonomy): 0 not allowed, 1 proposed and the parent (the admin) decides, 2 by
# themselves. The admin sets them per profile; the band is the ceiling the admin cannot pass. «cloud» has no approval:
# 0 never, 1 the parent's yes once (decision 3), so its ceiling is 1 at most.
KINDS = ("own_items", "projects", "messages", "home", "cloud")
CEILING: dict[str, dict[str, int]] = {
    "kids": {"own_items": 1, "projects": 0, "messages": 0, "home": 0, "cloud": 0},
    "preteen": {"own_items": 2, "projects": 1, "messages": 0, "home": 1, "cloud": 1},
    "teen": {"own_items": 2, "projects": 2, "messages": 2, "home": 2, "cloud": 1},
    "adult": {k: 2 for k in KINDS},
}
DEFAULT: dict[str, dict[str, int]] = {
    "kids": {"own_items": 1, "projects": 0, "messages": 0, "home": 0, "cloud": 0},
    "preteen": {"own_items": 1, "projects": 0, "messages": 0, "home": 0, "cloud": 0},
    "teen": {"own_items": 2, "projects": 0, "messages": 0, "home": 0, "cloud": 0},
    "adult": {k: 2 for k in KINDS},
}


def levels_of(band_: str, stored: dict | None) -> dict[str, int]:
    """A profile's levels as they hold now: the admin's choice (or the band's default), never above the band's ceiling —
    at a birthday the new ceiling applies, nothing is raised by itself."""
    stored = stored if isinstance(stored, dict) else {}
    out = {}
    for k in KINDS:
        v = stored.get(k, DEFAULT[band_][k])
        out[k] = min(int(v) if isinstance(v, int) and not isinstance(v, bool) else DEFAULT[band_][k], CEILING[band_][k])
    return out


def check_levels(band_: str, levels) -> dict[str, int]:
    """What the admin sets, checked → the levels to store: known kinds, 0–2, never above the band's ceiling."""
    if band_ == "adult":
        raise ValueError("levels: only for a minor (an adult decides their own actions)")
    if not isinstance(levels, dict):
        raise ValueError("levels: a JSON object {kind: 0|1|2}")
    out = {}
    for k, v in levels.items():
        if k not in KINDS:
            raise ValueError(f"levels: unknown kind {k!r} (one of {', '.join(KINDS)})")
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 2:
            raise ValueError(f"levels: {k} is 0, 1 or 2")
        if v > CEILING[band_][k]:
            raise ValueError(f"levels: {k} at most {CEILING[band_][k]} for the {band_} band")
        out[k] = v
    return out


def cut(band_: str, stored: dict | None) -> dict[str, int]:
    """The stored levels cut to a (younger) band's ceiling: a floor set by the admin never keeps an older band's freedom
    for when it is lifted."""
    stored = stored if isinstance(stored, dict) else {}
    return {k: min(int(v), CEILING[band_][k]) for k, v in stored.items() if k in KINDS and isinstance(v, int)}


def of(cfg, user: str | None, today: dt.date | None = None) -> dict:
    """A user's band and levels by name, from users.db (F3: what every gate reads). The admin, background work with no
    user and an unknown name are adults; a store that cannot be read is NOT guessed adult for a known minor — it
    raises, and the gate refuses."""
    from . import sys_users
    adult = {"band": "adult", "minor": False, "levels": levels_of("adult", None)}
    store = sys_users.Users(cfg)
    if not user or not store.path.exists():              # single user, or no users yet: never create the store here
        return adult
    u = store.by_name(user)
    if u is None or u["role"] == "admin":
        return adult
    b = band(u.get("birth", ""), u.get("band_floor", ""), today)
    return {"band": b, "minor": b != "adult", "levels": levels_of(b, u.get("age_levels"))}
