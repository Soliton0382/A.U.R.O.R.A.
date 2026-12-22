# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""One agent acts on the desktop at a time (desk/acting_lock.py, adapted from third-party MIT code)."""
import pytest

from desk import acting_lock as L


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(L.Path, "home", classmethod(lambda cls: tmp_path))
    return tmp_path


def test_a_second_agent_is_refused_while_the_first_acts(home):
    with L.acting():
        assert L.lock_path().is_file() and str(L.lock_path()).startswith(str(home))
        with pytest.raises(L.AgentActing):
            with L.acting():
                pass


def test_the_lock_is_free_again_after_the_block(home):
    with L.acting():
        pass
    with L.acting():
        pass


def test_a_lock_that_cannot_be_created_refuses_to_act(home):
    (home / ".local").write_text("not a folder")
    with pytest.raises(L.LockUnavailable):
        with L.acting():
            pass
