# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C990/C993: the cloud mask's learnt values as a prefix tree (same matches, no long GIL hold) and the loop's watch."""
from __future__ import annotations

import asyncio
import random
import re
import string
import threading
import time


def _flat(words):
    return re.compile(r"(?<![\w\[])(?:" + "|".join(map(re.escape, words)) + r")(?![\w\]])")


def test_trie_matches_the_flat_alternation():
    """Prefixes of one another, spaces, dots, brackets, accents, values past TRIE_MAX: the same text out."""
    from aurora import sec_mask
    rnd = random.Random(11)
    alphabet = string.ascii_letters + " .'-àèé[]()+*?"
    words = {"".join(rnd.choices(alphabet, k=rnd.randint(3, 10))).strip() for _ in range(3000)}
    words |= {"Mario", "Mario Rossi", "Mar", "Rossi", "a.b", "a.bc", "x" * (sec_mask.TRIE_MAX + 5), "C++", "(x)"}
    words = sorted({w for w in words if len(w) >= 3}, key=len, reverse=True)
    pieces = list(words[:400]) + ["the", "Mario Rossiano", "[PRIVATE_1]", "xMarioy", "x" * (sec_mask.TRIE_MAX + 5)]
    text = " ".join(rnd.choice(pieces) if rnd.random() < .5 else "".join(rnd.choices(alphabet, k=6))
                    for _ in range(4000))
    sec_mask._words_rx.cache_clear()
    assert sec_mask._words_rx(tuple(words)).sub("§", text) == _flat(words).sub("§", text)
    assert sec_mask._words_rx(()).sub("§", "nothing to mask") == "nothing to mask"


def test_a_big_page_is_masked_in_one_short_call():
    """C993 (M460): 106,000 values over 875,000 characters took 12.7 s in one C call; the tree, well under a second."""
    from aurora import sec_mask
    rnd = random.Random(3)
    word = lambda: "".join(rnd.choices(string.ascii_lowercase, k=rnd.randint(4, 12)))   # noqa: E731
    words = sorted({word() for _ in range(50000)}, key=len, reverse=True)
    text = " ".join(word() if rnd.random() < .9 else rnd.choice(words) for _ in range(40000))   # ~300,000 characters
    rx = sec_mask._words_rx(tuple(words))
    t = time.perf_counter()
    rx.sub("§", text)
    assert time.perf_counter() - t < 1.0


class _Log:
    def __init__(self):
        self.lines = []

    def warning(self, msg, *a):
        self.lines.append(msg % a)


def _loop_in_thread():
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    return loop


def test_the_watch_says_a_late_loop_with_the_threads():
    from aurora import sys_loopwatch
    loop, log, stop = _loop_in_thread(), _Log(), threading.Event()
    t = threading.Thread(target=sys_loopwatch.watch, args=(loop, log, lambda: "PHOTO", stop),
                         kwargs={"every": 0.05, "late": 0.2}, daemon=True)
    t.start()
    time.sleep(0.2)
    loop.call_soon_threadsafe(time.sleep, 0.6)       # a blocking call inside the loop
    time.sleep(1.0)
    stop.set()
    t.join(2)
    loop.call_soon_threadsafe(loop.stop)
    assert any(line.startswith("event loop late") and "PHOTO" in line for line in log.lines), log.lines
    assert any(line.startswith("event loop back after") for line in log.lines), log.lines


def test_the_watch_is_quiet_on_a_free_loop_and_reads_the_pool():
    from aurora import sys_loopwatch
    loop, log, stop = _loop_in_thread(), _Log(), threading.Event()
    r = sys_loopwatch.once(loop, late=2.0)
    assert r["lag"] is not None and r["lag"] < 2.0
    borrowed, total, waiting = r["pool"]
    assert total == 40 and borrowed == 0 and waiting == 0            # AnyIO's default: 40 threads
    t = threading.Thread(target=sys_loopwatch.watch, args=(loop, log, lambda: "PHOTO", stop),
                         kwargs={"every": 0.05, "late": 0.5}, daemon=True)
    t.start()
    time.sleep(0.4)
    stop.set()
    t.join(2)
    loop.call_soon_threadsafe(loop.stop)
    assert log.lines == []
