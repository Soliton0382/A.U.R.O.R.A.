# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""aurora-harvester: brings new knowledge into the vault, round after round.

The owner chooses the domains on the Harvester page (kno_sources): off, "round" (every
AURORA_HARVEST_INTERVAL_H hours, the newest AURORA_HARVEST_PER_CATEGORY items of each source) or
"until exhausted" (rounds follow one another, walking back through every source of the domain, until
all are done). The sources of each domain are in config/harvest_sources.json: arXiv, Normattiva,
Europe PMC, bioRxiv/medRxiv, Wikipedia, GitHub. Files go to POST /v1/aurora/import, ready passages
(the articles of a law) to POST /v1/aurora/solitons; each text keeps its licence and origin.
arXiv is asked at most once every AURORA_ARXIV_DELAY_S seconds, every other host once every
AURORA_HARVEST_DELAY_S.

The harvester waits while a migration is running (a state file in
<AURORA_STATUS_DIR>/migrate/ updated in the last 15 minutes): the encoder is busy.
Harvested ids are kept in <AURORA_STATUS_DIR>/harvest/seen.json; the vault would
recognise a duplicate anyway (same text, same sid).

The owner steers it from the WebUI (kno_harvest): "harvest now" runs a round at once, also when
AURORA_HARVEST_ENABLED is off; a batch of arXiv ids or links is downloaded paper by paper, each in
the domain of its category. The state is written to <AURORA_STATUS_DIR>/harvest/status.json.
"""
from __future__ import annotations

import base64
import json
import re
import shutil
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import httpx  # noqa: E402

from aurora import kno_arxiv, kno_cited, kno_domain, kno_harvest, kno_harvest_plan, kno_sources, sys_config, sys_health, sys_log, sys_sleep  # noqa: E402
from aurora.kno_acquire import MAP_FILE, domain_of, parse_atom  # noqa: E402
from aurora.kno_ingest import chunk  # noqa: E402
from aurora.sol_schema import load_taxonomy  # noqa: E402

cfg = sys_config.get()
log = sys_log.get_logger("harvester")
BASE = f"http://{cfg['AURORA_API_HOST']}:{cfg['AURORA_API_PORT']}"
STATE = cfg.path("AURORA_STATUS_DIR") / "harvest"
MIGRATE = cfg.path("AURORA_STATUS_DIR") / "migrate"
RETRY_STATUS = (429, 500, 502, 503, 504)      # 500/502/504: EuropePMC answered them for a whole day (17 Dec), each domain knocking again
# arXiv refused every call from 06:03 to 06:13 on 2026-10-09 (23 domains lost for that round): the waits add up to
# 11 min, longer than that; a host that still refuses is skipped for COOL_S
BACKOFF_S = (60, 180, 420)
COOL_S = 1800
# C825: from 1 Dec arXiv's search API answered 403 to every call (its pages still 200), one error every 3 s per domain.
# A host that refuses FORBIDDEN_AFTER times in a row is paused for FORBIDDEN_COOL_S (a choice: a block of this kind
# usually lasts hours; not measured); one answer that is not 403 starts the count again
FORBIDDEN_AFTER = 3
FORBIDDEN_COOL_S = 6 * 3600
_stop = False


def disk_free_gb() -> float:
    """Free space on the disk that holds the vault, in GB (the nearest existing folder of AURORA_VAULT_DIR)."""
    p = Path(cfg["AURORA_VAULT_DIR"])
    if not p.is_absolute():
        p = sys_config.CODE_ROOT / p
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def disk_low() -> float | None:
    """The free GB when they are below AURORA_HARVEST_MIN_FREE_GB (0 = no cap), else None (owner, 26 Nov: 100 GB)."""
    cap = cfg["AURORA_HARVEST_MIN_FREE_GB"]
    free = disk_free_gb()
    return free if cap and free < cap else None


def retry_after(r: httpx.Response) -> int:
    """The seconds a 429/503 asks for (Retry-After), at most 15 min; 0 when it gives none or a date."""
    v = r.headers.get("Retry-After", "")
    return min(int(v), 900) if v.isdigit() else 0


def migration_running() -> bool:
    return any(time.time() - p.stat().st_mtime < 900 for p in MIGRATE.glob("*.json")) if MIGRATE.is_dir() else False


# C821 (1 Dec): one slow request (Europe PMC, ten minutes) left no heartbeat and the health page turned yellow. A
# request in flight beats for the harvester, every 30 s, but only up to the longest it may last: a harvester stuck past
# that goes yellow, as it should. The web's sources: 120 s without a byte (it was 300).
WEB_TIMEOUT = httpx.Timeout(120, connect=30)
WEB_MAX_S, API_MAX_S = 900, 1860


class _InFlight:
    def __init__(self):
        self._lock = threading.Lock()
        self._open: dict[int, float] = {}               # request's id -> by when it must be over
        self._n = 0

    def enter(self, max_s: float) -> int:
        with self._lock:
            self._n += 1
            self._open[self._n] = time.time() + max_s
            return self._n

    def leave(self, n: int) -> None:
        with self._lock:
            self._open.pop(n, None)

    def busy(self) -> bool:
        with self._lock:
            return any(t > time.time() for t in self._open.values())

    def run(self, beat) -> None:
        while not _stop:
            if self.busy():
                beat()
            time.sleep(30)


IN_FLIGHT = _InFlight()


class Client(httpx.Client):
    """httpx's client whose requests beat while they last (C821), never longer than `max_s`."""

    def __init__(self, *a, max_s: float, **kw):
        super().__init__(*a, **kw)
        self._max_s = max_s

    def send(self, request, **kw):
        n = IN_FLIGHT.enter(self._max_s)
        try:
            return super().send(request, **kw)       # the body read inside, when not streamed
        finally:
            IN_FLIGHT.leave(n)


class Harvester:
    def __init__(self):
        self.api = Client(headers={"Authorization": f"Bearer {cfg['AURORA_API_KEY']}"}, timeout=1800, max_s=API_MAX_S)
        self.web = Client(timeout=WEB_TIMEOUT, max_s=WEB_MAX_S, follow_redirects=True, headers={
            "User-Agent": "Aurora/1.0 (https://github.com/Soliton0382/A.U.R.O.R.A.; personal knowledge harvester)"})
        self.table = json.loads(MAP_FILE.read_text(encoding="utf-8"))["map"]
        STATE.mkdir(parents=True, exist_ok=True)
        self.seen_file = STATE / "seen.json"
        self.seen: set[str] = set(json.loads(self.seen_file.read_text())) if self.seen_file.exists() else set()
        self._last: dict[str, float] = {}
        self._tls: dict[str, httpx.Client] = {}            # hosts whose certificate chain had to be completed
        self._cool: dict[str, float] = {}                   # host -> until when it is left alone (C214)

    def tell(self, event: str, payload: dict) -> None:
        """Report to aurora-api's activity feed (shown in the WebUI); never blocks harvesting."""
        try:
            self.api.post(f"{BASE}/v1/aurora/activity", json={"source": "harvester", "event": event, "payload": payload},
                          timeout=10)
        except httpx.HTTPError as e:
            log.warning("activity report failed: %s", e)

    def _save(self) -> None:
        tmp = self.seen_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(sorted(self.seen)))
        tmp.replace(self.seen_file)

    def _get(self, url: str, **params) -> httpx.Response:
        """One host at a time, politely: arXiv every AURORA_ARXIV_DELAY_S, the others every AURORA_HARVEST_DELAY_S.
        A host that says "slow down" (429) or "briefly down" (500, 502, 503, 504) is asked again after BACKOFF_S (or its
        Retry-After); when it still refuses, it is left alone for COOL_S: the next domains skip it instead of
        knocking every few seconds (C214)."""
        if _stop:                                       # asked to stop: no more requests (13 Oct: a long Wikipedia
            raise httpx.HTTPError("the harvester is stopping")   # list ignored SIGTERM for 90 s and was killed)
        host = httpx.URL(url).host
        if time.time() < self._cool.get(host, 0.0):
            if self.__dict__.get("_forbidden", {}).get(host, 0) >= FORBIDDEN_AFTER:
                raise kno_harvest.HostPaused(f"{host} refuses us (403): source paused until "
                                      f"{time.strftime('%d %b %H:%M', time.localtime(self._cool[host]))}")
            raise kno_harvest.HostPaused(f"{host} asked us to slow down: left alone until "
                                  f"{time.strftime('%H:%M', time.localtime(self._cool[host]))}")
        gap = cfg["AURORA_ARXIV_DELAY_S"] if "arxiv.org" in host else cfg["AURORA_HARVEST_DELAY_S"]
        wait = self._last.get(host, 0.0) + gap - time.time()
        while wait > 0 and not _stop:                   # the polite pause, still listening for a stop
            time.sleep(min(wait, 0.5))
            wait = self._last.get(host, 0.0) + gap - time.time()
        if _stop:
            raise httpx.HTTPError("the harvester is stopping")
        try:
            for pause in (*BACKOFF_S, None):
                r = self._fetch(host, url, params)
                if r.status_code not in RETRY_STATUS:
                    self._count_forbidden(host, r.status_code)
                    return r.raise_for_status()
                if pause is None or _stop:
                    self._cool[host] = time.time() + COOL_S
                    return r.raise_for_status()
                pause = retry_after(r) or pause
                log.info("%s answered %d: asking again in %d s", host, r.status_code, pause)
                self._pause(pause)
        finally:
            self._last[host] = time.time()

    def _count_forbidden(self, host: str, status: int) -> None:
        """C825: refused FORBIDDEN_AFTER times in a row (403), the host is paused for FORBIDDEN_COOL_S, said once."""
        seen = self.__dict__.setdefault("_forbidden", {})
        if status != 403:
            seen.pop(host, None)
            return
        seen[host] = seen.get(host, 0) + 1
        if seen[host] == FORBIDDEN_AFTER:
            self._cool[host] = time.time() + FORBIDDEN_COOL_S
            log.warning("%s refused %d requests in a row (403): source paused for %d h", host, seen[host],
                        FORBIDDEN_COOL_S // 3600)
        elif seen[host] > FORBIDDEN_AFTER:              # after the pause, still refused: paused again
            self._cool[host] = time.time() + FORBIDDEN_COOL_S
            log.warning("%s still refuses (403): paused again for %d h", host, FORBIDDEN_COOL_S // 3600)

    def _fetch(self, host: str, url: str, params: dict) -> httpx.Response:
        try:
            return self._tls.get(host, self.web).get(url, params=params or None)
        except httpx.ConnectError as e:
            if "CERTIFICATE_VERIFY_FAILED" not in str(e) or host in self._tls or not self._complete_chain(host):
                raise
            return self._tls[host].get(url, params=params or None)

    def _pause(self, seconds: float) -> None:
        """Wait inside a round, beating so that the health check knows the harvester is alive."""
        end = time.time() + seconds
        while not _stop and time.time() < end:
            sys_health.heartbeat(cfg, "harvester")
            time.sleep(max(0.0, min(5, end - time.time())))

    def _complete_chain(self, host: str) -> bool:
        """A server that sends its certificate without the intermediate (as api.normattiva.it did on 2026-10-01):
        fetch the intermediate named in the certificate (AIA "CA Issuers"), as browsers do. Verification stays
        whole: the chain must still reach a root of the system store and the name must match."""
        import ssl
        from cryptography import x509
        from cryptography.hazmat.primitives.serialization import Encoding
        from cryptography.x509.oid import AuthorityInformationAccessOID, ExtensionOID
        try:
            leaf = x509.load_pem_x509_certificate(ssl.get_server_certificate((host, 443), timeout=20).encode())
            aia = leaf.extensions.get_extension_for_oid(ExtensionOID.AUTHORITY_INFORMATION_ACCESS).value
            url = next(d.access_location.value for d in aia if d.access_method == AuthorityInformationAccessOID.CA_ISSUERS)
            raw = httpx.get(url, timeout=30, follow_redirects=True).content
            inter = x509.load_der_x509_certificate(raw) if raw[:1] == b"\x30" else x509.load_pem_x509_certificate(raw)
            ctx = ssl.create_default_context()
            ctx.load_verify_locations(cadata=inter.public_bytes(Encoding.PEM).decode())
        except (OSError, ValueError, StopIteration, x509.ExtensionNotFound, httpx.HTTPError) as e:
            log.warning("%s: incomplete certificate chain, intermediate not found: %s", host, e)
            return False
        self._tls[host] = Client(timeout=WEB_TIMEOUT, max_s=WEB_MAX_S, follow_redirects=True, headers=self.web.headers,
                                 verify=ctx)
        log.warning("%s sends no intermediate certificate: fetched %s from %s (chain still verified)",
                    host, inter.subject.rfc4514_string(), url)
        return True

    def _post(self, url: str, body: dict) -> dict:
        """POST to aurora-api, waiting through a restart of it (~10-20 s): a document harvested while the API is
        briefly down is delivered, not lost (C87). Other errors are raised at once."""
        for attempt in range(12):
            try:
                r = self.api.post(url, json=body)
                if r.status_code in (502, 503) and attempt < 11:
                    raise httpx.ConnectError(f"API {r.status_code}")
                return r.raise_for_status().json()
            except (httpx.ConnectError, httpx.RemoteProtocolError) as e:
                if attempt == 11 or _stop:
                    raise
                if attempt == 0:
                    log.info("aurora-api not answering (%s): waiting for it", e)
                time.sleep(5)
        raise httpx.ConnectError("aurora-api did not come back")

    def reader(self):
        """The model that chooses a Wikipedia article's domain by reading it (the route role's: local)."""
        if getattr(self, "_reader", None) is None:
            from aurora import mdl_router
            from aurora.mdl_llm import LLM
            self._reader = mdl_router.model_for("route", LLM(cfg), cfg)
        return self._reader

    def take(self, doc: kno_sources.Doc) -> int | None:
        """Send one harvested document to aurora-api; the passages written, or None when it failed (logged)."""
        if doc.origin.startswith("wikipedia:") and doc.data:     # the domain by what it says, not by its list (M195)
            chosen = kno_domain.choose(self.reader(), doc.title, doc.data[:2000].decode("utf-8", "replace"), doc.domain)
            if chosen != doc.domain:
                log.info("%s: %s, not %s (read)", doc.key, chosen, doc.domain)
                doc.domain = chosen
        try:
            if doc.passages:
                parts = [c for p in doc.passages for c in chunk(p, cfg["AURORA_CHUNK_CHARS"], cfg["AURORA_CHUNK_MIN_CHARS"])]
                written = 0
                for i in range(0, len(parts), 300):
                    r = self._post(f"{BASE}/v1/aurora/solitons", {"items": [
                        {"text": t, "domain": doc.domain, "lang": doc.lang, "source_id": doc.origin, "title": doc.title,
                         "chunk_index": i + j, "chunk_count": len(parts),
                         "extra": {"origin": doc.origin, "licence": doc.licence, "url": doc.url}}
                        for j, t in enumerate(parts[i:i + 300])]})
                    written += r["written"]
                chunks = len(parts)
            else:
                r = self._post(f"{BASE}/v1/aurora/import", {
                    "name": doc.name, "domain": doc.domain, "title": doc.title, "origin": doc.origin,
                    "licence": doc.licence, "url": doc.url,
                    "data": base64.b64encode(doc.data).decode("ascii")})
                written, chunks = r["written"], r["chunks"]
        except (httpx.HTTPError, ValueError) as err:
            log.warning("%s (%s): %s", doc.key, doc.title[:60], err)
            return None
        self.seen.add(doc.key)
        self._save()
        sys_health.heartbeat(cfg, "harvester")             # alive inside a long round too, not only between rounds
        log.info("%s -> %s: %s (%d chunks, %d new) [%s]", doc.key, doc.domain, doc.title[:80], chunks, written, doc.licence)
        self.tell("harvest.paper", {"id": doc.key, "title": doc.title, "domain": doc.domain, "chunks": chunks,
                                    "written": written, "licence": doc.licence})
        return written

    def domain(self, domain: str, mode: str) -> dict:
        """One pass over the sources of a domain: the newest (round) or the next stretch (exhaust)."""
        stats = {"domain": domain, "new": 0, "chunks": 0, "failed": 0}
        for n, spec in kno_sources.specs(cfg, domain):       # with each language harvested (Wikipedia)
            if _stop:
                break
            st = kno_sources.load_state(cfg, domain, n)
            if mode == "exhaust" and st.get("done"):
                continue
            try:
                docs = kno_sources.SOURCES[spec["source"]](self._get, cfg, domain, spec, st,
                                                         cfg["AURORA_HARVEST_PER_CATEGORY"], mode == "exhaust", self.seen)
            except (httpx.HTTPError, ValueError, KeyError) as e:
                kno_harvest.source_failed(log, domain, spec["source"], e)
                kno_sources.save_state(cfg, domain, n, st)
                continue
            for doc in docs:
                if _stop:
                    break
                if disk_low() is not None:               # the cap is checked before every document, not per round
                    stats["disk_low"] = True
                    break
                w = self.take(doc)
                if w is None:
                    stats["failed"] += 1
                else:
                    stats["new"] += 1
                    stats["chunks"] += w
                    st["taken"] = st.get("taken", 0) + 1
            kno_sources.save_state(cfg, domain, n, st)
            if stats.get("disk_low"):
                break
        return stats

    def ingest(self, e, domain: str) -> dict | None:
        """Download one paper and import it into `domain`; None when it failed (logged)."""
        try:
            name, data = kno_arxiv.paper(e.arxiv_id, e.pdf, self._get)        # HTML only (C137): NoHTML said below
            r = self.api.post(f"{BASE}/v1/aurora/import", json={
                "name": name, "domain": domain, "title": e.title,
                "origin": f"arxiv:{e.arxiv_id}", "data": base64.b64encode(data).decode("ascii")}).raise_for_status().json()
        except kno_arxiv.NoHTML as err:                  # no HTML: not taken, not asked again (owner, 13 Oct)
            log.info("%s", err)
            self.seen.add(e.arxiv_id)
            self._save()
            return None
        except (httpx.HTTPError, ValueError) as err:
            log.warning("%s (%s): %s", e.arxiv_id, e.title[:60], err)
            return None
        self.seen.add(e.arxiv_id)
        self._save()
        log.info("%s -> %s: %s (%d chunks, %d new)", e.arxiv_id, domain, e.title[:80], r["chunks"], r["written"])
        self.tell("harvest.paper", {"id": e.arxiv_id, "title": e.title, "domain": domain, "chunks": r["chunks"],
                                    "written": r["written"]})
        return r

    def wiki_item(self, it: dict, show) -> None:
        """One Wikipedia article of a batch: «wikipedia:<lang>:<title>@<domain>», imported like the rounds' ones."""
        _, lang, rest = it["id"].split(":", 2)
        title, _, domain = rest.rpartition("@")
        tax = load_taxonomy()
        given = domain in tax and not tax[domain].get("memory")
        it.update(title=title, domain=domain if given else "", state="downloading")
        show()
        try:
            name, text = kno_sources.wiki_page(self._get, lang, title)
            if len(text) < 500:
                it["state"] = "not found on Wikipedia"
                show()
                return
            if not given:                                 # no domain written: read from the article (kno_domain)
                domain = kno_domain.choose(self.reader(), name, text, "general")
                it["domain"] = domain
            key = f"wikipedia:{name}" if lang == "en" else f"wikipedia:{lang}:{name}"
            r = self.api.post(f"{BASE}/v1/aurora/import", json={
                "name": re.sub(r"\W+", "_", name)[:80] + ".txt", "domain": domain, "title": name, "origin": key,
                "data": base64.b64encode(text.encode()).decode("ascii")}).raise_for_status().json()
        except (httpx.HTTPError, ValueError) as err:
            log.warning("wikipedia %s: %s", title, err)
            it["state"] = "failed"
            show()
            return
        self.seen.add(key)
        self._save()
        log.info("%s -> %s: %d chunks, %d new", key, domain, r["chunks"], r["written"])
        it.update(state="done", chunks=r["chunks"], written=r["written"])
        show()

    def page_item(self, it: dict, items: list[dict]) -> None:
        """N154: a news page a reading cited — opened (net_public: never this machine nor the LAN), the arXiv ids and
        DOIs it names added to the batch; the page itself is never imported."""
        url = it["id"][5:]
        try:
            got = kno_cited.from_page(url)
        except Exception as err:                          # noqa: BLE001 — a refused or broken page: that page only
            log.info("page %s: %s", url[:120], type(err).__name__)
            it["state"] = "page not read"
            return
        have = {x["id"] for x in items}
        new = [a for a in got["arxiv"] if a not in have and a not in self.seen] + \
              [f"doi:{d}" for d in got["doi"] if f"doi:{d}" not in have]
        items += [{"id": i, "state": "queued", "from": url[:200]} for i in new]
        it["state"] = f"read: {len(got['arxiv'])} arXiv, {len(got['doi'])} DOI"
        log.info("page %s: %d arXiv, %d DOI", url[:120], len(got["arxiv"]), len(got["doi"]))

    def doi_item(self, it: dict, show) -> None:
        """N154: a DOI imported only from Europe PMC's open full text, with its licence; any other: «not open»."""
        doi = it["id"][4:]
        try:
            hit = kno_cited.open_doi(self._get, doi)
            if hit is None:
                it["state"] = "not open"
                show()
                return
            if hit.get("arxiv"):                          # its arXiv version (OpenAlex): imported as arXiv's
                self.arxiv_of_doi(it, hit, show)
                return
            key = hit["pmcid"]
            if key in self.seen:
                it.update(state="done", title=hit["title"], chunks=0, written=0)
                show()
                return
            it.update(title=hit["title"], state="downloading")
            show()
            title, text = kno_sources.jats_text(self._get(f"{kno_sources.EPMC}/{key}/fullTextXML").content)
        except (httpx.HTTPError, ValueError) as err:
            log.warning("doi %s: %s", doi, err)
            it["state"] = "failed"
            show()
            return
        if len(text) < 500:
            it["state"] = "no full text"
            show()
            return
        domain = kno_domain.choose(self.reader(), title or hit["title"], text[:2000], "general")
        doc = kno_sources.Doc(key, domain, title or hit["title"], f"europepmc:{key}", hit["licence"],
                              f"https://europepmc.org/article/PMC/{key}", name=f"{key}.txt", data=text.encode())
        written = self.take(doc)
        it.update(domain=domain, state="done" if written is not None else "failed", written=written or 0)
        show()

    def arxiv_of_doi(self, it: dict, hit: dict, show) -> None:
        a = hit["arxiv"]
        it.update(title=hit["title"], arxiv=a)
        if a in self.seen:
            it.update(state="done", chunks=0, written=0)
            show()
            return
        found = {e.arxiv_id: e for e in parse_atom(self._get(cfg["AURORA_ARXIV_API"], id_list=a, max_results=1).text)}
        e = found.get(a)
        if e is None:
            it["state"] = "not found on arXiv"
            show()
            return
        it.update(domain=domain_of(e.category, self.table), state="downloading")
        show()
        r = self.ingest(e, it["domain"])
        it.update(state="done" if r else "failed", chunks=r["chunks"] if r else 0, written=r["written"] if r else 0)
        show()

    def batch(self, ids: list[str], cmd_id: str) -> None:
        """The owner's list of papers: looked up on arXiv, each imported in its category's domain."""
        t0 = time.time()
        items = [{"id": i, "state": "queued"} for i in ids]
        def show(**extra):
            kno_harvest.set_status(cfg, state="batch", batch={"cmd": cmd_id, "total": len(items), "items": items,
                                                            "started": t0, **extra})
        show()
        self.tell("harvest.batch", {"papers": len(ids)})
        for it in [x for x in items if x["id"].startswith("page:")]:   # N154: the papers a news page names
            if _stop:
                break
            self.page_item(it, items)
            show()
        found = {}
        papers = [i["id"] for i in items if not i["id"].startswith(("wikipedia:", "page:", "doi:"))]
        for i in range(0, len(papers), 50):
            try:
                xml = self._get(cfg["AURORA_ARXIV_API"], id_list=",".join(papers[i:i + 50]), max_results=50).text
                found.update({e.arxiv_id: e for e in parse_atom(xml)})
            except httpx.HTTPError as err:
                log.warning("batch lookup failed: %s", err)
        for it in items:
            if _stop:
                break
            if it["id"].startswith("wikipedia:"):           # a Wikipedia article (kno_harvest.parse_items)
                self.wiki_item(it, show)
                continue
            if it["id"].startswith("page:"):                # read above: what it named is in the list
                continue
            if it["id"].startswith("doi:"):                 # N154: imported when Europe PMC has it open
                self.doi_item(it, show)
                continue
            e = found.get(it["id"])
            if e is None:
                it["state"] = "not found on arXiv"
                show()
                continue
            it.update(title=e.title, domain=domain_of(e.category, self.table), state="downloading")
            show()
            r = self.ingest(e, it["domain"])
            it.update(state="done" if r else "failed", chunks=r["chunks"] if r else 0, written=r["written"] if r else 0)
            show()
        done = sum(1 for it in items if it["state"] == "done")
        log.info("batch %s: %d of %d papers in %.0f s", cmd_id, done, len(items), time.time() - t0)
        self.tell("harvest.batch_end", {"papers": done, "of": len(items), "seconds": round(time.time() - t0),
                                        "text": f"{done}/{len(items)} paper in {time.time() - t0:.0f} s"})
        show(finished=time.time())

    def round(self, only_exhaust: bool = False) -> bool:
        """Every chosen domain once; True when a domain "until exhausted" still has something to take."""
        t0 = time.time()
        chosen = {d: m for d, m in kno_sources.modes(cfg).items() if m != "off" and (m == "exhaust" or not only_exhaust)}
        self.tell("harvest.start", {"domains": sorted(chosen)})
        totals = [self.domain(d, m) for d, m in chosen.items() if not _stop]
        new, chunks = sum(s["new"] for s in totals), sum(s["chunks"] for s in totals)
        log.info("round done in %.0f s: %d documents, %d passages (%s)", time.time() - t0, new, chunks,
                 ", ".join(sorted(chosen)) or "no domain chosen")
        self.tell("harvest.end", {"papers": new, "chunks": chunks, "failed": sum(s["failed"] for s in totals),
                                  "seconds": round(time.time() - t0), "text": f"{new} documenti, {chunks} passaggi"})
        sys_log.trace("harvester", "harvest.round", {"domains": totals, "seconds": round(time.time() - t0)})
        return any(m == "exhaust" and not kno_sources.progress(cfg, d)["done"] for d, m in chosen.items())


def sleep(seconds: float) -> None:
    """Sleep, beating every minute so that the health check knows the harvester is alive."""
    end, beat = time.time() + seconds, 0.0
    while not _stop and time.time() < end:
        if time.time() - beat > 60:
            sys_health.heartbeat(cfg, "harvester")
            beat = time.time()
        if kno_harvest.pending(cfg) and not sys_sleep.asleep(cfg):    # the owner asked for something: wake up
            return
        time.sleep(max(0.0, min(5, end - time.time())))


def main() -> int:
    def stop(*_):
        global _stop
        _stop = True
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    from aurora import sys_ethics
    sys_ethics.require_intact(log)
    chosen = {d: m for d, m in kno_sources.modes(cfg).items() if m != "off"}
    log.info("aurora-harvester started: %d domains chosen (%s), every %d h", len(chosen),
             ", ".join(f"{d}:{m}" for d, m in sorted(chosen.items())), cfg["AURORA_HARVEST_INTERVAL_H"])
    h = Harvester()
    threading.Thread(target=IN_FLIGHT.run, args=(lambda: sys_health.heartbeat(cfg, "harvester"),), daemon=True,
                     name="in-flight-beat").start()
    end = time.time() + 300                             # units start together: wait for aurora-api
    while not _stop and time.time() < end:
        try:
            sys_health.heartbeat(cfg, "harvester")
            if h.api.get(f"{BASE}/health", timeout=3).status_code == 200:
                break
        except httpx.HTTPError:
            pass
        time.sleep(2)
    said_off = False
    next_round = regular = time.time()
    while not _stop:
        if why := "asleep" if sys_sleep.asleep(cfg) else "migration running" if migration_running() else "":
            log.info("%s: waiting", why)         # 😴 N183 asleep (the GPUs lent): commands and the owed round wait
            h.tell("harvest.waiting", {"reason": why})
            kno_harvest.set_status(cfg, state="waiting", reason=why)
            sleep(900)
            continue
        for c in kno_harvest.take(cfg):                 # the owner's commands come first
            log.info("command from the owner: %s", c["cmd"])
            if c["cmd"] == "now":
                kno_harvest.set_status(cfg, state="harvesting", started=time.time())
                h.round()
                kno_harvest.set_status(cfg, last_round=time.time())
            elif c["cmd"] == "batch":
                # C776: a batch from the routines' readings (N154) waits for the harvest being on and the disk's room;
                # the owner's own batch from the page goes as before
                if c.get("origin") == "reading" and (not cfg["AURORA_HARVEST_ENABLED"] or disk_low() is not None):
                    log.info("a reading's batch not taken: harvest off or the disk low")
                    continue
                h.batch(c.get("ids", []), c["id"])
            elif c["cmd"] == "wake":                      # the owner changed the domains: look again now
                next_round = time.time()
            elif c["cmd"] == "plan":                      # the owner asked the projection again now
                kno_harvest.set_status(cfg, plan_at=0)
        if not _stop and kno_harvest_plan.due(cfg) and cfg["AURORA_HARVEST_ENABLED"]:
            try:                                        # once a day: what is left, the room it takes (roadmap 95)
                kno_harvest.set_status(cfg, state="planning")
                kno_harvest.set_status(cfg, plan=kno_harvest_plan.build(h._get, cfg))
            except Exception as e:                      # noqa: BLE001 — a projection never stops the harvest
                log.warning("harvest plan not made: %s", e)
        if not cfg["AURORA_HARVEST_ENABLED"]:
            if not said_off:
                log.info("harvesting is off (AURORA_HARVEST_ENABLED=0): idle, alive for the health check")
                said_off = True
            kno_harvest.set_status(cfg, state="off", enabled=False)
            sleep(600)
            continue
        low = disk_low()
        if low is not None:                             # below the owner's cap: nothing new until room is made
            log.warning("only %.0f GB free (cap %d GB): not harvesting", low, cfg["AURORA_HARVEST_MIN_FREE_GB"])
            h.tell("harvest.waiting", {"reason": "disk", "free_gb": round(low), "cap_gb": cfg["AURORA_HARVEST_MIN_FREE_GB"]})
            kno_harvest.set_status(cfg, state="waiting", reason=f"disk: {low:.0f} GB free, cap {cfg['AURORA_HARVEST_MIN_FREE_GB']} GB")
            sleep(3600)
            continue
        if time.time() >= next_round:
            kno_harvest.set_status(cfg, state="harvesting", enabled=True, started=time.time())
            due = time.time() >= regular                 # the regular round; otherwise only "until exhausted"
            more = h.round(only_exhaust=not due)
            if due:
                regular = time.time() + cfg["AURORA_HARVEST_INTERVAL_H"] * 3600
            # more to take: the next stretch at once (each host is still asked at most once every DELAY_S)
            next_round = time.time() + 5 if more else regular
            kno_harvest.set_status(cfg, last_round=time.time())
        kno_harvest.set_status(cfg, state="idle", enabled=True, next_round=next_round)
        sleep(next_round - time.time())
    log.info("aurora-harvester stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
