# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Each streamed line of a plan runs once (aurora/agt_stream_guard.py, adapted from third-party MIT code)."""
from aurora.agt_stream_guard import Delta, StreamGuard


def test_a_repeated_chunk_is_dropped():
    g = StreamGuard()
    assert g.feed(Delta("click 1 2\n", 0)) == "click 1 2\n"
    assert g.feed(Delta("click 1 2\n", 0)) == ""
    assert g.repeats == 1


def test_a_chunk_ahead_of_a_gap_waits_for_it():
    g = StreamGuard()
    assert g.feed(Delta("type ciao\n", 10)) == ""
    assert g.feed(Delta("click 1 2\n", 0)) == "click 1 2\ntype ciao\n"
    assert g.reordered == 1


def test_a_new_attempt_passes_on_only_what_did_not_run():
    g = StreamGuard()
    g.feed(Delta("click 1 2\n", 0))
    assert g.feed(Delta("click 1 2\nscroll down\n", 0, attempt=1)) == "scroll down\n"
    assert g.restarts == 1


def test_an_attempt_that_disagrees_stops_the_turn():
    g = StreamGuard()
    g.feed(Delta("click 1 2\n", 0))
    assert g.feed(Delta("click 9 9\n", 0, attempt=1)) == ""
    assert g.diverged
    assert g.feed("anything") == ""


def test_plain_text_passes_through_even_when_repeated():
    g = StreamGuard()
    assert g.feed("scroll down\n") == "scroll down\n"
    assert g.feed("scroll down\n") == "scroll down\n"
