# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N157 stage 1: the verifier — root's check of a procedure Aurora asks to run on the owner's desktop (design bozza 2
§1–§3, bozza 3 and its review: the approval on the phone, signed). No key is sent here; nothing is drawn on the
owner's screen.

What it guarantees, and only this: the user aurora asks for a procedure byte-identical to the one the owner signed with
the code, of an allowed class, with values inside their limits; and, where needed, the owner approved that very
request on the phone.

 request(uid, id, values)   uid must be aurora's (SO_PEERCRED of the socket, stage 2); the procedure from the general
                            library, its sha256 equal to the owner's signed code list, its format valid
                            (library_check), every step «legge» or «scrive in locale» (first version), every value
                            checked (§3); then: on the trust list (signed by the owner, not tampered, under its daily
                            cap) → «trusted»; else a summary R signed by the verifier (ECDSA P-256), with a 16-byte
                            nonce, an expiry of 120 s and a number — one open R per procedure, a second cancels the first
 answer(uid, number, rho)   rho = the app's signature (its key, made in the phone's Keystore) of sha256(R): valid once,
                            only for that R, before its expiry by the verifier's clock → the procedure's bytes and values
Every request and decision is one line in the root log (append only); values never in clear, only their sha256.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
import unicodedata
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

from desk import verifier_plan
from desk.verifier_plan import (  # noqa: F401  (re-exported)
    PLAN_MAX_BYTES, PLAN_PAUSE_S, PLAN_PER_HOUR, PLAN_RUN_S, PLAN_TARGETS, TABLE_MAX_BYTES, TABLE_TTL_S,
    TABLES_KEPT)

ALLOWED = ("legge", "scrive in locale")            # first version: nothing that leaves or cannot be undone (bozza 2 §2)
EXPIRY_S = 120
TARGETS = ("virtual", "desktop")                         # N157 4a: the virtual desktop first (owner, 2 Dec), then his
# N157 4b (design draft 2 §1): on the real desktop only these; every other `do` refused before the launch
DESKTOP_DO = ("press", "press_each", "read", "wait")
RECORD_S = 30                                            # N7: the record expires 30 s after it is signed
MAX_PROCEDURE = 256 * 1024
ID = __import__("re").compile(r"gen:[a-z0-9][a-z0-9-]*(?:/[a-z0-9][a-z0-9-]*)+")
# a procedure the owner approved for themselves (owner, 2 Dec: «nelle personali ci finiscono in bozze o approvate quelle
# che ogni utente insegna»): root copied it into the owner's own folder of root's (aurora-root desk approve)
PER_ID = __import__("re").compile(r"per:[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*/[a-z0-9][a-z0-9-]*")
LOG_PER_MINUTE = 60                                   # review of 1 Dec: aurora must not fill root's disk
LOG_MAX_BYTES = 20 * 1024 * 1024
NEVER_UNDER = (".config", ".local/share/applications", ".config/autostart", ".ssh", ".gnupg")


Refused = verifier_plan.Refused                         # one class, defined with the plans (split)


def _script(ch: str) -> str:
    try:
        return unicodedata.name(ch).split()[0]
    except ValueError:
        return "?"


LINE_SEPARATORS = {"\u2028", "\u2029", "\u0085"}       # a new line Python's split() and many editors honour


def check_text(name: str, value, spec: dict) -> None:
    if not isinstance(value, str):
        raise Refused(f"{name}: not text")
    if "max" not in spec:
        raise Refused(f"{name}: the procedure gives it no max")
    if len(value) > int(spec["max"]):
        raise Refused(f"{name}: longer than {spec['max']}")
    if value.startswith("-"):
        raise Refused(f"{name}: starts with «-» (it could be read as an option)")
    if any(unicodedata.category(c).startswith("C") or c in LINE_SEPARATORS for c in value):
        raise Refused(f"{name}: a control character (a new line among them)")
    for i, c in enumerate(value):                        # audit 1 Dec: a mark with no letter to sit on
        if unicodedata.category(c).startswith("M") and (i == 0 or value[i - 1].isspace()):
            raise Refused(f"{name}: a combining mark with no letter before it")
    if unicodedata.normalize("NFKC", value) != value:
        raise Refused(f"{name}: characters that look like others (NFKC)")
    for word in value.split():
        scripts = {_script(c) for c in word if c.isalpha()}
        if len(scripts) > 1:
            raise Refused(f"{name}: letters of different alphabets in one word ({', '.join(sorted(scripts))})")
    if spec.get("chars") is not None and any(c not in spec["chars"] for c in value):
        raise Refused(f"{name}: a character outside «{spec['chars']}»")


def check_path(name: str, value, spec: dict, home: Path, allowed: list[Path]) -> None:
    check_text(name, value, {"max": spec.get("max", 400)})
    p = Path(value).expanduser()
    if not p.is_absolute():
        raise Refused(f"{name}: not an absolute path")
    parts = p.parts
    if ".." in parts:
        raise Refused(f"{name}: «..» in the path")
    rel = None
    for a in allowed:                                    # review of 1 Dec: the folders first, so root never says
        try:                                             # what lies on a path outside them
            rel = p.relative_to(a)
            break
        except ValueError:
            continue
    if rel is None or rel == Path("."):
        raise Refused(f"{name}: outside the folders allowed")
    if any(x.startswith(".") for x in rel.parts):       # C834: under the allowed folder; root's own folder
        raise Refused(f"{name}: a hidden file or folder")  # (the virtual one is under ~/.local) may be hidden
    for bad in NEVER_UNDER:
        if p == home / bad or (home / bad) in p.parents:
            raise Refused(f"{name}: under ~/{bad}")
    cur = Path(parts[0])
    for part in parts[1:]:                               # every existing piece: never a link
        cur = cur / part
        if cur.is_symlink():
            raise Refused(f"{name}: a link on the way")
    if p.suffix == ".desktop":
        raise Refused(f"{name}: a .desktop file")
    if spec.get("must_not_exist") and p.exists():
        raise Refused(f"{name}: exists already")


def summary_ok(verifier_public: ec.EllipticCurvePublicKey, r: bytes, sig: bytes, now: float, seen: set,
               late_s: float = 600) -> dict | None:
    """What the phone does before showing R (the reference the app follows): the verifier's signature on these very
    bytes, not long expired, a number never seen. None: dropped (and said)."""
    try:
        verifier_public.verify(sig, r, ec.ECDSA(hashes.SHA256()))
        d = json.loads(r)
    except (InvalidSignature, ValueError):
        return None
    if d.get("number") in seen or now > float(d.get("expires", 0)) + late_s:
        return None
    seen.add(d["number"])
    return d


class Verifier(verifier_plan.PlanMixin):
    def __init__(self, *, library: Path, signed: dict, key: ec.EllipticCurvePrivateKey, aurora_uid: int,
                 home: Path, allowed: list[Path], log_path: Path, app_key: ec.EllipticCurvePublicKey | None = None,
                 trust: dict | None = None, owner_public_hex: str = "", clock=time.time,
                 counts_path: Path | None = None, target: str = "virtual", personal: Path | None = None,
                 targets: list | None = None, allowed_by: dict | None = None, gate=None,
                 runner_uid: int | None = None, plan_apps: list | None = None, machine: str = "", proc_info=None):
        import threading
        self.library, self.signed, self.key, self.uid = Path(library), signed, key, aurora_uid
        self.personal = Path(personal) if personal else None        # root's folder of the owner's approved ones
        self.personal_owner = 0                                        # only root writes there (tests: their own uid)
        self.target = target if target in TARGETS else "virtual"     # N157 4a: where it runs, root's choice, in R
        # N157 4b: the machine's ceiling (verifier.json «targets», default the virtual desktop alone); a request names
        # its target inside it; `gate(target)` (the brake's latch, the heartbeat, busy) asked at request and answer
        self.targets = {t for t in (targets or [self.target]) if t in TARGETS}
        self.allowed_by = {k: [Path(a) for a in v] for k, v in (allowed_by or {}).items()}
        self.gate = gate
        self.lock = threading.RLock()                    # review 5 N1: the service answers in threads
        self.home, self.allowed, self.log_path, self.app_key = Path(home), [Path(a) for a in allowed], Path(log_path), app_key
        self.clock = clock
        self.trust = self._trusted(trust or {}, owner_public_hex)
        self.open: dict[str, dict] = {}                  # procedure id → its open R
        self.by_number: dict[int, dict] = {}
        self.used: set[int] = set()
        self.counts_path = Path(counts_path) if counts_path else None
        self.counts_broken = False
        self._log_minute, self._log_n, self._log_dropped = 0, 0, 0
        self.runs_today: dict[tuple[str, str], int] = self._load_counts()
        self.number = int(clock() * 1000)
        # N178 step 5: free plans (F1, F4, F5, F9). The runner's uid (the owner's) is the only one giving tables; the
        # apps allowed are executables (verifier.json «plan_apps», empty: no free plan on this computer)
        self.runner_uid = runner_uid
        self.plan_apps = [str(a) for a in (plan_apps or [])]
        self.machine = machine or verifier_plan._machine_id()
        self.proc_info = proc_info or verifier_plan._proc_info
        self.tables: dict[str, dict] = {}
        self.plan_open: dict | None = None
        self.plan_pointer = False                       # the open session's mouse (review 18 Dec #6)
        self.plan_target = "virtual"                    # and where it reads and acts
        self.plan_times: list[float] = []
        self.plan_pause_until = 0.0

    # ---- the root log ------------------------------------------------------------------------------------------------
    def _log(self, what: str, **kw) -> None:
        minute = int(self.clock() // 60)
        if minute != self._log_minute:
            if self._log_dropped:
                kw = {**kw, "dropped_before": self._log_dropped}
            self._log_minute, self._log_n, self._log_dropped = minute, 0, 0
        self._log_n += 1
        if self._log_n > LOG_PER_MINUTE or (self.log_path.exists() and self.log_path.stat().st_size > LOG_MAX_BYTES):
            self._log_dropped += 1                        # counted, said in the next minute's first line
            return
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(self.clock(), 3), "what": what, **kw}, ensure_ascii=False) + "\n")

    # ---- the trust list's daily cap, kept on disk (audit 1 Dec: a restart must not give the day back) ---------------
    def _load_counts(self) -> dict[tuple[str, str], int]:
        if not self.counts_path or not self.counts_path.is_file():
            return {}
        try:
            d = json.loads(self.counts_path.read_text(encoding="utf-8"))
            return {tuple(k.split("|", 1)): int(v) for k, v in d.items() if "|" in k}
        except (OSError, ValueError, AttributeError, TypeError):
            self.counts_broken = True                     # unreadable: no trusted run today (never a day given back)
            return {}

    def _save_counts(self) -> None:
        if not self.counts_path:
            return
        day = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
        keep = {f"{i}|{d}": n for (i, d), n in self.runs_today.items() if d == day}
        self.counts_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.counts_path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(keep, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.counts_path)

    # ---- the trust list --------------------------------------------------------------------------------------------
    @staticmethod
    def _trusted(trust: dict, owner_public_hex: str) -> dict:
        """The owner's signed list {"entries": [...], "signature": hex}; a wrong signature: no list at all."""
        if not trust or not owner_public_hex:
            return {}
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        body = json.dumps(trust.get("entries", []), sort_keys=True, separators=(",", ":")).encode()
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(owner_public_hex)).verify(
                bytes.fromhex(trust.get("signature", "")), body)
        except (InvalidSignature, ValueError):
            return {}
        return {e["id"]: e for e in trust.get("entries", []) if isinstance(e, dict) and e.get("id")}

    # ---- the procedure -----------------------------------------------------------------------------------------------
    def procedure(self, proc_id: str) -> tuple[Path, bytes, dict]:
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        from desk import library_check
        # review of 1 Dec: «gen:/x» made an absolute path (pathlib drops the left side), and root read any .json
        if isinstance(proc_id, str) and PER_ID.fullmatch(proc_id):
            return self._personal(proc_id, library_check)
        if not isinstance(proc_id, str) or not ID.fullmatch(proc_id):
            raise Refused("not a procedure of the general library")
        path = self.library / (proc_id[4:] + ".json")
        try:
            path.resolve().relative_to(self.library.resolve())
        except ValueError:
            raise Refused("not in the general library") from None
        if not path.is_file() or path.is_symlink():
            raise Refused("not in the general library")
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            if os.fstat(f.fileno()).st_size > MAX_PROCEDURE:
                raise Refused("too large for a procedure")
            raw = f.read(MAX_PROCEDURE + 1)
        rel = "sys/core/desk/library/" + proc_id[4:] + ".json"
        if self.signed.get(rel) != hashlib.sha256(raw).hexdigest():
            raise Refused("its bytes are not the ones the owner signed")
        if errs := library_check.check(path, self.library, data=raw):     # the very bytes hashed (audit 1 Dec)
            raise Refused("invalid: " + "; ".join(errs)[:300])
        proc = json.loads(raw)
        if bad := sorted({s.get("class") for s in proc["steps"]} - set(ALLOWED)):
            raise Refused(f"a step of class {', '.join(bad)}: not in this version")
        return path, raw, proc

    def _personal(self, proc_id: str, library_check) -> tuple[Path, bytes, dict]:
        """One of the owner's approved procedures: only root writes that folder, so its bytes are the approved ones;
        every component opened without following a link, every one root's and written by root alone."""
        if self.personal is None:
            raise Refused("no approved personal procedures on this computer")
        parts = proc_id[4:].split("/")
        try:
            fd = os.open(str(self.personal), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            raise Refused("not among the approved ones") from None
        try:
            for part in [*parts[:-1], parts[-1] + ".json"]:
                st = os.fstat(fd)
                if st.st_uid != self.personal_owner or st.st_mode & 0o022:
                    raise Refused("its folder is not root's alone")
                nfd = os.open(part, os.O_RDONLY | os.O_NOFOLLOW | (0 if part.endswith(".json") else os.O_DIRECTORY),
                              dir_fd=fd)
                os.close(fd)
                fd = nfd
            st = os.fstat(fd)
            if st.st_uid != self.personal_owner or st.st_mode & 0o022 or st.st_size > MAX_PROCEDURE:
                raise Refused("not root's alone, or too large")
            raw = os.read(fd, MAX_PROCEDURE + 1)
        except OSError:
            raise Refused("not among the approved ones") from None
        finally:
            os.close(fd)
        path = self.personal.joinpath(*parts[:-1], parts[-1] + ".json")
        if errs := library_check.check(path, self.personal, ns="per", data=raw):
            raise Refused("invalid: " + "; ".join(errs)[:300])
        proc = json.loads(raw)
        if bad := sorted({s.get("class") for s in proc["steps"]} - set(ALLOWED)):
            raise Refused(f"a step of class {', '.join(bad)}: not in this version")
        return path, raw, proc

    def values(self, proc: dict, values: dict, target: str | None = None) -> None:
        params = proc.get("params", {})
        allowed = self.allowed_by.get(target, self.allowed) if target else self.allowed
        if not isinstance(values, dict) or set(values) != set(params):
            raise Refused(f"values: exactly {sorted(params)}")
        for name, spec in params.items():
            if spec.get("kind") == "path":
                check_path(name, values[name], spec, self.home, allowed)
                continue
            check_text(name, values[name], spec)
            v = values[name]                             # audit 1 Dec: no path in a text or a name
            if v.startswith(("/", "~", "./", "../")) or "../" in v or "/.." in v or (spec.get("kind") == "name" and (
                    v.startswith((".", "~")) or "/" in v or "\\" in v)):
                raise Refused(f"{name}: looks like a path (only a «path» value may be one)")

    # ---- request and answer ----------------------------------------------------------------------------------------
    def record(self, number: int, proc_id: str, digest: str, values: dict, target: str | None = None) -> tuple[bytes, bytes]:
        """N157 4a: what the runner gets for one run, approved or trusted alike — signed, its own type (review 5 N2);
        4b: the target R named, and an expiry (N7: the runner refuses it RECORD_S after this signature)."""
        rec = {"type": "record", "number": number, "procedure": proc_id, "sha256": digest, "values": values,
               "target": target or self.target, "nonce": secrets.token_hex(16),
               "expires": round(self.clock() + RECORD_S, 3)}
        rb = json.dumps(rec, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        return rb, self.key.sign(rb, ec.ECDSA(hashes.SHA256()))

    def request(self, uid: int, proc_id: str, values: dict, target: str | None = None) -> dict:
        with self.lock:
            return self._request(uid, proc_id, values, self.target if target is None else target)

    def answer(self, uid: int, number: int, rho: bytes) -> dict:
        with self.lock:
            return self._answer(uid, number, rho)

    def where(self, target, proc: dict) -> None:
        """N157 4b: the target inside the machine's ceiling; on the real desktop only DESKTOP_DO (R1); the gate."""
        if target not in TARGETS:
            raise Refused(f"unknown target {str(target)[:20]!r}")
        if target not in self.targets:
            raise Refused(f"target {target} is off on this computer (aurora-root desk target {target} on)")
        if target == "desktop" and (bad := sorted({str(s.get("do")) for s in proc["steps"]} - set(DESKTOP_DO))):
            raise Refused(f"on the real desktop not: {', '.join(bad)} (only {', '.join(DESKTOP_DO)})")
        if self.gate is not None and (why := self.gate(target)):
            raise Refused(why)

    def _request(self, uid: int, proc_id: str, values: dict, target: str = "virtual") -> dict:
        try:
            if uid != self.uid:
                raise Refused("only Aurora's user asks")
            _, raw, proc = self.procedure(proc_id)
            self.where(target, proc)
            self.values(proc, values, target)
        except Refused as e:
            self._log("refused", id=str(proc_id)[:120], uid=uid, why=str(e))
            return {"status": "refused", "why": str(e)}
        digest = hashlib.sha256(raw).hexdigest()
        vals = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
        t = self.trust.get(proc_id)
        day = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
        if t and target != "desktop" and not self.counts_broken and t.get("sha256") == digest \
                and self.runs_today.get((proc_id, day), 0) < int(t.get("per_day", 0)):
            try:
                for name, lim in (t.get("limits") or {}).items():
                    check_text(name, values.get(name, ""), {**proc["params"].get(name, {}), **lim})
            except Refused:
                t = None
            if t:
                self.runs_today[(proc_id, day)] = self.runs_today.get((proc_id, day), 0) + 1
                self._save_counts()
                self._log("trusted", id=proc_id, values=vals)
                self.number += 1
                return {"status": "trusted", "procedure": raw, "values": values, "number": self.number,
                        "record": self.record(self.number, proc_id, digest, values, target)}
        if old := self.open.pop(proc_id, None):          # one open R per procedure: the second cancels the first
            self.by_number.pop(old["number"], None)
            self._log("cancelled", id=proc_id, number=old["number"])
        self.number += 1
        r = {"type": "r", "procedure": proc_id, "title": proc.get("title", {}), "program": proc["program"]["name"],
             "values": values, "sha256": digest, "nonce": secrets.token_hex(16),
             "expires": round(self.clock() + EXPIRY_S, 3), "number": self.number, "target": target}
        rb = json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        sig = self.key.sign(rb, ec.ECDSA(hashes.SHA256()))
        entry = {"number": self.number, "r": rb, "raw": raw, "values": values, "id": proc_id, "sha256": digest,
                 "target": target, "proc": proc}
        self.open[proc_id] = entry
        self.by_number[self.number] = entry
        self._log("asked", id=proc_id, number=self.number, values=vals)
        return {"status": "approve", "r": rb, "sig": sig}

    def _answer(self, uid: int, number: int, rho: bytes) -> dict:
        try:
            if uid != self.uid:
                raise Refused("only Aurora's user answers")
            if number in self.used:
                raise Refused("answered already")
            e = self.by_number.get(number)
            if e is None:
                raise Refused("no open request with that number (cancelled, unknown or answered)")
            r = json.loads(e["r"])
            if self.clock() > r["expires"]:
                raise Refused("expired")
            if self.app_key is None:
                raise Refused("no phone paired")
            self.where(e["target"], e["proc"])            # N3: the ceiling, the latch, the heartbeat — again now
            try:
                # the phone signs R's bytes with SHA256withECDSA (review of 1 Dec: not their digest hashed again)
                self.app_key.verify(rho, e["r"], ec.ECDSA(hashes.SHA256()))
            except InvalidSignature:
                raise Refused("the phone's answer is not for this request") from None
        except Refused as err:
            self._log("refused", number=number, uid=uid, why=str(err))
            return {"status": "refused", "why": str(err)}
        self.used.add(number)
        self.by_number.pop(number, None)
        self.open.pop(e["id"], None)
        self._log("approved", id=e["id"], number=number)
        return {"status": "run", "procedure": e["raw"], "values": e["values"], "number": number,
                "record": self.record(number, e["id"], e["sha256"], e["values"], e["target"])}
