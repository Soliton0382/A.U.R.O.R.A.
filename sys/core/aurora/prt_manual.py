# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📘 The printer's manual, read by Aurora for its maintenance (owner, 28 Dec: «fare proprio la parte link al manuale
così aurora lo scarica e si crea… la sua manutenzione basata sul manuale»).

    set_url(cfg, user, pid, url)          the manual's link (https, a public address: net_public)
    read(cfg, user, pid, llm)             downloads it, takes its text (pdftotext; OCR with tesseract when the pages are
                                          pictures), keeps the maintenance passages, asks the local model for checks
    accept(cfg, user, pid, driver, keys)  the chosen proposals become the printer's own checks (prt_maint)

Law 1 kept: an interval is kept only when the passage it comes from states it in hours or prints (a number and the
unit in the quoted words); «regularly», «as needed» stay without one — the user sets it. Every proposal carries the
manual's own words and page. The PDF is kept under the user's 3D models folder (`.manuals/`, skipped by the backup with
the folder) — it can be downloaded again.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from . import sys_config

MOST_BYTES = 80 * 1024 * 1024
MOST_PAGES = 80
OCR_DPI = 150
OCR_SIDE = 2500                     # C1162: a page's longer side at most, in pixels (A4 at 150 dpi: 1754)
MOST_TEXT = 4 << 20                 # C1162: text read from a manual, at most
TOOL_MEMORY = 2 << 30               # C1162: address space of pdftotext, pdftoppm, tesseract
TOOL_FILE = 64 << 20                # C1162: any file they write
KEYWORDS = re.compile(r"\b(maint\w*|clean\w*|lubric\w*|greas\w*|oil\w*|inspect\w*|replac\w*|fan|fans|belt\w*|nozzle|"
                      r"lead screw|shaft\w*|wipe|dust|tension\w*|every|regular\w*|hours?)\b", re.I)
INTERVAL = re.compile(r"\b(\d{1,5})\s*(?:-|to)?\s*(?:\d{1,5}\s*)?(hours?|hrs?|h|prints?)\b", re.I)
KEY = re.compile(r"[a-z0-9_]{2,30}")
SETUP = re.compile(r"\b(unbox\w*|install\w*|(?<!lead )screws?|allen ?key|unlock\w*|foam|packag\w*)\b", re.I)   # assembly, not upkeep
_busy: set[tuple] = set()
_lock = threading.Lock()
_one = threading.Semaphore(1)       # C1162: one read at a time on the machine, whoever asks


class Invalid(ValueError):
    """A link or a choice not accepted."""


def _dir(cfg: sys_config.Config, user: str | None) -> Path:
    from . import prt_library
    d = prt_library.folder(cfg, user) / ".manuals"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _state(cfg, user, pid) -> dict:
    from . import prt_maint
    with prt_maint._lock:
        return dict(prt_maint._printer(prt_maint._load(cfg, user), pid).get("manual") or {})


def _put(cfg, user, pid, **kw) -> dict:
    from . import prt_maint
    with prt_maint._lock:
        d = prt_maint._load(cfg, user)
        m = prt_maint._printer(d, pid).setdefault("manual", {})
        m.update(kw)
        prt_maint._save(cfg, user, d)
        return dict(m)


def state(cfg: sys_config.Config, user: str | None, pid: str) -> dict:
    m = _state(cfg, user, pid)
    m["reading"] = (user, pid) in _busy
    return m


def set_url(cfg: sys_config.Config, user: str | None, pid: str, url) -> dict:
    from . import net_public
    url = str(url or "").strip()
    if not url:
        return _put(cfg, user, pid, url="", proposals=[], status="", error="")
    if len(url) > 1000 or not url.startswith("https://"):
        raise Invalid("the manual's link: an https:// address")
    try:
        net_public.check(url)                                  # never this machine nor the LAN
    except net_public.Refused as e:
        raise Invalid(str(e)) from None
    return _put(cfg, user, pid, url=url, status="", error="", proposals=[])


# ---- the text ----
def pages_text(pdf: Path, ocr: bool = True) -> list[str]:
    """One text per page: the PDF's own text, else (pages that are pictures) tesseract's reading."""
    with tempfile.TemporaryDirectory() as tmp:
        txt = Path(tmp) / "all.txt"                     # C1162: to a file under RLIMIT_FSIZE, not into our memory
        _tool(["pdftotext", "-layout", "-l", str(MOST_PAGES), str(pdf), str(txt)], 120)
        try:
            with open(txt, "rb") as f:
                out = f.read(MOST_TEXT).decode("utf-8", "replace")
        except OSError:
            out = ""
    pages = out.split("\f")
    if sum(len(p.split()) for p in pages) >= 30 * max(1, len(pages) - 1) or not ocr or not shutil.which("tesseract"):
        return pages
    with tempfile.TemporaryDirectory() as tmp:
        # C1162: -scale-to caps each page's longer side (a 200-inch page at 150 dpi would be 30 000 px square)
        _tool(["pdftoppm", "-r", str(OCR_DPI), "-scale-to", str(OCR_SIDE), "-l", str(MOST_PAGES), "-png", str(pdf),
               f"{tmp}/p"], 600)
        texts = []
        for png in sorted(Path(tmp).glob("p-*.png")):
            texts.append(_tool(["tesseract", str(png), "-", "-l", "eng"], 120, out=True)[:MOST_TEXT // MOST_PAGES])
    return texts


def _limits() -> None:
    import resource
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_AS, (TOOL_MEMORY, TOOL_MEMORY))
    resource.setrlimit(resource.RLIMIT_FSIZE, (TOOL_FILE, TOOL_FILE))


def _tool(cmd: list[str], timeout: int, out: bool = False) -> str:
    """One of poppler's or tesseract's programs under a memory and file ceiling (C1162), one thread for tesseract."""
    import os
    env = {**os.environ, "OMP_THREAD_LIMIT": "1"}
    r = subprocess.run(cmd, stdout=subprocess.PIPE if out else subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=timeout, check=False, env=env, preexec_fn=_limits if os.name == "posix" else None)
    return r.stdout.decode("utf-8", "replace") if out else ""


def passages(pages: list[str], most: int = 40) -> list[dict]:
    """The paragraphs that speak of maintenance: {page, text}, at most `most`."""
    out = []
    for n, page in enumerate(pages, 1):
        for para in re.split(r"\n\s*\n", page):
            t = " ".join(para.split())
            if 25 <= len(t) <= 900 and len(KEYWORDS.findall(t)) >= 1 and re.search(
                    r"maint|clean|lubric|greas|\boil\b|inspect|replac|\bwipe\b|\bdust\b", t, re.I) and not SETUP.search(t):
                out.append({"page": n, "text": t})
    return out[:most]


PROMPT = """Below are passages of a 3D printer's user manual about maintenance, each with its page.
List the maintenance checks they ask for, as a JSON array, one object per check:
{"key": a short snake_case id, "it": the check in Italian (a few words), "en": the check in English (a few words),
 "how_it": how to do it in Italian (one sentence, from the passage), "how_en": the same in English,
 "page": the page number, "quote": the passage's exact words that ask for it (at most 200 characters)}.
"it" and "how_it" MUST be written in Italian, "en" and "how_en" in English. Skip unboxing and assembly steps.
Only what the passages say; no check of your own; no interval unless the quote states it. Answer with the JSON only.

PASSAGES:
"""


def _json_list(text: str) -> list:
    m = re.search(r"\[.*\]", text or "", re.S)
    if not m:
        return []
    try:
        v = json.loads(m.group(0))
    except ValueError:
        return []
    return v if isinstance(v, list) else []


def proposals(llm, found: list[dict]) -> list[dict]:
    """The model's checks, each held to its passage: a quote not in the passages is dropped; an interval only when
    the quote states hours or prints."""
    if not found:
        return []
    body = "\n".join(f"[page {p['page']}] {p['text']}" for p in found)
    raw = llm.complete("You extract maintenance steps from manuals, faithfully.", PROMPT + body[:12000], 1500).answer
    every = " ".join(p["text"] for p in found)
    norm = lambda s: re.sub(r"\W+", " ", str(s)).strip().lower()       # noqa: E731
    out, seen = [], set()
    for c in _json_list(raw):
        if not isinstance(c, dict):
            continue
        key, quote = str(c.get("key") or "").lower(), str(c.get("quote") or "")[:300]
        q = norm(quote)                                 # C1162: the whole quote in the manual, not its first 60 letters
        if not KEY.fullmatch(key) or key in seen or len(q) < 15 or q not in norm(every):
            continue
        seen.add(key)
        m = INTERVAL.search(quote)
        unit = (m.group(2).lower() if m else "")
        out.append({"key": key, "it": str(c.get("it") or key)[:60], "en": str(c.get("en") or key)[:60],
                    "how_it": str(c.get("how_it") or "")[:300], "how_en": str(c.get("how_en") or "")[:300],
                    "page": int(c["page"]) if str(c.get("page", "")).isdigit() else None, "quote": quote,
                    "every_h": float(m.group(1)) if m and unit.startswith("h") else None,
                    "every_prints": int(m.group(1)) if m and unit.startswith("print") else None})
    return out


# ---- the round: download, read, propose (a thread: OCR takes minutes) ----
def _download(url: str, dest: Path) -> int:
    from . import net_public
    r = net_public.request("GET", url, max_bytes=MOST_BYTES, timeout=60, https_only=True, deadline=600)
    if r.status_code != 200:
        raise Invalid(f"the manual's page answered {r.status_code}")
    if not r.content.startswith(b"%PDF"):
        raise Invalid("the link does not give a PDF")
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)
    return len(r.content)


def _run(cfg, user, pid, llm) -> None:
    try:
        _one.acquire()                                  # C1162: one manual read at a time on the machine
        url = _state(cfg, user, pid).get("url")
        if not url:
            raise Invalid("no link to the manual")
        pdf = _dir(cfg, user) / f"{pid}.pdf"
        size = _download(url, pdf)
        pages = pages_text(pdf)
        found = passages(pages)
        props = proposals(llm, found)
        _put(cfg, user, pid, status="read", error="", at=time.time(), bytes=size, pages=len(pages),
             passages=len(found), proposals=props)
    except Exception as e:                               # noqa: BLE001 — the page shows the reason
        _put(cfg, user, pid, status="error", error=f"{type(e).__name__}: {e}"[:300], at=time.time())
    finally:
        _one.release()
        with _lock:
            _busy.discard((user, pid))


def read(cfg: sys_config.Config, user: str | None, pid: str, llm) -> dict:
    with _lock:
        if (user, pid) in _busy:
            return state(cfg, user, pid)
        _busy.add((user, pid))
    threading.Thread(target=_run, args=(cfg, user, pid, llm), daemon=True, name=f"manual-{pid}").start()
    return state(cfg, user, pid)


def accept(cfg: sys_config.Config, user: str | None, pid: str, driver: str, keys) -> dict:
    """The chosen proposals become own checks («own:<check>»), with the manual's how-to and page; their interval the
    manual's when it stated one in hours, else none (the user sets it)."""
    from . import prt_maint
    keys = [str(k) for k in (keys or [])] if isinstance(keys, list) else []
    props = {p["key"]: p for p in _state(cfg, user, pid).get("proposals") or []}
    chosen = [props[k] for k in keys if k in props]
    if not chosen:
        raise Invalid("choose at least one of the manual's checks")
    with prt_maint._lock:
        d = prt_maint._load(cfg, user)
        p = prt_maint._printer(d, pid)
        for c in chosen:
            k = "own:" + (re.sub(r"[<>\x00-\x1f]", "", c["it"]).strip()[:40] or c["key"])
            p["checks"][k] = {**p["checks"].get(k, {"done_h": prt_maint.hours(p)}), "every_h": c.get("every_h"),
                              "en": c["en"], "how_it": c["how_it"], "how_en": c["how_en"],
                              "source": f"manual p. {c['page']}" if c.get("page") else "manual"}
        prt_maint._save(cfg, user, d)
    return prt_maint.state(cfg, user, pid, driver)
