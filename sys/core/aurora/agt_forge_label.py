# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The label of a forged plugin's install approval, read from its manifest (C794)."""
from __future__ import annotations

from .sys_approvals import EFFECTS


def install_effect(m: dict) -> str:
    """C794: the approval's label from the plugin's manifest, its strongest tool effect (network: external;
    a writable folder: at least write_local); unknown or none: external. A label only: the owner decides either way."""
    vals = [v for v in (m.get("effects") or {}).values()]
    if not vals or any(v not in EFFECTS for v in vals):
        return "external"
    e = max(vals, key=EFFECTS.index)
    sb = m.get("sandbox") or {}
    if sb.get("network") is not False and EFFECTS.index(e) < EFFECTS.index("external"):
        e = "external"
    if sb.get("write") and e == "read":
        e = "write_local"
    return e
