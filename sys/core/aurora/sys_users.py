# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The people who use Aurora: one admin always, other users only in multi-user mode.

    <AURORA_STATUS_DIR>/users.db        SQLite, mode 600, schema versioned in `meta`

A user logs in with name, password and a TOTP code (RFC 6238, the 6 digits of Google
Authenticator). The password is kept only as a scrypt hash, the TOTP secret only here. Single-user mode is
the same table with the admin alone: going back from multi to single removes every other user with all that
is theirs (sys_users_mode), so the two modes never leave traces of each other.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import struct
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from . import sys_config

SCHEMA = 4                                  # 2: birth and band_floor (N197 F1); 3: a minor's PIN (F2); 4: levels (F3)
DDL = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
    password TEXT NOT NULL,                 -- scrypt$n$r$p$salt$hash, '' until the first password is set
    totp TEXT NOT NULL DEFAULT '',          -- base32 secret, '' when not enrolled
    totp_on INTEGER NOT NULL DEFAULT 0,     -- 1 after the first correct code
    totp_last INTEGER NOT NULL DEFAULT 0,   -- last accepted time step: a code is never accepted twice
    created TEXT NOT NULL,
    birth TEXT NOT NULL DEFAULT '',         -- YYYY-MM-DD the admin enters, '' unknown (the adult band: sys_age)
    band_floor TEXT NOT NULL DEFAULT '',    -- the younger band the admin keeps a minor in, '' none
    pin TEXT NOT NULL DEFAULT '',           -- scrypt of a kid's or pre-teen's PIN (family devices only), '' none
    age_levels TEXT NOT NULL DEFAULT ''     -- JSON {kind: 0|1|2}: who approves a minor's actions (sys_age, F3)
);
"""
ROLES = ("admin", "user")
AGE_COLUMNS = (("birth", "TEXT NOT NULL DEFAULT ''"), ("band_floor", "TEXT NOT NULL DEFAULT ''"),   # schema 1 -> 2
               ("pin", "TEXT NOT NULL DEFAULT ''"),                                                 # 2 -> 3
               ("age_levels", "TEXT NOT NULL DEFAULT ''"))                                          # 3 -> 4
PIN_BANDS = ("kids", "preteen")             # who may log in with a PIN on a family device (AGE_PROFILES F2)
STEP, DIGITS, WINDOW = 30, 6, 1             # RFC 6238 defaults; one step of clock drift either way
SCRYPT = (2 ** 14, 8, 1)


# ---- TOTP (RFC 4226 / 6238) ----------------------------------------------------------------------
def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def hotp(secret: str, counter: int, digits: int = DIGITS, algo: str = "sha1") -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    mac = hmac.new(key, struct.pack(">Q", counter), algo).digest()
    off = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % 10 ** digits
    return str(code).zfill(digits)


def totp_step(code: str, secret: str, now: float | None = None) -> int | None:
    """The time step a code belongs to (within WINDOW), or None."""
    code = "".join(c for c in str(code) if c.isdigit())
    if len(code) != DIGITS or not secret:
        return None
    t = int((time.time() if now is None else now) // STEP)
    for s in range(t - WINDOW, t + WINDOW + 1):
        if hmac.compare_digest(hotp(secret, s), code):
            return s
    return None


def otpauth_uri(secret: str, user: str, issuer: str = "Aurora") -> str:
    """What the authenticator app reads from the QR code."""
    return (f"otpauth://totp/{quote(issuer)}:{quote(user)}?secret={secret}&issuer={quote(issuer)}"
            f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")


# ---- passwords -----------------------------------------------------------------------------------
def hash_password(pw: str) -> str:
    n, r, p = SCRYPT
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${h.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), h)


_DUMMY: list[str] = []
_PENDING: dict[str, str] = {}                        # uid -> a new authenticator's secret waiting for its first code (C440)


def _dummy() -> str:
    """A hash made once, checked against for an unknown name: the same cost as a known one (C432: hashing and checking
    cost twice, so the time of a login told which names exist)."""
    if not _DUMMY:
        _DUMMY.append(hash_password("x" * 16))
    return _DUMMY[0]


# ---- the store -----------------------------------------------------------------------------------
def _private(path: Path) -> None:
    """The store and SQLite's files next to it readable by their owner only (C739: made 0600 only when new, the file
    was found 660, group aurora — the service's umask on a file made again by another path — so the owner's own
    processes read every user's TOTP secret). A link is never followed; a file of another account is left as it is
    (the kernel refuses its change). POSIX modes only: the ports keep the store in their account's own folder."""
    if os.name != "posix":
        return
    for f in (path, *(path.with_name(path.name + x) for x in ("-wal", "-shm", "-journal"))):
        try:
            fd = os.open(f, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            continue
        try:
            if os.fstat(fd).st_mode & 0o077:
                os.fchmod(fd, 0o600)
        except PermissionError:
            pass
        finally:
            os.close(fd)


def _migrate(con: sqlite3.Connection) -> None:
    """An older store brought to SCHEMA in place: the columns it lacks added with their default (every user known so far
    stays in the adult band until the admin enters a birth date), then the version written."""
    have = {r[1] for r in con.execute("PRAGMA table_info(users)")}
    for col, decl in AGE_COLUMNS:
        if col not in have:
            try:
                con.execute(f"ALTER TABLE users ADD COLUMN {col} {decl}")
            except sqlite3.OperationalError as e:        # C1128: another process added it a moment before
                if "duplicate column" not in str(e):
                    raise
    con.execute("UPDATE meta SET value=? WHERE key='schema'", (str(SCHEMA),))


def _levels(raw: str) -> dict:
    """The stored levels; '' or a broken value = none (the band's defaults hold)."""
    try:
        v = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return v if isinstance(v, dict) else {}


class Users:
    def __init__(self, cfg: sys_config.Config | None = None, path: Path | None = None):
        self.cfg = cfg or sys_config.get()
        self.path = path or self.cfg.path("AURORA_STATUS_DIR") / "users.db"

    @contextmanager
    def _db(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            _private(self.path)                       # C739: at every open, not only when new
            con.executescript(DDL)
            v = con.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
            if v is None:
                con.execute("INSERT INTO meta VALUES ('schema', ?)", (str(SCHEMA),))
            elif int(v[0]) > SCHEMA:
                raise RuntimeError(f"users.db schema {v[0]} is newer than this code ({SCHEMA})")
            elif int(v[0]) < SCHEMA:
                _migrate(con)
            yield con
            con.commit()
        finally:
            con.close()

    @staticmethod
    def public(row) -> dict:
        return {"id": row["id"], "name": row["name"], "role": row["role"], "totp_on": bool(row["totp_on"]),
                "has_password": bool(row["password"]), "created": row["created"],
                "birth": row["birth"], "band_floor": row["band_floor"], "has_pin": bool(row["pin"]),
                "age_levels": _levels(row["age_levels"])}

    def set_pin(self, uid: str, pin: str) -> None:
        """The admin sets (or, with '', removes) a kid's or pre-teen's PIN: 4-6 digits, kept as scrypt."""
        from . import sys_age
        pin = (pin or "").strip()
        if pin and not (pin.isdigit() and pin.isascii() and 4 <= len(pin) <= 6):
            raise ValueError("pin: 4 to 6 digits")
        with self._db() as con:
            r = con.execute("SELECT role, birth, band_floor FROM users WHERE id=?", (uid,)).fetchone()
            if r is None:
                raise ValueError("no such user")
            if pin and (r["role"] == "admin" or sys_age.band(r["birth"], r["band_floor"]) not in PIN_BANDS):
                raise ValueError("a PIN only for a kid or a pre-teen (enter the birth date first)")
            con.execute("UPDATE users SET pin=? WHERE id=?", (hash_password(pin) if pin else "", uid))

    def check_pin(self, name: str, pin: str) -> dict | None:
        """The user if the PIN is right and they are still a kid or a pre-teen (a PIN ends with the band: a teen logs
        in with the password). One scrypt whatever the name (C432)."""
        from . import sys_age
        with self._db() as con:
            r = con.execute("SELECT * FROM users WHERE name=?", (name.strip().lower(),)).fetchone()
        if r is None or not r["pin"] or r["role"] == "admin":
            check_password(pin, _dummy())
            return None
        if not check_password(pin, r["pin"]) or sys_age.band(r["birth"], r["band_floor"]) not in PIN_BANDS:
            return None
        return self.public(r)

    def set_age(self, uid: str, birth: str, floor: str = "", today=None) -> dict:
        """The admin enters a user's birth date and, for a minor, the younger band kept (N197 F1). The admin is always
        an adult; a floor is only ever younger than the age (sys_age.check)."""
        from . import sys_age
        with self._db() as con:
            r = con.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
            if r is None:
                raise ValueError("no such user")
            birth, floor = sys_age.check(birth, floor, admin=r["role"] == "admin", today=today)
            lv = con.execute("SELECT age_levels FROM users WHERE id=?", (uid,)).fetchone()["age_levels"]
            cut = sys_age.cut(sys_age.band(birth, floor, today), _levels(lv))   # F3: a younger band cuts the levels
            con.execute("UPDATE users SET birth=?, band_floor=?, age_levels=? WHERE id=?",
                        (birth, floor, json.dumps(cut) if cut else "", uid))
        return self.get(uid)

    def set_levels(self, uid: str, levels, today=None) -> dict:
        """The admin sets who approves a minor's actions, per kind (decision 7): 0 not allowed, 1 the parent decides,
        2 by themselves, never above the band's ceiling (sys_age.check_levels). {} = the band's defaults again."""
        from . import sys_age
        with self._db() as con:
            r = con.execute("SELECT role, birth, band_floor FROM users WHERE id=?", (uid,)).fetchone()
            if r is None:
                raise ValueError("no such user")
            b = "adult" if r["role"] == "admin" else sys_age.band(r["birth"], r["band_floor"], today)
            ok = sys_age.check_levels(b, levels)
            con.execute("UPDATE users SET age_levels=? WHERE id=?", (json.dumps(ok) if ok else "", uid))
        return self.get(uid)

    def list(self) -> list[dict]:
        with self._db() as con:
            return [self.public(r) for r in con.execute("SELECT * FROM users ORDER BY role, created")]

    def get(self, uid: str) -> dict | None:
        with self._db() as con:
            r = con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        return self.public(r) if r else None

    def admin_name(self) -> str | None:
        """The admin's name (the key of the per-user folders) without creating the store: None while there are no users."""
        if not self.path.exists():
            return None
        a = self.admin()
        return a["name"] if a else None

    def admin(self) -> dict | None:
        with self._db() as con:
            r = con.execute("SELECT * FROM users WHERE role='admin' ORDER BY created LIMIT 1").fetchone()
        return self.public(r) if r else None

    def add(self, name: str, role: str = "user", password: str = "") -> dict:
        name = name.strip().lower()                    # a user name in small letters (owner, 2026-10-06)
        if not name or len(name) > 40 or not all(c.isalnum() or c in "._-" for c in name):
            raise ValueError("name: 1-40 letters, digits, . _ -")
        if role not in ROLES:
            raise ValueError(f"role: one of {ROLES}")
        if password and len(password) < 10:
            raise ValueError("password: at least 10 characters")
        uid = uuid.uuid4().hex[:12]
        with self._db() as con:
            if role == "admin" and con.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
                raise ValueError("there is already an admin")
            try:
                con.execute("INSERT INTO users (id, name, role, password, created) VALUES (?,?,?,?,?)",
                            (uid, name, role, hash_password(password) if password else "",
                             time.strftime("%Y-%m-%dT%H:%M:%S")))
            except sqlite3.IntegrityError:
                raise ValueError(f"user {name} exists") from None
        return self.get(uid)

    def remove(self, uid: str) -> bool:
        """The record only: the data of the user is removed by sys_users_mode.purge, which calls this last."""
        with self._db() as con:
            r = con.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()
            if r is None:
                return False
            if r["role"] == "admin":
                raise ValueError("the admin cannot be removed")
            con.execute("DELETE FROM users WHERE id=?", (uid,))
        return True

    def set_password(self, uid: str, password: str) -> None:
        if len(password) < 10:
            raise ValueError("password: at least 10 characters")
        with self._db() as con:
            con.execute("UPDATE users SET password=? WHERE id=?", (hash_password(password), uid))

    def totp_begin(self, uid: str) -> str:
        """A new secret, not active until confirmed with a code. With an authenticator already on, the new secret waits
        apart and the old one stays in force until the new is confirmed (C440: it was overwritten at once — an
        enrolment left half done let whoever knew the password enrol their own)."""
        secret = new_secret()
        with self._db() as con:
            r = con.execute("SELECT totp_on FROM users WHERE id=?", (uid,)).fetchone()
            if r and r["totp_on"]:
                _PENDING[uid] = secret
                return secret
            _PENDING.pop(uid, None)                      # C1089 (audit 26 Dec): a first enrolment drops a stale change
            con.execute("UPDATE users SET totp=?, totp_on=0, totp_last=0 WHERE id=?", (secret, uid))
        return secret

    def totp_current(self, uid: str, code: str, now: float | None = None) -> bool:
        """The active authenticator's code right (and not used before): what a change of it must show first."""
        with self._db() as con:
            r = con.execute("SELECT totp, totp_on, totp_last FROM users WHERE id=?", (uid,)).fetchone()
            if not r or not r["totp_on"]:
                return False
            step = totp_step(code, r["totp"], now)
            if step is None or step <= (r["totp_last"] or 0):
                return False
            con.execute("UPDATE users SET totp_last=? WHERE id=?", (step, uid))
        return True

    def totp_confirm(self, uid: str, code: str, now: float | None = None) -> bool:
        if uid in _PENDING:                              # a change of an active authenticator: the new one confirmed
            step = totp_step(code, _PENDING[uid], now)
            if step is None:
                return False
            with self._db() as con:
                con.execute("UPDATE users SET totp=?, totp_on=1, totp_last=? WHERE id=?", (_PENDING.pop(uid), step, uid))
            return True
        with self._db() as con:
            r = con.execute("SELECT totp FROM users WHERE id=?", (uid,)).fetchone()
            step = totp_step(code, r["totp"], now) if r else None
            if step is None:
                return False
            con.execute("UPDATE users SET totp_on=1, totp_last=? WHERE id=?", (step, uid))
        return True

    def check_password(self, name: str, password: str) -> dict | None:
        """The user if the password is right (the first step of a login, and of the first TOTP enrolment)."""
        with self._db() as con:
            r = con.execute("SELECT * FROM users WHERE name=?", (name.strip(),)).fetchone()
        if r is None or not r["password"]:
            check_password(password, _dummy())               # one scrypt, as for a wrong password (C432)
            return None
        return {**self.public(r), "totp": r["totp"]} if check_password(password, r["password"]) else None

    def by_name(self, name: str) -> dict | None:
        with self._db() as con:
            r = con.execute("SELECT * FROM users WHERE name=?", (name.strip().lower(),)).fetchone()
        return self.public(r) if r else None

    def totp_reset(self, uid: str) -> None:
        """The admin resets a lost authenticator: the next login asks to enrol again."""
        _PENDING.pop(uid, None)                          # C1089: a change waiting from before never outlives a reset
        with self._db() as con:
            con.execute("UPDATE users SET totp='', totp_on=0, totp_last=0 WHERE id=?", (uid,))

    def login(self, name: str, password: str, code: str, mfa: bool = True, now: float | None = None) -> dict | None:
        """The user if name, password and (when MFA is required or enrolled) the TOTP code are right.
        A code already used cannot be used again (replay inside its 30 seconds)."""
        with self._db() as con:
            r = con.execute("SELECT * FROM users WHERE name=?", (name.strip().lower(),)).fetchone()
            if r is None or not r["password"]:
                check_password(password, hash_password("x" * 10))       # same time as a wrong password
                return None
            if not check_password(password, r["password"]):
                return None
            if mfa or r["totp_on"]:
                if not r["totp_on"]:
                    return None
                step = totp_step(code, r["totp"], now)
                if step is None or step <= r["totp_last"]:
                    return None
                con.execute("UPDATE users SET totp_last=? WHERE id=?", (step, r["id"]))
        return self.public(r)
