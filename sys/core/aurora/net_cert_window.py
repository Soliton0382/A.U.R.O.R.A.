# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The certificate copy's window (net_certs; moved out of it: the module size rule) — pure: no clock, no files."""
from __future__ import annotations

import re
from datetime import datetime, timedelta

# 🗓️ When the copy may run (owner, 3 Nov: «la copia di default a seguito del rinnovo, se no scegliamo una finestra per
# fargliela eseguire» — the NAS sleeps at night): AURORA_CERTS_COPY_WINDOW empty = at once, after each renewal and at
# the daily look; else days and hours, «10-20», «sab,dom 9-12», «lun-ven 18-23», «22-6» across midnight: only then,
# looked at every hour (svc_rem), a copy missed tried again at the next.
DAYS = {"lun": 0, "mar": 1, "mer": 2, "gio": 3, "ven": 4, "sab": 5, "dom": 6,
        "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}


def window(raw: str) -> tuple[set[int], int, int] | None:
    """«[days] H-H» → (weekdays, first hour, hour it ends); None when empty; ValueError when not understood."""
    raw = " ".join(str(raw or "").lower().split())
    if not raw:
        return None
    m = re.fullmatch(r"(?:([a-z,\- ]+?) )?(\d{1,2})\s*-\s*(\d{1,2})", raw)
    if not m or int(m.group(2)) > 23 or not 0 <= int(m.group(3)) <= 24 or m.group(2) == m.group(3):
        raise ValueError(f"not a window: {raw!r} (e.g. 10-20, sab,dom 9-12)")
    days: set[int] = set()
    for part in (m.group(1) or "").replace(" ", "").split(",") if m.group(1) else []:
        a, _, b = part.partition("-")
        if a[:3] not in DAYS or (b and b[:3] not in DAYS):
            raise ValueError(f"not a day: {part!r}")
        i, j = DAYS[a[:3]], DAYS[(b or a)[:3]]
        days |= {(i + k) % 7 for k in range((j - i) % 7 + 1)}
    return days or set(range(7)), int(m.group(2)), int(m.group(3))


def in_window(w: tuple[set[int], int, int] | None, now: datetime) -> bool:
    if w is None:
        return True
    days, h0, h1 = w
    if h0 < h1:
        return now.weekday() in days and h0 <= now.hour < h1
    if now.hour >= h0:                                # across midnight: the evening counts for its own day
        return now.weekday() in days
    return now.hour < h1 and (now.weekday() - 1) % 7 in days


def chances(raw: str, start: datetime, end: datetime) -> int | None:
    """The hours inside the window between the renewal and the certificate's end: how many tries the copy has."""
    try:
        w = window(raw)
    except ValueError:
        return None
    if w is None:
        return None
    t, n = start.replace(minute=0, second=0, microsecond=0), 0
    while t < end:
        n += in_window(w, t)
        t += timedelta(hours=1)
    return n
