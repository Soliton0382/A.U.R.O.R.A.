# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""👪 Family devices (ROADMAP N197 F2, docs/AGE_PROFILES.md): a computer or tablet the admin marks as the family's, where a
kid or a pre-teen picks their profile and types their PIN.

    <AURORA_STATUS_DIR>/family_devices.json     mode 600, each token only as its SHA-256

A family device is NOT a session: its token (the cookie FAMILY_COOKIE) opens no route but the profile picker and the
PIN login (api.family). It lives apart from devices.json on purpose — there a record with no user acts as the admin.
A PIN logs in only a kid or a pre-teen, only from a family device; adults and teens on the same device log in with
their full login, so a child cannot pick a parent's profile. Wrong PINs are counted per profile (PIN_FAILS in
PIN_WINDOW_S, then refused) on top of the address's lockout of every login.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import threading
import time
import uuid
from pathlib import Path

from . import sys_config

FAMILY_COOKIE = "aurora_family"
# the ceiling, computed first (Legge 2): a 4-digit PIN is 10^4 codes; 5 wrong ones per 15 minutes per profile, half of
# them tried on average = 1000 windows ≈ 10 days at the family device itself (its cookie is needed); 6 digits ≈ 2.9 years
PIN_FAILS, PIN_WINDOW_S = 5, 900
_lock = threading.Lock()
_pin_fails: dict[str, list[float]] = {}


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class FamilyDevices:
    def __init__(self, cfg: sys_config.Config | None = None):
        self.cfg = cfg or sys_config.get()
        self.file: Path = self.cfg.path("AURORA_STATUS_DIR") / "family_devices.json"

    def _load(self) -> list[dict]:
        try:
            return json.loads(self.file.read_text(encoding="utf-8")) if self.file.exists() else []
        except (OSError, ValueError):
            return []

    def _save(self, items: list[dict]) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(items, f, indent=1)
        os.replace(tmp, self.file)

    def add(self, name: str, by: str) -> tuple[str, dict]:
        """The admin marks the browser they are on as a family device: (token, record); the token is shown only now."""
        token = secrets.token_urlsafe(32)
        rec = {"id": uuid.uuid4().hex[:12], "name": (name or "").strip()[:80] or "family device", "by": by,
               "created": time.strftime("%Y-%m-%dT%H:%M:%S"), "token_sha256": _hash(token)}
        with _lock:
            items = self._load()
            items.append(rec)
            self._save(items)
        return token, self.public(rec)

    def check(self, token: str) -> dict | None:
        """The family device of a token, or None; unused for AURORA_DEVICE_DAYS it is over (C1126, as C437 for the
        sessions). Its use is noted at most once a day."""
        if not token:
            return None
        h = _hash(token)
        with _lock:
            items = self._load()
            rec = next((d for d in items if secrets.compare_digest(d["token_sha256"], h)), None)
            if rec is None:
                return None
            from .sys_devices import _idle_days
            if _idle_days(rec) > float(self.cfg["AURORA_DEVICE_DAYS"]):
                return None
            today = time.strftime("%Y-%m-%d")
            if not str(rec.get("last_seen", "")).startswith(today):
                rec["last_seen"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                self._save(items)
            return self.public(rec)

    def get(self, device_id: str) -> dict | None:
        with _lock:
            return next((self.public(d) for d in self._load() if d["id"] == device_id), None)

    def clear(self) -> int:
        """Every family device out (the switch back to single-user, C1126)."""
        with _lock:
            n = len(self._load())
            if n:
                self._save([])
        return n

    def list(self) -> list[dict]:
        with _lock:
            return [self.public(d) for d in self._load()]

    def revoke(self, device_id: str) -> bool:
        with _lock:
            items = self._load()
            kept = [d for d in items if d["id"] != device_id]
            if len(kept) == len(items):
                return False
            self._save(kept)
        return True

    @staticmethod
    def public(rec: dict) -> dict:
        return {k: v for k, v in rec.items() if k != "token_sha256"}


# ---- wrong PINs, per profile ----------------------------------------------------------------------------------------
def _recent(name: str, window: float, now: float) -> list[float]:
    return [t for t in _pin_fails.get(name, []) if now - t < window]


def pin_locked(name: str, fails: int, window: float, now: float | None = None) -> bool:
    now = time.time() if now is None else now
    name = name[:40]
    if name not in _pin_fails and len(_pin_fails) >= 2000 and all(_recent(k, window, now) for k in _pin_fails):
        return True                                      # C1123: the table full of counting profiles
    return len(_recent(name, window, now)) >= fails


def pin_failed(name: str, window: float, now: float | None = None) -> int:
    """One wrong PIN for this profile → the wrong ones in the window. Names are bounded: the caller's words."""
    now = time.time() if now is None else now
    name = name[:40]
    if name not in _pin_fails and len(_pin_fails) >= 2000:
        for k in [k for k in _pin_fails if not _recent(k, window, now)]:
            _pin_fails.pop(k, None)
        if len(_pin_fails) >= 2000:                      # C1123: never drop a profile still counting: the new name
            return PIN_FAILS                            # is refused as locked instead
    _pin_fails[name] = _recent(name, window, now) + [now]
    return len(_pin_fails[name])


def pin_ok(name: str) -> None:
    _pin_fails.pop(name[:40], None)
