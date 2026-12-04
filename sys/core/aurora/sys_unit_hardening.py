# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The services' units' confinement block (moved from sys_install_services: the size rule, its text unchanged) and,
C900 (N176 M1, the owner's default of 4 Dec): the homes hidden.

The units had ProtectHome=read-only: the services' account read every world-readable file of the people's homes —
the owner's downloads, documents, his desktop's and programs' settings (the audit counted 1308 in .config and
.local/share alone). Now ProtectHome=tmpfs: /home, /root and /run/user are empty for every service, and only these
come back, bound into the empty homes:
  - the installation's folder (BindPaths: written as before, ReadWritePaths unchanged), and the account's HOME when it
    lives outside it;
  - read-only, what the settings name inside a home (AURORA_CLAUDE_CODE_BIN, AURORA_ASTRO_DARKS_DIR… of the machine
    and of every user) and, for a link, the place it leads to; the places the users' projects link to in a home
    (a «dati» folder kept outside Aurora, a project's Python). Missing ones are skipped («-»).
The plugins' cages already had their own empty homes (C548).
"""
from __future__ import annotations

import os
from pathlib import Path

HOMES = (Path("/home"), Path("/root"), Path("/run/user"))
SKIP = {".git", "node_modules", "site-packages", ".lake", "__pycache__", "lib", "include", "share"}


def hardening(root: Path, user: str, bind_low_port: bool, hosts_plugins: bool = False, also: tuple = (),
              caps: str = "", binds: list | None = None) -> str:
    """systemd confinement: the system read-only, the home read-only but for what a service writes, no new
    privileges, no capabilities (Caddy keeps only the one to open ports below 1024), kernel and clock protected.
    Devices stay visible: the GPUs and the camera are devices. A "-" path may be missing.
    The unit that hosts the plugins (aurora-api) keeps /proc whole: ProtectKernelTunables/ProtectKernelLogs/
    ProtectHostname mount over parts of /proc, and the kernel then refuses the plugin cage (bubblewrap) its own /proc
    ("Can't mount proc ... Operation not permitted"): no plugin would start.
    binds (C900): the homes an empty tmpfs, the installation (and the account's HOME outside it) bound back, `binds`
    read-only; None keeps the block as it was before C900 (ProtectHome=read-only)."""
    import pwd
    home = Path(pwd.getpwnam(user).pw_dir)
    writable = [str(root), f"-{home}/.cache", f"-{home}/.local/share/caddy", f"-{home}/.config/caddy",
                f"-{home}/.claude", f"-{home}/.claude.json", f"-{home}/.ssh/known_hosts", *also]
    caps = caps or ("CAP_NET_BIND_SERVICE" if bind_low_port else "")
    # the owner's private SSH keys (an account key can write to every repository he has): no service needs them
    ssh = home / ".ssh"
    hidden = sorted(f"-{f}" for f in (ssh.iterdir() if ssh.is_dir() else []) if f.is_file()
                    and not f.name.endswith(".pub") and not f.name.startswith(("known_hosts", "config", "authorized_keys")))
    return ("# confinement (AURORA_SERVICE_HARDENING)\n"
            # U6: what the services create stays the group's (the owner is in it), nobody else's
            "UMask=0007\nNoNewPrivileges=yes\nProtectSystem=strict\n" + _homes_block(root, home, binds)
            + f"ReadWritePaths={' '.join(writable)}\nPrivateTmp=yes\n"
            + (f"InaccessiblePaths={' '.join(hidden)}\n" if hidden else "")
            + f"CapabilityBoundingSet={caps}\nRestrictSUIDSGID=yes\nLockPersonality=yes\nRestrictRealtime=yes\n"
            + ("" if hosts_plugins else "ProtectKernelTunables=yes\nProtectKernelLogs=yes\nProtectHostname=yes\n")
            # read-only vault connections are cached per thread: ~50 pooled threads x 37 shards x 3 files can pass
            # the default 1024 (C103)
            + ("LimitNOFILE=8192\n" if hosts_plugins else "")
            # C654: the API's delegated cgroup writable in a cgroup namespace of its own, the rest of the tree unseen
            + "ProtectKernelModules=yes\n"
            + f"ProtectControlGroups={'private' if hosts_plugins else 'yes'}\n"
            # the opened chats and keys never written to a swap file on the disk, which may be plain (C462)
            + "MemorySwapMax=0\n"
            "ProtectClock=yes\nSystemCallArchitectures=native\n"
            # one UMask only, 0007 above (U6): a second «0077» here won, and every log the services wrote was theirs
            # alone — the owner, in their group, could not read it, nor could the publish's privacy scan (C436)
            "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK\n")


def _homes_block(root: Path, home: Path, binds: list | None) -> str:
    if binds is None:
        return "ProtectHome=read-only\n"
    back = [str(p) for p in (root, home) if _in_home(p) and (p == root or not p.is_relative_to(root))]
    return ("ProtectHome=tmpfs\n" + (f"BindPaths={' '.join('-' + b if b != str(root) else b for b in back)}\n" if back else "")
            + (f"BindReadOnlyPaths={' '.join(binds)}\n" if binds else ""))


def _in_home(p: Path) -> bool:
    return any(p == h or p.is_relative_to(h) for h in HOMES)


def _with_targets(p: Path) -> list[Path]:
    """A path and, when it is a link, where it leads: a folder as it is; a file's folder (a program's versions come with
    it), or the whole installation of a program kept in a «bin» folder (a Python)."""
    out = [p]
    if p.is_symlink():
        t = Path(os.path.realpath(p))
        out.append(t if t.is_dir() else t.parent.parent if t.parent.name == "bin" else t.parent)
    return out


def _project_links(root: Path, depth: int = 3) -> list[Path]:
    """The links inside the users' projects (usr/*/projects/<p>/…, a few levels) that lead into a home."""
    out = []
    for projects in sorted((root / "usr").glob("*/projects")):
        stack = [(projects, 0)]
        while stack:
            d, n = stack.pop()
            try:
                entries = list(os.scandir(d))
            except OSError:
                continue
            for e in entries:
                if e.is_symlink():
                    t = Path(os.readlink(e.path))
                    if t.is_absolute() and _in_home(t) and not t.is_relative_to(root):
                        out.append(Path(e.path))
                elif e.is_dir(follow_symlinks=False) and n < depth and e.name not in SKIP:
                    stack.append((Path(e.path), n + 1))
    return out


def home_binds(cfg) -> list[str]:
    """«-path» for every place inside a home, outside the installation, that a service reads (read-only binds)."""
    import re
    root = cfg.root.resolve()
    values = [str(v) for v in cfg.values.values() if isinstance(v, (str, Path))]
    try:
        from aurora import sys_user_config as U
        for d in sorted((root / "usr").iterdir()) if (root / "usr").is_dir() else []:
            try:
                values += [str(v) for v in dict(U._own(cfg, d.name)).values() if isinstance(v, str)]
            except (OSError, ValueError):
                continue
    except ImportError:
        pass
    found: set[Path] = set()
    for v in values:
        v = v.strip()
        if not v.startswith("/") or "\n" in v or not re.fullmatch(r"[^\x00-\x1f\x7f$`\"'\\;&|<>]+", v):
            continue
        p = Path(v)
        if _in_home(p) and not p.is_relative_to(root) and p.exists():
            found.update(_with_targets(p))
    for link in _project_links(root):
        found.update(Path(os.path.realpath(x)) for x in _with_targets(link)[1:])
    keep = sorted(p for p in found if _in_home(p) and not p.is_relative_to(root))
    return [f'"-{p}"' if " " in str(p) else f"-{p}" for p in keep]      # systemd unquotes a path with a space
