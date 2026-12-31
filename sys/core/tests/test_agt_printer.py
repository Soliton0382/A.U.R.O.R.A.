# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Owner, 30 Dec: the chat reaches what the 🖨️ Printers and 🦠 Antivirus sections do («se in chat chiedo… a che punto
è… e viceversa… avviare una stampa»). A print sent from the chat waits for the approval card like the page's; the
tools come only when the request speaks of them, never in the anonymous chat; the «/» menu lists them."""
from types import SimpleNamespace

from aurora import agt_antivirus as AV, agt_printer as P, chat_commands as C, sys_age_gate, sys_anon


def test_the_tools_come_only_when_the_request_speaks_of_printing(monkeypatch):
    monkeypatch.setattr(P.sys_context, "anonymous_now", lambda: False)
    assert [t["name"] for t in P.offered(None, "a che punto è la stampa?")] == list(P.NAMES)
    assert P.offered(None, "progettami un porta pennarelli da 12 cm")
    assert P.offered(None, "che tempo fa domani?") == []
    monkeypatch.setattr(P.sys_context, "anonymous_now", lambda: True)
    assert P.offered(None, "a che punto è la stampa?") == []


def test_the_state_said_has_no_address_and_no_stale_progress_when_idle():
    st = {"state": "printing", "progress": 42, "file": "holder.gcode", "layer": 120, "layers": 500,
          "remaining_s": 7260, "elapsed_s": 3600, "temps": {"nozzle": 220, "bed": 60, "chamber": None},
          "slots": [{"slot": 1, "material": "PLA", "name": "PLA", "hex": "#FFFFFF", "loaded": True, "active": True}],
          "exceptions": [], "address": "198.51.100.9"}
    out = P.status_of(st)
    assert out["progress_pct"] == 42 and out["layer"] == 120 and out["remaining"] == "2 h 01 min"
    assert out["temps_c"] == {"nozzle": 220, "bed": 60} and out["slots"][0]["in_use"] is True
    assert "198.51.100.9" not in str(out)
    idle = P.status_of({**st, "state": "idle", "file": None})
    assert "progress_pct" not in idle and "remaining" not in idle and idle["state"] == "idle"


def test_a_print_from_the_chat_waits_for_the_approval_card(cfg, monkeypatch):
    from aurora import prt_library_job, prt_store
    monkeypatch.setattr(P.sys_context, "anonymous_now", lambda: False)
    monkeypatch.setattr(P, "_user", lambda: "someone")
    monkeypatch.setattr(prt_store, "mine", lambda cfg, user: [{"id": "p1", "name": "CC2"}])
    sent = {}
    monkeypatch.setattr(prt_library_job, "send", lambda cfg, user, jid, pid, plate: sent.update(
        jid=jid, pid=pid, plate=plate) or {"approval": "ap1", "status": "pending"})
    out = P.agent_call(SimpleNamespace(cfg=None), P.PRINT, {"job": "j1"})
    assert sent == {"jid": "j1", "pid": "p1", "plate": 1}
    assert out.startswith("SENT") and "approval card ap1" in out and "Nothing is printing yet" in out


def test_pause_or_stop_only_when_the_user_asked_in_the_conversation(cfg, monkeypatch):
    from aurora import prt_actions, prt_store
    monkeypatch.setattr(P.sys_context, "anonymous_now", lambda: False)
    monkeypatch.setattr(P, "_user", lambda: "someone")
    monkeypatch.setattr(prt_store, "mine", lambda cfg, user: [{"id": "p1", "name": "CC2"}])
    done = []
    monkeypatch.setattr(prt_actions, "command", lambda cfg, user, pid, what: done.append(what) or {})
    assert P.agent_call(SimpleNamespace(cfg=None, asked=False), P.COMMAND, {"what": "stop"}).startswith("ERROR")
    assert done == []
    assert P.agent_call(SimpleNamespace(cfg=None, asked=True, net_read=[]), P.COMMAND, {"what": "pause"}).startswith("DONE")
    assert done == ["pause"]


def test_several_printers_need_a_name(cfg, monkeypatch):
    from aurora import prt_store
    monkeypatch.setattr(prt_store, "mine", lambda cfg, user: [{"id": "a", "name": "Uno"}, {"id": "b", "name": "Due"}])
    assert P._printer(None, "u", "due")["id"] == "b"
    try:
        P._printer(None, "u", "")
    except LookupError as e:
        assert "Uno" in str(e) and "Due" in str(e)
    else:
        raise AssertionError("no printer named: refused")


def test_the_gates_know_the_new_tools():
    assert all(sys_age_gate.builtin_kind(n) == "home" for n in P.NAMES)
    assert all(sys_age_gate.builtin_kind(n) == "never" for n in AV.NAMES)
    assert set(P.ACTS) <= set(sys_anon.LOOP_ACTS)


def test_the_antivirus_report_read_short(monkeypatch):
    rep = {"installed": True, "mode": "auto", "engine": {"name": "AV"}, "health": {"state": "good"},
           "counts": {"open": 0}, "detections": [{"status": "closed", "severity": "high", "title": "test file",
                                                  "id": "x", "samples": ["long"]}],
           "scans": [{"at": 1, "file": "a.txt", "verdict": "clean", "ms": 1}], "news": [{"line": "l1"}]}
    b = AV.brief(rep)
    assert b["product"] == "AV" and b["detections"][0] == {"status": "closed", "severity": "high",
                                                            "received": None, "title": "test file", "count": None,
                                                            "source": None}
    assert "news" not in b and AV.brief(rep, True)["news"] == ["l1"]


def test_the_slash_menu_lists_the_sections():
    cmds = {c["cmd"] for c in C.listing("it", available=None)}
    assert {"/stampa", "/antivirus", "/astro", "/sicurezza", "/evidentia", "/salute", "/backup", "/routine",
            "/musica", "/diario"} <= cmds
    assert "/stampa" in {c["cmd"] for c in C.listing("it", available=set())}       # built in: always
    assert "/astro" not in {c["cmd"] for c in C.listing("it", available=set())}    # its plugin not connected
    assert C.forced("/print a che punto è?")[0]["cmd"] == "/stampa"
    assert P.WANTS.search(C.goal(C.forced("/stampa x")[0], "x"))                   # the forced goal brings the tools
    assert AV.WANTS.search(C.goal(C.forced("/antivirus x")[0], "x"))


def test_aurora_health_in_the_chat_the_whole_report_only_for_the_admin(monkeypatch):
    """C1183 (owner, 30 Dec: «check dello stato di salute di aurora» from the chat): the Status page's check."""
    from aurora import agt_health as H
    v = {"level": "warn", "checked": 1, "problems": ["disk: 9 % free"],
         "items": [{"name": "disk", "label": "Disco", "level": "warn", "text": "9 % free", "detail": "/srv"}]}
    b = H.brief(v, True)
    assert b["level"] == "warn" and b["problems"] == ["disk: 9 % free"]
    assert b["items"] == [{"label": "Disco", "level": "warn", "text": "9 % free"}]
    assert H.brief(v, False) == {"level": "warn", "checked": 1}
    monkeypatch.setattr(H.sys_context, "anonymous_now", lambda: False)
    assert H.offered(None, "Aurora, come stai? c'è qualcosa che non va?") and H.offered(None, "che tempo fa") == []
    assert sys_age_gate.builtin_kind(H.NAME) == "read"
    assert C.forced("/status x")[0]["cmd"] == "/stato" and H.WANTS.search(C.goal(C.forced("/stato x")[0], "x"))
