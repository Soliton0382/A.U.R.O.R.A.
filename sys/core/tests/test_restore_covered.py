# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C804 (audit 1 Dec): a snapshot forged with the backup's key never has root write outside what the backup takes."""
import importlib.util
from pathlib import Path


def _restore():
    spec = importlib.util.spec_from_file_location("sys_restore", Path(__file__).resolve().parents[1] / "script" / "sys_restore.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_c804_only_the_backup_s_own_paths_go_back(cfg):
    R = _restore()
    root = cfg.root.resolve()
    status = str(cfg.path("AURORA_STATUS_DIR").resolve().relative_to(root))
    for bad in (".venv/lib/python3.14/site-packages/x.pth", "install.sh", "uninstall.sh", "sys/core/script/publish.sh",
                "sys/core/aurora/sys_config.py", "sys/deploy/systemd/aurora-api.service", "x.py", "../etc/passwd",
                "/etc/passwd", "usr/../.venv/x", "", "sys/https/certx/a"):
        assert not R.covered(cfg, root, bad), bad
    for good in (".env", "sys/core/ethics/MANIFEST.json", f"{status}/users.db", "usr/someone/notes/a.md",
                 "sys/https/cert/fullchain.pem", "sys/app/keys/k"):
        assert R.covered(cfg, root, good), good
    src = (Path(__file__).resolve().parents[1] / "script" / "sys_restore.py").read_text()
    place = src[src.index("5/6 the restored parts in place"):]
    assert place.index("covered(cfg, root, rel)") < place.index("move(src, root / rel)")
