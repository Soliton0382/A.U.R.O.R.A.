# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N154: what a routine reads is kept — its papers found, the arXiv ones queued to the harvester, a short memory, a
line in the projects it touches (never a reserved or archived one) — and said in the morning."""
import json

from aurora import kno_harvest, kno_morning, kno_reading as R, prj_policy, sys_routines

ITEM = ("📘 Post di scienza: un nuovo materiale termomagnetico con gadolinio converte calore in corrente.\n"
        "Fonte: https://arxiv.org/abs/2611.01234v2 e doi 10.1103/PhysRevB.110.064401. Anche arXiv:2610.05555 e "
        "https://doi.org/10.48550/arXiv.2609.11111.")


def _projects(cfg):
    base = cfg.path("AURORA_PROJECTS_DIR")
    for name, title in (("termomagnetico", "# Termomagnetico: corrente dal gadolinio"),
                        ("elica-chirale", "# Elica chirale termomagnetico gadolinio"), ("_vecchio-termomagnetico", "# x"),
                        ("stellarator-chirale", "# Stellarator")):
        (base / name).mkdir(parents=True, exist_ok=True)
        (base / name / "README.md").write_text(title + "\n", encoding="utf-8")
    prj_policy.save(cfg, "elica-chirale", {"riservato": True})
    return base


def test_the_papers_of_a_text_are_found_once_each():
    f = R.found(ITEM + " again arxiv.org/pdf/2611.01234")
    assert f["arxiv"] == ["2611.01234", "2610.05555", "2609.11111"]           # the arXiv DOI counted as its id
    assert f["doi"] == ["10.1103/PhysRevB.110.064401"]                        # the full stop after it left out
    assert R.found("nothing here, 10 kV and 2024.11") == {"arxiv": [], "doi": [], "links": []}
    news = R.found("1. Marte (https://www.ansa.it/scienza/marte_16f.html). 2. https://www.bbc.co.uk/news/articles/cmy8?at_medium=RSS&at_campaign=rss, e phys.org")
    assert news["links"] == ["https://www.ansa.it/scienza/marte_16f.html", "https://www.bbc.co.uk/news/articles/cmy8"]   # R1: the news read


def test_a_routine_s_reading_is_kept_queued_and_linked_never_to_a_reserved_project(cfg):
    base = _projects(cfg)
    e = R.seen(cfg, {"id": "r1", "title": "📘 Post di scienza"}, ITEM, now=1795800000.0)
    assert e["arxiv"] == ["2611.01234", "2610.05555", "2609.11111"] and e["projects"] == ["termomagnetico"]
    ids = [c for c in kno_harvest.take(cfg) if c["cmd"] == "batch"][0]["ids"]
    assert ids == e["arxiv"] + [f"doi:{d}" for d in e["doi"]] + [f"page:{u}" for u in e["links"]]   # N154 phase 2
    line = (base / "termomagnetico" / "novita.md").read_text(encoding="utf-8")
    assert "arXiv:2611.01234" in line and "https://doi.org/10.1103/PhysRevB.110.064401" in line and "«📘 Post di scienza»" in line
    assert "gadolinio" not in line                                              # C776: never the page's words
    assert not (base / "elica-chirale" / "novita.md").exists()                  # reserved
    assert not (base / "_vecchio-termomagnetico" / "novita.md").exists()        # archived
    assert not (base / "stellarator-chirale" / "novita.md").exists()            # one word is not enough
    assert R.seen(cfg, {"id": "r1"}, ITEM) is None and len(R.recent(cfg)) == 1  # nothing new: not again
    assert R.seen(cfg, {"id": "r1"}, "niente di nuovo") is None


def test_a_routine_s_result_goes_to_the_readings_and_the_morning_says_it(cfg, monkeypatch):
    _projects(cfg)
    sys_routines._save(cfg, "routines.json", [{"id": "r9", "title": "Novità dalla ricerca", "kind": "agent", "plugins": ["news", "web"],
                                               "schedule": {"every": "day", "at": "08:00"}, "enabled": True}])
    sys_routines.record(cfg, "r9", ITEM, True)
    assert R.recent(cfg)[0]["routine"] == "Novità dalla ricerca"
    read = kno_morning._read(cfg, 0)
    assert read == {"papers": 4, "news": 0, "queued": 3, "projects": ["termomagnetico"]}
    quiet = {"dream": "", "learned": [], "not_yet": [], "blocked": 0, "links_today": 0, "concepts": 0, "documents": 0,
             "passages": 0, "read": read}
    text = kno_morning.compose(quiet, "Ada", "Aurora")
    assert "📰 Nelle notizie ho trovato 4 articoli, 3 da importare; riguardano termomagnetico." in text
    sys_routines.record(cfg, "r9", ITEM.replace("2611.01234", "2611.09999"), False)   # a failed run: nothing kept
    assert len(R.recent(cfg)) == 1


def test_a_broken_reading_never_breaks_the_routine(cfg, monkeypatch):
    monkeypatch.setattr(R, "_seen", lambda *a: 1 / 0)
    assert R.seen(cfg, {"id": "x"}, ITEM) is None


def test_news_without_papers_are_kept_with_their_links_and_told(cfg):
    """R1 (28 Nov): the real results cite news pages (0 of 45 cited a paper): those are kept, once."""
    text = "Novità: 1. Vulcani su Marte, https://www.ansa.it/scienza/marte.html 2. Voyager, https://phys.org/news/voyager.html"
    e = R.seen(cfg, {"id": "n1", "title": "🔬 Novità dalla ricerca"}, text)
    assert e["links"] == ["https://www.ansa.it/scienza/marte.html", "https://phys.org/news/voyager.html"] and e["queued"]
    batch = [c for c in kno_harvest.take(cfg) if c["cmd"] == "batch"][0]      # phase 2: the pages opened for their paper
    assert batch["ids"] == ["page:https://www.ansa.it/scienza/marte.html", "page:https://phys.org/news/voyager.html"]
    assert batch["origin"] == "reading"
    assert R.seen(cfg, {"id": "n1"}, text) is None
    read = kno_morning._read(cfg, 0)
    quiet = {"dream": "", "learned": [], "not_yet": [], "blocked": 0, "links_today": 0, "concepts": 0, "documents": 0,
             "passages": 0, "read": read}
    assert "📰 Ho letto e conservato 2 notizie con il loro link." in kno_morning.compose(quiet, "Ada", "Aurora")


def test_only_reading_tools_and_reading_routines_make_readings(cfg):
    """A link checker's links are not what she read; a news tool's results are, even when the post cites none."""
    from types import SimpleNamespace
    sys_routines._save(cfg, "routines.json", [
        {"id": "lk", "title": "Report link rotti", "kind": "agent", "plugins": ["facebook", "linkcheck"], "enabled": True,
         "schedule": {"every": "day", "at": "21:00"}},
        {"id": "fb", "title": "📘 Post di scienza", "kind": "agent", "plugins": ["facebook", "news"], "enabled": True,
         "schedule": {"every": "day", "at": "09:45"}}])
    sys_routines.record(cfg, "lk", "Link rotto: https://example.org/rotto.html", True)
    assert R.recent(cfg) == []
    agent = SimpleNamespace(reads=[("news__news_headlines", "Voyager a un giorno luce https://phys.org/news/voyager.html"),
                                   ("facebook__list_posts", "post https://facebook.com/p/1")])
    sys_routines.record(cfg, "fb", "⏳ Proposto, non ancora fatto: facebook.publish_post", True, reads=R.reads_of(agent))
    assert [r["links"] for r in R.recent(cfg)] == [["https://phys.org/news/voyager.html"]]


def test_c776_a_linked_file_or_folder_is_never_followed_and_only_the_admin_feeds_the_harvester(cfg, tmp_path):
    import os
    base = _projects(cfg)
    outside = tmp_path / "outside.txt"
    outside.write_text("keep\n")
    os.symlink(outside, base / "termomagnetico" / "novita.md")
    (base / "gadolinio-termomagnetico").symlink_to(base / "termomagnetico")         # a linked project folder: skipped
    e = R.seen(cfg, {"id": "r1", "title": "x"}, ITEM)
    assert e["projects"] == [] and outside.read_text() == "keep\n"       # the link not written through, the reading kept
    many = " ".join(f"arXiv:2611.{10000 + i}" for i in range(50)) + " 10." + "1" * 5 + "/" + "a" * 500
    f = R.found(many)
    assert len(f["arxiv"]) == R.MAX_IDS and f["doi"] == []


def test_c776_a_user_s_routine_never_feeds_the_shared_harvester(cfg, monkeypatch):
    from aurora import sys_log
    monkeypatch.setattr(sys_log, "admin_name", lambda c: "ada")
    monkeypatch.setattr(type(cfg), "user", property(lambda self: "bob"), raising=False)
    e = R.seen(cfg, {"id": "r1", "title": "x"}, "arXiv:2611.01234")
    assert e["queued"] is False and not [c for c in kno_harvest.take(cfg) if c["cmd"] == "batch"]
