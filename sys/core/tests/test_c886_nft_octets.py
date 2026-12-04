# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C886 (N176 L4): aurora-nft refuses an octet with a leading zero — «0177.0.0.1» passed the regex and the 127.*
case, and is 127.0.0.1 once read as octal (loopback dropped). A fake «nft» first in PATH: the machine's is never run."""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "nft" / "aurora-nft"


@pytest.fixture
def run(tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "nft").write_text("#!/bin/sh\necho FAKE-NFT \"$@\"\n")
    (fake / "nft").chmod(0o755)
    env = {**os.environ, "PATH": f"{fake}:/usr/bin:/bin"}
    return lambda *a: subprocess.run(["bash", str(SCRIPT), *a], capture_output=True, text=True, env=env, timeout=30)


@pytest.mark.parametrize("ip", ["0177.0.0.1", "010.0.0.1", "8.8.8.08", "08.8.8.8", "8.8.00.8", "1.2.3.0255"])
def test_a_leading_zero_is_refused(run, ip):
    r = run("block", ip, "600")
    assert r.returncode == 2 and "FAKE-NFT" not in r.stdout and "not a blockable IPv4" in r.stderr, (r.stdout, r.stderr)
    assert run("unblock", ip).returncode == 2


@pytest.mark.parametrize("ip", ["203.0.113.200", "198.51.100.7", "192.0.2.9", "203.0.113.0"])
def test_a_plain_address_still_goes_to_nft(run, ip):
    r = run("block", ip, "600")
    assert r.returncode == 0 and f"FAKE-NFT add element inet aurora blocklist {{ {ip} timeout 600s }}" in r.stdout
