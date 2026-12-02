# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""A run's events as a client reads them: a message's text, a line of the trace, the final answer (moved out of
api/core.py: the module size rule; pure — shared code, no routes)."""
from __future__ import annotations

from aurora.sys_lang import say as _t   # each sentence in the reader's language (C526)


def text_of(content) -> str:
    """OpenAI message content: a string or a list of parts; only text parts are read for now."""
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content or [] if isinstance(p, dict) and p.get("type") == "text")


LABELS = {"acquire.confirmed": "🛰️", "acquire.round": "🛰️", "acquire.paper": "📥", "route": "🧭", "self.state": "🩺", "attach.image": "🖼️", "attach.document": "📄", "translate": "🌐", "retrieval.hits": "🔎", "retrieval.filter": "🧹", "memory.recent": "🧠", "gate": "🚪",
          "synthesis.domain": "🧩", "verify.keep": "✅", "verify.drop": "✂️", "memory.write": "💾", "error": "⛔"}


def trace_line(e: dict) -> str | None:
    """One readable line per event, for the reasoning panel of third-party clients."""
    p, name = e["payload"], e["event"]
    icon = LABELS.get(name)
    if name == "synthesis.delta":
        return p["text"] if p["kind"] == "thought" else None
    if name == "route":
        return f"{icon} " + (_t("domanda su di me", "a question about me") if p["mode"] == "self" else _t("domanda di conoscenza", "a question of knowledge")) + "\n"
    if name == "translate":
        return f"{icon} {_t('traduzione', 'translation')}: {p['translation']}\n"
    if name == "retrieval.hits":
        return f"{icon} {len(p['hits'])} {_t('passaggi', 'passages')}: " + ", ".join(f"[{h['n']}] {h['domain']}" for h in p["hits"]) + "\n"
    if name == "gate":
        return f"{icon} " + (_t("cancello aperto: ", "gate open: ") + str(p["passages"]) if p["open"] else _t("cancello chiuso: nessun passaggio risponde", "gate closed: no passage answers")) + "\n"
    if name == "synthesis.domain":
        return f"{icon} {p['domain']}: " + (_t("estratto", "extracted") if p["kept"] else _t("niente di rilevante", "nothing relevant")) + "\n"
    if name in ("verify.drop",):
        return f"{icon} {_t('tolta', 'removed')}: {p['sentence'][:120]} ({p['reason']})\n"
    if icon:
        return f"{icon} {name}\n"
    return None


def final_text(ans) -> str:
    if ans is None:
        return _t("Si è verificato un errore: vedi la traccia.", "An error happened: see the trace.")
    text = ans.text
    if ans.sources:
        text += _t("\n\nFonti:\n", "\n\nSources:\n") + "\n".join(f"[{s['n']}] {s['title'] or s['source']} ({s['domain']})" for s in ans.sources)
    return text
