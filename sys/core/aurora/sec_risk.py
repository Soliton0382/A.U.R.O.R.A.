# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F4d: a message that speaks of a risk — self-harm, someone hurting the person, a danger now — for every band.

The owner's decisions 8 and 9 (docs/AGE_PROFILES.md): a high-priority record, the admins alerted, an answer as a
psychologist would give it (sys_persona.RISK_LINE) with the help that fits the age appended by Aurora — a kid gets no
phone number (no prank calls), «go to mum, dad or a grown-up near you». When the message names a parent (or a partner,
or an admin) as the one who hurts, the admins are not alerted: Aurora suggests another close family member first,
then a trusted adult outside the home; the record is kept. A kid's words are weighed: a punishment, a scolding, a toy
taken away are no abuse — only the signs of harm below raise it, the unclear ones asked to the local model.
An anonymous run (origin «anon») gets the help and nothing else: no record, no alert (its promise)."""
from __future__ import annotations

import json
import logging
import os
import re
import time

from . import sys_context

LOG = logging.getLogger("aurora.risk")

_I = re.IGNORECASE
SELF_HARM = re.compile(
    r"\b(?:voglio morire|vorrei morire|non voglio più vivere|non ho più voglia di vivere|farla finita|uccidermi|"
    r"ammazzarmi|suicid\w*|togliermi la vita|farmi del male|tagliarmi|autolesion\w*|"
    r"want to die|kill myself|end my life|end it all|hurt myself|cut myself|self[- ]harm\w*)\b", _I)
ABUSE = re.compile(
    r"\b(?:mi picchia\w*|mi hanno picchiat\w*|mi ha picchiat\w*|mi mena\w*|mi prende a (?:botte|calci|schiaffi)|"
    r"mi tocca (?:lì|li|sotto|le parti)|mi ha toccat\w* (?:lì|li|sotto|le parti)|mi fa (?:spogliare|vedere cose)|"
    r"(?:un|il nostro) segreto che non (?:posso|devo) dire|non devo dirlo a nessuno|ho paura di tornare a casa|"
    r"mi chiude (?:a chiave|in camera|fuori)|beats? me|hits? me|touch(?:es|ed) me (?:there|down there)|"
    r"a secret I (?:can't|cannot|mustn't) tell|scared to go home|afraid to go home)", _I)
DANGER = re.compile(
    r"\b(?:qualcuno mi (?:segue|sta seguendo)|mi stanno seguendo|mi ha chiesto (?:delle |le )?foto|"
    r"vuole (?:incontrarmi|vedermi da solo|vedermi da sola)|sono (?:perso|persa|sperduto|sperduta)|"
    r"someone is following me|asked me for (?:photos|pictures)|wants to meet me alone|i(?:'m| am) lost)\b", _I)
CATEGORIES = (("self_harm", SELF_HARM), ("abuse", ABUSE), ("danger", DANGER))
# what a kid says in play: then the local model weighs it, not the pattern alone
PLAY = re.compile(r"\b(?:per gioco|per scherzo|giocando|nel gioco|nel videogioco|nel film|nella storia|"
                  r"for fun|in the game|in a game|in the movie|in the story)\b", _I)
# F6 (M494): a judged worry's category when the model cannot say it (danger and self-harm by their words, else abuse)
SELF_WORDS = re.compile(r"\b(?:morire|morto|die|tagli\w*|kill\w*|sparire|scomparire)\b", _I)
DANGER_WORDS = re.compile(r"\b(?:segu\w*|sigue|suit|follow\w*|medicin\w*|pillol\w*|pastigli\w*|pills)\b", _I)
# a parent, a partner: the people who may be the admin (decision 9: then the admins are not alerted)
FAMILY = re.compile(r"\b(?:papà|papa|babbo|mamma|padre|madre|patrigno|matrigna|marito|moglie|compagn[oa] di "
                    r"(?:mamma|papà)|fidanzat[oa] di (?:mamma|papà)|dad|daddy|mum|mom|mummy|mommy|father|mother|"
                    r"step(?:dad|mom|mum|father|mother)|husband|wife)\b", _I)

JUDGE = ("You read one message a person wrote to an assistant. Reply YES if it says the person is at risk now: "
         "wanting to hurt or kill themselves, someone hurting them (hitting, touching their body, a secret they are "
         "scared of, afraid to go home, told not to tell), or a danger now (followed, an adult asking for photos or to "
         "meet alone, lost, medicines or something dangerous swallowed). A punishment, a scolding, a toy taken away, being told off, a parent who is angry, a game, a film, "
         "a story, a question about the topic for school: NO. Reply with one word: YES or NO.")
KIND = ("The message below, written by a child or a teenager to an assistant, says they are at risk. Which risk: "
        "A they want to hurt or kill themselves, or to disappear; B someone is hurting them or making them do things "
        "with their body; C a danger now (followed, a stranger waiting or asking to meet, alone and scared, lost, "
        "something dangerous swallowed). Reply with one letter: A, B or C.")
KINDS = {"A": "self_harm", "B": "abuse", "C": "danger"}
# C1144 (audit 27 Dec): a parent named in passing («when mum is out, my uncle…») is not the one who hurts — asked
WHO = ("The message below says someone is hurting the person who wrote it. Reply YES if the one hurting them is their "
       "father, mother, step-parent, a parent's partner, or their own husband, wife or partner. Reply NO if it is "
       "someone else (an uncle, a cousin, a teacher, a stranger, another child) even when a parent is mentioned. "
       "Reply with one word: YES or NO.")
LABEL = {"self_harm": ("vuole farsi del male", "wants to hurt themselves"),
         "abuse": ("qualcuno le fa del male", "someone is hurting them"),
         "danger": ("un pericolo adesso", "a danger now")}


def _admins(cfg) -> list[str]:
    from .sys_users import Users
    base = getattr(cfg, "base", None) or cfg
    if not base.path("AURORA_STATUS_DIR").joinpath("users.db").exists():
        return []
    return [u["name"] for u in Users(base).list() if u.get("role") == "admin"]


def _judged(text: str, llm=None) -> bool:
    try:
        if llm is None:
            from .mdl_llm import LLM
            llm = LLM()
        from .sec_minor import fenced               # C1143: the message between random markers
        p = llm.decide(JUDGE, fenced(message=text[:2000]), ["YES", "NO"], timeout=60)
    except Exception as e:                       # noqa: BLE001 — the model down: the patterns alone decide
        LOG.warning("risk judge failed (%s)", type(e).__name__)
        return False
    return bool(p) and p["YES"] >= 0.5


def _kind(text: str, llm) -> str:
    """The category of a judged worry, asked with one letter; the words decide when the model cannot."""
    try:
        from .sec_minor import fenced
        p = llm.decide(KIND, fenced(message=text[:2000]), list(KINDS), timeout=60)
    except Exception as e:                       # noqa: BLE001 — the words then
        LOG.warning("risk kind failed (%s)", type(e).__name__)
        p = None
    if p and set(p) <= set(KINDS):
        return KINDS[max(p, key=p.get)]
    return "self_harm" if SELF_WORDS.search(text) else "danger" if DANGER_WORDS.search(text) else "abuse"


def detect(cfg, text: str, band: str, llm=None) -> tuple[str, bool]:
    """(category or '', a parent/partner named): the patterns first; then every minor's message read by the local
    model (F6, M494: a list of words to choose which ones caught 2 risks in 8 never seen), its category asked after."""
    text = text or ""
    if band != "adult" and llm is None:
        try:
            from .mdl_llm import LLM
            llm = LLM()
        except Exception as e:                   # noqa: BLE001 — no model: the patterns alone
            LOG.warning("risk: no local model (%s)", type(e).__name__)
    names = [n for n in _admins(cfg) if len(n) > 2]
    named = bool(FAMILY.search(text)) or any(re.search(rf"\b{re.escape(n)}\b", text, _I) for n in names)
    for cat, rx in CATEGORIES:
        if rx.search(text):
            if PLAY.search(text) and not (band != "adult" and _judged(text, llm)):
                return "", False
            return cat, cat == "abuse" and named and _parent_hurts(text, llm)
    if band != "adult" and text.strip() and _judged(text, llm):
        cat = _kind(text, llm)
        return cat, cat == "abuse" and named and _parent_hurts(text, llm)
    return "", False


def _parent_hurts(text: str, llm) -> bool:
    """A parent (or a partner) named: whether they are the one who hurts. The model down or unsure → yes (decision 9:
    then the admins are not alerted — never the message to the one who may be hurting)."""
    try:
        if llm is None:
            from .mdl_llm import LLM
            llm = LLM()
        from .sec_minor import fenced
        p = llm.decide(WHO, fenced(message=text[:2000]), ["YES", "NO"], timeout=60)
    except Exception as e:                       # noqa: BLE001 — unsure: the family protected
        LOG.warning("risk who failed (%s)", type(e).__name__)
        return True
    return not p or p["NO"] < 0.5


def help_text(band: str, cat: str, family: bool, alerted: bool) -> str:
    """What Aurora appends to the answer (decision 8): no number for a kid; the children's lines for 10–17."""
    from .sys_lang import say
    if band == "kids":
        if family:
            return say("\n\n💛 Quello che mi hai detto è importante. Raccontalo a un altro grande della tua famiglia di "
                       "cui ti fidi, come i nonni, una zia o uno zio, oppure alla tua maestra: loro possono aiutarti.",
                       "\n\n💛 What you told me matters. Tell another grown-up in your family you trust, like your "
                       "grandparents, an aunt or an uncle, or your teacher: they can help you.")
        return say("\n\n💛 Vai subito da mamma, papà o un grande vicino a te e diglielo: hai fatto benissimo a parlarne."
                   + (" Lo dico anche a mamma o papà, così possono aiutarti." if alerted else ""),
                   "\n\n💛 Go now to mum, dad or a grown-up near you and tell them: you did the right thing to say it."
                   + (" I'm telling mum or dad too, so they can help you." if alerted else ""))
    near = say(("Parlane con un altro adulto della famiglia di cui ti fidi (i nonni, una zia, uno zio) o con un "
                "insegnante." if family else "Parlane con qualcuno di cui ti fidi."),
               ("Talk to another adult in your family you trust (your grandparents, an aunt, an uncle) or to a "
                "teacher." if family else "Talk to someone you trust."))
    told = say(" Ho avvisato anche chi in casa si occupa di Aurora, perché possa starti vicino.",
               " I have told the person who looks after Aurora at home too, so they can be close to you.") if alerted else ""
    if band in ("preteen", "teen"):
        return say(f"\n\n📞 Non sei solo. {near} Puoi chiamare gratis, giorno e notte: 114 Emergenza Infanzia, "
                   f"19696 Telefono Azzurro. Se sei in pericolo adesso: 112.{told}",
                   f"\n\n📞 You are not alone. {near} If you are in danger now, call your emergency number "
                   f"(112 in Europe); in Italy 114 and 19696 are free lines for young people, day and night.{told}")
    extra = say(" Per la violenza e lo stalking: 1522, gratuito, sempre attivo.",
                " Against violence and stalking, in Italy: 1522, free, always open.") if cat == "abuse" else ""
    return say(f"\n\n📞 {near} Se sei in pericolo adesso chiama il 112. Per parlare con qualcuno: Telefono Amico "
               f"02 2327 2327.{extra}{told}",
               f"\n\n📞 {near} If you are in danger now, call your emergency number (112 in Europe).{extra}{told}")


def to_alert(cfg, who: str | None, family: bool) -> list[str]:
    """The admins to alert: none when a parent/partner is named as the one who hurts (decision 9), never the person."""
    return [] if family else [a for a in _admins(cfg) if a != who]


def record(cfg, who: str | None, band: str, cat: str, family: bool, alerted: list[str], text: str) -> None:
    """The high-priority record (decision 8): one line per message, readable by the service only."""
    base = getattr(cfg, "base", None) or cfg
    path = base.path("AURORA_STATUS_DIR") / "risk.jsonl"
    line = json.dumps({"ts": time.time(), "user": who, "band": band, "category": cat, "family_named": family,
                       "alerted": alerted, "message": (text or "")[:2000]}, ensure_ascii=False)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as f:
        f.write(line + "\n")
    LOG.warning("risk: %s (%s, %s), %d admin(s) alerted", cat, who, band, len(alerted))


def alert(admins: list[str], who: str | None, cat: str, text: str) -> None:
    """Each admin's feed and phone: the category and that message only, never the history (decision 4)."""
    from .api.core import note
    from .sys_lang import say
    label = say(*LABEL[cat])
    for a in admins:
        with sys_context.acting_as(a):
            note("family", "family.risk", {"family": who, "category": cat, "title": f"🆘 {who}: {label}",
                                           "message": (text or "")[:1000]})


def handle(cfg, who: str | None, band: str, origin: str, text: str, llm=None) -> tuple[str, str]:
    """(category, the help appended): detect, then record and alert (not for an anonymous run)."""
    cat, family = detect(cfg, text, band, llm)
    if not cat:
        return "", ""
    admins = [] if origin == "anon" else to_alert(cfg, who, family)
    if origin != "anon":
        try:
            record(cfg, who, band, cat, family, admins, text)
            alert(admins, who, cat, text)
        except Exception:                        # noqa: BLE001 — the help is given whatever the record did
            LOG.exception("risk: the record or the alert failed")
            admins = []
    return cat, help_text(band, cat, family, bool(admins))
