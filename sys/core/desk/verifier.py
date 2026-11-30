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

ALLOWED = ("legge", "scrive in locale")            # first version: nothing that leaves or cannot be undone (bozza 2 §2)
EXPIRY_S = 120
NEVER_UNDER = (".config", ".local/share/applications", ".config/autostart", ".ssh", ".gnupg")


class Refused(Exception):
    pass


def _script(ch: str) -> str:
    try:
        return unicodedata.name(ch).split()[0]
    except ValueError:
        return "?"


def check_text(name: str, value, spec: dict) -> None:
    if not isinstance(value, str):
        raise Refused(f"{name}: not text")
    if "max" not in spec:
        raise Refused(f"{name}: the procedure gives it no max")
    if len(value) > int(spec["max"]):
        raise Refused(f"{name}: longer than {spec['max']}")
    if value.startswith("-"):
        raise Refused(f"{name}: starts with «-» (it could be read as an option)")
    if any(unicodedata.category(c).startswith("C") for c in value):
        raise Refused(f"{name}: a control character (a new line among them)")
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
    cur = Path(parts[0])
    for part in parts[1:]:                               # every existing piece: never a link
        cur = cur / part
        if cur.is_symlink():
            raise Refused(f"{name}: {cur} is a link")
    if any(x.startswith(".") for x in parts[1:]):
        raise Refused(f"{name}: a hidden file or folder")
    rel = None
    for a in allowed:
        try:
            rel = p.relative_to(a)
            break
        except ValueError:
            continue
    if rel is None or rel == Path("."):
        raise Refused(f"{name}: outside the folders allowed")
    for bad in NEVER_UNDER:
        if p == home / bad or (home / bad) in p.parents:
            raise Refused(f"{name}: under ~/{bad}")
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


class Verifier:
    def __init__(self, *, library: Path, signed: dict, key: ec.EllipticCurvePrivateKey, aurora_uid: int,
                 home: Path, allowed: list[Path], log_path: Path, app_key: ec.EllipticCurvePublicKey | None = None,
                 trust: dict | None = None, owner_public_hex: str = "", clock=time.time):
        self.library, self.signed, self.key, self.uid = Path(library), signed, key, aurora_uid
        self.home, self.allowed, self.log_path, self.app_key = Path(home), [Path(a) for a in allowed], Path(log_path), app_key
        self.clock = clock
        self.trust = self._trusted(trust or {}, owner_public_hex)
        self.open: dict[str, dict] = {}                  # procedure id → its open R
        self.by_number: dict[int, dict] = {}
        self.used: set[int] = set()
        self.runs_today: dict[tuple[str, str], int] = {}
        self.number = int(clock() * 1000)

    # ---- the root log ------------------------------------------------------------------------------------------------
    def _log(self, what: str, **kw) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(json.dumps({"t": round(self.clock(), 3), "what": what, **kw}, ensure_ascii=False) + "\n")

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
        if not isinstance(proc_id, str) or not proc_id.startswith("gen:") or ".." in proc_id:
            raise Refused("not a procedure of the general library")
        path = self.library / (proc_id[4:] + ".json")
        if not path.is_file() or path.is_symlink():
            raise Refused("not in the general library")
        raw = path.read_bytes()
        rel = "sys/core/desk/library/" + proc_id[4:] + ".json"
        if self.signed.get(rel) != hashlib.sha256(raw).hexdigest():
            raise Refused("its bytes are not the ones the owner signed")
        if errs := library_check.check(path, self.library):
            raise Refused("invalid: " + "; ".join(errs)[:300])
        proc = json.loads(raw)
        if bad := sorted({s.get("class") for s in proc["steps"]} - set(ALLOWED)):
            raise Refused(f"a step of class {', '.join(bad)}: not in this version")
        return path, raw, proc

    def values(self, proc: dict, values: dict) -> None:
        params = proc.get("params", {})
        if not isinstance(values, dict) or set(values) != set(params):
            raise Refused(f"values: exactly {sorted(params)}")
        for name, spec in params.items():
            if spec.get("kind") == "path":
                check_path(name, values[name], spec, self.home, self.allowed)
            else:
                check_text(name, values[name], spec)

    # ---- request and answer ----------------------------------------------------------------------------------------
    def request(self, uid: int, proc_id: str, values: dict) -> dict:
        try:
            if uid != self.uid:
                raise Refused("only Aurora's user asks")
            _, raw, proc = self.procedure(proc_id)
            self.values(proc, values)
        except Refused as e:
            self._log("refused", id=str(proc_id)[:120], uid=uid, why=str(e))
            return {"status": "refused", "why": str(e)}
        digest = hashlib.sha256(raw).hexdigest()
        vals = hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()
        t = self.trust.get(proc_id)
        day = time.strftime("%Y-%m-%d", time.localtime(self.clock()))
        if t and t.get("sha256") == digest and self.runs_today.get((proc_id, day), 0) < int(t.get("per_day", 0)):
            try:
                for name, lim in (t.get("limits") or {}).items():
                    check_text(name, values.get(name, ""), {**proc["params"].get(name, {}), **lim})
            except Refused:
                t = None
            if t:
                self.runs_today[(proc_id, day)] = self.runs_today.get((proc_id, day), 0) + 1
                self._log("trusted", id=proc_id, values=vals)
                return {"status": "trusted", "procedure": raw, "values": values}
        if old := self.open.pop(proc_id, None):          # one open R per procedure: the second cancels the first
            self.by_number.pop(old["number"], None)
            self._log("cancelled", id=proc_id, number=old["number"])
        self.number += 1
        r = {"procedure": proc_id, "title": proc.get("title", {}), "program": proc["program"]["name"], "values": values,
             "sha256": digest, "nonce": secrets.token_hex(16), "expires": round(self.clock() + EXPIRY_S, 3),
             "number": self.number}
        rb = json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        sig = self.key.sign(rb, ec.ECDSA(hashes.SHA256()))
        entry = {"number": self.number, "r": rb, "raw": raw, "values": values, "id": proc_id}
        self.open[proc_id] = entry
        self.by_number[self.number] = entry
        self._log("asked", id=proc_id, number=self.number, values=vals)
        return {"status": "approve", "r": rb, "sig": sig}

    def answer(self, uid: int, number: int, rho: bytes) -> dict:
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
            try:
                self.app_key.verify(rho, hashlib.sha256(e["r"]).digest(), ec.ECDSA(hashes.SHA256()))
            except InvalidSignature:
                raise Refused("the phone's answer is not for this request") from None
        except Refused as err:
            self._log("refused", number=number, uid=uid, why=str(err))
            return {"status": "refused", "why": str(err)}
        self.used.add(number)
        self.by_number.pop(number, None)
        self.open.pop(e["id"], None)
        self._log("approved", id=e["id"], number=number)
        return {"status": "run", "procedure": e["raw"], "values": e["values"]}
