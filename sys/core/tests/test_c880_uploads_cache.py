# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C880 (N176 M6): the decrypted uploads' cache was one module-level dict cleared, filled and read back by every request:
two people fetching sealed files at once could get each other's plaintext. Now keyed by person, file and time, under a
lock, and each request returns its own bytes."""
import importlib
import sys
import threading
import time

import pytest

from aurora import sys_context


@pytest.fixture
def U(cfg, monkeypatch):
    """The API's uploads module on the test's own installation (as test_c818_call_ws does)."""
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "_cached", cfg)
    for m in [m for m in sys.modules if m.startswith("aurora.api")]:
        monkeypatch.delitem(sys.modules, m)
    return importlib.import_module("aurora.api.uploads")


class FakeSealed:
    """A sealed file as the route sees it: its time, and its plaintext after a decrypt that takes a moment."""

    def __init__(self, data: bytes, mtime: int = 1, delay: float = 0.0):
        self.data, self.mtime, self.delay = data, mtime, delay

    def stat(self):
        return type("S", (), {"st_mtime_ns": self.mtime})()

    def read_bytes(self):
        time.sleep(self.delay)
        return self.data

    def __str__(self):
        return "/same/name"                         # the same path text for both: only the person tells them apart


def test_two_people_with_the_same_file_id_and_time_get_their_own_bytes(U):
    U._opened.clear()
    with sys_context.acting_as("anna"):
        assert U._plain(FakeSealed(b"ANNA"), "0123456789abcdef") == b"ANNA"
    with sys_context.acting_as("bruno"):
        assert U._plain(FakeSealed(b"BRUNO"), "0123456789abcdef") == b"BRUNO"


def test_concurrent_requests_of_two_people_never_cross(U):
    U._opened.clear()
    wrong, errors = [], []
    barrier = threading.Barrier(2)

    def fetch(name: str, n: int):
        try:
            with sys_context.acting_as(name):
                barrier.wait()
                for i in range(n):
                    want = f"{name}-{i % 3}".encode()
                    got = U._plain(FakeSealed(want, mtime=i % 3, delay=0.0005 * (i % 2)), f"{i % 3:016x}")
                    if got != want:
                        wrong.append((name, want, got))
        except Exception as e:                      # noqa: BLE001
            errors.append(repr(e))
    threads = [threading.Thread(target=fetch, args=(n, 300)) for n in ("anna", "bruno")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not errors and not wrong, (errors[:3], wrong[:3])
    assert len(U._opened) <= U.KEEP_OPENED


def test_the_cache_is_bounded_and_a_changed_file_is_opened_again(U):
    U._opened.clear()
    f = FakeSealed(b"v1", mtime=1)
    assert U._plain(f, "a" * 16, user="anna") == b"v1"
    f.data, f.mtime = b"v2", 2
    assert U._plain(f, "a" * 16, user="anna") == b"v2"
    for i in range(10):
        U._plain(FakeSealed(b"x"), f"{i:016x}", user="anna")
    assert len(U._opened) <= U.KEEP_OPENED
