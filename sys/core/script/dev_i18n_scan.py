# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Where Aurora still speaks Italian to an English reader: the WebUI's literals, its two tables, the server's sentences.

    python sys/core/script/dev_i18n_scan.py            # counts by category; --list prints every hit

(a) the WebUI's JavaScript: every string literal outside comments (template pieces between ${…} one by one, regex
    literals skipped) that holds an accented letter or a word of WORDS standing alone (not part of a CSS class, an
    i18n key, a path or a URL);
(b) the tables it_IT.json / en_US.json: keys in one only, placeholders ({name}) that differ, English values that read
    Italian;
(c) the server (aurora/, local/ and the tests left out): Italian string constants outside a two-language choice — a
    call of _t/say, a dict with an "en" key, a NAME_IT with its NAME_EN — that are not regexes nor the model's prompts
    (by their variable's name). A scan, not a proof: a hit is a candidate, sorted by hand in docs/local/I18N_sweep.md.
The test (tests/test_i18n_guard.py) holds (a) and (b) to zero outside its allow-list.
"""
from __future__ import annotations

import ast
import collections
import json
import re
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[1]
WEB = CORE / "webui"

# Italian words that are not English words nor common identifiers (a dictionary made from it_IT.json's values: the
# words used at least 8 times there and never in en_US.json, the ambiguous ones taken out — per, come, data, file…)
WORDS = frozenset("""il della delle dello degli dei del nel nella nelle negli nei sul sulla sulle sui dal dalla dalle dai
agli alla alle allo che non con una uno sono anche questo questa questi queste quello quella quelli quelle nessun
nessuna nessuno ancora già più può perché dove quando tutto tutti tutte ogni sarà essere stato stata fatto salva
salvato salvata elimina eliminare annulla chiudi apri aggiungi nuovo nuova nuovi nuove cerca errore impossibile
attendi caricamento oggi ieri domani adesso settimana mese giorno giorni minuti secondi utente utenti impostazioni
pagina pagine scegli scrivi invia inviato inviati conferma vuoi sicuro niente qualcosa prima dopo sempre mai fra
senza sotto sopra dentro fuori attivo attiva spento spenta acceso accesa nome cartella leggi modifica aggiorna
riprova disponibile pronto pronta fallito fallita riuscito riuscita chiave codice tuo tua tuoi suo sua suoi sue
rete dati macchina risposta dispositivo dispositivi voce guida prova poi resta progetto progetti fonti copia notte
casa telefono servizi servizio parte amministratore usa legge serve notifiche notifica documenti documento sicurezza
restano passo accesso fino certificato volta verso scheda altri altra altre altro puoi crea viene passi testo
stato modifiche scrive risponde memoria installazione modelli modello domanda domande ferma ultimo ultima
ultimi ultime aspetta comando comandi collega lavoro incidenti esce indirizzi fase passaggi valore lettura azioni
tocca parole chiedi strumenti agenti vede scarica collegato dice valori vuoto controllo gruppo programma stampante
ripristino blocchi conoscenza misurato premi propone quanto almeno prepara cielo luci oppure chiavi massimo scelto
automatico controlla corso terminale mostra hai risposte loro subito manca applica finché deve pacchetto ognuno
stelle riga così regola vengono storia ciò tiene livello mascherato pausa limite salute batteria autonomia arriva
modalità impara chiede togli apre togliere profilo firma immagini verifica sogni stesso conversazione fare ombra
blocco difesa elenco conversazioni attesa approvazione installa spunta uscita vedi scelta obiettivo carica immagine
ricordi configurazione collegamenti regole giro torna resoconto né scena insieme controlli cestino numeri avanti
brani uscite sequenza sceglie aperto installata leggo percorso importa volte nomi cui servono righe guarda
richiesta quale movimento calendario persone trovato musica messaggio minimo carico approvazioni esterno indietro
pubblicare bene primo raggiungibile connessioni avviso compare fornitore copiato diventa ordine proposte
medico manuale verificata avviato sistema ripristina vanno limiti icona invio aggiornamenti blocca avvisa condivisi
mascherati connessione attivi vista installato condiviso sito quali gira circa luce stampa stanotte scala lascia
menù eventi lingua attività chiuso letto intero numero sogno totale azione spegni collegata qualche libera altrimenti
cambiare mappa esempio avvia troppo meno campo inventario manuali prossimo sì fonte leggere consigliato avvisi
pensiero ricordo nulla sé provato accendi pubblica entro spegnere privati frase pubblicato arrivano novità allarmi
allarme schermo creato ragiona sessione usare barra possono permesso vedere usano filtro chiamate caratteri
ricevuti gg dell nell sull dall un di la le da si ha ho""".split())
ACCENT = re.compile(r"[àèìòùÀÈÌÒÙé](?![a-z]*(?:ais|ol|ês))")     # not Français, Español, Português
TOKEN = re.compile(r"(?<![\w\-./#$:@'])[A-Za-zÀ-ÿ]+(?![\w\-/(=.@#]|\.\w|:\S)")


def italian(text: str) -> bool:
    """An accented letter, or one word of WORDS standing alone."""
    return bool(ACCENT.search(text)) or any(w.lower() in WORDS for w in TOKEN.findall(text))


# --- (a) the WebUI's JavaScript ----------------------------------------------------------------------------------
_AFTER = set("(,=:[!&|?{};+-*%<>~^")


def literals(src: str) -> list[tuple[int, str, str]]:
    """(line, kind, text) of every string literal outside comments: kind ' " or ` (a template's pieces between ${…}
    one by one) or / (a regex literal). A small tokenizer, enough for this code base's JavaScript."""
    out: list[tuple[int, str, str]] = []
    i, n, line, depth = 0, len(src), 1, 0
    stack: list[int] = []                    # the brace depth at which each open ${ returns to its template
    prev = ""                                # what came before: may a '/' start a regex here?
    while i < n:
        c = src[i]
        if c == "\n":
            line += 1
            i += 1
            continue
        if c in " \t\r":
            i += 1
            continue
        if src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
            continue
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            line += src.count("\n", i, j)
            i = j
            continue
        if c in "'\"":
            j, buf, start = i + 1, [], line
            while j < n and src[j] != c:
                if src[j] == "\\":
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                line += src[j] == "\n"
                buf.append(src[j])
                j += 1
            out.append((start, c, "".join(buf)))
            i, prev = j + 1, "x"
            continue
        if c == "`" or (c == "}" and stack and stack[-1] == depth):
            if c == "}":
                stack.pop()
                depth -= 1
            j, buf, start = i + 1, [], line
            while j < n and src[j] != "`" and not src.startswith("${", j):
                if src[j] == "\\":
                    buf.append(src[j:j + 2])
                    j += 2
                    continue
                line += src[j] == "\n"
                buf.append(src[j])
                j += 1
            out.append((start, "`", "".join(buf)))
            if j < n and src[j] == "`":
                i, prev = j + 1, "x"
            else:
                depth += 1
                stack.append(depth)
                i, prev = j + 2, "{"
            continue
        if c == "/" and (prev == "" or prev in _AFTER or prev in ("return", "typeof", "case", "=>")):
            j, cls = i + 1, False
            while j < n and src[j] != "\n":
                if src[j] == "\\":
                    j += 2
                    continue
                if src[j] == "[":
                    cls = True
                elif src[j] == "]":
                    cls = False
                elif src[j] == "/" and not cls:
                    break
                j += 1
            out.append((line, "/", src[i + 1:j]))
            j += 1
            while j < n and src[j].isalpha():
                j += 1
            i, prev = j, "x"
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
        m = re.match(r"[A-Za-z_$][\w$]*|\d[\w.]*", src[i:i + 64])
        if m:
            prev = m.group(0) if m.group(0) in ("return", "typeof", "case") else "x"
            i += len(m.group(0))
            continue
        if src.startswith("=>", i):
            prev = "=>"
            i += 2
            continue
        prev = "x" if c in ")]" else c
        i += 1
    return out


def js_files() -> list[Path]:
    return sorted(f for f in WEB.rglob("*.js") if "vendor" not in f.relative_to(WEB).parts)


def js_hits() -> list[tuple[str, int, str]]:
    """(file relative to webui/, line, literal) for every Italian-looking literal of the WebUI's JavaScript."""
    out = []
    for f in js_files():
        for ln, kind, s in literals(f.read_text(encoding="utf-8")):
            if kind != "/" and italian(s):
                out.append((str(f.relative_to(WEB)), ln, s))
    return out


def html_hits() -> list[tuple[str, int, str]]:
    """Text and user-facing attributes of the pages (index.html) that read Italian."""
    out = []
    for f in sorted(WEB.glob("*.html")):
        src = f.read_text(encoding="utf-8")
        bare = re.sub(r"<script.*?</script>|<style.*?</style>|<!--.*?-->", lambda m: "\n" * m.group(0).count("\n"),
                      src, flags=re.S)
        for m in re.finditer(r">([^<>]+)<|(?:title|placeholder|aria-label|alt)=\"([^\"]*)\"", bare):
            s = m.group(1) or m.group(2) or ""
            if italian(s):
                out.append((f.name, bare.count("\n", 0, m.start()) + 1, s.strip()))
    return out


# --- (b) the two tables ------------------------------------------------------------------------------------------
def tables() -> tuple[dict, dict]:
    it = json.loads((WEB / "i18n/it_IT.json").read_text(encoding="utf-8"))
    en = json.loads((WEB / "i18n/en_US.json").read_text(encoding="utf-8"))
    return it, en


def table_problems(it: dict, en: dict) -> dict[str, list]:
    places = lambda s: sorted(re.findall(r"\{\w+\}", s))
    both = set(it) & set(en)
    return {"only_it": sorted(set(it) - set(en)), "only_en": sorted(set(en) - set(it)),
            "placeholders": sorted(k for k in both if places(it[k]) != places(en[k])),
            "en_reads_italian": sorted(k for k in both if italian(en[k]))}


# --- (c) the server's Python -------------------------------------------------------------------------------------
REGEX = re.compile(r"\\[sbwdS]|\(\?|\[\^|^\^|\$$")
REGEX_CALLS = {"compile", "search", "match", "fullmatch", "sub", "findall", "split", "finditer"}
PAIR_CALLS = {"_t", "say", "_say", "tr", "_two", "pick", "_lang", "_s", "_row", "_line", "_safe", "tell"}
PROMPT_NAME = re.compile(r"PROMPT|^SYS|_SYS|INSTR|RULE|SYSTEM|ASK|STOP|WORDS|_RX|^RX|PATTERN|TEMPLATE", re.I)


def _name(f) -> str:
    return f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")


def _keys(d: ast.Dict) -> set:
    """A dict's constant keys, and the parts of its tuple keys ({("future", "en"): …})."""
    out = set()
    for k in d.keys:
        for c in (k.elts if isinstance(k, ast.Tuple) else [k]):
            if isinstance(c, ast.Constant):
                out.add(c.value)
    return out


def _text(node) -> str | None:
    """A string constant's text, an f-string's fixed pieces; None for anything else."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(v.value for v in node.values if isinstance(v, ast.Constant))
    return None


def _english(node) -> bool:
    s = _text(node)
    return s is not None and not italian(s) and len(re.findall(r"[A-Za-z]{2,}", s)) >= 1


def _other_is_english(ifexp: ast.IfExp, child) -> bool:
    other = ifexp.orelse if child is ifexp.body else ifexp.body
    return _english(other)


def _pair_in(tup: ast.Tuple, child) -> bool:
    """The Italian element has an English sentence (two words or more) right beside it."""
    i = next((k for k, e in enumerate(tup.elts) if e is child), None)
    if i is None:
        return False
    near = [tup.elts[k] for k in (i - 1, i + 1) if 0 <= k < len(tup.elts)]
    return any(_english(e) and len(re.findall(r"[A-Za-z]{2,}", _text(e))) >= 2 for e in near)


def py_hits(root: Path | None = None) -> list[tuple[str, int, str]]:
    """(module relative to aurora/, line, constant) for every Italian-only candidate of the server."""
    root = root or CORE / "aurora"
    out = []
    for f in sorted(root.rglob("*.py")):
        if "local" in f.relative_to(root).parts:          # an installation's own extensions: not the product's
            continue
        src = f.read_text(encoding="utf-8")
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        parents = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        docs = {n.body[0].value for n in ast.walk(tree)
                if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for n in ast.walk(tree):
            if not (isinstance(n, ast.Constant) and isinstance(n.value, str)) or n in docs or not italian(n.value):
                continue
            if REGEX.search(n.value):
                continue
            p, covered, child = parents.get(n), False, n
            while p is not None:
                if isinstance(p, ast.IfExp) and child is not p.test and _other_is_english(p, child):
                    covered = True                                   # en if english else it
                    break
                if isinstance(p, ast.Tuple) and _pair_in(p, child):
                    covered = True                                   # ("…italiano…", "…English…") side by side
                    break
                if isinstance(p, (ast.JoinedStr, ast.BinOp, ast.Tuple, ast.List, ast.Set, ast.IfExp, ast.keyword,
                                  ast.FormattedValue, ast.Dict, ast.Subscript)):
                    if isinstance(p, ast.Dict) and {"en", "en_US"} & _keys(p):
                        covered = True
                        break
                    p, child = parents.get(p), p
                    continue
                if isinstance(p, ast.Call) and _name(p.func) in PAIR_CALLS | REGEX_CALLS:
                    covered = True
                if isinstance(p, (ast.Assign, ast.AnnAssign)):
                    tg = p.targets[0] if isinstance(p, ast.Assign) else p.target
                    nm = getattr(tg, "id", getattr(tg, "attr", "")) or ""
                    covered = (bool(PROMPT_NAME.search(nm)) or f"{nm}_EN" in src
                               or (nm.endswith("_IT") and nm[:-3] + "_EN" in src))
                break
            if not covered:
                out.append((str(f.relative_to(root)), n.lineno, n.value))
    return out


def main(argv: list[str]) -> int:
    show = "--list" in argv
    js, html = js_hits(), html_hits()
    it, en = tables()
    tp = table_problems(it, en)
    py = py_hits()
    print(f"(a) WebUI JS literals: {len(js)} in {len({f for f, _, _ in js})} files; HTML: {len(html)}")
    print(f"(b) tables: {len(it)} it / {len(en)} en keys; " + ", ".join(f"{k} {len(v)}" for k, v in tp.items()))
    per = collections.Counter(f for f, _, _ in py)
    print(f"(c) server candidates: {len(py)} in {len(per)} modules")
    if show:
        for f, ln, s in js + html:
            print(f"  a {f}:{ln} {s[:100]!r}")
        for k, v in tp.items():
            for key in v:
                print(f"  b {k} {key}")
        for f, ln, s in py:
            print(f"  c {f}:{ln} {s[:100]!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
