# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1085 (audit 26 Dec): the plugins' cage bound / read only and left /mnt, /media and /srv in it — every plugin read
the NAS shares (the backup's copies, the astro frames) and other disks. Hidden now, as in the projects' cage."""
from pathlib import Path

from aurora import plg_sandbox


def test_c1085_the_shares_are_hidden_from_a_plugin(cfg, tmp_path):
    env = tmp_path / "filtered.env"
    env.write_text("X=1\n")
    folder = tmp_path / "plug"
    folder.mkdir()
    man = {"name": "demo", "version": "1", "kind": "mcp", "command": ["x"], "requires": [], "sandbox": {"network": False}}
    args = plg_sandbox.wrap(["/usr/bin/true"], folder, man, env, cfg)
    pairs = {(a, b) for a, b in zip(args, args[1:])}
    for share in ("/mnt", "/media", "/srv"):
        if Path(share).is_dir():
            assert ("--tmpfs", share) in pairs, share
