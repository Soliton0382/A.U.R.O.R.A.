# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
import base64
import time
from types import SimpleNamespace

import pytest

from aurora import sys_push
from conftest import private  # noqa: E402 — who may read a file, asked of this system

SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc", "keys": {"p256dh": "k", "auth": "a"}}


def test_vapid_key_is_made_once_private_and_well_formed(cfg):
    k1, k2 = sys_push.public_key(cfg), sys_push.public_key(cfg)
    raw = base64.urlsafe_b64decode(k1 + "=" * (-len(k1) % 4))
    assert k1 == k2 and len(raw) == 65 and raw[0] == 4                # uncompressed P-256 point
    assert private(cfg.path("AURORA_STATUS_DIR") / "push" / "vapid_private.pem")


def test_subscriptions_are_validated_and_deduplicated(cfg):
    with pytest.raises(ValueError):
        sys_push.subscribe({"endpoint": "http://plain/x", "keys": {}}, None, cfg)
    assert sys_push.subscribe(SUB, "pc", cfg) == 1 and sys_push.subscribe(SUB, "pc", cfg) == 1
    assert sys_push.unsubscribe(SUB["endpoint"], cfg) == 0


def test_only_the_events_the_owner_chose_notify(cfg):
    cfg.values["AURORA_PUSH_EVENTS"] = "incident,dream"
    assert sys_push.message("rem.dream", {"text": "x" * 400}, cfg)["body"].endswith("…")
    assert sys_push.message("rem.thought", {"text": "t"}, cfg) is None
    assert sys_push.message("run.end", {}, cfg) is None
    assert sys_push.message("incident", {"title": "ips_alert · 1.2.3.4"}, cfg)["view"] == "security"


def test_gone_subscriptions_are_dropped(cfg, monkeypatch):
    import pywebpush
    sys_push.subscribe(SUB, None, cfg)
    sys_push.subscribe({**SUB, "endpoint": "https://fcm.googleapis.com/fcm/send/ok"}, None, cfg)

    def fake(info, data, **kw):
        if info["endpoint"].endswith("abc"):
            raise pywebpush.WebPushException("gone", response=SimpleNamespace(status_code=410))
    monkeypatch.setattr(pywebpush, "webpush", fake)
    out = sys_push.send(sys_push.message("test", {}, cfg), cfg)
    assert out == {"sent": 1, "dropped": 1, "failed": 0} and sys_push.count(cfg) == 1


def test_each_channel_follows_the_owners_choice(cfg):
    p = sys_push.set_prefs(cfg, {"push": ["update", "nonsense"], "webui": sys_push.PRESETS["all"]})
    assert p["push"] == ["update"] and set(p["webui"]) == set(sys_push.KINDS)
    assert sys_push.message("update.available", {"text": "3 novità"}, cfg, "push")["view"] == "approvals"
    assert sys_push.message("rem.dream", {"text": "x"}, cfg, "push") is None
    assert sys_push.message("rem.dream", {"text": "x"}, cfg, "webui")["title"]
    sys_push.set_prefs(cfg, {"push": [], "webui": []})
    assert sys_push.message("incident", {"title": "t"}, cfg, "webui") is None


def test_a_device_confirms_a_push_once_and_only_a_real_one(cfg, monkeypatch):
    import json
    import time
    import pywebpush
    sys_push.subscribe(SUB, None, cfg)
    sys_push.subscribe({**SUB, "endpoint": "https://fcm.googleapis.com/fcm/send/two"}, None, cfg)
    payloads = []
    monkeypatch.setattr(pywebpush, "webpush", lambda info, data, **kw: payloads.append(json.loads(data)))
    sys_push.send(sys_push.message("test", {}, cfg), cfg)
    pid = payloads[0]["id"]
    assert len(pid) == 16 and payloads[1]["id"] == pid                 # one id per push, the same on every device
    assert not sys_push.ack("0" * 16, SUB["endpoint"], cfg)              # an id never sent
    assert sys_push.ack(pid, SUB["endpoint"], cfg) and not sys_push.ack(pid, SUB["endpoint"], cfg)
    assert not sys_push.ack("../../etc", SUB["endpoint"], cfg)
    monkeypatch.setattr(time, "time", lambda real=time.time(): real + 120)      # past the one minute still on its way
    assert sys_push.delivery(cfg) == {"days": 7, "pushes": 1, "accepted": 2, "confirmed": 1, "rate": 0.5}


def test_each_kind_is_shown_or_masked_on_the_phone_as_the_user_chooses(cfg):
    """Owner, 30 Oct: all in clear, each user choosing kind by kind which ones show only the neutral line."""
    cfg.values["AURORA_PUSH_PRIVATE"] = False                                 # recommended: all in clear
    weather = {"title": "☀️", "body": "Sole, 18 gradi", "tag": "aurora-weather"}
    thought = {"title": "💭", "body": "Zanzibar violetto", "tag": "aurora-thought"}
    cal = {"title": "📅", "body": "Dentista alle 9", "tag": "aurora-calendar-k1"}
    assert sys_push.prefs(cfg)["masked"] == [] and sys_push.outgoing(thought, cfg)["body"] == "Zanzibar violetto"
    p = sys_push.prefs(cfg)
    sys_push.set_prefs(cfg, {**p, "masked": ["thought", "calendar", "not-a-kind"]})
    assert sys_push.prefs(cfg)["masked"] == ["thought", "calendar"]
    assert sys_push.outgoing(weather, cfg)["body"] == "Sole, 18 gradi"
    assert sys_push.outgoing(thought, cfg)["body"] == "Aurora ha qualcosa per te"
    assert sys_push.outgoing(cal, cfg)["body"] == "Aurora ha qualcosa per te"
    assert sys_push.outgoing({"title": "📞", "body": "senza tipo"}, cfg)["body"] == "senza tipo"   # no kind: the setting
    cfg.values["AURORA_PUSH_PRIVATE"] = True
    assert sys_push.outgoing(weather, cfg)["body"] == "Sole, 18 gradi"           # a choice saved wins over the start


def test_the_chat_says_what_the_owner_chose_and_never_twice(cfg):
    """Proactive messages (owner, 9 Nov): the chat channel's suggestion, a choice saved before it, a kind chat-born."""
    import json
    assert sys_push.prefs(cfg)["chat"] == sys_push.CHAT_SUGGESTED                      # never chosen
    f = sys_push._mine(cfg) / "prefs.json"
    f.write_text(json.dumps({"push": ["incident"], "webui": [], "known": list(sys_push.KINDS)}))
    assert sys_push.prefs(cfg)["chat"] == sys_push.CHAT_SUGGESTED                      # saved before the channel
    assert sys_push.message("forge.installed", {"text": "pdf_tools"}, cfg, "chat")["body"] == "pdf_tools"
    sys_push.set_prefs(cfg, {"push": [], "webui": [], "chat": ["incident", "dream"]})
    assert sys_push.message("forge.installed", {"text": "x"}, cfg, "chat") is None    # not chosen
    assert sys_push.message("incident", {"title": "ips"}, cfg, "chat")["view"] == "security"
    assert sys_push.message("rem.dream", {"text": "x"}, cfg, "chat") is None          # its own bubble in the chat


def test_a_told_event_lands_in_the_chats_feed(cfg, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)   # C1008: api.core reads the config at import (C683)
    from aurora.api import core, knowledge
    monkeypatch.setattr(core, "cfg", cfg)
    monkeypatch.setattr(knowledge, "cfg", cfg)
    kept = []                                            # the history (conftest keeps it off the disk)
    monkeypatch.setattr(sys_push, "remember", lambda msg, event, channels, cfg: kept.append(
        {"at": time.time(), "event": event, "title": msg["title"], "body": msg["body"], "view": msg["view"], "channels": channels}))
    monkeypatch.setattr(sys_push, "history", lambda cfg, n=200: kept[::-1])
    sys_push.set_prefs(cfg, {"push": [], "webui": [], "chat": ["plugin"]})
    core._push("forge.installed", {"text": "pdf_tools"})
    core._push("rem.thought", {"text": "not for the chat"})
    assert [k["channels"] for k in kept] == [["chat"]]
    assert any(a["event"] == "chat.told" for a in core._activity)                     # an open chat shows it now
    told = knowledge.told_lately(datetime.now(timezone.utc) - timedelta(hours=1))
    assert [(x["role"], x["text"], x["view"]) for x in told] == [("told", "pdf_tools", "plugins")]
    assert not knowledge.told_lately(datetime.now(timezone.utc) + timedelta(hours=1))  # older than the window: not said


def test_a_notification_speaks_the_readers_language(cfg):
    """9 Nov: the language chosen in the WebUI is the person's; their notifications follow it, not the machine's."""
    import dataclasses
    import json
    cfg.values["AURORA_LANG_DEFAULT"] = "it_IT"
    cfg.path("AURORA_STATUS_DIR").mkdir(parents=True, exist_ok=True)
    (cfg.path("AURORA_STATUS_DIR") / "ui_prefs.json").write_text(json.dumps({"anna": {"lang": "en_US"}}))
    anna, luca = dataclasses.replace(cfg, user="anna", base=cfg), dataclasses.replace(cfg, user="luca", base=cfg)
    sys_push.set_prefs(anna, {"push": ["update"], "webui": [], "chat": []})
    sys_push.set_prefs(luca, {"push": ["update"], "webui": [], "chat": []})
    assert sys_push.message("update.available", {"text": "x"}, anna)["title"].startswith("⬆️ Aurora update")
    assert sys_push.message("update.available", {"text": "x"}, luca)["title"].startswith("⬆️ Aggiornamento")


def test_c1090_only_a_browsers_push_service_is_an_endpoint(cfg):
    """C1090 (audit 26 Dec): any https endpoint was POSTed to — the LAN through Aurora."""
    for bad in ("https://192.168.1.1/x", "https://localhost:9700/v1", "https://fcm.googleapis.com.evil.io/x",
                "https://user@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x"):
        with pytest.raises(ValueError):
            sys_push.subscribe({**SUB, "endpoint": bad}, None, cfg)
    for good in ("https://fcm.googleapis.com/fcm/send/a", "https://updates.push.services.mozilla.com/wpush/v2/a",
                 "https://wns2-db5p.notify.windows.com/w/?token=a", "https://web.push.apple.com/a"):
        assert sys_push.push_host(good)
