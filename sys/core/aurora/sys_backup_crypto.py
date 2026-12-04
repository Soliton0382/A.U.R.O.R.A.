# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The backup's key and encryption (moved from sys_backup, 7 October 2026: one module per part): the owner's key and
its recovery code, the sub-keys, and the streams in frames of AES-256-GCM with the last one marked (a cut file is
refused). An installation may add a layer of its own inside the frames (aurora.local.backup_layer()): each frame
passes through it before AES-256-GCM, whose security the backup rests on; a file says by its first bytes which it
was made with, and one made with a layer this installation does not have is refused by name. Since 3 Dec 2026
(C841–C843) files are written in format 2: one key per file, what the file is bound to its frames, the frame length
checked before it is read; format 1 is read as before."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import struct
from pathlib import Path

from . import sys_config
from .sys_backup import FRAME, MAGIC, BackupError


# ---- key ------------------------------------------------------------------------------------------
# Sealed like Aurora's own key (C461, 29 Oct 2026: a plain file on the same disk opened the escrow, so a stolen disk
# opened everything): the installer, as root, makes it a systemd credential bound to this machine and its TPM
# (sys_keyring), given to the units that use it by the same drop-in, and destroys the file and the owner's copy;
# backup.key.sealed beside it says so. A terminal, which systemd gives nothing, uses the recovery code (use_code).
CRED = "aurora-backup-key"
_given: list[bytes] = []                                 # the key from a recovery code typed in this process


def key_path(cfg: sys_config.Config) -> Path:
    """«~» is the services' account's home whoever reads it (C456 for the sealing; 9 Nov for root's restore through
    aurora-root: it looked in /root and said «no backup key» instead of asking the recovery code)."""
    raw = str(cfg["AURORA_BACKUP_KEY_FILE"])
    if raw.startswith("~/") and getattr(os, "geteuid", lambda: 1)() == 0:
        import pwd
        try:
            return Path(pwd.getpwnam(sys_config.service_user(cfg)).pw_dir) / raw[2:]
        except KeyError:
            pass
    return Path(os.path.expanduser(raw))


def marker(cfg: sys_config.Config) -> Path:
    return key_path(cfg).with_name(key_path(cfg).name + ".sealed")


def cred_path(cfg: sys_config.Config) -> Path:
    from . import sys_keyring
    return sys_keyring.cred_path(cfg).with_name(sys_keyring.cred_path(cfg).name.replace(sys_keyring.CRED, CRED, 1))


def has_key(cfg: sys_config.Config) -> bool:
    """Whether this installation has a backup key: a file, or sealed for the services (this process may not hold it)."""
    return key_path(cfg).is_file() or marker(cfg).exists() or _held() is not None


def _held() -> bytes | None:
    d = os.environ.get("CREDENTIALS_DIRECTORY", "")
    f = Path(d) / CRED if d else None
    return f.read_bytes() if f is not None and f.is_file() else None


def use_code(code: str) -> None:
    """The key from its recovery code, for the rest of this process (a terminal: sys_restore.py --code)."""
    raw = key_from_code(code)
    if len(raw) != 32:
        raise BackupError("that is not a backup recovery code")
    _given[:] = [raw]


def init_key(cfg: sys_config.Config, code: str = "") -> str:
    """Make the key (once) and return its recovery code; an existing key is never replaced. `code`: the key of a backup
    that already exists, on a new machine: the old snapshots stay readable and the next ones join them."""
    p = key_path(cfg)
    if p.exists() or marker(cfg).exists():
        raise BackupError(f"{p} exists: a backup key is never replaced (the old snapshots would become unreadable)")
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = key_from_code(code) if code else os.urandom(32)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
    try:                                               # N64: Aurora's key's recovery copy, now that there is a backup key
        from . import sys_keyring
        sys_keyring.escrow(cfg)
    except Exception:                                  # noqa: BLE001 — sealed for the services and not one of them: later
        pass
    return recovery_code(raw)


def recovery_code(raw: bytes) -> str:
    code = base64.b32encode(raw).decode().rstrip("=")
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def key_from_code(code: str) -> bytes:
    s = code.replace("-", "").replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def load_key(cfg: sys_config.Config) -> bytes:
    """The key: a recovery code typed here, the credential systemd opened for this service, or the file."""
    held = _given[0] if _given else _held()
    if held is not None:
        if len(held) != 32:
            raise BackupError("the backup's sealed key is not 32 bytes")
        return held
    p = key_path(cfg)
    if not p.is_file() and getattr(os, "geteuid", lambda: 1)() == 0 and cred_path(cfg).is_file():
        import subprocess                                  # root (aurora-root restore): the sealed credential opened as
        r = subprocess.run(["systemd-creds", "decrypt", f"--name={CRED}", str(cred_path(cfg)), "-"],   # systemd would
                           capture_output=True, timeout=60)
        if r.returncode == 0 and len(r.stdout) == 32:
            return r.stdout
    if not p.is_file() and marker(cfg).exists():
        raise BackupError("the backup's key is sealed for Aurora's services: give its recovery code (--code)")
    if not p.is_file():
        raise BackupError(f"no backup key ({p}): run `sys_backup.py init` once, and keep the recovery code safe")
    raw = p.read_bytes()
    if len(raw) != 32:
        raise BackupError(f"{p} is not a backup key (32 bytes)")
    return raw



def seal_host(cfg: sys_config.Config, owner_home: Path | None = None) -> str:
    """As root (the installer): the key file becomes a systemd credential (host+tpm2 when the TPM works), checked,
    then the file destroyed, and the owner's own copy too when it is the same key. A key sealed with the host key
    alone is sealed again with the TPM once it works. Returns what was done."""
    import pwd
    import subprocess
    from . import sys_keyring as K
    if os.geteuid() != 0:
        raise PermissionError("seal-host needs root")
    svc = pwd.getpwnam(sys_config.service_user(cfg))
    raw = str(cfg["AURORA_BACKUP_KEY_FILE"])           # «~» is the services' account's home, not root's (C456)
    f = Path(svc.pw_dir) / raw[2:] if raw.startswith("~/") else Path(raw)
    cred, mark = cred_path(cfg), f.with_name(f.name + ".sealed")
    K.no_links(f, mark, mark.with_suffix(mark.suffix + ".tmp"))       # C524: the services' folder, never through a link
    _bound(f, svc)                                                    # C537: never a root file named by the settings
    if mark.exists() and cred.exists():
        lines = mark.read_text().splitlines()
        if (lines[1] if len(lines) > 1 else "host") == "host+tpm2" or not K.tpm():
            done = "already sealed"
        else:
            key = subprocess.run(["systemd-creds", "decrypt", f"--name={CRED}", str(cred), "-"], check=True,
                                 capture_output=True).stdout
            mem = Path(os.environ.get("RUNTIME_DIRECTORY") or "/run") / f"aurora-backup-key-{os.getpid()}"   # in memory
            fd = os.open(mem, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, "wb") as h:
                    h.write(key)
                _seal_checked(mem, cred, "host+tpm2", key)
            finally:
                K._shred(mem)
            K._write_private(mark, f"{cred}\nhost+tpm2\n".encode())
            K._chown(mark, svc.pw_uid, svc.pw_gid)
            done = "sealed again with the TPM"
    elif not f.is_file():
        return "no backup key yet"
    else:
        key = K._read_nofollow(f)                       # C524: never through a link; sealed from memory
        if len(key) != 32:
            raise BackupError(f"{f} is not a backup key (32 bytes)")
        K.CREDSTORE.mkdir(mode=0o700, exist_ok=True)
        with_key = "host+tpm2" if K.tpm() else "host"
        mem = Path(os.environ.get("RUNTIME_DIRECTORY") or "/run") / f"aurora-backup-key-{os.getpid()}"
        fd = os.open(mem, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "wb") as h:
                h.write(key)
            _seal_checked(mem, cred, with_key, key)
        finally:
            K._shred(mem)
        K._write_private(mark, f"{cred}\n{with_key}\n".encode())
        K._chown(mark, svc.pw_uid, svc.pw_gid)
        K._shred(f)
        done = f"sealed ({with_key})"
    mine = Path(owner_home) / ".config" / "aurora" / "backup.key" if owner_home else None
    if mine is not None and os.path.lexists(mine):                  # C537: the owner's own file, never through a link
        K.no_links(mine)
        if os.lstat(mine).st_uid != os.stat(owner_home).st_uid:
            raise BackupError(f"{mine} is not the owner's file: refused")
    if mine is not None and mine.is_file() and mine.resolve() != f.resolve():
        held = subprocess.run(["systemd-creds", "decrypt", f"--name={CRED}", str(cred), "-"], check=True,
                              capture_output=True).stdout
        if mine.read_bytes() == held:                    # the same key: the plain copy goes (the code opens it)
            K._shred(mine)
            note = mine.with_name(mine.name + ".sealed")     # so that an init here never makes a second key
            note.write_text(f"{cred}\nsealed for Aurora's services: use the recovery code (--code)\n")
            st = mine.parent.stat()
            os.chown(note, st.st_uid, st.st_gid)
            done += "; the owner's plain copy destroyed"
        else:
            done += f"; {mine} is another key: left as it is"
    return done


def _bound(f: Path, svc) -> None:
    """C537: root seals and then destroys the key file the settings name — so it must be one of the services'
    account: inside its home (no «..») and, when it is there, a regular file it owns. A path pointing at a root file
    of 32 bytes is refused before it is read."""
    home = Path(os.path.normpath(svc.pw_dir))
    p = Path(os.path.normpath(f))
    if not p.is_absolute() or p == home or not p.is_relative_to(home):
        raise BackupError(f"{f}: the backup key must be inside {home} (AURORA_BACKUP_KEY_FILE): refused")
    if os.path.lexists(p):
        st = os.lstat(p)
        import stat as S
        if not S.S_ISREG(st.st_mode) or st.st_uid != svc.pw_uid:
            raise BackupError(f"{f} is not a file of the services' account: refused")


def _seal_checked(src: Path, cred: Path, with_key: str, key: bytes) -> None:
    import subprocess
    from . import sys_keyring as K
    tmp = cred.with_suffix(".tmp")
    K._encrypt(src, tmp, with_key, CRED)
    back = subprocess.run(["systemd-creds", "decrypt", f"--name={CRED}", str(tmp), "-"], check=True,
                          capture_output=True).stdout
    if back != key:
        tmp.unlink()
        raise BackupError("the sealed backup key does not give the same key back: nothing changed")
    os.chmod(tmp, 0o600)
    os.replace(tmp, cred)

def _subkeys(raw: bytes) -> tuple[bytes, bytes]:
    """One key to encrypt, one to name the blobs (the name says nothing about the content without the key)."""
    return (hmac.new(raw, b"aurora-backup-encrypt", hashlib.sha256).digest(),
            hmac.new(raw, b"aurora-backup-blob-id", hashlib.sha256).digest())


# ---- encryption: frames of AES-256-GCM, the last one marked (a cut file is refused) ---------------
# Format 1 (read only since 3 Dec 2026): MAGIC, 8 random bytes, the frames; nonce = those 8 bytes ‖ frame index under
# the one long-lived key (C843: ~2^-32 of a nonce collision over the blobs of an installation), associated data =
# index, last, the layer's nonce. Nothing said what the file was (C841: a snapshot renamed, a blob read as a snapshot).
# Format 2: MAGIC2 (or the layer's MAGIC), a random file id of FID bytes, the layer's nonce; the frames' key is HKDF of
# the backup's key and the file id (one key per file, so the nonce index ‖ 0 never repeats under a key), and the
# associated data of every frame carries the header and what the file is (its kind and name, given by the caller:
# blob_ad, snap_ad). A frame's length is checked before it is read (C842).
MAGIC2 = b"AURB2"
FID = 32
TAG = 16
WRITE_FORMAT = 2                                         # tests set 1 to write the old format; nothing else does


def blob_ad(bid: str) -> bytes:
    return b"aurora-backup blob " + bid.encode()


def snap_ad(stamp: str) -> bytes:
    return b"aurora-backup snapshot " + stamp.encode()


def _layer():
    """This installation's own layer inside the frames, if it has one: MAGIC (as long as MAGIC), NONCE (its length),
    key(a 32-byte seed) and xor(layer key, nonce, frame index, data); FORMAT = 2 when it is written in format 2 (a
    layer without it is read in format 1 only), and LEGACY: {magic: an older layer of the same kind}, read only."""
    try:
        from aurora import local                       # ImportError, not only ModuleNotFoundError (C267)
    except ImportError:
        return None
    return getattr(local, "backup_layer", lambda: None)()


def formats(layer=None) -> dict:
    """magic → (format, layer or None) of every kind of file this installation reads."""
    out = {MAGIC: (1, None), MAGIC2: (2, None)}
    if layer is not None:
        out[layer.MAGIC] = (2 if getattr(layer, "FORMAT", 1) >= 2 else 1, layer)
        for m, old in (getattr(layer, "LEGACY", None) or {}).items():
            out[m] = (1, old)
    return out


def format_of(head: bytes) -> int:
    """The format of a file from its first bytes (0: not a backup file this installation reads)."""
    return formats(_layer()).get(head[:len(MAGIC)], (0, None))[0]


def _file_keys(key: bytes, fid: bytes) -> tuple[bytes, bytes]:
    """Format 2: the frames' AES key and the layer's seed, both from the backup's key and the file id."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    k = HKDF(hashes.SHA256(), 64, salt=fid, info=b"aurora-backup frames v2").derive(key)
    return k[:32], k[32:]


def encrypt_stream(src, dst, key: bytes, ad: bytes = b"") -> None:
    """`ad`: what the file is (blob_ad, snap_ad), bound to every frame; reading it back needs the same."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    layer = _layer()
    if layer is not None and WRITE_FORMAT >= 2 and getattr(layer, "FORMAT", 1) < 2:
        layer = None                                     # a layer of format 1 only reads: the file is format 2 plain
    if WRITE_FORMAT < 2:
        aes, fid = AESGCM(key), os.urandom(8)
        nonce, lk = (os.urandom(layer.NONCE), layer.key(key)) if layer else (b"", b"")
        head = (layer.MAGIC if layer else MAGIC) + fid + nonce
        base, bound = fid, nonce
    else:
        fid = os.urandom(FID)
        aes_key, seed = _file_keys(key, fid)
        aes = AESGCM(aes_key)
        nonce, lk = (os.urandom(layer.NONCE), layer.key(seed)) if layer else (b"", b"")
        head = (layer.MAGIC if layer else MAGIC2) + fid + nonce
        base, bound = bytes(8), head
    dst.write(head)
    i, chunk = 0, src.read(FRAME)
    while True:
        nxt = src.read(FRAME) if chunk else b""
        last = not nxt
        body = layer.xor(lk, nonce, i, chunk) if layer else chunk
        frame_ad = struct.pack(">I?", i, last) + bound + (ad if WRITE_FORMAT >= 2 else b"")
        ct = aes.encrypt(base + struct.pack(">I", i), body, frame_ad)
        dst.write(struct.pack(">I", len(ct)) + ct)
        if last:
            return
        i, chunk = i + 1, nxt


def _open_frame(aes, nonce: bytes, ct: bytes, ad: bytes):
    try:
        return aes.decrypt(nonce, ct, ad)
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException:                               # noqa: BLE001 - InvalidTag, or the library's panic (C842)
        return None


def decrypt_stream(src, dst, key: bytes, ad: bytes = b"") -> int:
    """Writes the plaintext into `dst` frame by frame, each one authenticated first; returns the file's format. `ad`
    is checked in format 2 only (format 1 never carried it: its callers check what they can, read_snapshot)."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    head = src.read(len(MAGIC))
    layer = _layer()
    fmt, layer = formats(layer).get(head, (0, None))
    if not fmt:
        raise BackupError("made with a layer this installation does not have (README, the restore steps)"
                          if head.startswith(MAGIC[:3]) else "not an Aurora backup file")
    fid = src.read(8 if fmt == 1 else FID)
    nonce = src.read(layer.NONCE) if layer else b""
    if len(fid) != (8 if fmt == 1 else FID) or len(nonce) != (layer.NONCE if layer else 0):
        raise BackupError("the file is cut short: its header is missing")
    if fmt == 1:
        aes, base, bound, ad = AESGCM(key), fid, nonce, b""
        lk = layer.key(key) if layer else b""
    else:
        aes_key, seed = _file_keys(key, fid)
        aes, base, bound = AESGCM(aes_key), bytes(8), head + fid + nonce
        lk = layer.key(seed) if layer else b""
    i = 0
    while True:
        n = src.read(4)
        if len(n) < 4:
            raise BackupError("the file is cut short: its last part is missing")
        size = struct.unpack(">I", n)[0]
        if size > FRAME + TAG:                          # C842: never read (nor allocate) what no frame can be
            raise BackupError(f"a frame of {size} bytes, more than the format allows: refused")
        ct = src.read(size)
        if len(ct) < size:
            raise BackupError("the file is cut short: its last part is missing")
        last = False
        pt = _open_frame(aes, base + struct.pack(">I", i), ct, struct.pack(">I?", i, False) + bound + ad)
        if pt is None:                                  # the same frame, read as the last one
            last = True
            pt = _open_frame(aes, base + struct.pack(">I", i), ct, struct.pack(">I?", i, True) + bound + ad)
            if pt is None:
                raise BackupError("wrong key, or the file was changed (or is not what its name says)")
        dst.write(layer.xor(lk, nonce, i, pt) if layer else pt)
        if last:
            if src.read(1):
                raise BackupError("data after the last part")
            return fmt
        i += 1


def _encrypt_bytes(data: bytes, key: bytes, ad: bytes = b"") -> bytes:
    import io
    out = io.BytesIO()
    encrypt_stream(io.BytesIO(data), out, key, ad)
    return out.getvalue()


def _decrypt_bytes(data: bytes, key: bytes, ad: bytes = b"") -> bytes:
    import io
    out = io.BytesIO()
    decrypt_stream(io.BytesIO(data), out, key, ad)
    return out.getvalue()


def _decrypt_bytes_fmt(data: bytes, key: bytes, ad: bytes = b"") -> tuple[bytes, int]:
    import io
    out = io.BytesIO()
    fmt = decrypt_stream(io.BytesIO(data), out, key, ad)
    return out.getvalue(), fmt


# ---- snapshots: sealed with their name and kind (C841; moved here from sys_backup, the module size rule) -------
def read_snapshot(path: Path, enc: bytes) -> dict:
    """C841: a format-2 snapshot opens only under its own name and as a snapshot (snap_ad in its frames). A format-1
    one (written before 3 Dec 2026) carries neither: it opens when its inner «created» is its name, and only when it
    is older than the first format-2 snapshot beside it (format 1 was never written after format 2 began)."""
    data, fmt = _decrypt_bytes_fmt(path.read_bytes(), enc, snap_ad(path.stem))
    try:
        snap = json.loads(data)
    except ValueError:
        raise BackupError(f"snapshot {path.stem}: not a snapshot") from None
    if fmt == 1:
        if not isinstance(snap, dict) or snap.get("created") != path.stem:
            raise BackupError(f"snapshot {path.stem}: its content says another name: refused (C841)")
        first = _first_v2(path.parent)
        if first is not None and path.stem >= first:
            raise BackupError(f"snapshot {path.stem}: old format, named after the new one began ({first}): refused")
    if not isinstance(snap, dict) or not isinstance(snap.get("files"), list):
        raise BackupError(f"snapshot {path.stem}: not a snapshot")
    return snap


_FIRST: dict = {}


def _first_v2(folder: Path) -> str | None:
    """The oldest snapshot in format 2 in a folder (its first bytes only), or None; kept while the folder's time
    stays (prune reads every snapshot: the folder is looked at once, not once per snapshot)."""
    t = folder.stat().st_mtime_ns
    hit = _FIRST.get(str(folder))
    if hit and hit[0] == t:
        return hit[1]
    first = None
    for p in sorted(folder.glob("*.snap")):
        with open(p, "rb") as f:
            if format_of(f.read(len(MAGIC))) >= 2:
                first = p.stem
                break
    _FIRST[str(folder)] = (t, first)
    return first


def seal_snapshot(snap: dict, enc: bytes) -> bytes:
    """A snapshot's bytes, bound to its name (snap["created"]) and kind (C841)."""
    return _encrypt_bytes(json.dumps(snap).encode(), enc, snap_ad(snap["created"]))
