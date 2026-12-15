# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C992 (owner, 8 Dec): the GPU-busy bar showed him «dream-…» of two other users. Another user's job is said with its
times only: never its title, in the bar nor in the «reasoner off» answer."""
import importlib
import sys

from aurora import sys_config, sys_context


def _api(cfg, monkeypatch):
    monkeypatch.setattr(sys_config, "get", lambda *a, **k: cfg)
    for m in [m for m in sys.modules if m.startswith("aurora.api")]:
        monkeypatch.delitem(sys.modules, m)
    for name in ("oai", "runs"):                                                     # the app's own order (svc_api)
        importlib.import_module(f"aurora.api.{name}")
    from aurora.api import core, core_route
    from aurora import sys_sleep
    monkeypatch.setattr(core, "_admin", lambda: "owner")
    monkeypatch.setattr(sys_sleep, "asleep", lambda *a, **k: False)
    return core_route


def test_another_users_video_is_said_without_its_title(cfg, monkeypatch):
    cr = _api(cfg, monkeypatch)
    monkeypatch.setattr(cr, "_video", {"busy": True, "title": "alice's secret trip", "ready_at": 2e9, "started": 1e9,
                                       "user": "alice"})
    tok = sys_context.CURRENT.set("owner")
    try:
        v = cr.gpu_busy()
        assert v["busy"] and v["other"] and v["title"] == "" and "alice" not in str(v)
        said = []
        from aurora import sys_busy
        monkeypatch.setattr(sys_busy, "WAIT_S", 0)                                   # told, not waited for here
        monkeypatch.setattr(cr, "pipeline", lambda: type("P", (), {"remember": lambda *a, **k: said.append(a[2].text)})())
        cr.video_busy_answer("ciao, come stai?", lambda e, d: said.append(d), "r1")
        assert "altro utente" in str(said[0]) and len(said) >= 2                     # the line, then the kept answer
        assert "secret" not in str(said) and "alice" not in str(said)
    finally:
        sys_context.CURRENT.reset(tok)
    tok = sys_context.CURRENT.set("alice")
    try:
        assert cr.gpu_busy()["title"] == "alice's secret trip"                        # her own job: hers to see
    finally:
        sys_context.CURRENT.reset(tok)


def test_a_dream_painted_for_another_user_hides_its_title(cfg, monkeypatch):
    cr = _api(cfg, monkeypatch)
    from aurora import mdl_image, sys_health
    monkeypatch.setattr(sys_health, "gpu_job", lambda c: "paint dream-20261208-071914 since 07:19:14")
    monkeypatch.setattr(sys_health, "_unit", lambda u: "inactive")
    mdl_image.who_file(cfg).parent.mkdir(parents=True, exist_ok=True)
    mdl_image.who_file(cfg).write_text("test", encoding="utf-8")
    tok = sys_context.CURRENT.set("owner")
    try:
        v = cr.gpu_busy()
        assert v["other"] and v["title"] == ""
    finally:
        sys_context.CURRENT.reset(tok)
    mdl_image.who_file(cfg).write_text("", encoding="utf-8")                          # the installation's own work
    assert cr.gpu_busy()["title"] == "dream-20261208-071914"                          # the admin's to see
