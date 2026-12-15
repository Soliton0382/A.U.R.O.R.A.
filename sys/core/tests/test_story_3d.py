# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N184 step 3: the validated plan of a scene rendered in 3D by Blender (optional runtime), else step 2's flat drawing;
the «steps» kind validated like the others (every stage in the source, or none). Invented cases, no real chat."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from aurora import kno_story_3d as D, kno_story_anim as A, sys_config

RUN = subprocess.run                     # the real one: the tests replace subprocess.run for Blender only

ANSWER = ("Il campione viene diviso in due metà uguali [1]. Un classificatore addestrato su una metà viene applicato "
          "all'altra [1]. Ogni oggetto riceve un punteggio finale [1]. Il ponte misura 300 metri [2].")
SOURCES = [{"n": 1, "title": "A method", "source": "legacy:wiki_method"}, {"n": 2, "title": "A bridge", "source": "x"}]
STEPS = ["due metà uguali", "applicato all'altra", "punteggio finale"]


def scene(say, source=(1,), **kw):
    return {"say": say, "image": "x", "source": list(source), "badge": "literature", "beat": "in", **kw}


def test_steps_stand_only_when_every_stage_is_in_the_source():
    got = A.choose(scene("Il metodo divide e classifica.", anim={"kind": "steps", "steps": STEPS}), ANSWER, SOURCES)
    assert got["kind"] == "steps" and got["steps"] == STEPS                       # the planner's order kept
    one_invented = A.choose(scene("Il metodo.", anim={"kind": "steps", "steps": STEPS[:2] + ["rete quantistica"]}),
                            ANSWER, SOURCES)
    assert one_invented["kind"] == "kenburns" and "steps not all" in one_invented["why"]
    for bad in (["due metà uguali"], STEPS * 2, [STEPS[0], STEPS[0]], [STEPS[0], "x" * 41], "due metà uguali"):
        assert A._steps(ANSWER, bad) == []                                         # too few, too many, twice, long
    assert "steps" in A.HINT and "steps" in A.KINDS


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_the_flat_steps_render_and_light_up_in_order(tmp_path):
    got = A.render({"kind": "steps", "steps": STEPS}, None, 1.0, tmp_path / "s.mp4", "literature", "Fonte: x",
                   size=(216, 384), fps=10)
    assert got["kind"] == "steps" and got["frames"] == 10


class Cfg(dict):
    pass


def fake_blender(root: Path) -> Path:
    b = root / "sys" / "runtime" / "blender" / "blender"
    b.parent.mkdir(parents=True)
    b.write_text("#!/bin/sh\nexit 0\n")
    b.chmod(0o755)
    return b


def test_off_or_missing_blender_means_step_2(tmp_path):
    plan = {"kind": "kenburns"}
    assert D.mode({}) == "off" and D.mode(Cfg(AURORA_STORY_3D="GPU")) == "gpu" and D.mode(Cfg(AURORA_STORY_3D="x")) == "off"
    assert D.render(plan, None, 1.0, tmp_path / "a.mp4", tmp_path, Cfg(AURORA_STORY_3D="off")) == \
        (None, "3D off (AURORA_STORY_3D)")
    done, why = D.render(plan, None, 1.0, tmp_path / "a.mp4", tmp_path, Cfg(AURORA_STORY_3D="cpu"))
    assert done is None and why.startswith("Blender not installed")


def test_the_job_holds_the_validated_plan_only_and_reveals_in_the_spoken_order(tmp_path):
    plan = {"kind": "steps", "steps": STEPS, "why": "planner's steps"}
    say = "Prima due metà uguali, poi il modello applicato all'altra, infine un punteggio finale."
    j = D.job(plan, None, 6.0, say, 3, D.PROFILE["cpu"], "CPU", 4, tmp_path)
    assert j["kind"] == "steps" and j["items"] == STEPS and j["frames"] == 180 and j["picture"] is None
    assert j["times"] == sorted(j["times"]) and j["times"][0] < 1.0 and j["times"][-1] > 3.0
    assert "why" not in json.dumps(j) and say not in json.dumps(j, ensure_ascii=False)
    fig = D.job({"kind": "figures", "figures": [{"token": "10^6", "unit": "anni", "context": "circa 10^6 anni"}]},
                None, 2.0, "", 0, D.PROFILE["cpu"], "CPU", 4, tmp_path)
    assert fig["items"][0]["token"] == "10⁶"                                       # printed as written, not changed
    assert D.job({"kind": "kenburns"}, None, 1.0, "", 0, D.PROFILE["cpu"], "CPU", 4, tmp_path)["kind"] == "picture"
    t = D.times({"kind": "terms", "terms": ["a", "b", "c"]}, "", 10.0)
    assert all(b - a >= 0.6 - 1e-9 for a, b in zip(t, t[1:]))                      # evenly, never closer than 0.6 s


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_a_3d_scene_is_blender_frames_with_the_badge_on_top(tmp_path, monkeypatch):
    fake_blender(tmp_path)
    calls = []

    def run(cmd, **kw):
        calls.append((cmd, kw))
        j = json.loads(Path(cmd[-1]).read_text(encoding="utf-8"))
        Path(j["out"]).mkdir(parents=True)
        for i in range(j["frames"]):
            Image.new("RGB", tuple(j["size"]), (20, 30, 60)).save(Path(j["out"]) / f"f_{i:04d}.png")
        return subprocess.CompletedProcess(cmd, 0, "RENDER_DONE", "")
    monkeypatch.setattr(D.subprocess, "run", run)
    done, why = D.render({"kind": "kenburns"}, None, 0.5, tmp_path / "a.mp4", tmp_path, Cfg(AURORA_STORY_3D="cpu"),
                         "theorem", "Fonte: x", size=(216, 384), fps=10)
    assert why == "" and done["kind"] == "picture" and done["frames"] == 5 and done["device"] == "CPU"
    cmd, kw = calls[0]
    assert cmd[1:4] == ["-b", "--factory-startup", "-noaudio"] and "--python-exit-code" in cmd
    assert kw["env"]["CUDA_VISIBLE_DEVICES"] == "" and kw["timeout"] >= D.TIMEOUT_BASE_S
    assert not list(tmp_path.glob(".3d-*"))                                        # the frames are gone
    probe = RUN(["ffprobe", "-v", "error", "-show_entries", "stream=width,height", "-of", "csv=p=0",
                            str(tmp_path / "a.mp4")], capture_output=True, text=True).stdout
    assert probe.strip() == "216,384"


@pytest.mark.parametrize("outcome", ["exit", "frames", "timeout"])
def test_any_blender_failure_gives_the_reason_and_no_clip(tmp_path, monkeypatch, outcome):
    fake_blender(tmp_path)

    def run(cmd, **kw):
        if outcome == "timeout":
            raise subprocess.TimeoutExpired(cmd, kw["timeout"])
        return subprocess.CompletedProcess(cmd, 1 if outcome == "exit" else 0, "", "Traceback: boom")
    monkeypatch.setattr(D.subprocess, "run", run)
    done, why = D.render({"kind": "terms", "terms": ["a"]}, None, 0.5, tmp_path / "a.mp4", tmp_path,
                         Cfg(AURORA_STORY_3D="cpu"), fps=10)
    assert done is None and not (tmp_path / "a.mp4").exists()
    assert {"exit": "exit 1", "frames": "0 of 5 frames", "timeout": "timed out"}[outcome] in why


def test_the_gpu_only_when_free_else_the_cpu(monkeypatch):
    from aurora import mdl_image
    monkeypatch.setattr(mdl_image, "gpu_busy", lambda cfg: True)
    assert D._gpu_choice(Cfg()) is None                                           # a GPU job or asleep: the CPU
    monkeypatch.setattr(mdl_image, "gpu_busy", lambda cfg: False)
    monkeypatch.setattr(mdl_image, "free_gb", lambda i: [0.5, 3.0][i])
    assert D._gpu_choice(Cfg()) == 1                                               # the one with the memory free
    monkeypatch.setattr(mdl_image, "free_gb", lambda i: 0.5 if i < 2 else (_ for _ in ()).throw(RuntimeError()))
    assert D._gpu_choice(Cfg()) is None


REAL = D.blender(Path(sys_config.CODE_ROOT))


@pytest.mark.skipif(REAL is None or not shutil.which("ffmpeg"), reason="Blender not installed in sys/runtime/blender")
@pytest.mark.parametrize("plan", [{"kind": "kenburns"}, {"kind": "steps", "steps": STEPS},
                                  {"kind": "equation", "equation": "T = 2π √(L/g)"},
                                  {"kind": "figures", "figures": [{"token": "300", "unit": "metri", "context": "misura 300 metri"}]},
                                  {"kind": "terms", "terms": ["ponte"]}])
def test_real_blender_renders_every_kind(tmp_path, plan):
    Image.new("RGB", (96, 168), (30, 60, 120)).save(tmp_path / "p.png")
    done, why = D.render(plan, tmp_path / "p.png", 0.3, tmp_path / "a.mp4", Path(sys_config.CODE_ROOT),
                         Cfg(AURORA_STORY_3D="cpu"), "literature", "Fonte: x", size=(216, 384), fps=10)
    assert why == "" and done["frames"] == 3 and (tmp_path / "a.mp4").stat().st_size > 0
