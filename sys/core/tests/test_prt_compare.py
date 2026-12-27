# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""⚖️ A model sliced in a few ways before printing (owner, 26 Dec: «2–3 varianti… per confrontare ore e grammi»):
the variants proposed from the presets, each a real job, the fastest and the lightest marked, a refused one said on
its row. The slicer replaced: invented presets and numbers."""
import pytest

from aurora import prt_library_compare as C
from aurora import prt_slice

PRESETS = {"0.4": {"process": ["0.12mm Fine @X 0.4 nozzle", "0.20mm Standard @X 0.4 nozzle",
                               "0.24mm Draft @X 0.4 nozzle", "0.28mm Extra Draft @X 0.4 nozzle"], "filament": ["PLA"]},
           "0.6": {"process": ["0.30mm Standard @X 0.6 nozzle", "0.36mm Draft @X 0.6 nozzle"], "filament": ["PLA"]}}


@pytest.fixture
def sliced(cfg, monkeypatch):
    monkeypatch.setattr(prt_slice, "presets", lambda cfg: PRESETS)
    made = []

    def make(cfg, user, mid, body):
        made.append(body)
        if body["process"].startswith("0.30") and body.get("spools") == ["bad"]:
            raise C.Invalid("no presets")
        layer = float(body["process"].split("mm")[0])
        walls = (body.get("overrides") or {}).get("walls", 3)
        t = 3600 * 0.2 / layer * ((walls + 3) / 6)
        return {"id": f"j{len(made)}", "nozzle": body["nozzle"], "process": body["process"], "warnings": [],
                "plates": [{"n": 1, "stats": {"time_s": t, "weight_g": 10 * walls / 3 + layer, "layers": int(10 / layer)}}]}

    monkeypatch.setattr(C.prt_library_job, "make", make)
    return made


def test_the_variants_proposed_from_the_presets(cfg, sliced):
    v = C.defaults(cfg, "0.4", "0.20mm Standard @X 0.4 nozzle")
    assert [x["key"] for x in v] == ["base", "walls", "layers", "nozzle"]
    assert v[2]["process"] == "0.28mm Extra Draft @X 0.4 nozzle"                  # the coarsest «Draft»
    assert v[3] == {"label": "0.6 mm nozzle", "key": "nozzle", "nozzle": "0.6",
                    "process": "0.30mm Standard @X 0.6 nozzle", "by_hand": True}
    assert [x["key"] for x in C.defaults(cfg, "0.6", "0.36mm Draft @X 0.6 nozzle")] == ["base", "walls"]


def test_each_variant_a_real_job_side_by_side(cfg, sliced):
    r = C.compare(cfg, "u", "m1", {"nozzle": "0.4", "process": "0.20mm Standard @X 0.4 nozzle", "spools": ["s1"],
                                   "overrides": {"supports": "plate"}})
    rows = {x["key"]: x for x in r["variants"]}
    assert rows["walls"]["overrides"] == {"supports": "plate", "walls": 2}         # the base choice kept under it
    assert rows["walls"]["time_s"] < rows["base"]["time_s"] and rows["layers"]["time_s"] < rows["base"]["time_s"]
    assert rows["nozzle"]["by_hand"] and rows["nozzle"]["job"]["nozzle"] == "0.6"
    assert r["best"] == {"fastest": "nozzle", "lightest": "walls"}
    assert all(b["spools"] == ["s1"] for b in sliced)


def test_a_refused_variant_said_on_its_row_and_limits(cfg, sliced):
    r = C.compare(cfg, "u", "m1", {"nozzle": "0.4", "process": "0.20mm Standard @X 0.4 nozzle", "spools": ["bad"]})
    assert "error" in {x["key"]: x for x in r["variants"]}["nozzle"] and r["best"]["fastest"] == "layers"
    with pytest.raises(C.Invalid):
        C.compare(cfg, "u", "m1", {"nozzle": "0.4", "process": "p", "variants": [{}] * 5})


def test_one_comparison_at_a_time(monkeypatch):
    # C1162: a second comparison while one slices is told to wait, not run four more slicers
    assert C._one.acquire(blocking=False)
    try:
        with pytest.raises(C.Invalid, match="another comparison"):
            C.compare(None, "alice", "m1", {"nozzle": "0.4", "process": "x", "variants": [{"label": "a"}]})
    finally:
        C._one.release()
