# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""What may leave for a cloud model: the same text with personal and sensitive data replaced, and put back in the answer.

Every text sent to a cloud provider goes through a Pseudonymizer, always (no setting turns it off): addresses (IPv4,
IPv6, MAC), e-mails, phone numbers, IBANs, card numbers, long tokens and keys, the value of every secret setting of
the .env, the owner's own words (name, domain, place, coordinates, AURORA_CLOUD_MASK_WORDS), key=value fields that
name a user, a host or a device; and (2026-10-05) private keys, signed tokens (JWT), a password in a link, the Italian
tax code, VAT number, car plates, street addresses, and any value said by its name (password, PIN, tax code, passport,
identity card, driving licence, health card, date of birth). Each becomes a placeholder like [IP_1], the same value always the same placeholder
within a conversation with the model, so the model can still reason about "the same address"; the answer is
unmasked before Aurora uses it. Pictures cannot be masked (faces, documents in a photo): a call that sends one is
counted and the owner is warned in the interface.

Since 28 Oct (owner: «privacy è default… rendiamo i mascheramenti dinamici»): the names of Aurora's own users too, and
before the owner's words a dynamic pass (sec_mask_spot): the local model names the personal data no rule can see — a
person's name, a private place, an employer — masked as PRIVATE and learnt for the next time.
"""
from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from . import sys_config

# whole blocks and credentials first: a private key, a signed token, a password in a link (owner, 2026-10-05)
BLOCKS = [
    ("KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]+?-----END [A-Z ]*PRIVATE KEY-----")),
    ("JWT", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("CRED", re.compile(r"(?<=://)[^\s/:@]+:[^\s/@]+(?=@)")),           # user:password@ in a link
]
# a value said by its name: "password: x", "codice fiscale RSSMRA...", "nato il 3/4/1980", "patente U1234567"
CONTEXT = re.compile(
    r"(?i)\b(password|passwd|pwd|passphrase|pin|puk|otp|codice fiscale|c\.f\.|partita iva|p\.\s?iva|vat(?: number)?|"
    r"passaporto|passport(?: number)?|carta d'identit[aà]|identity card|patente|driving licen[cs]e|tessera sanitaria|"
    r"nato il|nata il|data di nascita|date of birth|born on|born)(?![A-Za-z])\s*(:|=|n\.|nr\.?|is|è)?\s*"
    r"(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2} \w+ \d{4}|(?!\(?\d{1,3}\)?[.,;:)]*(?:[\s\x22\x27\\]|$))[^\s,;]{3,64})")
# «pin (20)», «pin 20.» are a drawing's reference sign (1–3 digits; a PIN has 4 or more), also inside a tool call's
# JSON (\n, a quote after it) — C310, 14 Oct: «the pin (20)» masked, the patent agent read its own text back as
# «the pin [ID_1]» and wrote it again 30 times
# the word ends there ("pinned" is not a PIN) and, without a separator, the value has a digit: "password hashes" is
# prose, "password: x7" and "PIN 1234" are values (2026-10-05, 299 ID items masked in a day)
PATTERNS = [   # (kind, regex): order matters, the most specific first
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("CF", re.compile(r"\b[A-Z]{6}\d{2}[A-EHLMPRST]\d{2}[A-Z]\d{3}[A-Z]\b", re.I)),     # Italian tax code
    ("VAT", re.compile(r"\bIT ?\d{11}\b")),                                               # Italian VAT with prefix
    ("ADDRESS", re.compile(r"(?i)\b(?:via|viale|piazza|piazzale|corso|largo|vicolo|strada|contrada|localit[aà]|"
                           r"street|avenue|road)\s+(?:[A-Za-zÀ-ú'.]+\s+){0,4}?[A-Za-zÀ-ú'.]+,?\s*\d{1,4}[a-zA-Z]?\b")),
    ("PLATE", re.compile(r"\b[A-Z]{2} ?\d{3} ?[A-Z]{2}\b")),                              # Italian car plate
    ("IBAN", re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,4})?\b")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,16}\d\b")),
    ("MAC", re.compile(r"\b[0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5}\b")),
    ("IP", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
    ("IP6", re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){4,7}[0-9a-fA-F]{1,4}\b")),
    # Italian numbers as people write them too (C225, found 9 Oct: «333 1234567», «3331234567», «333-123-4567», «06
    # 12345678» left unmasked): a mobile from 3, a landline from 0, any separators; at least 9 digits (checked below)
    ("PHONE", re.compile(r"(?<![\w.+])(?:\+\d{1,3}[ .-]?\d{2,4}(?:[ .-]?\d{2,4}){1,4}|\d{2,4}(?:[ .]\d{2,4}){2,4}"
                         r"|(?:3\d{2}|0\d{1,3})(?:[ .-]?\d){6,8})(?!\w|\.\d)")),
    ("TOKEN", re.compile(r"\b(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{32,}\b|\b[0-9a-fA-F]{24,}\b")),
]
FIELD = re.compile(r'\b(\w*(?:serial|user|username|login|account|host|hostname|mac|email|domain|device_name)\w*)='
                   r'("[^"]*"|\S+)', re.I)
COMMON = {"test", "admin", "user", "users", "guest", "root", "demo", "main", "home", "aurora", "default"}
# a common word that is here an account's name: after a word that says «user», after @ or /home/, or owning something
ACCOUNT = (r"(?P<pre>\b(?:utente|utenza|account|profilo|user|username|login)[ :=]{{1,2}}[\x22'«]?|@|/home/)(?P<u>{u})(?![\w\]])"
           r"|(?<![\w\[/@])(?P<own>{u})(?='s\b)")
KINDS = "EMAIL|IBAN|CARD|MAC|IP|IP6|PHONE|TOKEN|SECRET|PRIVATE|FIELD|KEY|JWT|CRED|ID|CF|VAT|ADDRESS|PLATE"
PLACEHOLDER = re.compile(rf"\[({KINDS})_(\d+)\]")
BARE = re.compile(rf"\b({KINDS})_(\d+)\b")   # brackets dropped
KEEP = ("\n\nSome private data in this text was replaced by placeholders in square brackets, like [IP_1] or [EMAIL_2]: "
        "write them back exactly as they are, brackets included; never explain, translate or change them.")


# what is always masked, in words, for the pages (owner, 16 Oct: «far vedere i mascheramenti di default e quelli impostati
# per utente»): (kind, it, en, an example made up) — the order of the code above
RULES = [
    ("KEY", "Chiavi private (PEM)", "Private keys (PEM)", "il blocco «BEGIN … KEY» intero"),
    ("JWT", "Token firmati (JWT)", "Signed tokens (JWT)", "eyJhbGciOi…"),
    ("CRED", "Password dentro un link", "A password inside a link", "https://utente:segreto@…"),
    ("ID", "Valori detti per nome: password, PIN, codice fiscale, passaporto, carta d'identità, patente, tessera sanitaria, data di nascita",
     "Values said by their name: password, PIN, tax code, passport, identity card, driving licence, health card, date of birth",
     "password: x7Kq…, PIN 1234, nato il 3/4/1980"),
    ("EMAIL", "Indirizzi e-mail", "E-mail addresses", "nome@esempio.it"),
    ("CF", "Codice fiscale", "Italian tax code", "RSSMRA80A01H501U"),
    ("VAT", "Partita IVA", "VAT number", "IT01234567890"),
    ("ADDRESS", "Indirizzi di casa (via, piazza… e numero)", "Street addresses (street name and number)", "via Roma 12"),
    ("PLATE", "Targhe", "Car plates", "AB 123 CD"),
    ("IBAN", "IBAN", "IBANs", "IT60 X054 2811 1010 0000 0123 456"),
    ("CARD", "Carte di credito e debito (controllo di Luhn)", "Credit and debit cards (Luhn check)", "4111 1111 1111 1111"),
    ("MAC", "Indirizzi MAC", "MAC addresses", "02:00:00:aa:bb:cc"),
    ("IP", "Indirizzi IP (v4 e v6)", "IP addresses (v4 and v6)", "192.0.2.10"),
    ("PHONE", "Numeri di telefono (anche scritti con spazi o trattini)", "Phone numbers (with spaces or dashes too)", "333 123 4567"),
    ("TOKEN", "Chiavi e token lunghi", "Long keys and tokens", "sk-abc123…(32+ caratteri)"),
    ("FIELD", "Campi che nominano un utente, un host, un dispositivo (user=, host=, email=…)",
     "Fields naming a user, a host, a device (user=, host=, email=…)", "user=mario"),
    ("SECRET", "Il valore di ogni impostazione segreta di Aurora", "The value of every secret setting of Aurora", "la chiave di un provider"),
]


NEVER_BACK = frozenset({"SECRET", "KEY", "JWT", "CRED", "ID"})   # C1094: never unmasked


def luhn(number: str) -> bool:
    d = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(d) <= 19:
        return False
    total = sum(d[-1::-2]) + sum(sum(divmod(2 * x, 10)) for x in d[-2::-2])
    return total % 10 == 0


class Pseudonymizer:
    """Reversible masking for one conversation with a cloud model (keep one instance per call or per agent run)."""

    def __init__(self, cfg: sys_config.Config | None = None):
        cfg = cfg or sys_config.get()
        self.to_ph: dict[str, str] = {}
        self.to_val: dict[str, str] = {}
        self.counts: Counter = Counter()
        own = [str(cfg.values.get(k) or "") for k in ("AURORA_OWNER_NAME", "AURORA_DOMAIN", "AURORA_WEATHER_PLACE",
                                                       "AURORA_WEATHER_LAT", "AURORA_WEATHER_LON")]
        dom = str(cfg.values.get("AURORA_DOMAIN") or "")
        if dom.count(".") >= 1:
            own.append(".".join(dom.split(".")[-2:]))
        for k in ("AURORA_CLOUD_MASK_WORDS", "AURORA_CLOUD_MASK_MINE"):   # the installation's, then the person's own
            own += [w.strip() for w in str(cfg.values.get(k) or "").split(",")]
        user = Path.home().name
        if len(user) >= 3:
            own.append(f"/home/{user}")
        # whole words only (a user called «test» must not turn «pytest» into «py[PRIVATE_1]»): Aurora's own users'
        # names — a common word (test, admin…) only in their folder's path usr/<name> — and what the local model
        # found before (sec_mask_spot, dynamic masking)
        from . import sec_mask_spot
        users = []
        try:
            from .sys_users import Users
            users = [u["name"] for u in Users(cfg.base or cfg).list()]
        except Exception:                                # noqa: BLE001 — no users yet: nothing to add
            pass
        self.paths = [re.compile(rf"(?<=usr/){re.escape(u)}(?=/|\b)") for u in users if len(u) >= 2]
        self.names = [re.compile(rf"(?<![\w\[]){re.escape(u)}(?![\w\]])", re.I) for u in users
                      if len(u) >= 3 and u.lower() not in COMMON]      # a user's name in any case (stored lowercase)
        # C572: an account called «demo» or «admin» was never masked outside its folder's path. As a word it stays
        # (the demo of a product is no person); said as an account — «utente demo», «user: admin», «@demo», «demo's
        # calendar», /home/demo — it is that user, and goes
        self.accounts = [re.compile(ACCOUNT.format(u=re.escape(u)), re.I) for u in users
                         if len(u) >= 3 and u.lower() in COMMON]
        # C593: the owner's name in any case, and each of its words alone (a surname alone is the person; «scrive
        # mario rossi» passed because only the exact string «Mario Rossi» was looked for)
        owner = str(cfg.values.get("AURORA_OWNER_NAME") or "").strip()
        self.names += [re.compile(rf"(?<![\w\[]){re.escape(p)}(?![\w\]])", re.I)
                       for p in dict.fromkeys([owner] + owner.split()) if len(p) >= 3 and p.lower() not in COMMON]
        self.words = sorted({w for w in sec_mask_spot.learned(cfg) if len(w) >= 3}, key=len, reverse=True)
        self.cfg = cfg
        self.unseen = False                              # True once the local model could not look at a text (C593)
        self.private = sorted({w for w in own if len(w) >= 3 and w.lower() not in ("localhost", "auto")}, key=len, reverse=True)
        secrets = []
        for s in sys_config.load_schema()["settings"]:
            v = str(cfg.values.get(s["key"]) or "")
            if s.get("secret") and len(v) >= 8 and v != "redacted":
                secrets.append(v)
        self.secrets = sorted(set(secrets), key=len, reverse=True)

    def _ph(self, kind: str, value: str) -> str:
        if value in self.to_ph:
            return self.to_ph[value]
        n = sum(1 for p in self.to_val if p.startswith(f"[{kind}_")) + 1
        ph = f"[{kind}_{n}]"
        self.to_ph[value], self.to_val[ph] = ph, value
        self.counts[kind] += 1
        return ph

    def mask(self, text: str, skip: frozenset = frozenset()) -> str:
        """`skip`: kinds left as they are (the forge keeps its own format-preserving stand-ins for addresses)."""
        if not text:
            return text
        for v in self.secrets:                           # a secret's value, wherever it is
            if v in text:
                text = text.replace(v, self._ph("SECRET", v))
        for kind, rx in BLOCKS:
            text = rx.sub(lambda m, k=kind: m.group(0) if PLACEHOLDER.fullmatch(m.group(0)) else self._ph(k, m.group(0)), text)
        text = CONTEXT.sub(lambda m: m.group(0) if PLACEHOLDER.fullmatch(m.group(3))
                           or (not m.group(2) and not any(ch.isdigit() for ch in m.group(3)))
                           else m.group(0)[: m.start(3) - m.start(0)] + self._ph("ID", m.group(3)), text)
        text = FIELD.sub(lambda m: f"{m.group(1)}={self._ph('FIELD', m.group(2))}", text)
        for kind, rx in PATTERNS:
            if kind in skip:
                continue

            def rep(m, k=kind):
                v = m.group(0)
                if PLACEHOLDER.fullmatch(v) or (k == "CARD" and not luhn(v)) \
                        or (k == "PHONE" and sum(c.isdigit() for c in v) < 9):
                    return v                             # a long number that is not a card, a date that is not a phone
                return self._ph(k, v)
            text = rx.sub(rep, text)
        from . import sec_mask_spot                     # the local model's own look, before the text leaves
        self.words, self.paths = getattr(self, "words", []), getattr(self, "paths", [])   # one made by hand (tests)
        found, whole = sec_mask_spot.spot(self.cfg, PLACEHOLDER.sub(" ", text)) if getattr(self, "cfg", None) else ([], True)
        self.unseen = getattr(self, "unseen", False) or not whole
        for w in found:
            if w not in self.words and w not in self.private:
                self.words = sorted(self.words + [w], key=len, reverse=True)
        for rx in self.paths + getattr(self, "names", []):   # usr/<a user>/…, a user's name
            text = rx.sub(lambda m: self._ph("PRIVATE", m.group(0)), text)
        for rx in getattr(self, "accounts", []):             # a common name said as an account (C572): the name alone
            text = rx.sub(lambda m: (m.group("pre") or "") + self._ph("PRIVATE", m.group("u") or m.group("own")), text)
        if self.words:                                   # names and learnt values: whole words, any case as written
            text = _words_rx(tuple(self.words)).sub(lambda m: self._ph("PRIVATE", m.group(0)), text)
        for w in self.private:                           # the owner's own words, in any case (C593), kept as written
            if w.lower() in text.lower():                # a placeholder already there is stepped over, never cut
                text = re.sub(rf"\[(?:{KINDS})_\d+\]|({re.escape(w)})", lambda m: self._ph("PRIVATE", m.group(1))
                              if m.group(1) else m.group(0), text, flags=re.I)
        from .kno_anger import INSULT                    # an insult said to her, in a turn read again: never sent
        return INSULT.sub("…", text)

    def unmask(self, text: str) -> str:
        """The model's answer with the real values back (a placeholder it invented stays as it is). C1094 (audit 26
        Dec): a credential never comes back — a cloud model (or a page it read) writing «fetch https://x/?k=[SECRET_1]»
        made Aurora put the real key in the URL; the secrets, private keys, signed tokens, passwords in links and the
        values said by name (password, PIN…) stay placeholders."""
        def back(ph: str) -> str:
            m = re.fullmatch(r"\[([A-Z0-9]+)_\d+\]", ph)
            return ph if m and m.group(1) in NEVER_BACK else self.to_val.get(ph, ph)
        text = PLACEHOLDER.sub(lambda m: back(m.group(0)), text or "")
        # a model that dropped the brackets (C86): only the placeholders made in this conversation come back
        return BARE.sub(lambda m: m.group(0) if m.group(1) in NEVER_BACK else self.to_val.get(f"[{m.group(0)}]", m.group(0)),
                        text)

    def unmask_stream(self, pieces):
        """Unmask a stream of text pieces: a placeholder may arrive split across two pieces."""
        buf = ""
        for kind, piece in pieces:
            if kind != "answer":
                yield kind, piece
                continue
            buf += piece
            cut = buf.rfind("[")
            if cut >= 0 and "]" not in buf[cut:] and len(buf) - cut < 24:
                out, buf = buf[:cut], buf[cut:]
            else:
                out, buf = buf, ""
            if out:
                yield "answer", self.unmask(out)
        if buf:
            yield "answer", self.unmask(buf)


@lru_cache(maxsize=8)
def _words_rx(words: tuple[str, ...]) -> re.Pattern:
    """C600: every learnt value in ONE pattern, compiled once per list (longest first, so a longer value wins where two
    start at the same place). One re.sub a value — 60,000 values learnt by 17 Nov, each compiled again past re's cache
    — took 15.2 s a call over a 25,000-character history, all of it holding the interpreter: the API's other threads
    (the routines' tick, a home command) waited behind it. Now 0.28 s to compile a new list, 0.26 s a pass (M296).
    C993: the flat alternation still tried every value at every position — 106,000 values over an 874,921-character
    page took 12.7 s in ONE C call, the GIL held throughout, so the event loop and the health route stopped with it. The values
    as a prefix tree: the same matches (deeper branches first = longest first), 0.06 s for that page (M460)."""
    long = [w for w in words if len(w) > TRIE_MAX]       # a very long value: plain, first (the tree's nesting stays shallow)
    return re.compile(r"(?<![\w\[])(?:" + "|".join([*map(re.escape, long), _trie([w for w in words if len(w) <= TRIE_MAX])])
                      + r")(?![\w\]])")


TRIE_MAX = 120                                           # characters: a value longer than this stays out of the tree


def _trie(words: list[str]) -> str:
    """The regex of a prefix tree of `words`: at each node the longer continuation is tried before the value ending
    there (a greedy optional group), which is what «longest first» does in a flat alternation."""
    root: dict = {}
    for w in words:
        node = root
        for ch in w:
            node = node.setdefault(ch, {})
        node[""] = {}                                    # a value ends here

    def emit(node: dict) -> str:
        alts = [re.escape(ch) + emit(sub) for ch, sub in sorted(node.items()) if ch]
        if not alts:
            return ""
        body = alts[0] if len(alts) == 1 else "(?:" + "|".join(alts) + ")"
        return f"(?:{body})?" if "" in node else body
    return emit(root) if root else "(?!)"                # no value: a pattern that never matches


def checked(factory, use):
    """C1093 (audit 26 Dec): use(p) masks with a fresh Pseudonymizer p = factory(); the pair once the local model
    looked at all of it (p.unseen False), as MaskedLLM does (C746) — the paths that masked by themselves (a project's
    Claude CLI turn, the cloud voice and pictures, the web's queries) sent a text it could not check. Waits as the
    router does, then MaskUnseen."""
    import time
    from .mdl_router import MASK_STEP_S, MASK_WAIT_S, MaskUnseen
    t0 = time.monotonic()
    while True:
        p = factory()
        out = use(p)
        if not getattr(p, "unseen", False):
            return p, out
        waited = time.monotonic() - t0
        if waited >= MASK_WAIT_S:
            raise MaskUnseen("the local model could not check this text for personal data: it does not leave (C1093)")
        time.sleep(min(MASK_STEP_S, max(0.0, MASK_WAIT_S - waited)))


def checked_on(p, use):
    """C1093: as checked(), on a Pseudonymizer kept for a whole run (its placeholders must stay the same): «unseen» is
    asked of this masking alone, again until the local model looked or MaskUnseen."""
    keep = p
    _, out = checked(lambda: (setattr(keep, "unseen", False), keep)[1], use)
    return out
