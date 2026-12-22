"""Owner, 23 Dec (the dolphin): the last print's fixes (supports, temperature) come back with the model."""
import json
from types import SimpleNamespace

from aurora import prt_library, prt_library_job


def test_last_job_carries_supports_and_temperature(tmp_path, monkeypatch):
    monkeypatch.setattr(prt_library, "folder", lambda cfg, user: tmp_path)
    for jid, when, extra in (("old", 1, {}), ("new", 2, {"overrides": {"supports": "plate"}, "nozzle_temp": 210})):
        d = tmp_path / prt_library.JOBS / jid
        d.mkdir(parents=True)
        (d / "job.json").write_text(json.dumps({"id": jid, "model": "m1", "created": when, "plates": [],
                                                "process": "Strength", **extra}))
    last = prt_library_job.last_by_model(SimpleNamespace(), "u")["m1"]
    assert last["job"] == "new" and last["overrides"] == {"supports": "plate"} and last["nozzle_temp"] == 210
