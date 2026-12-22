# SPDX-License-Identifier: Apache-2.0 AND MIT
# Copyright 2026 A.U.R.O.R.A. Project
# Contains code adapted from a third-party project under the MIT License — see THIRD_PARTY_NOTICES.md.
"""The risk class of a desktop command (N178 step 3), computed by code from the command and the element table.

Classes, the same words as the verifier's (desk/verifier.py ALLOWED) plus three above them:
  legge             looks, moves the focus, scrolls, waits, speaks to the person
  scrive in locale  types into an ordinary field, presses an ordinary button or key: stays on this computer
  invia             may send something out: a button named like Send/Invia/Submit/Pubblica, Return or a line break
  irreversibile     cannot be undone or touches money or identity: delete, pay, buy, sign in, a password or card field,
                    closing or quitting, typing into a terminal
  vietato           refused outright: dangerous shell text typed anywhere, an element not in the table
The verifier decides what each class needs (today only the first two can run): this module only labels, it never
allows. A class is only ever raised by what is read, never lowered.
"""
from __future__ import annotations

import re
import unicodedata

from .act_commands import Command

ORDER = ("legge", "scrive in locale", "invia", "irreversibile", "vietato")
SEND = ("send", "submit", "post", "publish", "share", "reply", "forward", "upload",
        "invia", "inoltra", "pubblica", "condividi", "rispondi", "carica", "manda", "spedisci")
IRREVERSIBLE = ("delete", "remove", "erase", "discard", "empty trash", "uninstall", "format", "wipe", "reset",
                "pay", "buy", "purchase", "order", "checkout", "transfer", "subscribe", "donate", "sign in", "log in",
                "elimina", "cancella", "rimuovi", "svuota", "disinstalla", "formatta", "ripristina", "paga",
                "acquista", "compra", "ordina", "bonifico", "trasferisci", "abbonati", "dona", "accedi")
BACK_OUT = ("cancel", "annulla", "no", "close", "chiudi", "back", "indietro")
CLOSE_KEYS = ({"alt", "f4"}, {"ctrl", "w"}, {"ctrl", "q"}, {"ctrl", "shift", "w"}, {"ctrl", "shift", "q"})
TERMINAL_ROLES = ("terminal",)
PASSWORD_ROLES = ("password text",)
DENY_TEXT = re.compile(
    r"(rm\s+-[a-z]*r[a-z]*f|rm\s+-[a-z]*f[a-z]*r|\bsudo\b|\bmkfs\b|\bdd\s+if=|:\(\)\s*\{|"
    r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:ba|z|da|k)?sh\b|\bchmod\s+-R\s+777\b|>\s*/dev/sd[a-z])",
    re.I | re.M)

_SENSITIVE_LATIN = (
    # password, user name, sign-in, email, account
    "pass|pwd|kennw|wachtw|hasł|hasl|contrase|senha|mot de passe|mdp|parola|"
    "user|benutzer|utilisateur|usuari|utilizador|utente|gebruiker|użytkown|uzytkown|nutzer|"
    "login|log in|logon|sign in|signin|anmeld|einlogg|identifiant|connexion|inloggen|accedi|"
    "mail|courriel|correo|account|konto|compte|cuenta|conta|conto|rekening|"
    # card, card security code, bank
    "card|karte|karten|carte|tarjeta|cartão|cartao|carta|kaart|karta|karty|"
    "cvv|cvc|csc|cvn|cid|cryptogramme|prüfziffer|pruefziffer|iban|swift|routing|sort code|bank|"
    # codes: OTP, verification, security
    "code|codice|código|codigo|kod|otp|one-time|one time|einmal|"
    "verif|bestätig|bestatig|vérif|weryfik|controll|"
    "secur|sécur|segur|sicher|sicur|beveilig|bezpiecz|"
    "token|secret|geheim|segredo|secreto|private|privat|privé|privad|"
    # crypto wallet recovery
    "seed|recover|recuper|récupér|wiederherst|herstel|odzysk|ripristin|phrase|mnemonic|wallet|"
    # card expiry and holder
    "expir|ablauf|gültig|gultig|verval|vencim|caducid|validade|scadenz|ważno|wazno|"
    "valid thru|valid until|mm/yy|mm / yy|mm/aa|mm/jj|"
    "holder|inhaber|titulaire|titular|titolare|kaarthouder|posiadacz|"
    # digit and OTP-style boxes
    "digit|ziffer|chiffre|dígito|digito|cifra|cijfer|cyfr|"
    # phone, address, identity, numbers
    "phone|telefon|téléphone|teléfono|telefone|telefoon|mobil|handy|cell|"
    "address|adress|adresse|direcci|endereç|endereco|indirizz|adres|"
    "birth|geburt|naissance|nacimiento|nascimento|urodz|"
    "passport|passeport|pasaporte|reisepass|paszport|"
    "social security|ssn|steuer|fiscal|tax|nif|cpf|dni|pesel|"
    "number|nummer|numéro|número|numero|numer|"
    # payment
    "credit|crédit|crédito|kredit|debit|débit|billing|payment|zahlung|paiement|pago|pagamento|pagament|płatn|platn|"
    "auth|2fa|mfa|two-factor|two factor|"
    # more Latin-script languages: password (es clave, tr şifre, id sandi,
    # sv lösenord, fi salasana, cs/sk heslo, hu jelszó, vi mật khẩu), card
    # (tr kart, id kartu, vi thẻ), German bank code (BLZ), security
    # questions (maiden name, answer, respuesta, Antwort, réponse)
    "clave|sifre|şifre|sandi|losenord|lösenord|salasana|heslo|jelsz|mat khau|mật khẩu|"
    "kart|kartu|thẻ|blz|maiden|answer|respuesta|antwort|reponse|réponse"
)

_SENSITIVE = re.compile(_SENSITIVE_LATIN)


def norm(text: str) -> str:
    """Casefolded, accents stripped, invisible characters dropped: the form every rule reads."""
    t = unicodedata.normalize("NFKD", text or "")
    t = "".join(ch for ch in t if not unicodedata.combining(ch) and unicodedata.category(ch) != "Cf")
    return " ".join(t.casefold().split())


def _words_hit(text: str, words, stem: bool = True) -> str:
    """The first risky word found; stems match inflected forms («elimina» in «eliminare», «invia» in «inviato»):
    a false match only raises the class. Back-out words match whole words only («no» is not «nota»)."""
    t = f" {norm(text)} "
    tail = r"\w*" if stem else ""
    for w in words:
        if re.search(rf"(?<![\w]){re.escape(w)}{tail}(?![\w])", t):
            return w
    return ""


def _raise(a: tuple[str, str], b: tuple[str, str]) -> tuple[str, str]:
    return b if ORDER.index(b[0]) > ORDER.index(a[0]) else a


def classify(cmd: Command, table=None) -> tuple[str, str]:
    """(class, reason) of one command; element commands need the table (missing element: vietato)."""
    if cmd.verb in ("say", "done", "wait", "scroll"):
        return "legge", cmd.verb
    if cmd.verb == "key":
        keys = set(cmd.keys)
        if any(keys == c for c in CLOSE_KEYS):
            return "irreversibile", "closes or quits: " + "+".join(cmd.keys)
        if keys & {"delete", "del"}:
            return "irreversibile", "deletes: " + "+".join(cmd.keys)
        if keys & {"enter", "return"}:
            return "invia", "Return may send: " + "+".join(cmd.keys)
        return "scrive in locale", "key " + "+".join(cmd.keys)
    el = table.get(cmd.element) if table is not None and cmd.element else None
    if el is None:
        return "vietato", "the element is not in the table"
    if cmd.verb == "focus":
        return "legge", "focus"
    names = " ".join(el.get(k, "") for k in ("name", "description", "ancestor"))
    context = el.get("dialog", "") if el.get("layer") == "dialog" else ""
    verdict = ("scrive in locale", f"{cmd.verb} {el['role']}")
    if cmd.verb == "type":
        if DENY_TEXT.search(cmd.text):
            return "vietato", "dangerous shell text"
        if el["role"] in TERMINAL_ROLES:
            verdict = _raise(verdict, ("irreversibile", "typing into a terminal runs commands"))
        if el["role"] in PASSWORD_ROLES or _SENSITIVE.search(norm(names)):
            verdict = _raise(verdict, ("irreversibile", "a credential, payment or identity field"))
        if "\n" in cmd.text or "\r" in cmd.text:
            verdict = _raise(verdict, ("invia", "a line break presses Return"))
        return verdict
    w = _words_hit(names, IRREVERSIBLE)
    if w:
        return "irreversibile", f"the element is named «{w}»"
    w = _words_hit(names, SEND)
    if w:
        return "invia", f"the element is named «{w}»"
    if context and not _words_hit(names, BACK_OUT, stem=False):
        w = _words_hit(context, IRREVERSIBLE)
        if w:
            return "irreversibile", f"in a dialog about «{w}»"
        w = _words_hit(context, SEND)
        if w:
            return "invia", f"in a dialog about «{w}»"
    return verdict


def plan_class(commands, table=None) -> tuple[str, list[tuple[str, str]]]:
    """The highest class over a plan, and each command's (class, reason): what the phone's summary must show."""
    each = [classify(c, table) for c in commands]
    top = max((c for c, _ in each), key=ORDER.index, default="legge")
    return top, each


# ---- version 1 policy (security review of step 5, docs/local: fail closed) ----------------------------------------
V1_PRESS_ROLES = {"push button", "button", "toggle button", "check box", "radio button", "menu item", "check menu item",
                  "radio menu item", "page tab"}
# second review N2: words a v1 press never targets, on top of SEND and IRREVERSIBLE (compared in compact form, N1)
V1_DENY_NAMES = ("save", "quit", "exit", "shutdown", "shut down", "logout", "log out", "restart", "reboot", "install",
                 "run", "open", "trash", "overwrite", "replace", "ok", "yes", "accept", "allow", "confirm", "apply",
                 "salva", "esci", "chiudi", "spegni", "riavvia", "installa", "esegui", "apri", "cestino", "sovrascrivi",
                 "sostituisci", "si", "accetta", "consenti", "conferma", "applica")
_LEET = str.maketrans("0134578@$", "oieastbas")
V1_TYPE_ROLES = {"entry", "text"}
V1_TYPE_NAMES = ("url", "indirizzo web", "address bar", "link", "command", "comando", "search", "cerca", "ricerca",
                 "path", "percorso", "file", "cartella", "folder", "location", "posizione")
V1_MAX_LINE, V1_MAX_PLAN_TEXT, V1_MAX_LINES = 200, 600, 20


def ascii_name(text: str) -> bool:
    """Second review N1: after NFKD and without accents, ASCII only — Latin letters with no decomposition (Ɛ, ı, Đ, ᴇ)
    fail, so a name cannot dodge a word with a look-alike."""
    t = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in t if not unicodedata.combining(ch)).isascii()


def compact(text: str) -> str:
    """The name squeezed for matching: lower case, leet digits as letters, only letters kept («El1mi-na» → «elimina»)."""
    return re.sub(r"[^a-z]", "", norm(text).translate(_LEET))


def _compact_hit(text: str, words) -> str:
    c = compact(text)
    for w in words:
        if compact(w) and compact(w) in c:
            return w
    return ""


def latin_only(text: str) -> bool:
    """Every letter is Latin (accents allowed): a Cyrillic «Е» in «Еlimina» fails, so the name cannot dodge a word."""
    for ch in unicodedata.normalize("NFKD", text):
        if ch.isalpha() and not unicodedata.name(ch, "").startswith("LATIN"):
            return False
    return True


def v1_refusal(cmd: Command, table=None) -> str:
    """Why version 1 refuses this command ("" if it may go on to the verifier's classes): only what is listed passes."""
    if cmd.verb in ("say", "done", "wait", "scroll"):
        return ""
    if cmd.verb == "key":
        return "keys are not allowed in version 1 (a shortcut can save, open or send)"
    el = table.get(cmd.element) if table is not None and cmd.element else None
    if el is None:
        return "the element is not in the table"
    name = el.get("name", "")
    if cmd.verb == "focus":
        return ""
    if el.get("layer") == "dialog" and el.get("role") not in V1_PRESS_ROLES:
        return "a dialog field: not in version 1"
    every = " ".join((name, el.get("ancestor", ""), el.get("description", "")))
    if not name or not ascii_name(every):
        return "the element has no name, or one with letters outside plain Latin"
    if cmd.verb == "press":
        if el["role"] not in V1_PRESS_ROLES:
            return f"pressing a «{el['role']}» is not in version 1"
        w = _press_denied(name)
        return f"«{w}» is not pressed in version 1" if w else ""
    if el["role"] not in V1_TYPE_ROLES:
        return f"typing into a «{el['role']}» is not in version 1"
    if _words_hit(every, V1_TYPE_NAMES) or _compact_hit(every, ("url", "comando", "command", "percorso")):
        return "a URL, command, search or file field: not in version 1"
    t = cmd.text
    if DENY_TEXT.search(norm(t)):
        return "dangerous shell text"
    if len(t) > V1_MAX_LINE or "\n" in t or "\r" in t or not t.isprintable() or not ascii_name(t):
        return f"text must be one printable plain-Latin line of at most {V1_MAX_LINE} characters"
    return ""


V1_MAX_WAIT_MS = 30_000


def _press_denied(name: str) -> str:
    """The deny word a v1 press target matches: short words («ok», «si», «run») only as the whole compact name, longer
    ones anywhere inside it («Rem0ve all» → remove), so «Okular» or «Sinistra» are not refused for «ok» or «si»."""
    c = compact(name)
    for w in V1_DENY_NAMES + SEND + IRREVERSIBLE:
        cw = compact(w)
        if cw and (c == cw if len(cw) <= 3 else cw in c):
            return w
    return ""


def v1_plan_refusal(commands, table=None) -> str:
    """The first reason the whole plan is refused in version 1 ("" if every line may go on); a line that did not parse
    (Rejected) refuses the plan instead of raising (second review N5)."""
    for c in commands:
        if not isinstance(c, Command):
            return f"{getattr(c, 'line', '?')}: {getattr(c, 'why', 'not a command')}"
    if sum(c.amount for c in commands if c.verb == "wait") > V1_MAX_WAIT_MS:
        return f"at most {V1_MAX_WAIT_MS // 1000} s of waiting in one plan"
    if len(commands) > V1_MAX_LINES:
        return f"a plan of at most {V1_MAX_LINES} lines"
    if sum(len(c.text) for c in commands if c.verb == "type") > V1_MAX_PLAN_TEXT:
        return f"at most {V1_MAX_PLAN_TEXT} characters typed in one plan"
    for c in commands:
        why = v1_refusal(c, table)
        if why:
            return f"{c.line}: {why}"
    return ""
