# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C816, the signed plugins (owner, 3 Dec: «a third way, no proxy»): Home Assistant, Mastodon, WebDAV and mail resolved a
user's address again at every call, so a name answering a public address at the check and this machine a moment later
(DNS rebinding) reached it. Now each call resolves once, checks, and connects to that very address. Fake resolvers,
fake sockets and a fake HTTP client: nothing is resolved or reached for real. Invented names and addresses."""
import importlib.util
import io
import json
from pathlib import Path

import pytest

from aurora import net_pinned, plg_host

PLUGINS = Path(__file__).resolve().parents[2] / "plugins"
PUBLIC, OTHER_PUBLIC = "9.9.9.9", "149.112.112.112"


class Rebinding:
    """Each lookup gives the next answer: the first a public address, the later ones this machine (rebinding)."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, host, port, *a, **k):
        self.asked.append(host)
        ip = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        return [(2, 1, 6, "", (ip, port))]


class FakeClient:
    made: list = []

    def __init__(self, **kw):
        self.kw = kw

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def request(self, method, url, headers=None, extensions=None, **kw):
        FakeClient.made.append({"method": method, "url": url, "headers": headers, "ext": extensions, **kw})
        import httpx
        return httpx.Response(200, json={"ok": True})


@pytest.fixture
def http(monkeypatch):
    import httpx
    FakeClient.made = []
    monkeypatch.setattr(httpx, "Client", FakeClient)
    return FakeClient.made


def test_p8_p9_rebinding_cannot_redirect_the_call_and_tls_keeps_the_name(monkeypatch, http):
    dns = Rebinding(PUBLIC, "127.0.0.1")
    monkeypatch.setattr(net_pinned, "resolve", dns)
    net_pinned.request("GET", "https://ha.example:8443/api/states", "AURORA_HA_URL", rule="public",
                       headers={"Authorization": "Bearer t"})
    assert dns.asked == ["ha.example"]                                  # asked once for this call
    got = http[0]
    assert got["url"] == f"https://{PUBLIC}:8443/api/states"            # the address checked, not a second answer
    assert got["headers"]["Host"] == "ha.example:8443" and got["headers"]["Authorization"] == "Bearer t"
    assert got["ext"] == {"sni_hostname": "ha.example"}                 # the certificate checked against the name
    with pytest.raises(net_pinned.Refused, match="this machine"):        # the next call: its own check, refused
        net_pinned.request("GET", "https://ha.example:8443/api/states", "AURORA_HA_URL", rule="public")
    assert len(http) == 1                                                # and nothing was sent


@pytest.mark.parametrize("ip,rule,ok", [
    (PUBLIC, "public", True), ("192.168.1.20", "public", False), ("127.0.0.1", "public", False),
    ("192.168.1.20", "house", True), ("127.0.0.1", "house", False), ("169.254.1.1", "house", False),
    ("127.0.0.1", "own", True), ("192.168.1.20", "own", True)])
def test_p11_who_reaches_what(monkeypatch, http, ip, rule, ok):
    monkeypatch.setattr(net_pinned, "resolve", Rebinding(ip))
    if ok:
        net_pinned.request("GET", "http://srv.example/x", "AURORA_HA_URL", rule=rule)
        assert http[0]["url"] == f"http://{ip}/x" and http[0]["ext"] == {}
    else:
        with pytest.raises(net_pinned.Refused):
            net_pinned.request("GET", "http://srv.example/x", "AURORA_HA_URL", rule=rule)
        assert http == []


def test_a_name_with_one_bad_answer_among_good_ones_is_refused(monkeypatch, http):
    monkeypatch.setattr(net_pinned, "resolve", lambda h, p, *a, **k: [(2, 1, 6, "", (PUBLIC, p)),
                                                                      (2, 1, 6, "", ("10.0.0.5", p))])
    with pytest.raises(net_pinned.Refused, match="local network"):
        net_pinned.request("GET", "http://srv.example/x", "AURORA_MASTODON_URL", rule="public")


def test_p12_the_policy_is_closed_when_the_host_said_nothing(monkeypatch):
    monkeypatch.delenv(net_pinned.ENV, raising=False)
    assert net_pinned.policy("AURORA_HA_URL") == "public"
    monkeypatch.setenv(net_pinned.ENV, json.dumps({"AURORA_HA_URL": "own"}))
    assert net_pinned.policy("AURORA_HA_URL") == "own" and net_pinned.policy("AURORA_WEBDAV_URL") == "public"
    monkeypatch.setenv(net_pinned.ENV, json.dumps({"AURORA_HA_URL": "anything"}))
    assert net_pinned.policy("AURORA_HA_URL") == "public"


class _View(dict):
    def __getitem__(self, k):
        return self.get(k, "")


def test_p12_the_host_computes_the_rule_per_user(cfg, monkeypatch):
    from aurora import sys_user_config, sys_users
    monkeypatch.setattr(sys_users.Users, "admin_name", lambda self: "boss")
    monkeypatch.setattr(sys_user_config, "for_user", lambda base, name: _View(AURORA_HA_URL="http://ha.house:8123"))
    m = {"env": ["AURORA_HA_URL", "AURORA_HA_TOKEN"]}
    assert json.loads(net_pinned.rules(cfg, m, "")) == {"AURORA_HA_URL": "own"}           # the admin
    cfg.values["AURORA_HA_URL"] = "http://HA.house:8123/"
    assert json.loads(net_pinned.rules(cfg, m, "carla")) == {"AURORA_HA_URL": "house"}    # the admin's own address
    cfg.values["AURORA_HA_URL"] = "http://ha.house:9999"
    assert json.loads(net_pinned.rules(cfg, m, "carla")) == {"AURORA_HA_URL": "public"}   # another port
    cfg.values["AURORA_HA_URL"] = "http://elsewhere.example:8123"
    assert json.loads(net_pinned.rules(cfg, m, "carla")) == {"AURORA_HA_URL": "public"}


def test_p12_the_plugin_gets_the_rule_and_its_manifest_cannot_set_it(cfg, tmp_path, monkeypatch):
    folder = tmp_path / "homeassistant"
    folder.mkdir()
    cfg.values["AURORA_PLUGIN_SANDBOX"] = False
    m = {"name": "homeassistant", "command": ["{python}", "server.py"], "env": ["AURORA_HA_URL"],
         "env_as": {"AURORA_HA_URL": "AURORA_PLUGIN_NET"}}
    with pytest.raises(RuntimeError, match="env_as"):                    # a name of Aurora's: refused
        plg_host.PluginHost(cfg)._params(plg_host.Plugin("homeassistant", folder, m))
    m.pop("env_as")
    env = plg_host.PluginHost(cfg)._params(plg_host.Plugin("homeassistant", folder, m)).env
    assert json.loads(env[net_pinned.ENV]) == {"AURORA_HA_URL": "own"}


# ---- IMAP and SMTP ---------------------------------------------------------------------------------------------------

class FakeSock:
    def __init__(self, greeting=b"220 mail ready\r\n"):
        self.greeting = greeting

    def makefile(self, mode):
        return io.BytesIO(self.greeting)

    def sendall(self, data):
        pass

    def close(self):
        pass


class FakeTLS:
    def __init__(self):
        self.names = []

    def wrap_socket(self, sock, server_hostname=None):
        self.names.append(server_hostname)
        return sock


@pytest.fixture
def sockets(monkeypatch):
    made = []
    monkeypatch.setattr(net_pinned, "connect", lambda addr, *a: made.append(addr) or FakeSock())
    return made


def test_p10_smtp_starttls_and_ssl_go_to_the_checked_address_tls_on_the_name(monkeypatch, sockets):
    monkeypatch.setattr(net_pinned, "resolve", Rebinding(PUBLIC, "127.0.0.1"))
    s = net_pinned.SMTP("mail.example", 587, "AURORA_EMAIL_SMTP_HOST", rule="public")
    assert sockets == [(PUBLIC, 587)] and s._host == "mail.example"     # starttls checks this name's certificate
    s.close()
    tls = FakeTLS()
    monkeypatch.setattr(net_pinned, "resolve", Rebinding(OTHER_PUBLIC, "127.0.0.1"))
    s = net_pinned.SMTP_SSL("mail.example", 465, "AURORA_EMAIL_SMTP_HOST", tls, rule="public")
    assert sockets[-1] == (OTHER_PUBLIC, 465) and tls.names == ["mail.example"]
    s.close()


def test_p10_imap_goes_to_the_checked_address_tls_on_the_name(monkeypatch, sockets):
    monkeypatch.setattr(net_pinned, "resolve", Rebinding(PUBLIC, "127.0.0.1"))
    tls = FakeTLS()
    m = net_pinned.IMAP4_SSL.__new__(net_pinned.IMAP4_SSL)              # the socket step alone (no IMAP dialogue)
    m._ip, m.host, m.port, m.ssl_context = net_pinned.checked_ip("imap.example", 993, "public"), "imap.example", 993, tls
    m._create_socket(30)
    assert sockets == [(PUBLIC, 993)] and tls.names == ["imap.example"]


def test_p11_mail_to_the_house_for_a_user_is_refused_before_any_socket(monkeypatch, sockets):
    monkeypatch.setattr(net_pinned, "resolve", Rebinding("192.168.1.9"))
    with pytest.raises(net_pinned.Refused):
        net_pinned.IMAP4_SSL("imap.example", 993, "AURORA_EMAIL_IMAP_HOST", FakeTLS(), rule="public")
    with pytest.raises(net_pinned.Refused):
        net_pinned.SMTP_SSL("smtp.example", 465, "AURORA_EMAIL_SMTP_HOST", FakeTLS(), rule="public")
    assert sockets == []


# ---- the four plugins ------------------------------------------------------------------------------------------------

def _load(name: str, monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location(f"plugin_{name}_c816", PLUGINS / name / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_the_four_plugins_connect_only_through_the_pinned_calls():
    for name in ("homeassistant", "mastodon", "nextcloud", "email"):
        src = (PLUGINS / name / "server.py").read_text()
        assert "net_pinned" in src, name
        for direct in ("httpx.request(", "httpx.get(", "httpx.put(", "httpx.post(", "imaplib.IMAP4", "smtplib.SMTP"):
            assert direct not in src, f"{name}: {direct}"


def test_home_assistant_for_a_user_is_not_redirected_by_rebinding(monkeypatch, http):
    ha = _load("homeassistant", monkeypatch, AURORA_HA_URL="http://ha.example:8123", AURORA_HA_TOKEN="t0k",
               AURORA_PLUGIN_NET=json.dumps({"AURORA_HA_URL": "public"}))
    monkeypatch.setattr(net_pinned, "resolve", Rebinding(PUBLIC, "127.0.0.1"))
    ha._call("GET", "/states")
    assert http[0]["url"] == f"http://{PUBLIC}:8123/api/states" and http[0]["headers"]["Host"] == "ha.example:8123"
    from mcp.server.mcpserver.exceptions import ToolError
    with pytest.raises(ToolError, match="AURORA_HA_URL: .*this machine"):
        ha._call("GET", "/states")
    assert len(http) == 1


def test_mastodon_and_webdav_take_the_same_road(cfg, monkeypatch, http):
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda: cfg)                  # the test's installation, never this one
    mas = _load("mastodon", monkeypatch, AURORA_MASTODON_URL="https://social.example", AURORA_MASTODON_TOKEN="t0k",
                AURORA_PLUGIN_NET=json.dumps({"AURORA_MASTODON_URL": "public"}))
    monkeypatch.setattr(net_pinned, "resolve", Rebinding(PUBLIC))
    mas._api("GET", "/api/v1/accounts/verify_credentials")
    assert http[-1]["url"] == f"https://{PUBLIC}/api/v1/accounts/verify_credentials"
    assert http[-1]["ext"] == {"sni_hostname": "social.example"}
    nc = _load("nextcloud", monkeypatch, AURORA_WEBDAV_URL="https://cloud.example/remote.php/dav/files/u/",
               AURORA_WEBDAV_USER="u", AURORA_WEBDAV_PASSWORD="p",
               AURORA_PLUGIN_NET=json.dumps({"AURORA_WEBDAV_URL": "own"}))
    monkeypatch.setattr(net_pinned, "resolve", Rebinding("127.0.0.1"))
    from mcp.server.mcpserver.exceptions import ToolError
    with pytest.raises(ToolError, match="this machine"):                 # the admin's WebDAV: never this machine (C426)
        nc._req("GET", nc._url("a.txt"))
    monkeypatch.setattr(net_pinned, "resolve", Rebinding("192.168.1.30"))
    nc._req("GET", nc._url("a.txt"))                                    # the admin's NAS in the house: as before
    assert http[-1]["url"] == "https://192.168.1.30/remote.php/dav/files/u/a.txt"


def test_email_sends_through_the_checked_address(monkeypatch, sockets):
    mail = _load("email", monkeypatch, AURORA_EMAIL_IMAP_HOST="imap.example", AURORA_EMAIL_SMTP_HOST="smtp.example:465",
                 AURORA_EMAIL_USER="me@example.org", AURORA_EMAIL_PASSWORD="pw",
                 AURORA_PLUGIN_NET=json.dumps({"AURORA_EMAIL_SMTP_HOST": "public"}))
    monkeypatch.setattr(net_pinned, "resolve", Rebinding("10.1.1.1"))
    from mcp.server.mcpserver.exceptions import ToolError
    with pytest.raises(ToolError, match="AURORA_EMAIL_SMTP_HOST"):
        mail.send_email("you@example.org", "s", "b")
    assert sockets == []
