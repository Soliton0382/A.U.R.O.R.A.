# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The one call an agent owes at the end (C768, 28 Nov): Evidentia's lead agents spent their 40 calls reading, twice,
told by a countdown how many were left, and never sent report_lead; at the cap the loop asks for a report without
tools, so the lead's report could not come any more. An agent given `last_call` (a tool's name) gets, when it ends
without having made that call, up to two turns in which only that tool runs: its result told back, a refusal (a quote
its page does not hold) answered once more. Off for every other agent (`last_call` empty)."""
from __future__ import annotations

import json

from . import agt_tools
from .agt_calls import parse

ASK = ("No more reading: your tool calls are spent. Call {tool} now, once, with what you found — it is the only way "
       "your work counts; no other tool runs.")


def _ok(result: str) -> bool:
    head = result.lstrip()[:40]
    return not result.startswith(("ERROR", "REFUSED")) and '"detail"' not in head and '"error"' not in head


def owed(agent, sep: str) -> bool:
    tool = str(getattr(agent, "last_call", "") or "")
    return bool(tool) and not any(ok and n.split(sep)[-1] == tool.split(sep)[-1] for n, ok in agent.ledger)


TOKENS = 3000      # lead 28 (28 Nov): two last turns without a call that parsed, 30k tokens of context, 1500 to answer


def last_call(agent, messages: list, index: dict, emit, run_id: str, sep: str, turns: int = 2) -> bool:
    """True when the owed call ran and was taken."""
    tool = agent.last_call.split(sep)[-1]
    full = agent.last_call if sep in agent.last_call else ""
    for _ in range(turns):
        # C776 (the audit): 🛑 and the worker's «off» stop these turns too; the owner's question goes first
        if getattr(agent, "cancelled", None) and agent.cancelled():
            return False
        if getattr(agent, "between", None):
            agent.between()
        hint = str(getattr(agent, "last_call_hint", "") or "")
        messages.append({"role": "user", "content": ASK.format(tool=tool) + (" " + hint if hint else "")})
        try:
            room = agent._fit(messages, TOKENS, emit)
            answer = agent._model().complete_turns(messages, min(TOKENS, room), think=False).answer
        except Exception as e:                       # noqa: BLE001 — the run still ends with its report
            agent.log.warning("agent run %s: the last call not asked (%s)", run_id, type(e).__name__)
            return False
        _, calls, _ = parse(answer)
        messages.append({"role": "assistant", "content": str(answer)[:4000]})
        picked = None
        for raw in calls:
            try:
                call = json.loads(raw)
            except ValueError:
                continue
            name = agt_tools.full_name(str(call.get("name", "")), index, sep, getattr(agent, "builtin_names", ()))
            if name in index and (name == full if full else name.split(sep)[-1] == tool):
                picked = (name, dict(call.get("arguments") or {}))
                break
        if picked is None:                           # what it wrote instead, for whoever reads the run
            emit("agent.nudge", {"reason": "last call missing", "tool": tool, "wrote": str(answer)[-600:]})
            continue
        name, args = picked
        emit("tool.call", {"name": name, "arguments": json.dumps(args, ensure_ascii=False)[:1500],
                           "effect": index[name][2]})
        result = agent._call(name, args, index, emit, run_id)
        ok = _ok(result)
        agent.ledger.append((name, ok))
        emit("tool.result", {"name": name, "ok": ok, "text": result[:1500]})
        messages.append({"role": "tool", "content": agt_tools.clip(result)})
        if ok:
            return True
    return False
