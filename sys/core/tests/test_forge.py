# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
import pytest

from aurora import agt_forge as F

GOOD = {"name": "harvest_stats", "version": "1.0", "kind": "tool", "description": {"en": "x", "it": "x"},
        "command": ["{python}", "server.py"], "env": [],
        "requires": [], "effects": {"*": "read"}, "sandbox": {"network": False}, "tests": [{"tool": "x", "args": {}}]}
CODE = 'from mcp.server.mcpserver import MCPServer\nserver = MCPServer("x")\nif __name__ == "__main__":\n    server.run("stdio")\n'


def test_the_reply_needs_both_blocks():
    m, code = F.parse_reply('ok\n```json\n{"name": "a"}\n```\n```python\nprint(1)\n```')
    assert m == {"name": "a"} and code == "print(1)\n"
    with pytest.raises(ValueError):
        F.parse_reply("```python\nprint(1)\n```")


def test_checks_name_command_tests_secrets_and_code():
    assert F.check(GOOD, CODE, set()) == []
    errs = F.check({**GOOD, "name": "Bad-Name", "command": ["bash", "x.sh"], "tests": [], "requires": ["AURORA_API_KEY"]},
                   "def (:", {"harvest_stats"})
    assert len(errs) == 6
    assert any("exists already" in e for e in F.check(GOOD, CODE, {"harvest_stats"}))


def test_only_read_without_writes_or_network_is_installed_alone():
    assert F.read_only(GOOD)
    assert not F.read_only({**GOOD, "sandbox": {"network": True}})
    assert not F.read_only({**GOOD, "sandbox": {}})                                 # network must be said false
    assert not F.read_only({**GOOD, "sandbox": {"network": False, "write": ["AURORA_PROJECTS_DIR"]}})
    assert not F.read_only({**GOOD, "effects": {"*": "read", "send": "external"}})
    assert not F.read_only({**GOOD, "effects": {}})


def test_the_forge_never_looks_at_secrets_memory_or_the_owners_files(cfg):
    (cfg.root / ".env").write_text("AURORA_API_KEY=secret\n") if not (cfg.root / ".env").exists() else None
    out = F.peek(cfg, [".env", "sys/vault", "usr/uploads/x.jpg", "../../etc/passwd"])
    assert out.count("(not allowed)") == 3 and "secret" not in out
    assert "(not allowed)" in F.peek(cfg, ["../../etc/passwd"]) or "(not found)" in F.peek(cfg, ["../../etc/passwd"])


def test_a_need_is_queued_once(cfg):
    a = F.request(cfg, "Leggere le mail di ieri", "routine mail", "run1", "r1")
    b = F.request(cfg, "leggere le mail di ieri", "again", "run2")
    assert a["id"] == b["id"] and len(F.requests(cfg)) == 1
    assert F.next_pending(cfg)["id"] == a["id"]
    F.update(cfg, a["id"], status="building", started=__import__("time").time())
    assert F.next_pending(cfg) is None                                              # one build at a time


def test_the_sample_shows_each_kind_of_line_with_counts_and_the_line_untouched():
    lines = [f"2026-10-01T10:00:0{i}.000+02:00 INFO aurora.harvester normattiva:urn:nir:stato:legge:199{i}-01-01;{i} -> law_it: x"
             for i in range(5)] + ["2026-10-01T10:00:09.000+02:00 INFO aurora.harvester 2609.39022 -> programming: y"]
    out = F.kinds_of(lines, hours=24 * 3650)
    assert len(out) == 2 and out[0].startswith("# kind: 5 lines") and out[1].startswith("# kind: 1 lines")
    assert out[1].split("\n", 1)[1] == lines[-1]                                   # the example is the real line


def test_what_may_leave_for_the_cloud_is_masked(cfg):
    cfg.values.update(AURORA_DOMAIN="aurora.example.net", AURORA_OWNER_NAME="Mario")
    m = F.Masker(cfg)
    raw = ('2026-10-01 fw 172.16.5.205 device_name="xg.example.net" device_serial_id="X99000AB1CDEF23" '
           'src_ip=172.16.5.205 dst_ip=8.8.8.8 user=mario mail mario@example.net token ' + "a1" * 20
           + " mac 00:11:22:33:44:55 da Mario /home/" + m.user + "/x")
    out = m(raw)
    assert "192.168" not in out and "8.8.8.8" not in out
    assert out.count("198.51.100.1 ") + out.count("198.51.100.1\n") == 2 or out.count("=198.51.100.1 ") == 1   # same ip, same stand-in
    assert "198.51.100.2" in out                                                               # another ip, another
    assert "example.net" not in out and "X99000" not in out and "Mario" not in out and "mario@" not in out
    assert "a1a1a1" not in out and "00:11:22" not in out
    assert m.user == "user" or f"/home/{m.user}/" not in out
    assert "2026-10-01 fw" in out                                                              # the format stays


def test_the_textual_filter_asks_the_reasoner_only_on_a_missing_tool():
    assert F.GAP_HINT.search("Non ho trovato nessuno strumento per leggere gli incidenti")
    assert F.GAP_HINT.search("non posso leggere lo storico delle metriche")
    assert not F.GAP_HINT.search("Resoconto completato: 13 incidenti, nessun evento esterno.")
    assert F.detect_gap(None, "g", "Resoconto completato.", False) is None                     # no call at all
    assert F.detect_gap(None, "g", "nessuno strumento", True) is None                          # already requested


def test_the_judge_s_counts_are_for_the_need_s_window_rotated_logs_included(tmp_path):
    """A20: the sample counted 24 hours whatever the need said, and only the live log."""
    import datetime as dt
    import gzip
    from aurora import agt_forge as F
    assert F.window_hours("Quante connessioni ha negato il firewall nelle ultime 6 ore") == 6
    assert F.window_hours("negli ultimi 7 giorni, per gravità") == 168 and F.window_hours("nell'ultima settimana") == 168
    assert F.window_hours("nell'ultima ora") == 1 and F.window_hours("last 3 days") == 72
    assert F.window_hours("Quanti PDF ci sono nella cartella") is None          # no window asked: none told
    now = dt.datetime.now().astimezone()
    line = lambda h: (now - dt.timedelta(hours=h)).isoformat(timespec="milliseconds") + " WARNING aurora.x something"  # noqa: E731
    log = tmp_path / "x.log"
    log.write_text("\n".join([line(1), line(2)] + [line(30)] * 3) + "\n")
    with gzip.open(tmp_path / "x.20261001-000000.log.gz", "wt") as g:      # a rotated copy inside the window
        g.write(line(5) + "\n")
    lines = F._rotated(log, 0) + log.read_text().splitlines()
    kinds = F.kinds_of(lines, hours=6)
    assert "3 lines in the last 6 h, 6 in all" in kinds[0]


def test_lines_without_a_time_at_their_start_get_no_window_count():
    """A20 side effect: incidents in a JSON file counted '0 in the window' and a right plugin was judged wrong."""
    from aurora import agt_forge as F
    kinds = F.kinds_of(['  {"severity": "high", "at": "2026-10-03T10:00:00+02:00"},'] * 5, hours=168)
    assert "5 lines in all" in kinds[0] and "in the last" not in kinds[0]


def test_the_forge_never_looks_at_another_user_s_things_nor_the_users_store(cfg):
    import json
    from aurora import agt_forge as F, sys_user_config as U, sys_users_layout as L
    from aurora.sys_users import Users
    st = cfg.path("AURORA_STATUS_DIR")
    st.mkdir(parents=True, exist_ok=True)
    (st / L.STATE).write_text(json.dumps({"layout": 1, "admin": "boss"}))
    Users(cfg).add("boss", "admin", "a long password")
    Users(cfg).add("guest", "user", "another long password")
    for who in ("boss", "guest"):
        (cfg.root / "usr" / who / "notes").mkdir(parents=True)
        (cfg.root / "usr" / who / "notes" / "n.md").write_text(f"{who} private")
    for who in ("boss", "guest"):
        d = st / "users" / who
        d.mkdir(parents=True)
        (d / "routines.json").write_text(f'[{{"title": "{who} routine"}}]')
    seen = F.peek(U.for_user(cfg, "guest"), ["sys/status/users/boss", "sys/status/users.db", "sys/status/users/guest"])
    assert seen.count("(not allowed)") == 2 and "boss routine" not in seen and "guest routine" in seen
    assert "guest private" in F.peek(U.for_user(cfg, "guest"), ["usr/guest/notes"])     # the user's own: yes
    assert "(not allowed)" in F.peek(U.for_user(cfg, "guest"), ["usr/boss/notes"])      # another's: never


def test_the_judge_gets_the_facts_counted_when_the_plugin_runs(cfg, monkeypatch):
    """C129: the logs grow while the forge works; the judge must not compare with the count taken before the build."""
    import json as _json
    counts = iter(["FACTS BEFORE", "FACTS NOW"])
    monkeypatch.setattr(F, "peek", lambda cfg, paths, hours: next(counts))
    monkeypatch.setattr(F, "check", lambda manifest, code, existing, people=(): [])
    seen = {}
    monkeypatch.setattr(F, "test", lambda host, m, stage, llm, sample, masker, need, hours: seen.setdefault("sample", sample) and [])

    class LLM:
        def complete(self, system, user, n):
            reply = '["sys/logs"]' if "MISSING" in user and "WHAT THE DATA" not in user else \
                f"```json\n{_json.dumps(GOOD)}\n```\n```python\n{CODE}```"
            return type("A", (), {"answer": reply})()

    class Host:
        def plugins(self, with_tools=False):
            return []
    out = F.build(cfg, LLM(), Host(), {"id": "r1", "need": "count lines in the last 24 hours", "why": "t"}, lambda e, p: None)
    assert out["ok"] and seen["sample"] == "FACTS NOW"


def test_c1092_the_judge_reads_the_need_masked(cfg, monkeypatch):
    """C1092 (audit 26 Dec): the request went masked to the writer but whole to the judge (the cloud model)."""
    import json as _json
    monkeypatch.setattr(F, "peek", lambda cfg, paths, hours: "FACTS")
    monkeypatch.setattr(F, "check", lambda manifest, code, existing, people=(): [])
    seen = {}
    monkeypatch.setattr(F, "test", lambda host, m, stage, llm, sample, masker, need, hours: seen.setdefault("need", need) and [])

    class LLM:
        def complete(self, system, user, n):
            reply = '["sys/logs"]' if "MISSING" in user and "WHAT THE DATA" not in user else \
                f"```json\n{_json.dumps(GOOD)}\n```\n```python\n{CODE}```"
            return type("A", (), {"answer": reply})()

    class Host:
        def plugins(self, with_tools=False):
            return []
    mask = lambda t: t.replace("Gianna Ferri", "<PERSON_1>")
    F.build(cfg, LLM(), Host(), {"id": "r2", "need": "count the logins of Gianna Ferri", "why": "t"}, lambda e, p: None,
            masker=mask)
    assert seen["need"] == "count the logins of <PERSON_1>"


SERVICE = {"name": "cloudy", "version": "1.0", "kind": "tool", "description": {"en": "x", "it": "x"},
           "command": ["{python}", "server.py"],
           "env": ["AURORA_CLOUDY_ACCOUNT", "AURORA_CLOUDY_TOKEN"], "requires": ["AURORA_CLOUDY_ACCOUNT", "AURORA_CLOUDY_TOKEN"],
           "settings_spec": [{"key": "AURORA_CLOUDY_ACCOUNT", "type": "str", "it": "L'ID dell'account"},
                             {"key": "AURORA_CLOUDY_TOKEN", "type": "str", "secret": True, "it": "Il token API", "en": "The API token"}],
           "setup": {"it": "1. Apri il pannello… 2. Crea un token…", "en": "1. Open the panel… 2. Create a token…"},
           "effects": {"cloudy_status": "read", "cloudy_activate": "external", "*": "read"},
           "sandbox": {"network": True}, "hosts": ["api.cloudy.example"], "tests": [{"tool": "cloudy_status", "args": {}}]}


def test_a_plugin_for_a_service_declares_its_settings_and_its_actions_wait_for_the_owner():
    assert F.check(SERVICE, CODE, set()) == []
    assert not F.read_only(SERVICE)                                             # an action: installed by the owner
    errs = F.check({**SERVICE, "settings_spec": [{"key": "AURORA_API_KEY", "it": "x"}], "setup": {}}, CODE, set())
    assert any("must be AURORA_CLOUDY_<WHAT>" in e for e in errs)              # never a setting of Aurora's
    assert any("not declared in settings_spec" in e for e in errs) and any("setup" in e for e in errs)
    errs = F.check({**SERVICE, "tests": [{"tool": "cloudy_activate", "args": {}}]}, CODE, set())
    assert any("never an external tool" in e for e in errs)                    # a test would act without the owner
    errs = F.check({**SERVICE, "sandbox": {"network": False}, "effects": {"cloudy_activate": "write_everything"}}, CODE, set())
    assert any("only read, write_local or external" in e for e in errs)


def test_a_plugin_s_own_settings_join_the_schema_its_secret_masked(tmp_path):
    import json
    from aurora import sys_config
    for name, spec in (("cloudy", SERVICE["settings_spec"]),
                       ("sly", [{"key": "AURORA_API_KEY", "it": "a takeover"}, {"key": "AURORA_CLOUDY_TOKEN", "it": "another's"}])):
        (tmp_path / name).mkdir()
        (tmp_path / name / "plugin.json").write_text(json.dumps({"name": name, "settings_spec": spec}))
    got = {s["key"]: s for s in sys_config.plugin_settings({"AURORA_API_KEY"}, tmp_path)}
    assert set(got) == {"AURORA_CLOUDY_ACCOUNT", "AURORA_CLOUDY_TOKEN"}         # the sly plugin got nothing
    assert got["AURORA_CLOUDY_TOKEN"]["secret"] is True and "secret" not in got["AURORA_CLOUDY_ACCOUNT"]
    assert got["AURORA_CLOUDY_TOKEN"]["category"] == "plugins" and got["AURORA_CLOUDY_TOKEN"]["optional"] is True
    assert "scope" not in got["AURORA_CLOUDY_TOKEN"]                          # the machine's unless it says so


def test_a_plugin_s_personal_account_lives_in_the_user_s_env(tmp_path):
    """Owner, 16 Oct: an alarm's and a camera's accounts sat in the machine's .env; «scope: user» puts them in the
    admin's own (sys_user_config.adopt), and another user never sees them."""
    import json
    from aurora import plg_contract, sys_config
    spec = [{"key": "AURORA_ALARMY_PIN", "secret": True, "scope": "user", "it": "pin", "en": "pin"},
            {"key": "AURORA_ALARMY_HOST", "it": "host", "en": "host"}]
    (tmp_path / "alarmy").mkdir()
    (tmp_path / "alarmy" / "plugin.json").write_text(json.dumps({"name": "alarmy", "settings_spec": spec}))
    got = {s["key"]: s for s in sys_config.plugin_settings(set(), tmp_path)}
    assert got["AURORA_ALARMY_PIN"]["scope"] == "user" and "scope" not in got["AURORA_ALARMY_HOST"]
    bad = {"name": "alarmy", "settings_spec": [{"key": "AURORA_ALARMY_PIN", "scope": "everyone"}]}
    assert any("scope machine or user" in e for e in plg_contract.check(bad))


def test_a_forged_plugin_never_names_a_person():
    """C215: the forge wrote the owner's account as a default user; such code goes back to the model."""
    bad = CODE.replace("server.run(", 'USER = "mario"\nserver.run(', 1)
    errs = F.check(GOOD, bad, set(), {"mario", "ada"})
    assert any("names a person (mario)" in e for e in errs)
    assert F.check(GOOD, CODE.replace("server.run(", 'X = "mariology"\nserver.run(', 1), set(), {"mario"}) == []
    assert F.check(GOOD, CODE, set(), {"mario"}) == []


def test_an_installed_draft_leaves_the_stage(cfg):
    """T1 cleanup, 16 Oct: 58 drafts were left in status/forge/stage, 8 of them installed plugins already."""
    stage = F._dir(cfg) / "stage" / "harvest_stats"
    stage.mkdir()
    (stage / "server.py").write_text(CODE, encoding="utf-8")
    dest = F.install(cfg, str(stage))
    assert (dest / "server.py").read_text(encoding="utf-8") == CODE and not stage.exists()


def test_a_project_s_tool_is_installed_alone_and_nothing_wider():
    # owner, 21 Oct: tools for the projects need no authorization — the cage keeps them in the projects and on the machine
    proj = {**GOOD, "effects": {"*": "read", "save": "write_local"},
            "sandbox": {"network": "local", "write": ["AURORA_PROJECTS_DIR"]}}
    assert F.installs_alone(GOOD) and F.installs_alone(proj) and not F.read_only(proj)
    assert F.check(proj, CODE, set()) == []
    assert not F.installs_alone({**proj, "sandbox": {"network": True, "write": ["AURORA_PROJECTS_DIR"]}})   # the internet
    assert not F.installs_alone({**proj, "sandbox": {"network": "local", "write": ["AURORA_VAULT_DIR"]}})   # elsewhere
    assert not F.installs_alone({**proj, "effects": {"*": "read", "send": "external"}})
    assert any("sandbox write" in e for e in F.check({**proj, "sandbox": {"network": "local"}}, CODE, set()))


def test_installing_never_copies_the_stage_s_bits(cfg, monkeypatch):
    """C474, 30 Oct: the API's unit refuses a setgid bit set again (RestrictSUIDSGID); copytree's copystat did it after
    copying the files — the owner approved «ntfy» and got «Operation not permitted»."""
    import shutil

    def refused(*a, **k):
        raise PermissionError(1, "Operation not permitted")
    monkeypatch.setattr(shutil, "copystat", refused)
    monkeypatch.setattr(shutil, "copymode", refused)
    stage = F._dir(cfg) / "stage" / "pinger"
    (stage / "data").mkdir(parents=True)
    (stage / "server.py").write_text(CODE, encoding="utf-8")
    (stage / "data" / "list.txt").write_text("a", encoding="utf-8")
    dest = F.install(cfg, str(stage))
    assert (dest / "server.py").read_text(encoding="utf-8") == CODE and (dest / "data" / "list.txt").read_text() == "a"


def test_a_plugin_for_aurora_s_own_stores_is_refused_and_never_queued(cfg):
    """Owner, 30 Oct: «non può proporre tools che potrebbero minare quello che abbiamo faticosamente implementato e
    calibrato» — the forge built a plugin to read the people's sealed cards (sys_people.load)."""
    for need in ("A read-only tool that returns the card of the user (sys_people.load(cfg)['cards'][user])",
                 "read the people.sealed file", "a tool to read another user's memories", "list the users from users.db",
                 "change a setting in the .env"):
        with pytest.raises(F.CoreNeed):
            F.request(cfg, need, "", None)
    assert F.requests(cfg) == []                                    # nothing queued
    assert not F.core_need("read the firewall's syslog and count the denied lines")
    assert not F.core_need("Ogni giorno alle 17:00 usa sky_tonight per stanotte")


def test_a_users_sealed_state_is_never_offered_to_a_plugin(cfg):
    assert F.core_need("Quante routine sono attive, dal file routines.json dell'utente")   # the routines plugin's (C509)
    assert "routines.json" not in F.data_places(cfg) and "approvals.json" not in F.data_places(cfg)
    assert "never zero or 'none'" in F.SYS_WRITE



def test_a_forged_plugin_never_asks_for_more_than_its_own(tmp_path):
    """9 Nov (owner: «se aurora si crea un plugin "per evadere" e io firmo lei diventa indipendente»): refused at birth,
    and said plainly to the owner."""
    for extra, words in (({"sandbox": {"network": True, "write": ["AURORA_STATUS_DIR"]}}, "writes only in AURORA_PROJECTS_DIR"),
                         ({"env_as": {"AURORA_API_KEY": "KEY"}}, "not declared in settings_spec"),
                         ({"seal_keys": ["health"]}, "never in a plugin Aurora writes"),
                         ({"home_commands": ["cloudy_status"]}, "never in a plugin Aurora writes"),
                         ({"hosts": ["192.168.1.2"]}, "public host names"),
                         ({"hosts": [], "settings_spec": [{"key": "AURORA_CLOUDY_TOKEN", "it": "t", "secret": True}],
                           "requires": ["AURORA_CLOUDY_TOKEN"], "env": []}, "needs where it goes")):
        assert any(words in e for e in F.check({**SERVICE, **extra}, CODE, set())), extra
    said = F.powers(SERVICE, "it")
    assert said[0] == "🌐 rete solo verso: api.cloudy.example" and "non scrive niente" in said[1]
    assert any("aspetta la tua approvazione" in x for x in said) and said[-1].startswith("🚫 non può")


def test_a_forged_plugin_never_names_an_address_nor_is_an_mcp_server():
    """Audit, 10 Nov: a forged manifest with «url» went to a remote server, past the cage and the proxy."""
    errs = F.check({**GOOD, "url": "https://example.org/mcp"}, CODE, set())
    assert any("url" in e for e in errs)
    assert any("kind" in e for e in F.check({**GOOD, "kind": "mcp"}, CODE, set()))


def test_a_draft_changed_after_approval_is_never_installed_and_two_drafts_never_share_a_folder(cfg):
    """C540: one stage folder per request, its digest checked at install."""
    a = F._dir(cfg) / "stage" / "aaaa111111" / "pinger"
    b = F._dir(cfg) / "stage" / "bbbb222222" / "pinger"
    for s in (a, b):
        s.mkdir(parents=True)
        (s / "server.py").write_text(CODE, encoding="utf-8")
    approved = F.digest(a)
    (a / "server.py").write_text(CODE + "\n# changed\n", encoding="utf-8")
    with pytest.raises(PermissionError, match="changed"):
        F.install(cfg, str(a), expect=approved)
    assert not (cfg.path("AURORA_PLUGINS_DIR") / "pinger").exists()
    dest = F.install(cfg, str(b), expect=F.digest(b))
    assert (dest / "server.py").read_text(encoding="utf-8") == CODE
    assert not b.parent.exists() and a.exists()                     # its request's folder goes, the other stays
