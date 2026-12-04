# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C965: a self-repair sandbox must hold every folder of sys/ the test suite reads, or the suite is red before any fix
and no repair can ever be proposed (53 tests failed in every sandbox since Evidentia came inside Aurora, 27 Nov)."""
import re
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]
ROOT = CORE.parents[1]
# folders the tests may not need inside a sandbox: data and state, never copied there
NOT_COPIED = {"vault", "models", "status", "logs", "tmp", "sandbox", "runtime", "https", "core"}


def _read_by_tests() -> set[str]:
    found = set()
    for f in (CORE / "tests").glob("*.py"):
        text = f.read_text(encoding="utf-8", errors="replace")
        found |= set(re.findall(r'sys/([a-z_]+)/', text))
        found |= set(re.findall(r'"sys"\s*/\s*"([a-z_]+)"', text))
    return {d for d in found if (ROOT / "sys" / d).is_dir()} - NOT_COPIED


def test_the_self_plugin_copies_every_folder_the_tests_read():
    src = (ROOT / "sys" / "plugins" / "self" / "server.py").read_text(encoding="utf-8")
    missing = [d for d in sorted(_read_by_tests()) if f'"{d}"' not in src]
    assert not missing, f"sandbox_create does not copy sys/{missing}"


def test_the_repair_bench_copies_the_same():
    src = (CORE / "script" / "bench_repair.py").read_text(encoding="utf-8")
    missing = [d for d in sorted(_read_by_tests()) if f'"{d}"' not in src]
    assert not missing, f"bench_repair does not copy sys/{missing}"
