# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C897 (N176 L3): the tunnel's installer (run as root) takes the state folder from root's own copy of the code with the
system's Python (-I), holds it to a plain path inside Aurora's folder with no link on the way, makes the token's
folder as the account and never chowns a place the account named; the token's path is one argument in the unit.
The path check runs in bash on temporary folders; the rest is read from the script."""
import re
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[3] / "sys" / "deploy" / "cloudflared" / "install.sh"


def test_root_never_chowns_what_the_account_names():
    text = SCRIPT.read_text()
    code = "\n".join(re.sub(r"\s+#\s.*$", "", l) for l in text.splitlines() if not l.lstrip().startswith("#"))
    assert "chown" not in code and "install -d -m 0700 -o" not in code


def test_the_state_folder_comes_from_root_s_copy():
    text = SCRIPT.read_text()
    assert "/usr/bin/python3 -I" in text and "$LIB/sys/core" in text and ".venv/bin/python" not in text


def test_the_token_is_one_argument():
    assert 'SOURCE_ARGS="--token-file \\"$TOKEN\\""' in SCRIPT.read_text()


def test_the_path_check(tmp_path):
    text = SCRIPT.read_text()
    fn = re.search(r"^plain_under_root\(\) \{.*?^\}", text, re.S | re.M).group(0)
    root = tmp_path / "aurora"
    (root / "sys" / "status").mkdir(parents=True)
    (root / "odd name").mkdir()
    (tmp_path / "outside").mkdir()
    (root / "link").symlink_to(tmp_path / "outside")

    def ok(p) -> bool:
        return subprocess.run(["bash", "-c", f'ROOT="$1"; {fn}\nplain_under_root "$2"', "_", str(root), str(p)],
                              timeout=10).returncode == 0
    assert ok(root / "sys" / "status")
    for bad in (tmp_path / "outside", root / "link", root / "odd name", f"{root}/sys/../sys/status", root / "missing"):
        assert not ok(bad), bad
