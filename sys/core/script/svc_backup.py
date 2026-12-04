# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""aurora-backup: the owner's data to another disk, encrypted (aurora/sys_backup.py). Run by its systemd timer
(AURORA_BACKUP_TIME), or by hand:

    python sys/core/script/svc_backup.py init                   # once: the key and its recovery code
    python sys/core/script/svc_backup.py code                   # the recovery code again, from the key file
    python sys/core/script/svc_backup.py run                    # one backup now (what the timer runs)
    python sys/core/script/svc_backup.py failed                 # the unit could not start: tell the owner (OnFailure)
    python sys/core/script/svc_backup.py list                   # the snapshots kept
    python sys/core/script/svc_backup.py verify [--full]        # decrypt and check a sample (or every blob)
    python sys/core/script/svc_backup.py restore --to DIR [--snapshot S] [--only sys/vault] [--parts config,memory] [--code]
    python sys/core/script/svc_backup.py layer --from <backup>/local-layer [--code]   # an installation's own layer,
                                                                # checked against its HMAC, then copied (C846)

--code asks for the recovery code (never typed on the command line: every local account reads the arguments of a
running process, and the shell keeps them in its history — C593). From a script: pipe it on the standard input.

The result goes to the API's activity feed: the owner is notified of a failure (and of a success if he asks).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx  # noqa: E402

from aurora import sys_backup, sys_backup_parts, sys_config, sys_log  # noqa: E402


def tell(cfg, event: str, payload: dict) -> None:
    """The API's activity feed (toast, push): a backup that fails must never go unnoticed."""
    try:
        httpx.post(f"http://{cfg['AURORA_API_HOST']}:{cfg['AURORA_API_PORT']}/v1/aurora/activity",
                   headers={"Authorization": f"Bearer {cfg['AURORA_API_KEY']}"},
                   json={"source": "backup", "event": event, "payload": payload}, timeout=15)
    except httpx.HTTPError:
        pass                                           # the log has it; the health shows the age of the last backup


ASK = "\0ask"                                           # --code given alone: the value is asked, never an argument


def asked_code(ap, given: str) -> str:
    """The recovery code from the terminal, not echoed, or one line of the standard input (a script). A code typed
    after --code is refused (C593): it was already in the process list and in the shell's history."""
    if given != ASK:
        ap.error("--code takes no value: the recovery code is asked (or read from the standard input), never typed "
                 "on the command line, where every local account can read it")
    if sys.stdin.isatty():
        import getpass
        return getpass.getpass("Backup recovery code: ").strip()
    return sys.stdin.readline().strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("action", choices=["init", "code", "run", "list", "verify", "restore", "failed", "layer"])
    ap.add_argument("--from", dest="src", type=Path, help="layer: the backup's local-layer folder")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--to", type=Path)
    ap.add_argument("--snapshot", default="latest")
    ap.add_argument("--only", default="", help="restore only paths starting with this (e.g. sys/vault)")
    ap.add_argument("--parts", default="", help="restore only these parts: config,memory,vault,files,plugins,history")
    ap.add_argument("--user", action="append", default=[], help="only this user's files (repeatable)")
    ap.add_argument("--code", nargs="?", const=ASK, default="",
                    help="ask for the recovery code, when the key file is lost (never given here: it is asked)")
    a = ap.parse_args()
    if a.code:
        a.code = asked_code(ap, a.code)
    cfg = sys_config.get()
    log = sys_log.get_logger("backup")
    try:
        if a.action == "init":
            code = sys_backup.init_key(cfg, a.code)
            print("Backup key made:", sys_backup.key_path(cfg))
            print("\nRECOVERY CODE — write it down outside this computer (password manager, paper).")
            print("Without it, if this disk is lost, no backup can be read:\n")
            print("   ", code, "\n")
            return 0
        if a.action == "code":                           # the same code as at init: write it down if it was lost
            print(sys_backup.recovery_code(sys_backup.load_key(cfg)))
            return 0
        if a.action == "run":
            out = sys_backup.run(cfg)
            tell(cfg, "backup.done", {"text": f"{out['files']} file, {out['bytes'] / 1e9:.1f} GB "
                                      f"({out['bytes_written'] / 1e9:.2f} GB nuovi) in {out['seconds']:.0f} s", **out})
            print(json.dumps(out))
            return 0
        if a.action == "failed":
            why = sys_backup.unit_failure() or "il servizio di backup non è riuscito"
            log.error("backup unit failed: %s", why)
            sys_backup.record_failure(cfg, why, keep_newer=True)   # the code's own reason, if it wrote one, stays
            tell(cfg, "backup.failed", {"text": why})
            return 0
        if a.action == "list":
            st = sys_backup.status(cfg)
            print(json.dumps(st, indent=1))
            return 0
        if a.action == "verify":
            n = sys_backup.verify(cfg, sample=None if a.full else 20)
            print(f"ok: {n} blobs decrypted and checked")
            return 0
        if a.action == "layer":                          # C846: checked with the backup's key before anything is copied
            if not a.src:
                ap.error("layer needs --from <backup>/local-layer")
            from aurora import sys_backup_layer
            enc, _ = sys_backup._subkeys(sys_backup.key_from_code(a.code) if a.code else sys_backup.load_key(cfg))
            n = sys_backup_layer.install(a.src, enc, cfg.root / "sys" / "core" / "aurora" / "local")
            print(f"ok: {n} files of the layer checked and copied into sys/core/aurora/local")
            return 0
        if a.action == "restore":
            if not a.to:
                ap.error("restore needs --to DIR (an empty folder)")
            print(json.dumps(sys_backup.restore(cfg, a.to, a.snapshot, a.only, a.code, sys_backup_parts.chosen(a.parts) if a.parts else (),
                                                   tuple(a.user))))
            return 0
    except sys_backup.BackupError as e:
        log.error("backup %s failed: %s", a.action, e)
        if a.action == "run":
            sys_backup.record_failure(cfg, str(e))
            tell(cfg, "backup.failed", {"text": str(e)[:180]})
        print(f"ERROR: {e}", file=sys.stderr)
        return 1
    except Exception as e:                             # an unexpected failure is told too, then raised
        log.exception("backup %s failed", a.action)
        if a.action == "run":
            sys_backup.record_failure(cfg, f"{type(e).__name__}: {e}")
            tell(cfg, "backup.failed", {"text": f"{type(e).__name__}: {str(e)[:150]}"})
        raise
    return 2


if __name__ == "__main__":
    sys.exit(main())
