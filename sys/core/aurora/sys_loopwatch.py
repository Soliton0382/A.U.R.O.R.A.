# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The API's event loop and thread pool, watched from a thread of their own (C990, C993).

Twice the API stopped answering for minutes (the health route timed out, connections queued on its port) and nothing
in the log said why: no stack was taken while it hung. Every EVERY_S this thread asks the loop for one turn and,
through it, the AnyIO pool's state (the pool runs every sync route, the health route included). When the turn comes
later than LATE_S, or the pool is full with requests waiting, api.log gets one line with what every thread of the API
was doing at that moment (api.routines.threads_photo), and one more when the loop is back. A full pool is said at most
once a minute.

Measured before it existed (M460): a single C call holding the GIL — re.sub of the cloud mask over a page of 875,000
characters — stops the loop and every thread together; such a stop now leaves the stacks of the moment it ends.
"""
from __future__ import annotations

import asyncio
import threading
import time

EVERY_S, LATE_S, POOL_REPEAT_S = 2.0, 5.0, 60.0


async def _pool() -> tuple[int, int, int]:
    """(borrowed, total, waiting) of the AnyIO pool the sync routes run in."""
    from anyio.to_thread import current_default_thread_limiter
    lim = current_default_thread_limiter()
    return int(lim.borrowed_tokens), int(lim.total_tokens), int(lim.statistics().tasks_waiting)


def once(loop: asyncio.AbstractEventLoop, late: float = LATE_S) -> dict:
    """One look: {"lag": seconds until the loop ran our turn (None: not within `late`), "pool": (borrowed, total,
    waiting) or None}. Never raises: a watch, not a part of the API."""
    t0 = time.monotonic()
    fut = asyncio.run_coroutine_threadsafe(_pool(), loop)
    try:
        pool = fut.result(timeout=late)
        return {"lag": time.monotonic() - t0, "pool": pool}
    except Exception:                                 # noqa: BLE001 — late (TimeoutError) or the loop closing
        return {"lag": None, "pool": None, "future": fut, "t0": t0}


def watch(loop: asyncio.AbstractEventLoop, log, photo, stop: threading.Event | None = None, every: float = EVERY_S,
          late: float = LATE_S, pool_repeat: float = POOL_REPEAT_S) -> None:
    """Forever (until `stop`): the loop's turn and the pool, said in `log` when late or full; `photo()` the threads."""
    stop = stop or threading.Event()
    pool_said = 0.0
    while not stop.is_set():
        if loop.is_closed():
            return
        r = once(loop, late)
        if r["lag"] is None:
            log.warning("event loop late: no turn for %.0f s; the API's threads: %s", late, photo())
            try:
                r["future"].result()                  # until it comes back (never forever: the loop answers or closes)
            except Exception:                         # noqa: BLE001
                pass
            log.warning("event loop back after %.1f s", time.monotonic() - r["t0"])
        elif r["lag"] >= late:                        # the photo would come too late: the turn itself said
            log.warning("event loop late: its turn came after %.1f s", r["lag"])
        else:
            borrowed, total, waiting = r["pool"]
            if borrowed >= total and waiting and time.monotonic() - pool_said >= pool_repeat:
                pool_said = time.monotonic()
                log.warning("thread pool full: %d of %d busy, %d requests waiting (the health route among them); "
                            "the API's threads: %s", borrowed, total, waiting, photo())
        stop.wait(every)


def start(log, photo) -> threading.Thread:
    """From the API's startup (inside the running loop): the watch's thread, daemon."""
    loop = asyncio.get_running_loop()
    t = threading.Thread(target=watch, args=(loop, log, photo), name="watch-loop", daemon=True)
    t.start()
    return t
