# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C1068: a painted model whose colours all go on one spool is sliced in one colour (no purge tower, no flushes);
different spools keep the painting. Invented models only."""
import io
import json
import zipfile

from aurora import prt_library, prt_library_job, prt_onecolour, prt_spools
from test_printers_slice import STD, use_fake

MODEL = ('<model><resources><object id="1"><mesh><triangles>'
         '<triangle v1="0" v2="1" v3="2" paint_color="8"/><triangle v1="0" v2="2" v3="3" paint_color="0C"/>'
         '<triangle v1="1" v2="2" v3="3" slic3rpe:mmu_segmentation="4"/><triangle v1="0" v2="1" v3="3"/>'
         '</triangles></mesh></object></resources></model>')
SETTINGS = ('<config><object id="1"><metadata key="name" value="pesce"/><metadata key="extruder" value="3"/>'
            '<part id="1"><metadata key="extruder" value="2"/></part></object></config>')


def painted() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("3D/3dmodel.model", MODEL)
        z.writestr("Metadata/model_settings.config", SETTINGS)
        z.writestr("Metadata/project_settings.config", json.dumps({"enable_prime_tower": "1"}))
    return buf.getvalue()


def test_flatten_takes_the_painting_off_and_puts_all_on_filament_1(tmp_path):
    src, dst = tmp_path / "a.3mf", tmp_path / "b.3mf"
    src.write_bytes(painted())
    assert prt_onecolour.flatten(src, dst) == 3
    with zipfile.ZipFile(dst) as z:
        model, sett = z.read("3D/3dmodel.model").decode(), z.read("Metadata/model_settings.config").decode()
        assert z.read("Metadata/project_settings.config") == json.dumps({"enable_prime_tower": "1"}).encode()
    assert "paint_color" not in model and "mmu_segmentation" not in model and model.count("<triangle ") == 4
    assert 'value="3"' not in sett and 'value="2"' not in sett and sett.count('key="extruder" value="1"') == 2


def _put(cfg):
    inc = prt_library.Incoming(cfg, None, "pesce.3mf", {"kind": "personal", "source": "https://library.example/m/1"})
    inc.write(painted())
    return inc.commit()


def test_same_spool_for_every_colour_is_one_colour(cfg, tmp_path):
    use_fake(cfg, tmp_path)
    it = _put(cfg)
    sp = prt_spools.save(cfg, None, {"material": "PLA", "colour": "viola", "profile": "Test PLA", "remaining_g": 500})
    job = prt_library_job.make(cfg, None, it["id"], {"nozzle": "0.4", "process": STD, "spools": [sp["id"]] * 3})
    assert job["merged"] == 3 and len(job["filaments"]) == 1 and job["filaments"][0]["spool"]["id"] == sp["id"]
    assert any("niente torre" in w or "no purge tower" in w for w in job["warnings"])
    d = prt_library.folder(cfg, None) / prt_library.JOBS / job["id"]
    with zipfile.ZipFile(d / "one-colour.3mf") as z:
        assert "paint_color" not in z.read("3D/3dmodel.model").decode()
    with zipfile.ZipFile(prt_library.get(cfg, None, it["id"])[1]) as z:          # the user's model is untouched
        assert "paint_color" in z.read("3D/3dmodel.model").decode()


def test_different_spools_keep_the_colours(cfg, tmp_path):
    use_fake(cfg, tmp_path)
    it = _put(cfg)
    a = prt_spools.save(cfg, None, {"material": "PLA", "colour": "viola", "profile": "Test PLA", "remaining_g": 500})
    b = prt_spools.save(cfg, None, {"material": "PLA", "colour": "bianco", "profile": "Test PLA", "remaining_g": 500})
    job = prt_library_job.make(cfg, None, it["id"], {"nozzle": "0.4", "process": STD, "spools": [a["id"], b["id"], a["id"]]})
    assert "merged" not in job and len(job["filaments"]) == 3
