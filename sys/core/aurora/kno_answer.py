# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The answer pipeline: from a question to a verified answer, or an honest abstention.

Stages, each decided by a measurement (KNOWLEDGE_PIPELINE.md, M20-M24):

 1. translate   the question to English when it is not English (M14)
 2. search      knowledge and memory, question + translation, re-ranked (sol_search)
 3. context     the latest conversation turns by time, always (short follow-ups)
 4. gate        do these passages answer *this* question? if not: abstain (M24)
 5. extract     per domain, what is relevant, with citations
 6. synthesize  one answer across domains from the extractions, with thinking (M22)
 7. verify      every sentence against the passages it cites; unsupported ones go (M22)
 8. remember    the question and the answer become STM solitons, indexed at once

The stages live in their modules: 4-7 in kno_stages, the self route in kno_self, the trail and the answer in
kno_trail, the split of a case told as a story in kno_split (C183); this module runs them in order.

Every stage emits an event through `emit(event, payload)`; the API streams them
and sys_log keeps them in the trace. The draft of stage 6 is streamed as
reasoning; the answer shown is the verified one, because a sentence already
shown cannot be taken back.
"""
from __future__ import annotations

import re
import time
import uuid
from typing import Callable

from . import kno_abstain, kno_attach, kno_followup, kno_lawgate, kno_scope, kno_split, kno_think, mdl_router, sys_config, sys_log, txt_lang
from .sol_search import ONLY
from .kno_self import SelfTalk
from .kno_stages import SYS_TRANSLATE, SYS_TRANSLATE_ALL, Emit, Stages, as_text, untag
from .kno_trail import Answer, Trail, hebb  # noqa: F401 — imported from here by the API, the agents, the tests
from .mdl_llm import LLM
from .sol_index import Indexer
from .sol_reader import VaultReader
from .sol_schema import Soliton, now_iso
from .sol_search import Hit, Searcher
from .sol_writer import VaultWriter



OPTION = re.compile(r"(?m)^\s*[A-J]\)")              # the options of a question with choices, «A) …»
FINAL = re.compile(r"(?im)^\W*answer\s*:\s*(.+?)\W*$")


def cites(text: str) -> list[str]:
    return sorted(re.findall(r"\[\d+\]", text))


def final(text: str) -> str:
    """The result of a last line «Answer: …» (the form a benchmark asks for), without its markdown; or nothing."""
    m = FINAL.search(text.strip().splitlines()[-1]) if text.strip() else None
    return m.group(1).replace("*", "").strip() if m else ""


def kept(last: str, native: str, tail: str) -> bool:
    """The answer line came through a translation: its numbers, and its words that are the user's own (the names of
    the question), are in the translation's tail. C837: the whole English line was asked for — «Aldo sits opposite
    Ciro» is never in an Italian text, so every worded answer stayed in English; C320's cut solution still fails."""
    if not last:
        return True
    low = tail.lower()
    nums = re.findall(r"\d+(?:[.,]\d+)?", last)
    own = {w.lower() for w in re.findall(r"[^\W\d_]{2,}", native)}
    names = [w for w in re.findall(r"[^\W\d_]{2,}", last) if w.lower() in own and w[0].isupper()]
    sep = lambda n: "[.,]".join(re.split(r"[.,]", n))       # 3.5 = 3,5 (digits only: no escaping) # noqa: E731
    return all(re.search(rf"(?<![\d.,]){sep(n)}(?!\d)", tail) for n in nums) and \
        all(re.search(rf"\b{re.escape(w.lower())}\b", low) for w in names)


def wordy(question: str) -> bool:
    """A question made mostly of words, worth a translation: an ARC grid is digits — translated whole it cost 7.5 s
    more a puzzle, and the solution reads the grid as it is (C320)."""
    chars = [c for c in question if not c.isspace()]
    return not chars or sum(c.isalpha() for c in chars) >= 0.4 * len(chars)


def translate_budget(question: str) -> int:
    """Tokens for the question's English translation: room for all of it (C269), within reason — a character a token,
    since a grid's «0 0 0» is one (C320: half of that cut every ARC grid at 419 digits of 701)."""
    return max(200, min(4000, len(question)))


def whole(question: str, translation: str | None) -> bool:
    """The translation can stand for the question (the pivot): not empty, and not cut short — a long question kept
    to 60% of its length, one of 80 characters or more to half (C286: «Anna è più alta di Bruno, … Chi è il
    secondo più basso?» came back as «Who is the second shortest?», its facts gone)."""
    t = (translation or "").strip()
    if not t:
        return False
    if len(t) > 1.5 * len(question) + 100 or len(OPTION.findall(t)) != len(OPTION.findall(question)):
        return False                                 # the problem worked out, not translated (C320)
    if len(question) >= 300:
        return len(t) >= 0.6 * len(question)
    return len(question) < 80 or len(t) >= 0.5 * len(question)

class Pipeline(Stages, SelfTalk):
    def __init__(self, embedder, reranker, cfg: sys_config.Config | None = None, llm: LLM | None = None,
                 state_fn: Callable[[], dict] | None = None, user: str | None = None, index=None):
        self.cfg = cfg or sys_config.get()
        self.state_fn = state_fn                   # facts about Aurora measured by the caller (services, uptime)
        self.llm = llm or mdl_router.base(self.cfg)    # llama.cpp, or the cloud default where there is none
        self.cloud_roles = {r.strip() for r in self.cfg["AURORA_CLOUD_ROLES"].split(",") if r.strip()}
        # whose conversations and memories (multi-user, U3; None: today's single owner); the knowledge index is
        # shared between the users' pipelines (`index`): loaded once
        self.user = user
        self.search = Searcher(embedder, reranker, self.cfg, index=index, user=user)
        self.reader = VaultReader(self.cfg, user=user)
        self.writer = VaultWriter(self.cfg, component="api", user=user)
        self.indexer = Indexer(embedder, self.cfg, component="api", user=user)
        self.log = sys_log.get_logger("api")

    def run(self, question: str, emit: Emit | None = None, run_id: str | None = None,
            remember: bool = True, attached: list | None = None, focus: list[dict] | None = None,
            suggest: bool = False, think: str | None = None, quote: Soliton | None = None,
            alone: bool = False, lessons: bool = False, sources: dict | None = None) -> Answer:
        """`sources`: the 📚 choice of the chat (kno_scope.parse; None: auto, as before) — the vault searched only in
        its domains, for the whole run."""
        token = ONLY.set(frozenset(sources["domains"]) if sources else None)
        try:
            return self._run(question, emit, run_id, remember, attached, focus, suggest, think, quote, alone, lessons,
                             sources)
        finally:
            ONLY.reset(token)

    def _run(self, question: str, emit: Emit | None, run_id: str | None, remember: bool, attached: list | None,
             focus: list[dict] | None, suggest: bool, think: str | None, quote: Soliton | None, alone: bool,
             lessons: bool, sources: dict | None) -> Answer:
        """`remember=False` leaves the memory untouched (a caller that retries remembers only the outcome).
        `attached`: kno_attach.Attached items; their passages come first for this question.
        `focus`: sources ({"source", "domain"}) whose passages compete with the search's (a suggested follow-up).
        `suggest`: follow-up questions after a knowledge answer (the WebUI asks for them).
        `quote`: the message the owner replies to (kno_followup.quoted): the last turn, read with its sources.
        `alone`: a question of the seed script (shadow_seed.py), whose answers are published with the code: no
        conversation read — not to complete the question, not in the answer's prompt, not as a source (C251)."""
        attached = attached or []
        run_id = run_id or uuid.uuid4().hex[:12]
        t0 = time.time()
        self.speed = None                          # measured by the writing call of this run

        trail = Trail()

        def ev(event: str, payload: dict) -> None:
            sys_log.trace("api", event, payload, run_id=run_id)
            trail.add(event, payload)
            if emit:
                emit(event, payload)

        asked_at = now_iso()                        # the question's own time, not the answer's
        ev("run.start", {"question": question})
        lang = txt_lang.detect(question)
        # alone: none of the owner's turns — but a message replied to (↩️) is part of the question (C283: the battery's
        # follow-ups lost it with C276: «In che anno è uscito?» after «Il nome della rosa» was answered 1987)
        recent = kno_followup.with_quote([] if alone else self.reader.recent(self.cfg["AURORA_MEMORY_RECENT_TURNS"]), quote)
        if alone:
            ev("run.alone", {})
        if quote is not None:
            ev("question.reply", {"to": quote.text[:200]})
        if not attached and self._route(question, recent, quote) == "self":
            ev("route", {"mode": "self"})
            result = Answer(run_id, question, self._self_answer(question, recent, ev, quote), False, mode="self")
            result.seconds = time.time() - t0
            result.speed = self.speed
            ev("answer.final", {"text": result.text, "abstained": False, "sources": [], "dropped": [],
                                "seconds": round(result.seconds, 1), "mode": "self", "speed": result.speed})
            if suggest and self.cfg["AURORA_PIPELINE_SUGGEST"]:  # what she offers to do, as buttons (after the answer is shown)
                try:
                    result.suggestions = kno_followup.offers(self, result.text, ev)
                except Exception as e:              # noqa: BLE001 — a help, never a reason to fail the answer
                    self.log.warning("offers not read: %s", e)
            if remember:
                self.remember(question, result, run_id, ev, trail, asked_at, quote)
            ev("run.end", {"seconds": round(result.seconds, 1)})
            return result
        ev("route", {"mode": "attachments" if attached else "knowledge"})
        asked = question                            # the owner's words, kept for the answer and the memory
        question, auto_focus = kno_followup.standalone(self, question, recent, ev, quote)
        focus = (focus or []) + [f for f in auto_focus if f not in (focus or [])]
        lang = txt_lang.detect(question)
        translation = None
        if lang != "en" and wordy(question):
            # room for the whole question (C269: 200 tokens cut a long one, and with the pivot the cut translation
            # became the question — an ARC grid of 2,187 characters lost its test)
            translation = untag(self._for("translate").complete(SYS_TRANSLATE, as_text(question),
                                                                translate_budget(question)).answer)
            if not whole(question, translation):     # cut short (C286): once more, every sentence asked for
                again = untag(self._for("translate").complete(SYS_TRANSLATE_ALL, as_text(question),
                                                          translate_budget(question)).answer)
                ev("translate.again", {"cut": translation, "again": again})
                translation = again if whole(question, again) else None
            ev("translate", {"from": lang, "translation": translation})
        # the English pivot (owner, 10 Oct: «la traduzione in inglese… migliora velocità e qualità, poi si traduce nella
        # lingua di chi ha scritto»): extraction, synthesis and verification in English, the answer translated back
        self._pivot = bool(self.cfg["AURORA_PIPELINE_PIVOT_EN"] and whole(question, translation) and not attached)
        native, question = question, (translation.strip() if self._pivot else question)
        if self._pivot:
            ev("pivot", {"lang": lang})

        # a question about the attached picture only: its description is the one passage (D3)
        alone_file = bool(attached) and kno_attach.only_about(self._for("route"), native, attached)
        if alone_file:
            ev("attach.only", {"files": [a.name for a in attached]})

        law: dict = {}

        def retrieve(recall: list[str] | None = None):
            if alone_file:
                hits = self._with_attached(question, translation, [], attached)
                ev("retrieval.hits", {"hits": [{"n": i, "sid": h.sid, "domain": h.soliton.domain, "title": h.soliton.title,
                                                "source": h.soliton.source_id, "rerank": round(h.rerank, 3)}
                                               for i, h in enumerate(hits, 1)]})
                return hits, []
            # whether the law may come in at all (C694): asked once, before the search and the gate — or the 📚
            # choice says it (kno_scope): ⚖️ chosen, the law; chosen without it, none
            if "legal" not in law and sources:
                law["legal"] = sources["legal"]
                ev("law.gate", {"legal": sources["legal"], "uncertain": False, "why": "sources chosen"})
            if "legal" not in law:
                law["legal"] = kno_lawgate.legal(self, question, ev, native, bool(attached), focus, recent,
                                                 followup=quote is not None or kno_followup.leans_on_before(asked, native))
            # a case told as a story is searched by its problems and the provisions they need (C183); the story whole
            # only when those find nothing
            hits, subs = kno_split.search(self, question, lambda: self.search.search(question, translation, run_id=run_id,
                                                                                     recall=recall), ev, run_id,
                                          law["legal"], lang, short_cites=bool(sources and sources["legal"]))
            if not law["legal"]:
                out = [h for h in hits if kno_lawgate.legal_hit(h)]
                if out:
                    hits = [h for h in hits if h not in out]
                    ev("retrieval.filter", {"dropped_law": len(out)})
            same = [h for h in hits if kno_split.same_message(h, asked) or kno_split.same_message(h, question)]
            if same:                                     # the owner's own message asked before: not a source
                hits = [h for h in hits if h not in same]
                ev("retrieval.filter", {"dropped_same_message": len(same)})
            # Aurora's own past answers are never a source: their sources are already in the vault, and
            # letting them cite each other is how the previous installation turned its diary into "philosophy".
            # The owner's messages stay citable: they are facts about the owner.
            # Aurora's reflections and dreams are hers, not facts about the world: never sources either.
            own = [h for h in hits if h.soliton.kind == "reflection" or h.soliton.kind == "conversation"
                   and (alone or h.soliton.extra.get("role") == "assistant")]
            if own:
                hits = [h for h in hits if h not in own]
                ev("retrieval.filter", {"dropped_own_answers": len(own)})
            if focus:
                hits = kno_followup.with_focus(self, question, translation, hits, focus, ev)
            hits = kno_scope.restrict(hits, sources, ev)     # 📚 only the chosen domains (the memory neither)
            if attached:
                hits = self._with_attached(question, translation, hits, attached)
            ev("retrieval.hits", {"hits": [{"n": i, "sid": h.sid, "domain": h.soliton.domain, "title": h.soliton.title,
                                            "source": h.soliton.source_id, "rerank": round(h.rerank, 3)}
                                           for i, h in enumerate(hits, 1)]})
            return hits, subs

        recent_block = self._turns(recent, len(recent), cut=None)
        if recent:
            ev("memory.recent", {"turns": len(recent)})
        # how much to think (kno_think): the vault pipeline as before, or the way of the question's kind — the web
        # for a fact, the vault for an explanation, the deep pipeline for a case — read with where it was read
        # (kno_read); an attached file keeps the vault pipeline; a follow-up reads its sources in focus first
        # ⚖️ the legal choice: the vault's statutes only, never a web page as the source of a provision (kno_scope)
        mode = "vault" if attached or (sources and sources["legal"]) else kno_think.mode_of(self.cfg, think)
        classic = lambda h, sb: self._answer(kno_split.with_searches(question, sb), h, recent_block, ev) if h else None  # noqa: E731
        # her experience (kno_lessons): the lessons of method that fit this question, read by every reading prompt —
        # off unless asked: the trial of 13 Oct (M191) measured no effect (new questions 92 → 91 of 108), at ~1 s each
        self._lessons = ""
        if lessons:
            try:
                from . import kno_lessons
                found = kno_lessons.for_question(self.cfg, self.search.embedder, native, self._for("route"))
                if found:
                    self._lessons = kno_lessons.block(found)
                    ev("lessons", {"used": [{"id": x["id"], "when": x["when"], "cos": x["cos"]} for x in found]})
            except Exception as e:                       # noqa: BLE001 — experience is a help, never a reason to fail
                self.log.warning("lessons not read: %s", e)
        # what she knows of the person asking (C321: a Nutella dessert advised a day after «allergico alle nocciole»)
        self._about = ""
        if mode != "vault" and wordy(native):
            try:
                from . import kno_about
                self._about = kno_about.facts(self, native, ev)
            except Exception as e:                       # noqa: BLE001 — a help, never a reason to fail
                self.log.warning("the person's facts not read: %s", e)
        # a later year named: the future is said at once, without searching for it (C284)
        early = ("future" if mode != "vault" and kno_abstain.later_year(native)
                 and kno_abstain.kind(self._for("synthesis"), native) == "future" else "")
        if early:
            verified, answer, hits, subs = None, None, [], []
        else:
            verified, answer, hits, subs = kno_think.answer(self, question, translation, mode, retrieve, classic, ev,
                                                            focused=bool(focus), native=native)
        if verified:
            hebb(self.cfg, [x for x in verified["sources"] if x.get("sid")])
            result = Answer(run_id, asked, verified["text"], False, verified["sources"], verified["dropped"],
                            came_from=verified.get("came_from", ""), learn=verified.get("learn", False))
        elif answer is None:
            why = early or ("" if mode == "vault" else kno_abstain.kind(self._for("synthesis"), native))
            ev("abstain", {"why": why or "vault", **({"early": True} if early else {})})
            result = Answer(run_id, asked, self._abstention(native, lang, mode, why), True, why=why)
        else:
            result = Answer(run_id, asked, answer[0], False, answer[1], answer[2])
        if self._pivot and not result.abstained:
            result.text = self._back(result.text, lang, ev, native)
        self._pivot = False
        if sources:                                 # 📚 said in the answer: where she searched, what she cited
            if sources["legal"] and not result.abstained and kno_split.CASE_NOTE["it"] not in result.text \
                    and kno_split.CASE_NOTE["en"] not in result.text:
                result.text += "\n\n" + kno_split.CASE_NOTE["it" if lang == "it" else "en"]
            cited = kno_scope.used(result.sources)
            ev("sources", kno_scope.event(sources, cited))
            result.text += "\n\n" + kno_scope.line(sources, cited, lang)
        self._lessons = self._about = ""
        result.seconds = time.time() - t0
        result.speed = None if result.abstained else self.speed
        ev("answer.final", {"text": result.text, "abstained": result.abstained, "sources": result.sources,
                            "dropped": result.dropped, "seconds": round(result.seconds, 1), "mode": "knowledge",
                            "speed": result.speed})
        if suggest and self.cfg["AURORA_PIPELINE_SUGGEST"]:
            try:                                    # after the answer is shown: never a reason to fail it
                result.suggestions = kno_followup.suggest(self, native, result.text, result.sources, hits, ev,
                                                          abstained=result.abstained)
            except Exception as e:
                self.log.warning("suggestions failed: %s", e)
        if remember:                                # with the suggestions: another window shows them too (C110)
            names = f" [{', '.join(a.name for a in attached)}]" if attached else ""
            self.remember(asked + names, result, run_id, ev, trail, asked_at, quote)
        ev("run.end", {"seconds": round(result.seconds, 1)})
        return result

    def _back(self, text: str, lang: str, ev: Emit, native: str = "") -> str:
        """The English answer in the language of the question, citations where they were; the English one if the
        translation loses a citation, its last line «Answer: …», most of its length, or comes back empty (C320: the
        local translator cut a solution at «Verifica: f(20, 30) =»)."""
        from .kno_stages import LANGS, SYS_BACK
        out = untag(self._for("translate").complete(SYS_BACK.format(lang=LANGS.get(lang, lang)), as_text(text),
                                                    max(400, len(text))).answer)
        why = "empty" if not out else "citations changed" if cites(out) != cites(text) else \
            "cut short" if len(text) >= 300 and len(out) < 0.6 * len(text) else \
            "answer line lost" if not kept(final(text), native, out[-300:].replace("*", "")) else ""
        if why:
            ev("pivot.back", {"kept": "english", "why": why})
            return text
        ev("pivot.back", {"lang": lang, "chars": len(out)})
        return out

    def _with_attached(self, question: str, translation: str | None, hits: list[Hit], attached: list) -> list[Hit]:
        """Attached passages first: images and videos whole, documents their best chunks for this question."""
        top_k = self.cfg["AURORA_SEARCH_TOPK"]
        first: list[Hit] = []
        for a in attached:
            sols = a.solitons
            if not sols:
                continue
            queries = [translation if (translation and s.lang == "en") else question for s in sols]
            scores = self.search.reranker.score(list(zip(queries, [s.text for s in sols])))
            ranked = sorted(zip(sols, scores), key=lambda x: -float(x[1]))
            keep = ranked if a.kind in ("image", "video") else ranked[:top_k]
            first += [Hit(s.sid, s, 1.0, float(sc), "attachment") for s, sc in keep]
        seen = {h.sid for h in first}
        return (first + [h for h in hits if h.sid not in seen])[:max(top_k, len(first))]

    # ---- stage 0: route (the self route: kno_self) ---------------------------------
    def _standalone(self, question: str, recent: list[Soliton], ev: Emit) -> str:
        """The follow-up rewritten (kno_followup.standalone), without its focus: for the benchmarks."""
        return kno_followup.standalone(self, question, recent, ev)[0]

    def _for(self, role: str):
        """The model for a step, as the owner assigned it in the Models page (mdl_router: masked towards the cloud,
        the local model as fallback)."""
        from . import mdl_router
        return mdl_router.model_for(role, self.llm, self.cfg)

    def _abstention(self, question: str, lang: str, mode: str = "vault", why: str = "open") -> str:
        if mode != "vault":                          # the web was searched already: why there is no answer (kno_abstain)
            return kno_abstain.text(why or "open", lang)
        if lang == "it":
            return ("Nel mio vault non ho trovato conoscenza verificata che risponda a questa domanda, quindi non "
                    "rispondo di mio. Posso cercare fonti esterne e acquisirle: rispondimi «sì, cerca».")
        return ("I found no verified knowledge in my vault that answers this question, so I will not answer from my "
                "own training. I can search external sources and acquire them: reply \"yes, search\".")

    # ---- stage 8 ------------------------------------------------------------------
    def remember(self, question: str, result: Answer, run_id: str, ev: Emit, trail: "Trail | None" = None,
                 asked_at: str | None = None, quote: Soliton | None = None) -> None:
        """The question and the answer become STM turns; the answer keeps the path that produced it
        (steps and reasoning, in `extra`), so that Aurora and the owner can look back at what she did."""
        lang = txt_lang.detect(question)
        from dataclasses import replace
        from . import kno_anger
        first = kno_anger.SAID_FIRST.get()              # 😠 how she took the message, said before the answer
        if first and not result.text.startswith(first):
            result = replace(result, text=f"{first}\n\n{result.text}")
        turns = [Soliton.new(question, "conversation", "conversation", lang, f"run:{run_id}",
                             extra={"role": "user", "run_id": run_id,
                                    **({"reply_to": {"run_id": quote.extra.get("run_id"), "text": quote.text[:300]}}
                                       if quote is not None else {})}, created_at=asked_at),
                 Soliton.new(result.text, "conversation", "conversation", txt_lang.detect(result.text), f"run:{run_id}",
                             extra={"role": "assistant", "run_id": run_id, "abstained": result.abstained,
                                    **({"why": result.why} if result.why else {}),
                                    **({"came_from": result.came_from} if result.came_from else {}),
                                    **({"learn": True} if result.learn else {}),
                                    "mode": result.mode, "seconds": round(result.seconds, 1), "speed": result.speed,
                                    "sources": [s["sid"] for s in result.sources if s.get("sid")],
                                    "source_list": result.sources,
                                    **({"suggestions": result.suggestions} if result.suggestions else {}),
                                    **(trail.export() if trail else {})})]
        rep = self.writer.add_many(turns, run_id=run_id)
        added = self.indexer.update("conversation", run_id=run_id)
        ev("memory.write", {"written": len(rep.written), "indexed": added})
