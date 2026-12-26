# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1116 (owner, 27 Dec): the code about to be published is the code the owner signed, byte for byte.

dev_publish.sh runs this on the mirror right after the copy, before anything there runs (tests, checks, ports):
every file of the mirror that the signature covers (sys_ethics.code_files: the plugins Aurora forged and .gitignore
too, C1145) must be in the signed code list with the same hash. The list is the manifest `aurora-root verify --export`
wrote beside the copy, its signature checked here against the owner's key. A file changed after the check, one never
signed, or a forged plugin nobody signed stops the publication.

    python dev_publish_signed.py MIRROR [MANIFEST]      # exit 0: every published code file as signed
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from aurora import sys_ethics  # noqa: E402


def problems(mirror: Path, manifest: Path, public_hex: str) -> list[str]:
    """What stops the publication: [] when every code file of the mirror is in the signed list, as signed."""
    if not public_hex:
        return ["no owner key: nothing to check the code against"]
    try:
        m = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [f"{manifest}: missing or unreadable"]
    code = m.get("code") or {}
    if not code or not sys_ethics._verify(sys_ethics._canonical(code), m.get("code_signature", ""), public_hex):
        return [f"{manifest}: the code list is not signed by the owner"]
    out = []
    for rel in sys_ethics.code_files(mirror):
        if rel not in code:
            out.append(f"not signed: {rel}")
        elif sys_ethics._sha(mirror / rel) != code[rel]:
            out.append(f"changed after the signature: {rel}")
    return out


def main(argv: list[str]) -> int:
    if not argv or len(argv) > 2:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    mirror = Path(argv[0]).resolve()
    manifest = Path(argv[1]) if len(argv) > 1 else HERE.parents[1] / sys_ethics.MANIFEST
    public_hex, problem = sys_ethics.owner_public_key()
    found = problems(mirror, manifest, public_hex) if public_hex else [problem or "no owner key"]
    for line in found:
        print(f"  ✗ {line}")
    if not found:
        print(f"  every published code file as signed ({len(sys_ethics.code_files(mirror))})")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
