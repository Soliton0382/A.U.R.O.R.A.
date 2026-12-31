# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔎 What the public scholarly indexes say of one source (ROADMAP N206, part of kno_sources_audit).

Only identifiers leave the machine (a DOI, an arXiv id) and, for the erratum search, the cited work's title as Crossref
itself returned it — never a project's text. Every call has a timeout, a pause
per host (GAP), a generic User-Agent with no name and no address (UA), and its answer cached on disk (TTL); a host
that fails FAILS_MAX times in a row is not asked again in the same audit (offline: each source is NOT CHECKED
quickly, never «clean»). What each index exposes, as read in its documentation and seen in live answers (1 Jan 2027):

  Crossref  GET api.crossref.org/works/{doi}: «updated-by» on the work that was updated (each with «type»: retraction,
            partial_retraction, withdrawal, removal, expression_of_concern, correction, corrigendum, erratum,
            addendum, clarification, new_version, new_edition — the twelve update types of Crossref's schema; «source»:
            publisher or retraction-watch, since the Retraction Watch database joined the API), «update-to» on the
            notice itself, with the same «source» (a withdrawal deposited on the work itself names its own DOI).
            Metadata miss some errata: an erratum published as an ordinary article, never linked to the work it
            corrects (seen in a real audit: an erratum in the same journal, no updated-by on the original). So a
            HEURISTIC second query, erratum_search: /works?query.bibliographic=«Erratum» + the title, filtered on the
            journal's ISSN; a hit titled Erratum/Corrigendum/Correction/Addendum that holds the title's words (and the
            first author's name, when both have one) is a «possible erratum, not linked»: a human reads it. «relation» holds NO retraction
            or correction type (the API refuses «is-retracted-by», «has-correction»: not valid relation types); only
            is-replaced-by and has-comment are read, as notes. A 404 → GET /works/{doi}/agency: the DOI's registration
            agency (DataCite for Zenodo or arXiv DOIs), else none knows it.
  DataCite  GET api.datacite.org/dois/{doi}: only whether the DOI exists (its «state»); no retraction field.
  OpenAlex  GET api.openalex.org/works/doi:{doi}: «is_retracted» (it includes the Retraction Watch data: high
            precision, low recall, and a known bug between Dec 2023 and Mar 2024 — a false is never «clean» alone),
            «type», «cited_by_count», the venue
            (primary_location.source.display_name) and its «is_suspected_hijacked» flag (in the live answers; not
            found in the pages of the documentation read). No key needed (single works are free; without a key the
            daily budget is shared per network). No predatory-journal signal exists there, so none is invented.
  arXiv     GET export.arxiv.org/api/query?id_list=…: an id without version gives the latest version (its «id» ends
            in vN); «arxiv:comment», the abstract, «arxiv:doi», «arxiv:journal_ref». There is no withdrawn field: a
            withdrawal is read from the latest version's comment or abstract (arXiv writes «Withdrawn» there). arXiv
            only withdraws: the earlier versions stay readable, so the version actually read matters (a later one
            may supersede it) — a citation without a version is said, with the latest. Three
            seconds between calls, as arXiv's manual asks; several ids per call.
  PubPeer   not queried: no public API is documented (its FAQ answers 403 to automated reads; third-party code uses a
            keyed endpoint given to partners on request). Comments on PubPeer stay a human's check.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, urlsplit

UA = {"User-Agent": "Aurora-source-audit/1.0", "Accept": "application/json, application/atom+xml;q=0.9"}
CROSSREF = "https://api.crossref.org/works/"
DATACITE = "https://api.datacite.org/dois/"
OPENALEX = "https://api.openalex.org/works/doi:"
ARXIV = "https://export.arxiv.org/api/query"
TIMEOUT, CONNECT = 15.0, 5.0
GAP = {"api.crossref.org": 0.25, "api.openalex.org": 0.15, "api.datacite.org": 0.25, "export.arxiv.org": 3.1}
TTL = 7 * 86400                 # a cached answer is used for a week (a retraction is not minutes old news)
BODY_MAX = 3_000_000            # an answer read at most this far
FAILS_MAX = 2                   # a host failing this many times in a row is left for this audit
ARXIV_BATCH = 40
ATOM = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
# the whole paper withdrawn, as arXiv's withdrawal notices say it (a comment «Withdrawn», an abstract «This paper has
# been withdrawn …»); a partial withdrawal («v2: section 4 withdrawn») is only a «maybe», for a human to read
WITHDRAWN = re.compile(r"^\s*(?:(?:this|the)\s+(?:paper|article|submission|manuscript|preprint)\s+(?:has\s+been|is|was)"
                       r"\s+)?withdrawn\b", re.I)


class Offline(Exception):
    """No answer from a host (network down, timeout, rate limited, server error, or left after failures)."""


class Net:
    """The calls of one audit. get(url, params) → (status, text): the tests' own, no network."""

    def __init__(self, cache_dir: Path | None = None, get=None, offline: bool = False, sleep=time.sleep,
                 clock=time.monotonic):
        self.cache_dir = Path(cache_dir) if cache_dir else None
        self._get, self.offline, self._sleep, self._clock = get, offline, sleep, clock
        self.fails: dict[str, int] = {}
        self.failed: dict[str, str] = {}
        self.last: dict[str, float] = {}
        self.calls = self.cached = 0
        self._client = None
        self._lock = threading.Lock()

    # -- the cache -----------------------------------------------------------------------------------------
    def _path(self, key: str) -> Path | None:
        if not self.cache_dir:
            return None
        return self.cache_dir / (hashlib.sha256(key.encode()).hexdigest()[:40] + ".json")

    def cache_get(self, key: str):
        p = self._path(key)
        try:
            d = json.loads(p.read_text(encoding="utf-8")) if p else None
        except (OSError, ValueError):
            return None
        if not isinstance(d, dict) or time.time() - float(d.get("t") or 0) > TTL:
            return None
        self.cached += 1
        return d.get("v")

    def cache_put(self, key: str, value) -> None:
        p = self._path(key)
        if not p:
            return
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_suffix(f".{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps({"t": time.time(), "v": value}), encoding="utf-8")
            tmp.replace(p)
        except OSError:
            pass                                       # an answer not cached is asked again next time

    # -- one call ------------------------------------------------------------------------------------------
    def _http(self, url: str, params: dict | None) -> tuple[int, str]:
        import httpx
        if self._client is None:
            self._client = httpx.Client(timeout=httpx.Timeout(TIMEOUT, connect=CONNECT), headers=UA,
                                        follow_redirects=True, max_redirects=3)
        with self._client.stream("GET", url, params=params or None) as r:
            body = bytearray()
            for chunk in r.iter_bytes():
                body += chunk
                if len(body) > BODY_MAX:
                    raise Offline(f"the answer is larger than {BODY_MAX} bytes: not read")
            return r.status_code, bytes(body).decode(r.encoding or "utf-8", "replace")

    def fetch(self, url: str, params: dict | None = None, cache: bool = True) -> tuple[int, str]:
        """(status, text) for 200 and 404 (cached); Offline for anything else."""
        host = urlsplit(url).hostname or ""
        key = f"{url}?{json.dumps(params or {}, sort_keys=True)}"
        if cache and (hit := self.cache_get(key)) is not None:
            return int(hit[0]), str(hit[1])
        if self.offline:
            raise Offline("offline: no query sent")
        if self.fails.get(host, 0) >= FAILS_MAX:
            raise Offline(f"{host} left for this audit after {FAILS_MAX} failures ({self.failed.get(host, '')})")
        with self._lock:
            wait = GAP.get(host, 0.5) - (self._clock() - self.last.get(host, -1e9))
            if wait > 0:
                self._sleep(wait)
            self.last[host] = self._clock()
        self.calls += 1
        try:
            status, text = (self._get or self._http)(url, params)
        except Offline as e:
            self._fail(host, str(e))
            raise
        except Exception as e:  # noqa: BLE001 — a network error of any kind: the source is NOT CHECKED, said why
            self._fail(host, f"{type(e).__name__}: {str(e)[:120]}")
            raise Offline(self.failed[host]) from None
        if status not in (200, 404):
            self._fail(host, f"HTTP {status}")
            raise Offline(f"{host}: HTTP {status}")
        self.fails[host] = 0
        if cache:
            self.cache_put(key, [status, text])
        return status, text

    def _fail(self, host: str, why: str) -> None:
        self.fails[host] = self.fails.get(host, 0) + 1
        self.failed[host] = why

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None


# ---- the indexes ---------------------------------------------------------------------------------------------
def _json(text: str) -> dict:
    try:
        d = json.loads(text)
    except ValueError:
        raise Offline("not JSON") from None
    return d if isinstance(d, dict) else {}


def _updates(rows) -> list[dict]:
    out = []
    for u in rows if isinstance(rows, list) else []:
        if isinstance(u, dict):
            date = ((u.get("updated") or {}).get("date-parts") or [[None]])[0] or [None]
            out.append({"type": str(u.get("type") or "").lower(), "doi": str(u.get("DOI") or "").lower(),
                        "source": str(u.get("source") or ""), "label": str(u.get("label") or "")[:60],
                        "year": str(date[0] or "")})
    return out


def crossref(net: Net, doi: str) -> dict:
    """{found, agency, title, type, updated_by, update_to, relation, datacite_state}."""
    status, text = net.fetch(CROSSREF + quote(doi, safe="/()"))
    if status == 200:
        m = _json(text).get("message") or {}
        rel = m.get("relation") if isinstance(m.get("relation"), dict) else {}
        au = [a for a in m.get("author") or [] if isinstance(a, dict)]
        return {"found": True, "agency": "crossref", "title": " ".join(str((m.get("title") or [""])[0]).split())[:300],
                "issn": [str(x) for x in m.get("ISSN") or []][:4], "first_author": str((au[0] if au else {}).get("family") or "")[:80],
                "type": str(m.get("type") or ""), "container": str((m.get("container-title") or [""])[0])[:200],
                "updated_by": _updates(m.get("updated-by")), "update_to": _updates(m.get("update-to")),
                "relation": {k: len(v) for k, v in rel.items() if k in ("is-replaced-by", "has-comment")
                             and isinstance(v, list)}}
    out = {"found": False, "agency": "", "updated_by": [], "update_to": [], "relation": {}}
    status, text = net.fetch(CROSSREF + quote(doi, safe="/()") + "/agency")
    if status == 200:
        out["agency"] = str(((_json(text).get("message") or {}).get("agency") or {}).get("id") or "")
    if out["agency"] == "datacite":
        status, text = net.fetch(DATACITE + quote(doi, safe="/()"))
        if status == 200:
            a = (_json(text).get("data") or {}).get("attributes") or {}
            out.update(found=True, datacite_state=str(a.get("state") or ""),
                       title=str(((a.get("titles") or [{}])[0] or {}).get("title") or "")[:300])
    return out


ERRATUM_TITLE = re.compile(r"^\W*(erratum|errata|corrigendum|correction|addendum)\b", re.I)


def _fold(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(s or "")) if not unicodedata.combining(c)).lower()


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", _fold(s)) if len(w) > 3}


def erratum_search(net: Net, doi: str, title: str, issn: list[str], author: str = "") -> list[dict]:
    """HEURISTIC: notices titled as errata in the same journal that quote the work's title — [{doi, title}]. Only
    for a work with a title of four content words or more and an ISSN (fewer would match strangers)."""
    tw = _words(title)
    if len(tw) < 4 or not issn:
        return []
    q = "Erratum " + " ".join(title.split()[:20])
    status, text = net.fetch(CROSSREF.rstrip("/"), {"query.bibliographic": q, "filter": f"issn:{issn[0]}", "rows": 5,
                                                    "select": "DOI,title,author"})
    if status != 200:
        return []
    out = []
    for it in ((_json(text).get("message") or {}).get("items") or [])[:5]:
        t = " ".join(str((it.get("title") or [""])[0]).split())
        d = str(it.get("DOI") or "").lower()
        if not d or d == doi or not ERRATUM_TITLE.match(t):
            continue
        if len(tw & _words(t)) / len(tw) < 0.8:
            continue
        fam = [_fold(a.get("family")) for a in it.get("author") or [] if isinstance(a, dict) and a.get("family")]
        if author and fam and _fold(author) not in fam:
            continue
        out.append({"doi": d, "title": t[:300]})
    return out


def openalex(net: Net, doi: str) -> dict:
    """{found, is_retracted, type, cited_by_count, venue, venue_hijacked}."""
    status, text = net.fetch(OPENALEX + quote(doi, safe="/()"))
    if status != 200:
        return {"found": False}
    w = _json(text)
    src = ((w.get("primary_location") or {}).get("source") or {})
    return {"found": True, "is_retracted": w.get("is_retracted") is True, "type": str(w.get("type") or ""),
            "cited_by_count": w.get("cited_by_count") if isinstance(w.get("cited_by_count"), int) else None,
            "venue": str(src.get("display_name") or "")[:200],
            "venue_hijacked": src.get("is_suspected_hijacked") if isinstance(src.get("is_suspected_hijacked"), bool)
            else None}


def _entry(e) -> tuple[str, dict]:
    url = (e.findtext("a:id", "", ATOM) or "").strip()
    m = re.search(r"arxiv\.org/abs/(.+?)(?:v(\d+))?$", url)
    if not m:
        return "", {}
    comment = " ".join((e.findtext("arxiv:comment", "", ATOM) or "").split())
    summary = " ".join((e.findtext("a:summary", "", ATOM) or "").split())
    return m.group(1), {"found": True, "latest": int(m.group(2)) if m.group(2) else None, "comment": comment[:300],
                        "summary_head": summary[:300], "title": " ".join((e.findtext("a:title", "", ATOM) or "").split())[:300],
                        "doi": (e.findtext("arxiv:doi", "", ATOM) or "").strip().lower(),
                        "journal_ref": " ".join((e.findtext("arxiv:journal_ref", "", ATOM) or "").split())[:200]}


def arxiv_many(net: Net, ids: list[str]) -> tuple[dict, dict]:
    """({id: facts}, {id: why not checked}); facts: {found, latest, comment, summary_head, title, doi, journal_ref}."""
    got, failed, todo = {}, {}, []
    for i in dict.fromkeys(ids):
        hit = net.cache_get(f"arxiv-id:{i}")
        (got.__setitem__(i, hit) if isinstance(hit, dict) else todo.append(i))
    for k in range(0, len(todo), ARXIV_BATCH):
        part = todo[k:k + ARXIV_BATCH]
        try:
            status, text = net.fetch(ARXIV, {"id_list": ",".join(part), "max_results": len(part)}, cache=False)
            feed = ET.fromstring(text) if status == 200 else None
        except (Offline, ET.ParseError) as e:
            failed.update({i: str(e) or "no answer" for i in part})
            continue
        seen = dict(_entry(e) for e in (feed.findall("a:entry", ATOM) if feed is not None else []))
        for i in part:
            facts = seen.get(i) or {"found": False}
            got[i] = facts
            net.cache_put(f"arxiv-id:{i}", facts)
    return got, failed


def withdrawn(facts: dict) -> str:
    """'yes' when arXiv's latest version says it is withdrawn, 'maybe' when it only mentions a withdrawal, else ''."""
    c, s = facts.get("comment") or "", facts.get("summary_head") or ""
    if WITHDRAWN.match(c) or (WITHDRAWN.match(s) and re.match(r"\s*(?:this|the)\b", s, re.I)):
        return "yes"
    return "maybe" if re.search(r"withdr[ae]w", f"{c} {s[:200]}", re.I) else ""
