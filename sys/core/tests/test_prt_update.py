# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 C: the slicer's weekly check — a newer release's presets built beside the current ones, a trial copy for the
services only, the same invented models sliced by both versions (the stand-in slicer; the «new» one scaled), the
switch proposed only when they agree within the frozen tolerances, never made by Aurora; root's switch then adds the
version to those known to work. Also: root's record read only when it is root's, the presets copied into the job's
folder, the health line, the command card. Stand-in network, flatpak and slicer only."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from aurora import prt_profiles, prt_release, prt_slice, prt_update as U
from slicer_fakes import Flatpak, Net, site, vendor_files
from test_printers_slice import HERE

DATA = HERE / "data" / "slicer_trial"


def fake_cmd(rec: Path, scale: float = 1.0) -> str:
    return f"{sys.executable} {HERE / 'fake_slicer.py'} --record {rec} --scale {scale}"


@pytest.fixture
def world(cfg, tmp_path, monkeypatch):
    """Root installed 2.5.3 (its presets built from the invented sources); the release page says 2.6.0."""
    cur = tmp_path / "root-presets"
    src = tmp_path / "src"
    for rel, b in vendor_files().items():
        (src / rel).parent.mkdir(parents=True, exist_ok=True)
        (src / rel).write_bytes(b)
    prt_profiles.build(src / prt_release.VENDOR, prt_release.PRINTERS["cc2"], cur)
    rec = {"active": "2.5.3", "versions": {"2.5.3": {"profiles": str(cur), "notes": "https://github.com/x"}}}
    monkeypatch.setattr(prt_slice, "system", lambda record=None: rec)
    cfg.values["AURORA_SLICER_CMD"] = fake_cmd(tmp_path / "old.jsonl")             # «the current version»
    monkeypatch.setattr(U, "TRIAL_CMD", fake_cmd(tmp_path / "new.jsonl", 1.02))
    monkeypatch.setattr(U, "runtime", lambda c: tmp_path / "runtime")
    prt_slice._checked.clear()
    return {"rec": rec, "cur": cur, "net": Net(site("2.6.0")), "run": Flatpak(), "tmp": tmp_path}


def _check(cfg, w, **kw):
    asked = []
    told = []
    out = U.check(cfg, fetch=w["net"], run=w["run"], propose=lambda c: asked.append(c) or "appr1",
                  tell=lambda ev, p: told.append((ev, p)), linux=True, **kw)
    return out, asked, told


def test_the_trial_models_are_the_fixed_files():
    for _, parts, _, _ in U.TRIAL:
        for part, dx, dy, dz, x0 in parts:
            assert (DATA / f"{part}.stl").read_text(encoding="ascii") == U.box(part, dx, dy, dz, x0)


def test_tolerances_hold_at_their_edges():
    a = {"c": {"time_s": 1000.0, "weight_g": 10.0, "layers": 100, "filaments": [{"id": 1, "weight_g": 10.0}]}}
    same = {"c": {"time_s": 1100.0, "weight_g": 10.5, "layers": 101, "filaments": [{"id": 1, "weight_g": 10.5}]}}
    assert U.compare(a, same) == []
    off = {"c": {"time_s": 1101.0, "weight_g": 10.6, "layers": 102, "filaments": [{"id": 1, "weight_g": 10.6}]}}
    why = U.compare(a, off)
    assert len(why) == 4 and any("time" in w for w in why) and any("layers" in w for w in why)
    small = {"c": {"time_s": 10, "weight_g": 1.0, "layers": 5, "filaments": [{"id": 1, "weight_g": 1.0}]}}
    assert U.compare(small, {"c": {**small["c"], "weight_g": 1.2, "filaments": [{"id": 1, "weight_g": 1.2}]}}) == []
    assert U.compare(a, {"c": {"error": "the slicer said: no"}}) == ["c: the slicer said: no"]


def test_a_newer_version_that_agrees_is_proposed_and_nothing_switches(cfg, world):
    out, asked, told = _check(cfg, world)
    assert out["status"] == "agree" and len(asked) == 1 and not told
    c = out["candidate"]
    assert c["version"] == "2.6.0" and c["from"] == "2.5.3" and c["approval"] == "appr1" and c["keys"]["ok"]
    assert set(c["old"]) == set(c["new"]) == {"cube", "two_parts", "tall_thin"}
    assert c["new"]["cube"]["weight_g"] == pytest.approx(c["old"]["cube"]["weight_g"] * 1.02, abs=0.02)
    inst = [x for x in world["run"].calls if x[:2] == ["flatpak", "install"]]
    assert inst and all("--user" in x and "--system" not in x for x in inst)       # the trial copy only
    assert world["rec"]["active"] == "2.5.3"                                       # nothing switched
    assert (world["tmp"] / "runtime" / "aurora-profiles" / "v2.6.0" / "cc2" / "index.json").is_file()
    old_calls = (world["tmp"] / "old.jsonl").read_text().count("--load-settings")
    new_calls = (world["tmp"] / "new.jsonl").read_text().count("--load-settings")
    assert old_calls == new_calls == 4                                             # 1 + 2 (two parts) + 1 per side
    again, asked2, _ = _check(cfg, world)
    assert again["status"] == "known" and not asked2                               # not tried twice


def test_a_newer_version_that_differs_is_kept_out_and_said(cfg, world, monkeypatch):
    monkeypatch.setattr(U, "TRIAL_CMD", fake_cmd(world["tmp"] / "new.jsonl", 1.3))
    out, asked, told = _check(cfg, world)
    assert out["status"] == "disagree" and not asked and told[0][0] == "slicer.kept"
    assert any("time" in w for w in out["candidate"]["why"])
    assert told[0][1]["notes"].endswith("/v2.6.0")


def test_a_preset_key_gone_stops_the_switch_even_with_the_same_numbers(cfg, world):
    world["net"] = Net(site("2.6.0", files=vendor_files(drop_key=True)))
    out, asked, _ = _check(cfg, world)
    assert out["status"] == "disagree" and not asked
    assert out["candidate"]["keys"]["keys_gone"] == {"0.4/machine": ["printable_height"]}


def test_a_bundle_not_as_published_never_reaches_the_trial(cfg, world):
    world["net"] = Net(site("2.6.0", digest="sha256:" + "0" * 64))
    out, asked, _ = _check(cfg, world)
    assert out["status"] == "failed" and not asked and "sha256" in out["candidate"]["why"][0]
    assert not any(x[:2] == ["flatpak", "install"] for x in world["run"].calls)


def test_up_to_date_unreachable_and_not_installed(cfg, world, monkeypatch):
    world["net"] = Net(site("2.5.3"))
    assert _check(cfg, world)[0] == {"status": "up_to_date", "active": "2.5.3"}
    world["net"] = Net({})
    assert _check(cfg, world)[0]["status"] == "unreachable"
    monkeypatch.setattr(prt_slice, "system", lambda record=None: None)
    world["net"] = Net(site("2.6.0"))
    assert _check(cfg, world)[0] == {"status": "not_installed", "latest": "2.6.0"}


def test_no_flatpak_here_says_by_hand(cfg, world):
    out = U.check(cfg, fetch=world["net"], run=world["run"], linux=False)
    assert out["status"] == "by_hand" and not world["run"].calls


def test_weekly_and_caught_up_after_a_night_off(cfg, world):
    assert U.due(cfg)
    _check(cfg, world, now=time.time() - 3 * 86400)
    assert not U.due(cfg)
    assert U.due(cfg, now=time.time() + 5 * 86400)                                 # a week since: due whenever asked


def test_the_admin_s_yes_gives_root_s_command_and_root_s_switch_closes_it(cfg, world):
    out, _, _ = _check(cfg, world)
    title, text, preview, action = U.proposal(out["candidate"])
    assert "2.5.3 → 2.6.0" in title and preview["notes"].endswith("/v2.6.0") and "trial" in preview
    assert U.approved(cfg, {**action, "version": "2.7.0"})["ok"] is False
    ok = U.approved(cfg, action)
    assert ok == {"ok": True, "command": "sudo aurora-root install slicer --version 2.6.0",
                  "text": "lancia il comando da un terminale"}
    from aurora import sys_commands
    card = next(c for c in sys_commands.cards(cfg) if c["id"] == "slicer")
    assert card["command"] == ok["command"] and card["admin"]
    world["rec"]["active"] = "2.6.0"                                               # root ran the command
    world["rec"]["versions"]["2.6.0"] = {"profiles": str(world["cur"])}
    assert U.pending_switch(cfg) is None and not any(c["id"] == "slicer" for c in sys_commands.cards(cfg))
    world["net"] = Net(site("2.6.0"))
    after, _, told = _check(cfg, world)
    assert after["status"] == "up_to_date" and told[0][0] == "slicer.switched"
    assert "2.6.0" in U.status(cfg)["known_good"]
    assert ["flatpak", "uninstall", "--user", "--noninteractive", "-y", prt_release.APP] in world["run"].calls


def test_health_and_the_page_say_the_version_or_the_command(cfg, world, monkeypatch):
    monkeypatch.setattr(prt_slice, "available", lambda c, refresh=False: {"ok": True, "why": "", "account": "aurora"})
    level, text, detail = U.health_line(cfg)
    assert level == "ok" and "2.5.3" in text and "aurora" in text
    monkeypatch.setattr(prt_slice, "system", lambda record=None: None)
    monkeypatch.setattr(prt_slice, "available", lambda c, refresh=False: {"ok": False, "why": "no", "account": "aurora"})
    level, text, detail = U.health_line(cfg)
    assert text == "non installato per il servizio" and detail == U.install_hint()
    if sys.platform.startswith("linux"):
        assert detail == "sudo aurora-root install slicer"


def test_root_s_record_counts_only_when_it_is_root_s(tmp_path, cfg, monkeypatch):
    f = tmp_path / "installed.json"
    f.write_text(json.dumps({"active": "2.5.3", "versions": {"2.5.3": {"profiles": str(tmp_path / "p")}}}))
    if os.name == "posix":
        assert prt_slice.system(f) is None                                         # the tests' own file: not root's
        real = os.lstat
        monkeypatch.setattr(prt_slice.os, "lstat", lambda p: os.stat_result((0o100644, 0, 0, 1, 0, 0, 10, 0, 0, 0))
                            if Path(p) == f else real(p))
    assert prt_slice.system(f)["active"] == "2.5.3"
    monkeypatch.setattr(prt_slice, "RECORD", f)
    assert prt_slice.command(cfg) == prt_slice.SYSTEM_CMD                          # the default: root's slicer
    assert prt_slice.root(cfg) == tmp_path / "p"
    cfg.values["AURORA_SLICER_CMD"] = "/opt/my/slicer"                             # the admin's own: it wins
    assert prt_slice.command(cfg) == "/opt/my/slicer"


def test_the_presets_go_into_the_job_s_folder(cfg, tmp_path):
    from test_printers_slice import STD, calls, stl, use_fake
    rec = use_fake(cfg, tmp_path)
    prt_slice.slice_models(cfg, [stl(tmp_path / "c.stl")], "0.4", STD, ["Test PLA"], out=tmp_path / "out")
    argv = calls(rec)[0]["argv"]
    settings = argv[argv.index("--load-settings") + 1].split(";")
    fils = argv[argv.index("--load-filaments") + 1]
    work = Path(settings[1]).parent
    assert Path(settings[0]) == work / "presets" / "machine.json" and fils == str(work / "presets" / "filament" / "Test PLA.json")
    assert str(tmp_path / "presets") not in " ".join(argv)                         # the presets' folder not given
