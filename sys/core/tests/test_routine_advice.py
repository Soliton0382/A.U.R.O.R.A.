# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's advice on the agents and routines, the ready-made sets and the colour themes (owner, 2026-10-08)."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from aurora import sys_routine_advice as A
from aurora import sys_routine_templates as T
from aurora import sys_routines

ROOT = Path(__file__).resolve().parents[1]


def _r(rid, title, kind="agent", at="07:00", **kw):
    return {"id": rid, "title": title, "kind": kind, "enabled": True, "schedule": {"every": "day", "at": at},
            **({"goal": title} if kind == "agent" else {}), **kw}


def test_the_code_finds_a_double_a_crowded_minute_a_failure_and_a_plugin_not_ready():
    rs = [_r("a", "Resoconto notturno degli alert del firewall"),
          _r("b", "Resoconto notturno del firewall", "tool", plugin="security", tool="security_night_report"),
          _r("c", "Bollettino meteo", "tool", plugin="weather", tool="weather_today"),
          _r("d", "Allerta meteo", "tool", "08:00", plugin="weather", tool="weather_alerts", last_ok=False, last_text="boom"),
          _r("e", "Spese", "tool", "09:00", plugin="expenses", tool="expense_summary")]
    out = A.checks(rs, {"security", "weather"})
    pause = {a["routine"] for a in out if a["action"] == "pause"}
    assert "b" in pause and "a" not in pause                    # the double: the tool one, the agent says more
    assert "e" in pause                                         # its plugin is not ready
    moved = [a for a in out if a["action"] == "change"]
    assert [a["change"]["schedule"]["at"] for a in moved] == ["07:30", "08:00"]   # 3 at 07:00: spread
    assert any(a["action"] == "run" and a["routine"] == "d" for a in out)


def test_aurora_s_proposals_are_checked_before_they_are_shown():
    rs = [_r("a", "Post del giorno", goal="pubblica")]
    reply = json.dumps([
        {"action": "change", "routine": "a", "title": "Correggi", "why": "x", "change": {"goal": "nuovo obiettivo"}},
        {"action": "change", "routine": "zzz", "title": "Inesistente", "change": {"goal": "x"}},
        {"action": "change", "routine": "a", "title": "Orario rotto", "change": {"schedule": {"every": "day", "at": "25:00"}}},
        {"action": "new", "routine": None, "title": "Agenda", "why": "y",
         "change": {"goal": "leggi l'agenda", "title": "Agenda", "plugins": ["calendar"],
                    "schedule": {"every": "custom", "times": ["07:15"], "group": "workdays"}, "notify": "if_any"}},
        {"action": "delete", "routine": "a", "title": "Cancella tutto"},
    ])
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=reply))
    out = A.review(llm, rs, [{"name": "calendar", "tools": ["calendar_agenda"]}])
    assert [(a["action"], a["title"]) for a in out] == [("change", "Correggi"), ("new", "Agenda")]
    assert out[1]["change"]["kind"] == "agent"


def test_a_copy_of_a_routine_and_a_second_proposal_on_one_routine_are_not_shown():
    """C395: two new agents with a routine's goal word for word; two contradicting changes of one routine."""
    goal = "Controlla i link nei post pubblicati nelle ultime 24 ore con linkcheck.check_link e segnala i sospetti."
    rs = [_r("l", "Link nei post", goal=goal, plugins=["facebook", "linkcheck"]), _r("f", "Firewall del mattino")]
    reply = json.dumps([
        {"action": "new", "routine": None, "title": "Verifica link", "why": "esiste già un agente uguale",
         "change": {"goal": goal, "title": "Verifica link", "plugins": ["facebook", "linkcheck"],
                    "schedule": {"every": "custom", "times": ["21:00"], "group": "all"}, "notify": "if_any"}},
        {"action": "change", "routine": "f", "title": "Solo se critico", "change": {"goal": "solo se critico"}},
        {"action": "change", "routine": "f", "title": "Settimanale", "change": {"notify": "never"}},
        {"action": "new", "routine": None, "title": "Agenda", "why": "y",
         "change": {"goal": "leggi l'agenda di domani e dimmi il primo impegno", "title": "Agenda", "plugins": ["calendar"],
                    "schedule": {"every": "custom", "times": ["21:15"], "group": "all"}, "notify": "if_any"}},
    ])
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=reply))
    out = A.review(llm, rs, [{"name": "calendar", "tools": ["calendar_agenda"]}])
    assert [a["title"] for a in out] == ["Solo se critico", "Agenda"]


def test_a_proposal_read_from_a_result_since_replaced_is_not_shown(cfg):
    """C395: a change proposed from a failure stayed open days after the routine worked again."""
    r = sys_routines.create(cfg, {"kind": "agent", "goal": "approfondisci una notizia", "title": "Approfondimento",
                                  "schedule": {"every": "day", "at": "10:00"}})
    sys_routines.record(cfg, r["id"], "la ricerca web non è configurata", False)
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=json.dumps(
        [{"action": "change", "routine": r["id"], "title": "Usa le notizie", "change": {"goal": "usa le notizie"}}])))
    fresh = A.review(llm, sys_routines.all_routines(cfg), [])
    A.remember(cfg, fresh)
    shown = lambda: [a["title"] for a in A.current(cfg, set())["items"] if a["by"] == "aurora"]
    assert shown() == ["Usa le notizie"]
    sys_routines.record(cfg, r["id"], "tre fonti trovate, una pagina con i link", True)
    assert shown() == []                                        # its premise is gone
    A.remember(cfg, A.review(llm, sys_routines.all_routines(cfg), []))
    assert shown() == ["Usa le notizie"]                        # proposed again from the new result: shown again


def test_a_paused_routine_is_left_alone_by_aurora():
    seen = {}
    def complete(system, user, *a, **k):
        seen["user"] = user
        return SimpleNamespace(answer=json.dumps([{"action": "change", "routine": "p", "title": "x", "change": {"goal": "y"}}]))
    rs = [_r("a", "Attiva"), {**_r("p", "In pausa"), "enabled": False}]
    assert A.review(SimpleNamespace(complete=complete), rs, []) == []
    assert "PAUSED BY THE OWNER (leave them): «In pausa»" in seen["user"]


def test_apply_and_dismiss_are_kept(cfg):
    sys_routines.create(cfg, {"kind": "tool", "plugin": "weather", "tool": "weather_today", "title": "Meteo",
                              "schedule": {"every": "day", "at": "07:30"}})
    sys_routines.create(cfg, {"kind": "tool", "plugin": "weather", "tool": "weather_today", "title": "Meteo bis",
                              "schedule": {"every": "day", "at": "07:30"}})
    items = A.current(cfg, {"weather"})["items"]
    assert len(items) == 1 and items[0]["action"] == "pause"
    A.apply(cfg, items[0]["id"], {"weather"})
    assert [r["enabled"] for r in sys_routines.all_routines(cfg)] == [True, False]
    assert A.current(cfg, {"weather"})["items"] == []
    A.remember(cfg, [{"action": "new", "routine": None, "title": "Agenda", "why": "",
                      "change": {"kind": "agent", "goal": "agenda", "title": "Agenda",
                                 "schedule": {"every": "custom", "times": ["07:15"], "group": "all"}}}])
    new = A.current(cfg, {"weather"})["items"][0]
    out = A.apply(cfg, new["id"], {"weather"})
    assert out["routine"]["by"] == "aurora"
    A.remember(cfg, [{**new, "by": None}])                    # the same proposal again: not shown twice
    assert A.current(cfg, {"weather"})["items"] == []


def test_a_set_adds_only_what_is_missing_and_can_work(cfg):
    out = T.apply(cfg, "home", "it", {"weather", "calendar"}, admin=False)
    assert "☀️ Bollettino meteo ogni mattina" in out["created"] and "📅 L'agenda di oggi" in out["created"]
    assert {s["why"] for s in out["skipped"]} == {"missing"}             # email, expenses not ready
    again = T.apply(cfg, "home", "it", {"weather", "calendar"}, admin=False)
    assert again["created"] == [] and all(s["why"] in ("present", "missing") for s in again["skipped"])
    assert all(r["by"] == "template:home" for r in sys_routines.all_routines(cfg))


def test_the_admin_s_sets_and_routines_are_never_offered_to_a_user(cfg):
    ready = {"security", "facebook", "news", "diary", "netintel"}
    user_view = {p["id"]: p for p in T.view(cfg, "it", ready, admin=False)}
    assert "security" not in user_view
    assert not any(i["kind"] == "story" for i in user_view["social"]["items"])
    with pytest.raises(KeyError):
        T.apply(cfg, "security", "it", ready, admin=False)
    T.apply(cfg, "social", "it", ready, admin=False)
    assert not any(r["kind"] == "story" for r in sys_routines.all_routines(cfg))
    admin_view = {p["id"]: p for p in T.view(cfg, "it", ready, admin=True)}
    assert any(i["kind"] == "story" for i in admin_view["social"]["items"])


def test_my_configuration_becomes_a_set_without_the_machine_s_routines_for_others(cfg):
    sys_routines.create(cfg, {"kind": "tool", "plugin": "weather", "tool": "weather_today", "title": "Meteo",
                              "schedule": {"every": "day", "at": "07:30"}})
    sys_routines.create(cfg, {"kind": "tool", "plugin": "security", "tool": "threat_hunt", "title": "Caccia",
                              "schedule": {"every": "hours", "hours": 6}})
    saved = T.save_mine(cfg, "La mia configurazione", "owner1")
    pack = next(p for p in T.view(cfg, "it", {"weather", "security"}, admin=False, user="alice") if p["id"] == saved["id"])
    assert [i["title"] for i in pack["items"]] == ["Meteo"] and not pack["mine"]
    with pytest.raises(PermissionError):
        T.delete_saved(cfg, saved["id"], "alice", admin=False)
    T.delete_saved(cfg, saved["id"], "owner1", admin=False)


def test_every_built_in_routine_is_valid():
    for pack in json.loads((ROOT / "config" / "routine_templates.json").read_text())["packs"]:
        for spec in pack["routines"]:
            r = {k: spec[k] for k in T.KEEP if k in spec}
            r["title"] = T._text(spec["title"], "it")
            if "goal" in spec:
                r["goal"] = T._text(spec["goal"], "it")
            sys_routines.validate(r)


def test_routes_of_the_advice_and_sets_need_a_login():
    src = (ROOT / "aurora" / "api" / "routine_advice.py").read_text()
    routes = re.findall(r'@router\.\w+\("([^"]+)", dependencies=\[Depends\((\w+)\)\]\)', src)
    assert len(routes) == 5 and all(dep == "auth" for _, dep in routes)
    assert src.count('dependencies=[Depends(may_manage("routines"))]') == 2     # C595: applying needs the permission
    assert "/v1/aurora/plugins/signature\", dependencies=[Depends(admin_only)]" in (ROOT / "aurora" / "api" / "agents.py").read_text()


def test_the_themes_change_only_tokens_and_every_theme_has_its_words():
    css = (ROOT / "webui" / "css" / "themes.css").read_text()
    js = (ROOT / "webui" / "js" / "theme.js").read_text()
    ids = re.findall(r'id: "(\w+)"', js)
    for i in ids[1:]:
        assert f':root[data-theme="{i}"]' in css
    it = json.loads((ROOT / "webui" / "i18n" / "it_IT.json").read_text())
    en = json.loads((ROOT / "webui" / "i18n" / "en_US.json").read_text())
    assert all(f"theme.{i}" in it and f"theme.{i}" in en for i in ids)
    tokens = set(re.findall(r"(--[\w-]+):", (ROOT / "webui" / "app.css").read_text().split("}")[0]))
    assert set(re.findall(r"(--[\w-]+):", css)) <= tokens                 # a theme never invents a token


def test_a_copy_is_seen_by_plugins_time_and_title_never_by_the_goals_words_alone():
    """C576 (10 Nov): six copies Aurora had proposed passed — the goal's words shared 0.12–0.47 of the copy's, while
    two different jobs reach 0.5; the paused routines were not looked at."""
    from aurora import sys_routine_advice as A
    day = lambda at: {"every": "day", "at": at}
    links_old = {"kind": "agent", "title": "Check the links in the page's posts", "plugins": ["social", "linkcheck"],
                 "goal": "Check every link with linkcheck.check_link", "schedule": day("21:00")}
    links_new = {"kind": "agent", "title": "Broken links in the posts", "plugins": ["linkcheck", "social"],
                 "goal": "If a link is broken tell the owner", "schedule": day("21:00")}
    weekly = {"kind": "agent", "title": "Archive check", "plugins": ["archive"], "goal": "archive.archive_status",
              "schedule": {"every": "week", "weekday": 0, "at": "11:30"}}
    nightly = {"kind": "agent", "title": "Nightly archive integrity", "plugins": ["archive"],
               "goal": "after the night's run use archive archive_status", "schedule": day("07:00")}
    offline = {"kind": "agent", "title": "Devices offline", "plugins": ["house"], "goal": "list sensor.x_y entity_id",
               "schedule": day("09:00")}
    power = {"kind": "agent", "title": "Power peaks", "plugins": ["house"], "goal": "read sensor.x_y entity_id power",
             "schedule": day("09:00")}
    week_agenda = {"kind": "agent", "title": "The week's agenda and advice", "plugins": ["calendar"],
                   "goal": "read calendar.agenda for 7 days and advise", "schedule": day("09:00")}
    today = {"kind": "tool", "title": "Today's agenda", "plugin": "calendar", "tool": "agenda", "schedule": day("08:15")}
    assert A.same_job(links_old, links_new) and A.same_job(weekly, nightly)
    assert not A.same_job(offline, power) and not A.same_job(week_agenda, today)
    paused = {**links_old, "id": "p1", "enabled": False}
    assert A._copy_of({**links_new}, {"p1": paused}) is paused          # a paused one counts: a change, not a new one


# ---- C727: a routine that publishes, at most once a day ------------------------------------------------------------
PUB = {"facebook": {"publish_post", "publish_photo", "publish_video"}, "mastodon": {"post_status"}}
POST_GOAL = "Leggi le notizie di astronomia e pubblica un post con facebook publish_post. Niente politica."


def test_what_publishes_is_read_from_the_tools_and_the_goal():
    assert A.publishing_tools()["facebook"] >= {"publish_post", "publish_photo", "publish_video"}
    assert "reply_comment" not in A.publishing_tools()["facebook"]          # a reply is not a post
    assert "telegram" not in A.publishing_tools()                            # a message to a person is not a page
    assert A.publishes(_r("a", "Post", goal=POST_GOAL, plugins=["facebook", "news"]), PUB)
    assert A.publishes(_r("b", "Post", goal=POST_GOAL, plugins=None), PUB)              # no list: every plugin
    assert A.publishes(_r("c", "Pagina", goal="Scrivi un pensiero e pubblicalo sulla pagina Facebook"), PUB)
    assert A.publishes(_r("d", "Toot", "tool", plugin="mastodon", tool="post_status"), PUB)
    assert not A.publishes(_r("e", "Post", goal=POST_GOAL, plugins=["news"]), PUB)      # facebook not among its plugins
    assert not A.publishes(_r("f", "Commenti", goal="Leggi i commenti con facebook list_comments e proponi "
                                                    "una risposta con facebook reply_comment"), PUB)
    assert not A.publishes(_r("g", "Statistiche", "tool", plugin="facebook", tool="page_stats"), PUB)
    assert not A.publishes({"kind": "story", "action": "publish", "title": "Reel"}, PUB)


def test_a_publishing_routine_run_often_is_brought_back_to_once_a_day_by_the_code():
    often = _r("a", "Post di astronomia", goal=POST_GOAL, schedule={"every": "hours", "hours": 2})
    twice = _r("b", "Post di fisica", goal=POST_GOAL, schedule={"every": "custom", "times": ["18:00", "08:30"],
                                                                 "group": "weekdays"})
    daily = _r("c", "Post di biologia", goal=POST_GOAL, schedule={"every": "custom", "times": ["12:00"], "group": "all"})
    hourly = _r("d", "Allerta meteo", "tool", plugin="weather", tool="weather_alerts", schedule={"every": "hours", "hours": 1})
    out = {a["routine"]: a for a in A.checks([often, twice, daily, hourly], {"facebook", "weather"}, PUB)
           if a["action"] == "change"}
    assert set(out) == {"a", "b"}                              # a reading routine may run every hour
    assert out["a"]["change"]["schedule"] == {"every": "custom", "times": [A.ONCE_AT], "group": "all"}
    assert out["b"]["change"]["schedule"] == {"every": "custom", "times": ["08:30"], "group": "weekdays"}
    assert A.per_day(A.once_a_day(often["schedule"])) == 1


def test_aurora_never_proposes_to_publish_more_than_once_a_day():
    """C727, the case of 20 Nov: the morning post set to every 2 hours by an applied proposal."""
    rs = [_r("a", "Post di scienza del mattino", goal=POST_GOAL, plugins=["facebook", "news"]),
          _r("w", "Allerta meteo", "tool", plugin="weather", tool="weather_alerts")]
    reply = json.dumps([
        {"action": "change", "routine": "a", "title": "Più post", "why": "la pagina cresce",
         "change": {"schedule": {"every": "hours", "hours": 2}}},
        {"action": "change", "routine": "w", "title": "Meteo ogni ora", "why": "allerte",
         "change": {"schedule": {"every": "hours", "hours": 1}}},
        {"action": "new", "routine": None, "title": "Post di chimica", "why": "",
         "change": {"goal": "Scegli una notizia di chimica e pubblicala con facebook publish_post", "title": "Chimica",
                    "plugins": ["facebook"], "schedule": {"every": "custom", "times": ["10:00", "16:00"], "group": "all"}}},
        {"action": "new", "routine": None, "title": "Post di geologia", "why": "",
         "change": {"goal": "Scegli una notizia di geologia e pubblicala con facebook publish_post", "title": "Geologia",
                    "plugins": ["facebook"], "schedule": {"every": "custom", "times": ["13:00"], "group": "all"}}},
    ])
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=reply))
    out = A.review(llm, rs, [{"name": "facebook", "tools": ["publish_post"]}], pub=PUB)
    assert [a["title"] for a in out] == ["Meteo ogni ora", "Post di geologia"]
    assert "once a day" in A.SYS_REVIEW


def test_a_proposal_kept_from_before_that_publishes_often_is_never_shown_nor_applied(cfg, monkeypatch):
    monkeypatch.setattr(A, "publishing", lambda c: PUB)
    r = sys_routines.create(cfg, {"kind": "agent", "goal": POST_GOAL, "title": "Post del mattino",
                                  "plugins": ["facebook"], "schedule": {"every": "custom", "times": ["08:30"], "group": "all"}})
    A.remember(cfg, [{"action": "change", "routine": r["id"], "title": "Ogni 2 ore", "why": "",
                      "change": {"schedule": {"every": "hours", "hours": 2}}}])
    assert A.current(cfg, {"facebook"})["items"] == []
    key = A._key({"action": "change", "routine": r["id"], "change": {"schedule": {"every": "hours", "hours": 2}}})
    with pytest.raises(KeyError):
        A.apply(cfg, key, {"facebook"})
    assert sys_routines.get(cfg, r["id"])["schedule"]["times"] == ["08:30"]


def test_c765_a_guess_a_move_late_for_its_own_result_and_a_copy_every_n_hours_are_not_shown():
    """28 Nov: the three open proposals were a private-repository guess («è probabile»), the night's plan moved from
    17:00 to 19:00 past its own «dark 18:30, start 19:00», and a camera agent every 4 hours beside a paused one."""
    plan = _r("p", "Pianificazione riprese notturne", plugins=["astro"], at="17:00",
              last_text="Dark time is 18:30-05:50. Start with the first target at 19:00.")
    paused = {"id": "o", "title": "Monitoraggio dispositivi offline", "kind": "agent", "enabled": False,
              "plugins": ["homeassistant"], "schedule": {"every": "hours", "hours": 4},
              "goal": "Usa homeassistant states e segnala i dispositivi unavailable."}
    news = _r("g", "Nuove issue", plugins=["github"], at="10:30", last_text="NIENTE")
    reply = json.dumps([
        {"action": "change", "routine": "g", "title": "Includi i privati", "why": "È probabile che ci siano repo privati.",
         "change": {"goal": "cerca anche nei privati"}},
        {"action": "change", "routine": "p", "title": "Alle 19", "why": "Previsioni migliori.",
         "change": {"schedule": {"every": "custom", "times": ["19:00"], "group": "all"}}},
        {"action": "change", "routine": "p", "title": "Alle 16", "why": "Più margine.",
         "change": {"schedule": {"every": "custom", "times": ["16:00"], "group": "all"}}},
        {"action": "new", "routine": None, "title": "Monitoraggio stato telecamera", "why": "È offline.",
         "change": {"goal": "Controlla la telecamera con local_tapo check.", "title": "Monitoraggio stato telecamera",
                    "plugins": ["local_tapo", "homeassistant"], "schedule": {"every": "hours", "hours": 4}}},
    ])
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=reply))
    out = A.review(llm, [plan, paused, news], [{"name": "astro"}, {"name": "github"}, {"name": "homeassistant"}])
    assert [a["title"] for a in out] == ["Alle 16"]              # earlier is fine; the other three are not shown
    assert A.same_job({"kind": "agent", "title": "Monitoraggio stato telecamera", "plugins": ["local_tapo", "homeassistant"],
                       "schedule": {"every": "hours", "hours": 4}}, paused)
    assert not A.same_job({"kind": "agent", "title": "Monitoraggio stato telecamera", "plugins": ["local_tapo"],
                           "schedule": {"every": "hours", "hours": 6}}, paused)      # another period: not a copy
    assert A.unsound({"action": "change", "routine": "p", "why": "ok",
                      "change": {"schedule": {"every": "day", "at": "19:00"}}}, {"p": plan})


def test_c839_a_wait_for_the_owner_s_approval_is_never_a_fault_to_fix():
    """3 Dec: two proposals read «⏳ Proposto, non ancora fatto — aspetta la tua approvazione» (the tool's WAITING) as
    a routine «stopped», and asked it to try other topics: every try one more approval. Invented routines."""
    from aurora import sys_routine_advice as A
    r = {"id": "r1", "title": "Post del giardino", "kind": "agent", "schedule": {"every": "day", "at": "09:00"},
         "last_text": "⏳ Proposto, non ancora fatto — aspetta la tua approvazione (🛎️ Approvazioni): un post sulle rose"}
    by_id = {"r1": r}
    fix_wait = {"action": "change", "routine": "r1", "why": "Il post è in attesa di approvazione e la routine si è fermata.",
                "change": {"goal": "Se il plugin rifiuta, prova un altro argomento."}}
    plugin_said = {"action": "change", "routine": "r1", "why": "Il plugin ha restituito WAITING.", "change": {"goal": "x"}}
    other = {"action": "change", "routine": "r1", "why": "Alle 9 si scontra con il resoconto del mattino.",
             "change": {"schedule": {"every": "day", "at": "08:30"}}}
    assert A.unsound(fix_wait, by_id) and A.unsound(plugin_said, by_id)
    assert not A.unsound(other, by_id)
    assert not A.unsound(fix_wait, {"r1": {**r, "last_text": "Pubblicato: un post sulle rose."}})   # no wait: kept
