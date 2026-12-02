# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N179 part A (PRED_N179_A 9162f37c): a program's manuals found on this computer and cut by section.

The owner (2 Dec): an ingest «che non fagociti tutto ma che capisca come si utilizza il programma». This module does
the part with no model: where the manuals are (KDE's handbooks, man pages, GNOME's help), and each one cut along its
own sections (a docbook's chapters and sect1/sect2, a man page's .SH), every section with its title and its path in
the manual, and the ones that are not about using the program (credits, licence, installation) marked as such.
Reading only: nothing here runs a program or writes anything.

A docbook is read as data: its DOCTYPE dropped (no external entity is ever resolved, no entity declared by the file
itself is expanded), the KDE entities replaced from kdoctools' own lists (quoted values only), a file named by the
manual included only when it is a plain name in the same folder, one level deep.
"""
from __future__ import annotations

import gzip
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

SLUG = re.compile(r"[a-z0-9][a-z0-9+._-]{0,63}")
DOC_HTML = Path("/usr/share/doc/HTML")
MAN = Path("/usr/share/man")
GNOME_HELP = Path("/usr/share/help")
KDOCTOOLS = Path("/usr/share/kf6/kdoctools/customization")
MAX_FILE = 2 * 1024 * 1024
ENTITY_DECL = re.compile(r'<!ENTITY\s+([A-Za-z][\w.-]*)\s+"([^"]*)"\s*>')
ENTITY_REF = re.compile(r"&([A-Za-z][\w.-]*);")
INCLUDE_DECL = re.compile(r'<!ENTITY\s+([A-Za-z][\w.-]*)\s+SYSTEM\s+"([^"/\\]+\.docbook)"\s*>')
XML_OWN = {"lt", "gt", "amp", "quot", "apos"}
ISO = {"percnt": "%", "copy": "©", "nbsp": " ", "mdash": "—", "ndash": "–", "hellip": "…", "sgr": "σ", "Sgr": "Σ",
       "pi": "π", "times": "×", "divide": "÷", "minus": "−", "plusmn": "±", "deg": "°", "laquo": "«", "raquo": "»",
       "rarr": "→", "larr": "←", "le": "≤", "ge": "≥", "ne": "≠", "infin": "∞", "radic": "√", "sup2": "²",
       "sup3": "³", "frac12": "½", "eacute": "é", "egrave": "è", "agrave": "à", "ograve": "ò", "ugrave": "ù",
       "igrave": "ì", "micro": "µ", "reg": "®", "trade": "™"}      # the ISO ones the handbooks use (no DTD read)
SECTIONS = ("chapter", "sect1", "sect2", "appendix", "preface")
JOINED = {"keycombo": "+", "menuchoice": " › "}         # how a docbook writes a shortcut and a menu path
NOT_USE_IDS = re.compile(r"credit|copyright|licen|^install|acknowledg|authors?$|thanks|ringraz", re.I)
NOT_USE_TITLES = re.compile(r"riconosciment|crediti|licenz|copyright|credits|license|acknowledg|ringraziament|"
                            r"^installazione|compilazione e installazione|^installation|compilation and installation",
                            re.I)                 # Kate's «Estensione di compilazione» is a feature: used, kept


class Refused(ValueError):
    """Said to the admin; nothing read."""


@dataclass
class Source:
    kind: str                      # docbook | man | gnome
    path: Path
    lang: str
    size: int


@dataclass
class Section:
    title: str
    path: list[str]                # manual › chapter › section
    sid: str
    text: str
    use: bool = True               # False: credits, licence, installation (not how the program is used)
    files: list[str] = field(default_factory=list)


def _program(name: str) -> str:
    if not isinstance(name, str) or not SLUG.fullmatch(name) or ".." in name:
        raise Refused(f"not a program's name: {str(name)[:40]!r}")
    return name


def find(program: str, lang: str = "it", doc_html: Path = DOC_HTML, man: Path = MAN,
         gnome: Path = GNOME_HELP) -> list[Source]:
    """The manuals of `program` on this computer, the person's language first, then English."""
    program = _program(program)
    langs = [lang, "en", "C"] if lang not in ("en", "C") else ["en", "C"]
    out: list[Source] = []
    for lg in langs:
        d = doc_html / lg / program
        if (d / "index.docbook").is_file():
            out.append(Source("docbook", d / "index.docbook", lg, _size(d, "*.docbook")))
            break
    for sub in [f"{lang}/man1", "man1"]:
        for ext in (".1.gz", ".1"):
            f = man / sub / f"{program}{ext}"
            if f.is_file():
                out.append(Source("man", f, lang if sub.startswith(lang) else "en", f.stat().st_size))
                break
        else:
            continue
        break
    for lg in langs:
        d = gnome / lg / program
        if d.is_dir():
            out.append(Source("gnome", d, lg, _size(d, "*.page")))
            break
    return out


def _size(d: Path, pattern: str) -> int:
    return sum(f.stat().st_size for f in d.glob(pattern) if f.is_file())


# ---- the docbook ------------------------------------------------------------------------------------------------------
def kde_entities(lang: str = "it", root: Path = KDOCTOOLS) -> dict[str, str]:
    """kdoctools' quoted entities: the general ones, the contributors, then the language's own (they win)."""
    found: dict[str, str] = {}
    files = [root / "entities" / n for n in ("general.entities", "contributor.entities", "l10n.entities")]
    files += [root / lang / n for n in ("lang.entities", "strings.entities", "user.entities")]
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name, value in ENTITY_DECL.findall(text):
            found[name] = value
    return found


def _read(f: Path) -> str:
    if f.is_symlink() or not f.is_file() or f.stat().st_size > MAX_FILE:
        raise Refused(f"{f.name}: not a plain file, or larger than {MAX_FILE // 1024} kB")
    return f.read_text(encoding="utf-8", errors="replace")


def expand(text: str, entities: dict[str, str], includes: dict[str, str]) -> str:
    """Every &name; replaced: an included file's text, kdoctools' value, else the name itself (dots as spaces)."""
    def one(m: re.Match) -> str:
        n = m.group(1)
        if n in XML_OWN:
            return m.group(0)
        if n in includes:
            return includes[n]
        if n in entities:
            return entities[n]
        return ISO.get(n, n.replace(".", " "))
    for _ in range(4):                                  # values name other entities (&kde; inside &kcalc;'s): 4 levels
        new = ENTITY_REF.sub(one, text)
        if new == text:
            break
        text = new
        if len(text) > 4 * MAX_FILE:
            raise Refused("the manual grows past its size once expanded")
    return ENTITY_REF.sub(lambda m: m.group(0) if m.group(1) in XML_OWN else m.group(1).replace(".", " "), text)


def docbook_text(index: Path, entities: dict[str, str]) -> tuple[str, list[str]]:
    """The manual as one XML string with no DOCTYPE, its own files put in place; and those files' names."""
    raw = _read(index)
    head, _, body = raw.partition("]>") if "<!DOCTYPE" in raw else ("", "", raw)
    includes, used = {}, []
    for name, fname in INCLUDE_DECL.findall(head):
        f = index.parent / fname                         # a plain name in the same folder: no / in the regex
        if f.is_file() and not f.is_symlink():
            includes[name] = re.sub(r"<\?xml[^>]*\?>", "", _read(f))
            used.append(fname)
    body = re.sub(r"<\?xml[^>]*\?>", "", body)
    body = re.sub(r"<!DOCTYPE[^>]*>", "", body)
    return expand(body, entities, includes), used


def _flat(node: ET.Element, skip: tuple[str, ...]) -> str:
    """The text of a node, its child sections left out (each is a section of its own); a key combination written
    «Ctrl+R» and a menu path «Modifica › Copia», as the anchoring finds them (kno_manual_anchor)."""
    if node.tag in JOINED:
        bits = [re.sub(r"\s+", " ", _flat(ch, skip)).strip() for ch in node if ch.tag not in skip]
        return JOINED[node.tag].join(b for b in bits if b) + ("" if bits else (node.text or "").strip())
    parts = [node.text or ""]
    for ch in node:
        if ch.tag not in skip:
            parts.append(_flat(ch, skip))
        parts.append(ch.tail or "")
    return "".join(parts)


def _title(node: ET.Element) -> str:
    t = node.find("title")
    return re.sub(r"\s+", " ", "".join(t.itertext())).strip() if t is not None else ""


def docbook_sections(index: Path, lang: str = "it", entities: dict[str, str] | None = None) -> list[Section]:
    text, files = docbook_text(index, entities if entities is not None else kde_entities(lang))
    try:
        book = ET.fromstring(text)
    except ET.ParseError as e:
        raise Refused(f"{index.parent.name}: the manual does not read as XML ({e})") from None
    manual = _title(book.find("bookinfo") or book) or index.parent.name
    out: list[Section] = []

    def walk(node: ET.Element, path: list[str], use: bool) -> None:
        for ch in node:
            if ch.tag in SECTIONS:
                title = _title(ch) or ch.get("id", "")
                own = use and not (NOT_USE_IDS.search(ch.get("id", "")) or NOT_USE_TITLES.search(title))
                body = re.sub(r"[ \t]*\n\s*", "\n", re.sub(r"[ \t]+", " ", _flat(ch, SECTIONS))).strip()
                out.append(Section(title, [*path, title], ch.get("id", ""), body, own, files))
                walk(ch, [*path, title], own)
            elif ch.tag not in ("bookinfo", "title"):
                walk(ch, path, use)
    walk(book, [manual], True)
    return out


def plain_words(index: Path, entities: dict[str, str]) -> list[str]:
    """The docbook's words with every tag removed (what S1 compares the sections against)."""
    text, _ = docbook_text(index, entities)
    text = re.sub(r"<bookinfo>.*?</bookinfo>", " ", text, flags=re.S)
    return re.findall(r"\w+", re.sub(r"<[^>]+>", " ", text))


# ---- the man page -----------------------------------------------------------------------------------------------------
def man_sections(f: Path) -> list[Section]:
    """A man page cut at its .SH headers, the roff requests and font escapes removed."""
    if f.is_symlink() or not f.is_file() or f.stat().st_size > MAX_FILE:
        raise Refused(f"{f.name}: not a plain file")
    data = f.read_bytes()
    raw = (gzip.decompress(data) if f.suffix == ".gz" else data).decode("utf-8", errors="replace")
    name = f.name.split(".")[0]
    out: list[Section] = []
    title, lines = "", []

    def close() -> None:
        if title or lines:
            body = "\n".join(lines).strip()
            use = not NOT_USE_TITLES.search(title) and not re.search(r"AUTHOR|AUTOR|COPYRIGHT|BUGS|SEE ALSO|"
                                                                     r"VEDERE ANCHE|VEDI ANCHE|SEGNALAZIONE", title, re.I)
            out.append(Section(title or name, [name, title or name], title.lower(), body, use))
    for ln in raw.splitlines():
        if ln.startswith(".SH"):
            close()
            title, lines = ln[3:].strip().strip('"'), []
        elif ln.startswith((".\\\"", "'\\\"")):
            continue
        elif ln.startswith("."):
            rest = ln.split(None, 1)[1] if " " in ln else ""
            if ln[:3] in (".B ", ".I ", ".BR", ".IR", ".BI", ".RB", ".IB", ".IP", ".TP"[:3]):
                lines.append(rest.replace('"', ""))
        else:
            lines.append(ln)
    close()
    for s in out:
        s.text = re.sub(r"\\f[BIRP]|\\f\(..|\\&|\\\(..", "", s.text).replace("\\-", "-").replace("\\e", "\\")
    return out


def sections(src: Source, lang: str = "it") -> list[Section]:
    if src.kind == "docbook":
        return docbook_sections(src.path, lang)
    if src.kind == "man":
        return man_sections(src.path)
    raise Refused(f"{src.kind}: not read yet")


def known_programs(library: Path | None = None) -> dict[str, str]:
    """The programs Aurora Desktop's general library launches: name → executable (the only ones --help may run)."""
    import json
    lib = library or Path(__file__).resolve().parents[1] / "desk" / "library"
    out: dict[str, str] = {}
    for f in lib.glob("*/*/*.json"):
        try:
            exe = json.loads(f.read_text(encoding="utf-8"))["program"]["launch"]["exe"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        if isinstance(exe, str) and exe.startswith("/usr/bin/"):
            out[f.parent.name] = exe
    return out


def help_text(program: str, known: dict[str, str], run=None, timeout: float = 5.0) -> str:
    """`<program> --help`, only for a program of the library (never an executable named by a page or a person),
    with no display, no network variables and a clean environment; its output read as data."""
    import subprocess
    program = _program(program)
    if program not in known:
        raise Refused(f"{program}: not among the programs Aurora Desktop knows; --help is not run")
    run = run or subprocess.run
    p = run([known[program], "--help"], capture_output=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "QT_QPA_PLATFORM": "offscreen"})
    return (p.stdout or b"")[:MAX_FILE].decode("utf-8", errors="replace")
