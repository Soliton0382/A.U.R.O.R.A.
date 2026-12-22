# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1058: install.sh sealed the plugins' files with `sudo -u aurora` after the units' installer had sealed Aurora's
key for the services — no key in that process, «patent: not sealed — Aurora's key is sealed for her services», and
every plugin unsealed (the clean install on the test machine, 22 Dec). The seal now runs as a service, with the
credential named in the marker; anything else in the marker is never handed to systemd. The block is run as written,
sudo replaced by a stand-in that shows what it was asked."""
import subprocess
from pathlib import Path

INSTALL = Path(__file__).resolve().parents[3] / "install.sh"


def _seal_command(tmp_path: Path, marker: str | None) -> str:
    s = INSTALL.read_text(encoding="utf-8")
    a = s.index("CRED=$(sudo head -c 512 sys/status/keys/aurora.sealed")
    b = s.index('if "${SEAL[@]}"', a)
    keys = tmp_path / "sys/status/keys"
    keys.mkdir(parents=True)
    if marker is not None:
        (keys / "aurora.sealed").write_text(marker)
    stand_in = 'sudo() { if [ "$1" = head ]; then "$@"; else echo "$@"; fi; }\n'
    script = (f'set -euo pipefail\nROOT="{tmp_path}"\ncd "$ROOT"\n{stand_in}AS_SVC=(sudo -u aurora -g aurora)\n'
              f'{s[a:b]}\necho "${{SEAL[@]}}"\n')
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True, timeout=30).stdout.strip()


def test_the_seal_runs_as_a_service_holding_the_credential(tmp_path):
    out = _seal_command(tmp_path, "/etc/credstore.encrypted/aurora-key-7373237d28\nhost\n")
    assert out.startswith("sudo systemd-run --wait --pipe --quiet -p User=aurora -p Group=aurora")
    assert "LoadCredentialEncrypted=aurora-key:/etc/credstore.encrypted/aurora-key-7373237d28" in out


def test_no_sealed_key_the_account_as_before(tmp_path):
    assert _seal_command(tmp_path, None) == "sudo -u aurora -g aurora"


def test_a_marker_naming_anything_else_is_never_given_to_systemd(tmp_path):
    for bad in ("/etc/shadow\n", "/etc/credstore.encrypted/aurora-../../shadow\n", "/etc/credstore.encrypted/aurora-a b\n"):
        assert _seal_command(tmp_path / str(abs(hash(bad))), bad) == "sudo -u aurora -g aurora"
