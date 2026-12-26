# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N180 §13, the «Community» tab: the community models site framed only by its own origin (the WebUI's security
policy, read from the setting), the manifest Aurora writes for Aurora Desktop from the user's own settings, and the
desk's watcher of the Downloads folder: only model files (or a zip of them) finished downloading and newer than its
first look, MOVED (copy, check, then the original removed; kept when asked), never a folder outside the person's
home, a zip's members by their own names only."""
import json
import os
import time
import zipfile

import pytest

from desk.app import downloads as W


def test_the_site_is_framed_only_when_set_and_only_its_origin(cfg):
    from aurora import net_https
    cfg.values["AURORA_SPOTIFY_CLIENT_ID"] = ""
    cfg.values["AURORA_PRINT_LIBRARY_URL"] = ""
    assert net_https.csp(cfg) == net_https.CSP and "frame-src" not in net_https.CSP
    cfg.values["AURORA_PRINT_LIBRARY_URL"] = "https://Models.Example/en/home?x=1"
    on = {p.split()[0]: p for p in net_https.csp(cfg).split("; ")}
    assert on["frame-src"] == "frame-src 'self' https://models.example"
    assert on["script-src"] == "script-src 'self'" and on["connect-src"] == "connect-src 'self'"
    assert "frame-ancestors 'none'" in on.values()                     # Aurora itself is never framed
    for bad in ("http://models.example", "https://models.example/x'; script-src *", "https://u:p@models.example",
                "javascript:alert(1)"):
        cfg.values["AURORA_PRINT_LIBRARY_URL"] = bad
        assert net_https.csp(cfg) == net_https.CSP, bad
    cfg.values["AURORA_PRINT_LIBRARY_URL"] = ""


def test_the_manifest_follows_the_users_settings(cfg, tmp_path, monkeypatch):
    from aurora import prt_downloads, prt_library
    monkeypatch.setattr(prt_library, "folder", lambda c, u: tmp_path / "3d_models")
    monkeypatch.setattr(prt_downloads, "_desk_person", lambda c, u: u == "boss")
    cfg.values["AURORA_PRINT_DOWNLOADS_DIR"] = "/home/someone/Downloads"
    cfg.values["AURORA_PRINT_DOWNLOADS_KEEP"] = False
    got = prt_downloads.manifest(cfg, "boss")
    m = json.loads((tmp_path / "3d_models" / ".downloads.json").read_text())
    assert got["on"] and m["dir"] == "/home/someone/Downloads" and m["keep"] is False and ".zip" in m["kinds"]
    assert oct((tmp_path / "3d_models" / ".downloads.json").stat().st_mode & 0o777) == "0o664"
    cfg.values["AURORA_PRINT_DOWNLOADS_DIR"] = "relative/../x"                # not absolute: off
    assert not prt_downloads.manifest(cfg, "boss")["on"]
    assert not (tmp_path / "3d_models" / ".downloads.json").exists()
    cfg.values["AURORA_PRINT_DOWNLOADS_DIR"] = ""


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    (h / "Downloads").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(h))
    root = tmp_path / "aurora"
    dest = root / "usr" / "boss" / "3d_models"
    dest.mkdir(parents=True)
    (root / "usr" / "eve" / "3d_models").mkdir(parents=True)
    return {"home": h, "dl": h / "Downloads", "root": root, "dest": dest, "state": h / "state.json"}


def manifest(dest, folder, keep=False):
    (dest / ".downloads.json").write_text(json.dumps({"dir": str(folder), "keep": keep, "limit": 1000}))


def look(h, now):
    return W.tick(h["state"], root=h["root"], now=now)


def test_c1097_another_user_s_choice_is_never_a_manifest_for_the_desk(cfg, tmp_path, monkeypatch):
    """C1097 (audit 26 Dec): the desk follows every manifest in its person's home: another user's folder pointed at
    the admin's Downloads took the admin's models into theirs."""
    from aurora import prt_downloads, prt_library
    monkeypatch.setattr(prt_library, "folder", lambda c, u: tmp_path / "3d_models")
    monkeypatch.setattr(prt_downloads, "_desk_person", lambda c, u: u == "boss")
    cfg.values["AURORA_PRINT_DOWNLOADS_DIR"] = "/home/boss/Downloads"
    assert not prt_downloads.manifest(cfg, "guest")["on"]
    assert not (tmp_path / "3d_models" / ".downloads.json").exists()


def test_new_models_are_moved_old_and_unfinished_ones_are_not(home):
    h = home
    manifest(h["dest"], h["dl"])
    old = h["dl"] / "old.stl"
    old.write_text("solid old")
    os.utime(old, (time.time() - 3600,) * 2)
    t0 = time.time()
    assert look(h, t0) == []                                             # the first look: nothing older is taken
    (h["dl"] / "bracket.stl").write_text("solid bracket")
    (h["dl"] / "big.stl").write_bytes(b"x" * 2000)                       # above the cap
    (h["dl"] / "notes.txt").write_text("not a model")
    (h["dl"] / "half.3mf").write_bytes(b"PK")
    (h["dl"] / "half.3mf.crdownload").write_bytes(b"PK")                 # still downloading
    with zipfile.ZipFile(h["dl"] / "pack.zip", "w") as z:
        z.writestr("sub/dir/part.3mf", "PK fake")
        z.writestr("readme.txt", "hello")
        z.writestr("../evil.stl", "solid evil")
    for f in h["dl"].iterdir():
        if f != old:
            os.utime(f, (t0 + 1,) * 2)
    assert look(h, t0 + 10) == []                                        # seen once: is it still growing?
    moved = look(h, t0 + 20)
    assert sorted(m["from"] for m in moved) == ["bracket.stl", "pack.zip"]
    assert (h["dest"] / "bracket" / "bracket.stl").read_text() == "solid bracket"
    assert sorted(p.name for p in (h["dest"] / "pack").iterdir()) == ["evil.stl", "part.3mf"]   # names only
    assert not (h["dest"].parent / "evil.stl").exists()
    assert not (h["dl"] / "bracket.stl").exists() and not (h["dl"] / "pack.zip").exists()       # moved
    assert old.exists() and (h["dl"] / "big.stl").exists() and (h["dl"] / "half.3mf").exists()
    assert oct((h["dest"] / "bracket" / "bracket.stl").stat().st_mode & 0o777) == "0o664"
    assert not list(h["dest"].glob(".*.part"))
    desk = json.loads((h["dest"] / ".downloads.desk.json").read_text())
    assert desk["at"] == int(t0 + 20) and len(desk["moved"]) == 2
    assert look(h, t0 + 30) == []                                        # once


def test_keep_leaves_the_original_and_a_folder_outside_the_home_is_never_followed(home, tmp_path):
    h = home
    manifest(h["dest"], h["dl"], keep=True)
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    manifest(h["root"] / "usr" / "eve" / "3d_models", outside)
    t0 = time.time()
    look(h, t0)
    for d in (h["dl"], outside):
        (d / "clip.stl").write_text("solid clip")
        os.utime(d / "clip.stl", (t0 + 1,) * 2)
    look(h, t0 + 10)
    moved = look(h, t0 + 20)
    assert [m["from"] for m in moved] == ["clip.stl"] and moved[0]["kept"]
    assert (h["dl"] / "clip.stl").exists() and (h["dest"] / "clip" / "clip.stl").exists()
    assert (outside / "clip.stl").exists() and not (h["root"] / "usr" / "eve" / "3d_models" / "clip").exists()
    assert look(h, t0 + 30) == []                                        # kept, but not taken twice


def test_no_manifest_no_look(home):
    assert W.tick(home["state"], root=home["root"]) == []
    assert not (home["dest"] / ".downloads.desk.json").exists()
