"""C1070: the author's settings saved in a 3MF are read (the dolphin: Strength, 210 °C, 5 walls, no supports)."""
import json
import zipfile

from aurora import prt_author


def _3mf(p, settings):
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("3D/3dmodel.model", "<model/>")
        if settings is not None:
            z.writestr(prt_author.CONFIG, json.dumps(settings))
    return p


def test_the_dolphin_settings(tmp_path):
    f = _3mf(tmp_path / "a.3mf", {"print_settings_id": "0.20mm Strength @X", "nozzle_temperature": ["210", "210"],
                                  "enable_support": "0", "support_on_build_plate_only": "0", "wall_loops": "5",
                                  "sparse_infill_density": "20%"})
    a = prt_author.read(f)
    assert a == {"process": "0.20mm Strength @X", "nozzle_temp": 210, "supports": "off", "walls": 5, "density": 20.0}
    assert prt_author.overrides(a) == {"supports": "off", "walls": 5, "density": 20.0}


def test_supports_from_the_plate_and_odd_values(tmp_path):
    f = _3mf(tmp_path / "b.3mf", {"enable_support": "1", "support_on_build_plate_only": "1",
                                  "nozzle_temperature": ["999"], "wall_loops": "x"})
    assert prt_author.read(f) == {"supports": "plate"}


def test_nothing_to_read(tmp_path):
    assert prt_author.read(_3mf(tmp_path / "c.3mf", None)) == {}
    (tmp_path / "d.3mf").write_bytes(b"not a zip")
    assert prt_author.read(tmp_path / "d.3mf") == {}
    (tmp_path / "e.stl").write_bytes(b"solid")
    assert prt_author.read(tmp_path / "e.stl") == {}
