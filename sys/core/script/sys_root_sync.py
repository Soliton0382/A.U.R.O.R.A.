# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""What root keeps for Aurora, refreshed by root only (the installer, the owner's signature): run with sudo.

1. Root's copy of the code (/usr/local/lib/aurora) is no longer made here: `sudo aurora-root sign` writes it from the
   bytes it checked against the signature (sys_root.sync_lib). C784: this file's old copy took only the .py files of
   sys/core/aurora and replaced the whole folder, so a signature run the old way dropped Evidentia and the compiled
   helpers that the root units run.
2. /etc/aurora/nft-never: the addresses the root firewall helper never blocks, whatever it is asked (the owner's
   protected addresses, the gateways, this machine's own) — the list was only in the service's Python (C420).

Usage: sudo .venv/bin/python sys/core/script/sys_root_sync.py [--check]
"""
from __future__ import annotations

import ipaddress
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LIB = Path("/usr/local/lib/aurora")
NEVER = Path("/etc/aurora/nft-never")
SCRIPTS = ("sys_nas_mount.py", "sys_backup_retime.py", "sys_cert_perms.py")


def _own(path: Path, mode: int) -> None:
    os.chown(path, 0, 0)
    os.chmod(path, mode)


def _out(cmd: list[str]) -> str | None:
    """A command's output, or None when the program is not on this system or fails (C973: no `ip` on a Mac)."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def own_addresses() -> set[str]:
    """This machine's IPv4 addresses: psutil (every system), else Linux's `ip`, else `ifconfig` (macOS, BSD)."""
    try:
        import psutil
        import socket
        return {a.address for addrs in psutil.net_if_addrs().values() for a in addrs if a.family == socket.AF_INET}
    except Exception:                                    # noqa: BLE001 — no psutil here: the system's own programs
        pass
    text = _out(["ip", "-4", "-o", "addr", "show"])
    if text is not None:
        return {line.split()[3].split("/")[0] for line in text.splitlines() if len(line.split()) > 3}
    text = _out(["ifconfig"])
    if text is not None:
        return {w[w.index("inet") + 1] for w in (line.split() for line in text.splitlines())
                if "inet" in w and w.index("inet") + 1 < len(w)}
    print("  (this machine's addresses not read: neither psutil, `ip` nor `ifconfig` answered)")
    return set()


def gateways() -> set[str]:
    """The default gateways: Linux's `ip route`, else `route -n get default` (macOS, BSD); none said aloud."""
    text = _out(["ip", "-4", "route", "show", "default"])
    if text is not None:
        return {w[w.index("via") + 1] for w in (line.split() for line in text.splitlines())
                if "via" in w and w.index("via") + 1 < len(w)}
    text = _out(["route", "-n", "get", "default"])
    if text is not None:
        return {line.split(":", 1)[1].strip() for line in text.splitlines() if line.strip().startswith("gateway:")}
    print("  (default gateway not read: neither `ip` nor `route` answered)")
    return set()


def never_list() -> list[str]:
    """The addresses never blocked: this machine's, the default gateways, the owner's protected ones and the firewall."""
    out: set[str] = own_addresses() | gateways()
    sys.path.insert(0, str(ROOT / "sys" / "core"))
    try:
        from aurora import sec_defence, sys_config
        cfg = sys_config.load()
        out |= {str(n) for n in sec_defence.protected(cfg)}
        from urllib.parse import urlparse
        host = urlparse(str(cfg["AURORA_FIREWALL_API_URL"] or "")).hostname
        if host:
            out.add(host)
    except Exception as e:                               # noqa: BLE001 — no .env yet: the machine's own and the gateways
        print(f"  (protected addresses not read: {type(e).__name__})")
    good = []
    for a in sorted(out):
        try:
            net = ipaddress.ip_network(a, strict=False)
        except ValueError:
            continue
        if net.version == 4 and not net.is_loopback:
            good.append(str(net))
    return good


def write_never(nets: list[str]) -> None:
    NEVER.parent.mkdir(parents=True, exist_ok=True)
    NEVER.write_text("# addresses the firewall helper never blocks (sys_root_sync.py)\n" + "\n".join(nets) + "\n")
    _own(NEVER, 0o644)


def main() -> int:
    if not hasattr(os, "geteuid"):         # C1045: Windows (after a signature there): no root, no firewall helper
        print("  nothing for root to keep on this system (the root firewall helper is Linux's)")
        return 0
    if os.geteuid() != 0:
        print("run with sudo")
        return 1
    if "--check" in sys.argv:
        print(f"{LIB}: {'present' if LIB.is_dir() else 'missing'}; {NEVER}: {'present' if NEVER.is_file() else 'missing'}")
        return 0
    nets = never_list()
    write_never(nets)
    print(f"  never blocked: {len(nets)} addresses in {NEVER}; root's copy of the code: sudo aurora-root sign")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
