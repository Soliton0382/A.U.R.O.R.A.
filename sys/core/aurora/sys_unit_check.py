# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🛡️ What root checks in a unit before installing it, beyond sys_root.unit_problems (C1114, audit 26 Dec):

- `User=` is the services' account itself: the account that owns the installation's state folder (the services make
  it; they cannot give a folder to another account), never root, never the installation's owner (a sudoer) and never a
  member of a group that is root by another name (sudo, adm, docker, disk, lxd, libvirt, wheel);
- a unit pulls in, or starts on failure, only Aurora's own units and a few of the system's targets — `Wants=`/
  `Requires=`/`OnFailure=`… naming emergency.target or another service started it as root's choice.
"""
from __future__ import annotations

import grp
import os
import pwd
from pathlib import Path

POWERFUL = ("sudo", "adm", "docker", "disk", "lxd", "libvirt", "wheel", "root", "shadow")
PULLS = ("Wants", "Requires", "Requisite", "BindsTo", "PartOf", "Upholds", "OnFailure", "OnSuccess",
         "PropagatesReloadTo", "ReloadPropagatedFrom", "WantedBy", "RequiredBy", "UpheldBy")
SYSTEM_TARGETS = ("network-online.target", "network.target", "multi-user.target", "timers.target", "default.target",
                  "sockets.target", "paths.target")


def account_problem(user: str, state: Path, repo: Path) -> str:
    """Why `user` may not run a unit of Aurora's ('' when it may)."""
    try:
        pw = pwd.getpwnam(user)
        st = os.lstat(state)
        owner = os.lstat(repo).st_uid
    except (KeyError, OSError) as e:
        return f"User={user}: cannot be checked ({e})"
    if pw.pw_uid == 0 or pw.pw_uid == owner:
        return f"User={user}: root or the installation's owner"
    if pw.pw_uid != st.st_uid:
        return f"User={user}: not the services' account (the owner of {state})"
    groups = {g.gr_name for g in grp.getgrall() if user in g.gr_mem}
    try:
        groups.add(grp.getgrgid(pw.pw_gid).gr_name)
    except KeyError:
        pass
    if groups & set(POWERFUL):
        return f"User={user}: in a group that is root by another name ({', '.join(sorted(groups & set(POWERFUL)))})"
    return ""


def pull_problems(name: str, pairs: list[tuple[str, str]]) -> list[str]:
    """The units this one pulls in or starts that are not Aurora's own nor a plain system target."""
    bad = []
    for k, v in pairs:
        if k not in PULLS:
            continue
        for u in v.split():
            if not (u.startswith(("aurora", "evidentia")) or u in SYSTEM_TARGETS):
                bad.append(f"{name}: {k}={u} is not one of Aurora's units")
    return bad
