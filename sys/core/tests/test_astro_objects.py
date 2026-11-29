# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N173: the objects already photographed, read from the lights' OBJECT header — nights (a session past midnight is
one night), hours, hours per filter; a light without OBJECT counted apart; the night's plan says what is done."""
import json

import numpy as np

from aurora import ast_frames as F
from aurora import ast_skyplan


def fits(path, kind, exp, filt, obj, date):
    data = np.full((8, 8), 1000, dtype="<u2")
    cards = [("SIMPLE", "T"), ("BITPIX", "16"), ("NAXIS", "2"), ("NAXIS1", "8"), ("NAXIS2", "8"), ("BZERO", "32768"),
             ("IMAGETYP", f"'{kind}'"), ("EXPTIME", str(exp)), ("FILTER", f"'{filt}'"), ("DATE-OBS", f"'{date}'")]
    if obj:
        cards.append(("OBJECT", f"'{obj}'"))
    head = "".join(f"{k:<8}= {v:>20}".ljust(80) for k, v in cards) + "END".ljust(80)
    head = head.ljust(-(-len(head) // 2880) * 2880)
    body = (data.astype(np.int32) - 32768).astype(">i2").tobytes()
    path.write_bytes(head.encode() + body.ljust(2880, b"\0"))


def frames(tmp_path):
    d = tmp_path / "frames"
    d.mkdir()
    fits(d / "a1.fits", "Light", 300, "Ha", "NGC 7000", "2026-08-01T22:30:00")
    fits(d / "a2.fits", "Light", 300, "Ha", "NGC 7000", "2026-08-02T01:30:00")      # same night, past midnight
    fits(d / "a3.fits", "Light", 300, "OIII", "NGC-7000", "2026-08-05T23:00:00")    # another night, another spelling
    fits(d / "b1.fits", "Light", 120, "L", "M 31", "2026-09-10T23:00:00")
    fits(d / "f1.fits", "Flat", 2, "Ha", "NGC 7000", "2026-08-01T21:00:00")          # a flat: not an object's hours
    fits(d / "x1.fits", "Light", 60, "L", "", "2026-09-11T23:00:00")                 # no OBJECT: counted apart
    (d / "Nebulosa Velo" / "LIGHT").mkdir(parents=True)
    fits(d / "Nebulosa Velo" / "LIGHT" / "v1.fits", "Light", 180, "Ha", "", "2026-09-12T23:00:00")   # the folder names it
    return d


def test_the_register_counts_nights_hours_and_filters(tmp_path):
    rows = F.register(F.scan(frames(tmp_path)))
    assert [r["name"] for r in rows] == ["NGC 7000", "Nebulosa Velo", "M 31", "?"]
    assert [r["from_folder"] for r in rows] == [False, True, False, False]
    n = rows[0]
    assert n["frames"] == 3 and n["nights"] == ["2026-08-01", "2026-08-05"] and n["hours"] == 0.25
    assert n["filters"] == {"Ha": 0.17, "OIII": 0.08}
    assert F.done(rows, "M31", ["NGC 224"])["hours"] == 0.03 and F.done(rows, "M33", []) is None
    assert F.done(rows, "NGC 6992", [], ["Velo"])["name"] == "Nebulosa Velo"              # a common name's word
    assert F.done(rows, "M1", [], ["Granchio"]) is None


def test_a_photographed_name_matches_by_designation_or_common_name_never_by_a_stray_number():
    rows = [{"name": "Galassia del Triangolo Panel 2", "key": F._key("Galassia del Triangolo Panel 2")},
            {"name": "Nebulosa Testa di Strega", "key": F._key("Nebulosa Testa di Strega")},
            {"name": "M 33 Panel 3", "key": F._key("M 33 Panel 3")}]
    assert F.done(rows, "M33", [], ["Galassia del Triangolo"])["name"] == "Galassia del Triangolo Panel 2"
    assert F.done(rows, "IC 2118", [], ["Strega", "Witch Head"])["name"] == "Nebulosa Testa di Strega"
    assert F.done(rows[2:], "M33", [])["name"] == "M 33 Panel 3"
    assert F.done(rows, "M1", [], []) is None and F.done(rows, "NGC 1", [], ["Di"]) is None


def test_the_register_from_the_cache_alone_and_an_old_cache_read_again(tmp_path):
    d, cache = frames(tmp_path), tmp_path / "astro" / "frames.json"
    cache.parent.mkdir()
    F.scan(d, cache=cache)
    assert [r["name"] for r in F.register_cached(cache.parent)] == ["NGC 7000", "Nebulosa Velo", "M 31", "?"]
    old = json.loads(cache.read_text())
    for v in old.values():                                  # as written before N173: no object in the header kept
        if v["h"]:
            v["h"].pop("object")
    cache.write_text(json.dumps(old))
    assert F.register(F.scan(d, cache=cache))[0]["name"] == "NGC 7000"


def test_the_night_s_plan_says_what_is_done(tmp_path):
    d, folder = frames(tmp_path), tmp_path / "astro"
    folder.mkdir()
    F.scan(d, cache=folder / "frames.json")
    p = {"targets": [{"name": "M31", "aliases": ["NGC 224"], "common": ["Andromeda"]},
                     {"name": "M33", "aliases": [], "common": []}]}
    out = ast_skyplan.with_done(folder, p)
    assert out["targets"][0]["done"] == {"hours": 0.03, "nights": 1, "filters": {"L": 0.03}}
    assert "done" not in out["targets"][1] and len(out["targets"]) == 2      # marked, never left out


def test_c787_the_plan_reads_new_headers_and_the_plugin_never_says_the_nas_is_off(cfg, tmp_path, monkeypatch):
    """C787 (30 Nov): the astro plugin has no network, so its probe of the NAS always failed and the tool said «the NAS
    does not answer» while the backup wrote to it: the headers are read by the API's plan (refresh), the tool reads them."""
    import importlib.util
    from pathlib import Path
    from aurora import ast_inventory
    spec = importlib.util.spec_from_file_location(
        "astro_server", Path(__file__).resolve().parents[2] / "plugins" / "astro" / "server.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod.sys_config, "get", lambda: cfg)
    cfg.values["AURORA_ASTRO_FRAMES_DIR"] = ""
    assert "Nessuna cartella dei frame" in mod.astro_objects()
    cfg.values["AURORA_ASTRO_FRAMES_DIR"] = str(frames(tmp_path))
    assert "Nessuna posa light letta finora" in mod.astro_objects()          # nothing read yet: says how
    assert F.refresh(cfg) == ""
    text = mod.astro_objects()
    assert "- NGC 7000: 0.25 h in 2 notti" in text and "NAS" not in text
    assert (ast_inventory.folder(cfg) / "frames.json").exists()
    cfg.values["AURORA_ASTRO_FRAMES_DIR"] = "smb://192.0.2.1/share/frames"   # a NAS that does not answer: why, no wait
    monkeypatch.setattr(F, "local", lambda raw: (None, "the NAS (192.0.2.1) does not answer: off or asleep"))
    assert "does not answer" in F.refresh(cfg)
