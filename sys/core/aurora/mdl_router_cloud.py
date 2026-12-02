# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The cloud's calls counted (now and the last minutes), a cloud model with the local one behind it (Fallback), and
what went to the cloud in the last days (stats) — moved out of mdl_router.py: the module size rule."""
from __future__ import annotations

import json
import threading
import time
from collections import deque

from . import sys_config, sys_log


# ☁️ the cloud calls of this process, live (the top bar: owner, 2026-10-13 «manca qualcosa che indica le connessioni
# verso il cloud così si capisce quando il sistema sta comunicando»): calls under way, and the last minute's calls with
# the characters sent and received — what leaves is already masked
_CLOUD = {"active": 0, "recent": deque(maxlen=2000)}


_CLOUD_LOCK = threading.Lock()


class _cloud_call:
    def __init__(self, provider: str, sent: int):
        self.provider, self.sent, self.got = provider, sent, 0

    def __enter__(self):
        with _CLOUD_LOCK:
            _CLOUD["active"] += 1
        return self

    def __exit__(self, *exc):
        with _CLOUD_LOCK:
            _CLOUD["active"] -= 1
            _CLOUD["recent"].append((time.time(), self.provider, self.sent, self.got))
        return False


def cloud_live(window: float = 60.0) -> dict:
    """{"active", "calls", "sent", "received", "providers"} of the last `window` seconds (characters, masked text)."""
    now = time.time()
    with _CLOUD_LOCK:
        last = [r for r in _CLOUD["recent"] if now - r[0] <= window]
        active = _CLOUD["active"]
    return {"active": active, "calls": len(last), "sent": sum(r[2] for r in last), "received": sum(r[3] for r in last),
            "providers": sorted({r[1] for r in last})}


class Fallback:
    """A cloud model that falls back to the local one on any error (logged), so a step never dies."""

    def __init__(self, primary, local, role: str, cfg: sys_config.Config | None = None, provider: str = ""):
        self.primary, self.local, self.role, self.cfg, self.provider = primary, local, role, cfg, provider
        self.name, self.model = primary.name, getattr(primary, "model", "")
        self.context_tokens = getattr(primary, "context_tokens", 32_000)
        self.last_speed = None

    def _try(self, method: str, *a, **k):
        from . import mdl_budget
        if self.cfg is not None and mdl_budget.over(self.cfg, self.provider):    # today's ceiling: the local model
            return self._local(method, *a, **k)
        try:
            return getattr(self.primary, method)(*a, **k)
        except Exception as e:                           # noqa: BLE001 - a provider down must not stop Aurora
            sys_log.get_logger("llm_client").warning("%s on %s failed (%s): the local model does it", self.role,
                                                     self.name, str(e)[:200])
            sys_log.trace("llm_client", "cloud.fallback", {"role": self.role, "provider": self.name, "error": str(e)[:300]})
            return self._local(method, *a, **k)

    def _local(self, method: str, *a, **k):
        if method == "complete_turns" and self.cfg is not None and a:      # C331: fitted to the cloud's window
            from . import mdl_fit
            ctx = mdl_fit.window(self.cfg)
            messages, max_tokens = mdl_fit.fit(a[0], k.pop("max_tokens", a[1] if len(a) > 1 else 1500), ctx)
            # C385: a run that, even shortened, does not fit the local slot stops with a clear word, not a 400
            if not mdl_fit.fits(messages, max_tokens, ctx):
                raise mdl_fit.CloudOut("cloud esaurito: the run does not fit the local model's window")
            a = (messages, max_tokens) + tuple(a[2:])
            try:
                return self.local.complete_turns(*a, **k)
            except Exception as e:                       # noqa: BLE001 - only the context refusal is renamed
                if mdl_fit.context_error(e):
                    raise mdl_fit.CloudOut(f"cloud esaurito: the local model refused the run's size ({e})") from e
                raise
        return getattr(self.local, method)(*a, **k)

    def complete(self, *a, **k):
        return self._try("complete", *a, **k)

    def complete_turns(self, *a, **k):
        return self._try("complete_turns", *a, **k)

    def see(self, *a, **k):
        return self._try("see", *a, **k)

    def see_many(self, *a, **k):
        return self._try("see_many", *a, **k)

    def count_tokens(self, text: str) -> int:
        return self._try("count_tokens", text)

    def stream(self, *a, **k):
        """Each piece passed on as it comes (C344: the whole answer was gathered first, so the chat «streamed» it all
        at the end and nothing could be spoken while written). A failure before the first piece: the local model, as
        if nothing happened; after some: said, and the local model answers whole (what was shown cannot be taken back)."""
        from . import mdl_budget
        if self.cfg is not None and mdl_budget.over(self.cfg, self.provider):    # today's ceiling (the user's too)
            yield from self.local.stream(*a, **k)
            self.last_speed = getattr(self.local, "last_speed", None)
            return
        given = False
        try:
            for piece in self.primary.stream(*a, **k):
                given = given or bool(piece[1] if isinstance(piece, tuple) else piece)
                yield piece
            self.last_speed = getattr(self.primary, "last_speed", None)
            return
        except Exception as e:                           # noqa: BLE001
            sys_log.get_logger("llm_client").warning("%s stream on %s failed (%s): local", self.role, self.name, str(e)[:200])
            sys_log.trace("llm_client", "cloud.fallback", {"role": self.role, "provider": self.name, "error": str(e)[:300],
                                                         "midway": given})
        if given:
            from . import txt_lang
            user = a[1] if len(a) > 1 else k.get("user", "")
            yield "answer", ("\n\n⚠️ Il modello cloud si è interrotto: ti rispondo da capo con quello locale.\n\n"
                             if txt_lang.detect(str(user)) == "it" else
                             "\n\n⚠️ The cloud model stopped: the local one answers from the start.\n\n")
        yield from self.local.stream(*a, **k)
        self.last_speed = getattr(self.local, "last_speed", None)


def stats(cfg: sys_config.Config | None = None, days: float = 7) -> dict:
    """Cloud calls, tokens, cost, masked items, pictures sent, fallbacks and SSCC compression of the last `days`,
    read from the trace files (written by the code at every call: measured, not estimated)."""
    import datetime as dt
    import gzip
    from collections import Counter, defaultdict
    cfg = cfg or sys_config.get()
    since = (dt.datetime.now().astimezone() - dt.timedelta(days=days)).isoformat()
    tdir = cfg.path("AURORA_LOG_DIR") / "trace"
    calls: dict = defaultdict(lambda: {"calls": 0, "in": 0, "out": 0, "cached": 0, "cost_usd": 0.0, "seconds": 0.0})
    masked, by_role, images, fallbacks = Counter(), Counter(), 0, Counter()
    sscc = {"calls": 0, "chars_in": 0, "chars_out": 0}
    for f in sorted(tdir.glob("llm_client*")) + sorted(tdir.glob("api*")):
        opener = gzip.open if f.suffix == ".gz" else open
        try:
            with opener(f, "rt", errors="replace") as h:
                for line in h:
                    if '"cloud.' not in line or line[8:40] < since[:32]:
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e["ts"] < since:
                        continue
                    p, ev = sys_log.opened(cfg, e).get("payload") or {}, e.get("event")   # sealed since C572
                    if ev == "cloud.call":
                        u = p.get("usage") or {}
                        c = calls[f"{p.get('provider')} · {p.get('model')}"]
                        c["calls"] += 1
                        c["in"] += int(u.get("input_tokens") or u.get("prompt_tokens") or 0)
                        c["out"] += int(u.get("output_tokens") or u.get("completion_tokens") or 0)
                        c["cached"] += int(u.get("cache_read_input_tokens") or 0)
                        c["cost_usd"] += float(p.get("cost_usd") or 0)
                        c["seconds"] += float(p.get("seconds") or 0)
                    elif ev == "cloud.mask":
                        masked.update(p.get("masked") if isinstance(p.get("masked"), dict) else {})
                        by_role[p.get("role", "?")] += 1
                        images += int(p.get("images") or 0)
                    elif ev == "cloud.fallback":
                        fallbacks[p.get("role", "?")] += 1
                    elif ev == "cloud.compress":
                        sscc["calls"] += 1
                        sscc["chars_in"] += int(p.get("chars_in") or 0)
                        sscc["chars_out"] += int(p.get("chars_out") or 0)
        except OSError:
            continue
    sscc["saved_pct"] = round(100 * (1 - sscc["chars_out"] / sscc["chars_in"]), 1) if sscc["chars_in"] else None
    ref = None
    try:                                                  # the measured reference (M41, at the current 60%)
        bench = cfg.path("AURORA_STATUS_DIR") / "bench"
        f = bench / "sscc_long_60.json" if (bench / "sscc_long_60.json").exists() else bench / "sscc_long.json"
        b = json.loads(f.read_text())
        ref = {"tokens_full": b["tokens"][0], "tokens_sscc": b["tokens"][1], "score": b.get("mean"), "file": f.name}
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return {"days": days, "calls": {k: {**v, "cost_usd": round(v["cost_usd"], 4), "seconds": round(v["seconds"], 1)}
                                    for k, v in calls.items()},
            "masked": dict(masked), "masked_calls_by_role": dict(by_role), "pictures_sent": images,
            "fallbacks": dict(fallbacks), "sscc": sscc, "sscc_reference": ref}
