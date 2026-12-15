# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N184 step 3b (owner, 13 Dec: «l'agente può mettere a nanna aurora e riattivarla una volta creato il video»): the 3D
scenes of a scheduled video rendered on a GPU freed by Aurora's sleep, and she is ALWAYS woken — after a Blender
failure, a timeout, an exception; no sleep for a user's video, when she sleeps already for someone else, or
when the sleep is refused: the CPU path then. The sleep names what it is for (sys_busy, test_busy.py). The real sys_sleep, with systemctl, nvidia-smi and the reasoner stood in
for (as test_sleep.py); Blender stood in for by a stand-in render. Invented cases, no real chat."""
from types import SimpleNamespace

import pytest

from aurora import kno_story_3d as D, kno_story_auto, kno_story_sleep as K, mdl_image, sys_config, sys_health, sys_log, sys_sleep

from conftest import write_env


class Done:
    def __init__(self, code=0, err=""):
        self.returncode, self.stdout, self.stderr = code, "", err


@pytest.fixture
def box(tmp_path, monkeypatch):
    cfg = sys_config.load(write_env(tmp_path, AURORA_LLM_BACKEND="local", AURORA_EMBEDDER_DEVICE="cuda:1",
                                    AURORA_RERANKER_DEVICE="cuda:1", AURORA_STORY_3D="sleep"), check_root=False)
    sys_log.configure(cfg)
    b = {"cfg": cfg, "calls": [], "fail": set(), "used": [15200, 13400], "renders": [], "boom": set(), "slow": set(),
         "gpu_free": None}

    def run(cmd, **kw):
        b["calls"].append(tuple(cmd[1:]))
        if cmd[1] == "stop":
            b["used"] = [300, 400]                       # what nvidia-smi says once the holders are gone
        return Done(1, "polkit said no") if tuple(cmd[1:]) in b["fail"] else Done()
    monkeypatch.setattr(sys_sleep, "_run", run)
    monkeypatch.setattr(sys_sleep, "_gpus", lambda: [{"index": i, "used_mib": u, "total_mib": 16384,
                                                      "free_mib": 16384 - u} for i, u in enumerate(b["used"])])
    monkeypatch.setattr(sys_sleep, "_slots_idle", lambda c: True)
    monkeypatch.setattr(sys_sleep, "_release", lambda: None)
    monkeypatch.setattr(sys_sleep, "_llm_ok", lambda c: True)
    monkeypatch.setattr(sys_sleep, "_health", lambda c: {"level": "ok", "problems": []})
    monkeypatch.setattr(sys_health, "lock_holder", lambda c: "")
    monkeypatch.setattr(D, "blender", lambda root: tmp_path / "blender")
    monkeypatch.setattr(D, "_gpu_choice", lambda c: b["gpu_free"])

    def render(plan, picture, seconds, out, root, cfg=None, badge="", line="", say="", seed=0, gpu=None, limit_s=None,
               **kw):
        where = f"gpu{gpu}" if gpu is not None else "cpu"
        b["renders"].append((seed, where, limit_s, sys_sleep.asleep(cfg), len(b["calls"])))
        b.setdefault("doing", []).append({k: (sys_sleep.state(cfg) or {}).get(k) for k in ("doing", "until")})
        if gpu is not None and seed in b["boom"]:
            raise RuntimeError("CUDA error: out of memory")
        if gpu is not None and seed in b["slow"]:
            return None, f"Blender timed out after {limit_s:.0f} s"
        return {"kind": "terms", "frames": 3, "render_s": 1.0, "blender_s": 0.5, "device": where[:3].upper()}, ""
    monkeypatch.setattr(D, "render", render)
    return b


def jobs(n=3):
    return [{"plan": {"kind": "terms", "terms": ["a"]}, "picture": None, "seconds": 2.0, "out": f"/x/anim-{i}.mp4",
             "badge": "literature", "line": "", "say": "a", "seed": i} for i in range(1, n + 1)]


OK = True                                             # the admin's video: she may sleep for it


def test_another_mode_renders_as_before_and_never_sleeps(box, monkeypatch):
    monkeypatch.setitem(box["cfg"].values, "AURORA_STORY_3D", "cpu")
    out, night = K.render_all(jobs(2), box["cfg"], box["cfg"].root, OK)
    assert night is None and [r[1] for r in box["renders"]] == ["cpu", "cpu"] and box["calls"] == []


def test_no_sleep_for_a_users_video(box):
    out, night = K.render_all(jobs(2), box["cfg"], box["cfg"].root, False)
    assert not night["slept"] and "only the admin" in night["why"]
    assert box["calls"] == [] and [r[1] for r in box["renders"]] == ["cpu", "cpu"] and all(o[0] for o in out)


def test_she_sleeps_renders_on_the_gpu_then_wakes(box):
    events = []
    out, night = K.render_all(jobs(3), box["cfg"], box["cfg"].root, OK, lambda e, p: events.append(p.get("phase")))
    assert box["calls"] == [("stop", "aurora-llm"), ("stop", "aurora-models"),
                            ("start", "aurora-models"), ("start", "aurora-llm")]
    assert [(r[1], r[3], r[4]) for r in box["renders"]] == [("gpu0", True, 2)] * 3      # asleep, after both stops
    assert all(0 < r[2] <= K.CAP_S for r in box["renders"])                             # each within the cap
    assert night["slept"] and night["gpu"] == 0 and night["wake"]["healthy"] and "why" not in night
    assert not sys_sleep.asleep(box["cfg"]) and all(o[0]["device"] == "GPU" for o in out)
    assert events == ["falling", "waking", "done"]
    assert box["doing"][0]["doing"] in K.DOING and box["doing"][0]["until"] > 0        # what a question is told


def test_a_blender_exception_still_wakes_her_and_the_rest_goes_to_the_cpu(box):
    box["boom"] = {2}
    out, night = K.render_all(jobs(3), box["cfg"], box["cfg"].root, OK)
    assert box["calls"][-2:] == [("start", "aurora-models"), ("start", "aurora-llm")]
    assert not sys_sleep.asleep(box["cfg"]) and "out of memory" in night["why"]
    assert [r[1] for r in box["renders"]] == ["gpu0", "gpu0", "cpu", "cpu"]             # 2 and 3 after the wake
    assert [r[3] for r in box["renders"][2:]] == [False, False]
    assert all(o[0] for o in out)


def test_a_gpu_timeout_is_made_again_on_the_cpu_after_the_wake(box):
    box["slow"] = {1}
    out, night = K.render_all(jobs(2), box["cfg"], box["cfg"].root, OK)
    assert [r[1] for r in box["renders"]] == ["gpu0", "gpu0", "cpu"] and box["renders"][-1][3] is False
    assert night["gpu_failed"] == ["scene 1: Blender timed out after 1200 s"] and not sys_sleep.asleep(box["cfg"])
    assert out[0][0]["device"] == "CPU" and out[1][0]["device"] == "GPU"


def test_the_cap_sends_the_scenes_left_to_the_cpu(box, monkeypatch):
    monkeypatch.setattr(K, "CAP_S", K.MIN_SCENE_S - 1)
    out, night = K.render_all(jobs(2), box["cfg"], box["cfg"].root, OK)
    assert night["over_cap"] == 2 and [r[1] for r in box["renders"]] == ["cpu", "cpu"]
    assert not sys_sleep.asleep(box["cfg"]) and ("start", "aurora-llm") in box["calls"]


def test_a_refused_sleep_means_the_cpu_and_nothing_to_wake(box, monkeypatch):
    monkeypatch.setattr(sys_health, "lock_holder", lambda c: "song luce since 22:21:00")
    out, night = K.render_all(jobs(2), box["cfg"], box["cfg"].root, OK)
    assert not night["slept"] and "song luce" in night["why"] and box["calls"] == []
    assert [r[1] for r in box["renders"]] == ["cpu", "cpu"]


def test_asleep_for_someone_else_she_is_never_woken_nor_are_the_gpus_used(box):
    sys_sleep._write(box["cfg"], {"phase": "asleep", "since": 1.0, "by": "boss", "units": ["aurora-llm"]})
    out, night = K.render_all(jobs(2), box["cfg"], box["cfg"].root, OK)
    assert "lent" in night["why"] and box["calls"] == [] and sys_sleep.state(box["cfg"])["by"] == "boss"
    assert [r[1] for r in box["renders"]] == ["cpu", "cpu"]


def test_a_sleep_broken_halfway_is_woken_too(box, monkeypatch):
    real = sys_sleep._systemctl

    def broken(verb, unit):
        if verb == "stop" and unit == "aurora-models":
            raise RuntimeError("bus gone")
        return real(verb, unit)
    monkeypatch.setattr(sys_sleep, "_systemctl", broken)
    out, night = K.render_all(jobs(1), box["cfg"], box["cfg"].root, OK)
    assert "bus gone" in night["why"] and night["slept"]                    # «falling» on disk, written by the video
    assert not sys_sleep.asleep(box["cfg"]) and ("start", "aurora-llm") in box["calls"]


def test_a_wake_that_never_succeeds_is_said_loudly(box, monkeypatch):
    def no(cfg, **kw):
        raise sys_sleep.SleepError("another sleep or wake is going on")
    monkeypatch.setattr(sys_sleep, "wake", no)
    out, night = K.render_all(jobs(1), box["cfg"], box["cfg"].root, OK)
    assert night["still_asleep"] and len(night["wake_errors"]) == 3          # tried three times, then said


def test_a_gpu_free_already_is_used_without_sleeping(box):
    box["gpu_free"] = 1
    out, night = K.render_all(jobs(2), box["cfg"], box["cfg"].root, OK)
    assert box["calls"] == [] and not night["slept"] and [r[1] for r in box["renders"]] == ["gpu1", "gpu1"]


def test_only_the_job_that_put_her_to_sleep_gets_the_gpu_lock(box):
    cfg = box["cfg"]
    sys_sleep._write(cfg, {"phase": "asleep", "since": 1.0, "by": K.BY, "units": []})
    with pytest.raises(sys_sleep.Asleep):
        with mdl_image.gpu_lock(cfg, 0, "a picture"):
            pass
    with mdl_image.gpu_lock(cfg, 0, "video: 3D scenes", asleep_ok=True):
        assert mdl_image.gpu_busy(cfg)
    sys_sleep._file(cfg).unlink()


def test_the_routine_lets_the_video_sleep(monkeypatch, box):
    got = {}

    def make(pipeline, cfg, topic, emit, accept=None, may_sleep=False):
        got["may_sleep"] = may_sleep
        return {"folder": str(cfg.root), "video": "v.mp4", "length_s": 1.0, "sleep_3d": {"slept": True}}
    monkeypatch.setattr(kno_story_auto.kno_story, "make", make)
    monkeypatch.setattr(kno_story_auto.kno_story, "stories", lambda cfg, n: [])
    monkeypatch.setattr(kno_story_auto, "topics", lambda *a, **k: ["Perché il cielo è blu?"])
    monkeypatch.setattr(kno_story_auto, "_news", lambda host: "")
    out = kno_story_auto.make(SimpleNamespace(llm=None, reader=None), box["cfg"], None, lambda *a: None, may_sleep=True)
    assert got["may_sleep"] is True and out["sleep_3d"] == {"slept": True}


def test_make_has_every_voice_and_the_mood_before_the_scenes_and_no_model_call_after(box, monkeypatch, tmp_path):
    """The reasoner is off while she sleeps: make() asks it nothing between the 3D scenes and the end."""
    from aurora import kno_story as S, kno_story_anim as A, kno_story_lesson as L, mdl_tts
    order = []
    ans = SimpleNamespace(abstained=False, mode="knowledge", sources=[{"n": 1, "title": "W"}], text="Il cielo è blu [1].")
    llm = SimpleNamespace(complete=lambda *a, **k: (order.append("llm"), SimpleNamespace(answer="calm"))[1])
    pipe = SimpleNamespace(run=lambda *a, **k: ans, llm=llm, reader=None)
    items = [{"say": f"Frase {i}.", "image": "x", "source": [1], "badge": "literature", "beat": "in"} for i in range(3)]
    monkeypatch.setattr(S, "scenes", lambda *a: [dict(i) for i in items])
    monkeypatch.setattr(S, "check", lambda llm, a, it: (it, []))
    monkeypatch.setattr(L, "enrich", lambda r, s: s)
    monkeypatch.setattr(L, "review", lambda it, s: (it, [], []))
    monkeypatch.setattr(L, "title_for", lambda *a: ("Titolo", None))
    monkeypatch.setattr("aurora.mdl_image.paint_many", lambda prompts, folder, *a, **k: {"files": [tmp_path / f"p{i}.png" for i in range(3)]})
    monkeypatch.setattr(mdl_tts, "speak", lambda *a, **k: (order.append("voice"), S._silence(1.0))[1])
    monkeypatch.setattr(S, "opening", lambda cfg, kind: tmp_path / f"{kind}.png")
    for f in ("_clip", "_clip_video", "_ff"):
        monkeypatch.setattr(S, f, lambda *a, **k: None)
    monkeypatch.setattr(S, "pick_music", lambda cfg, feel: None)
    monkeypatch.setattr(A, "choose", lambda it, a, s: {"kind": "terms", "terms": ["cielo"]})
    monkeypatch.setattr(A, "source_line", lambda it, s: "Fonte: W")
    monkeypatch.setattr(A, "references", lambda s: [])
    seen = {}

    def render_all(jobs, cfg, root, may_sleep, emit):
        order.append("scenes")
        seen.update(n=len(jobs), may_sleep=may_sleep)
        return [({"kind": "terms", "render_s": 1.0, "device": "GPU"}, "") for _ in jobs], {"slept": True, "wake_s": 9.0}
    monkeypatch.setattr(S.kno_story_sleep, "render_all", render_all)
    out = S.make(pipe, box["cfg"], "Perché il cielo è blu?", lambda *a: None, out_root=tmp_path, may_sleep=True)
    assert seen == {"n": 3, "may_sleep": True}
    assert order.index("scenes") > max(i for i, o in enumerate(order) if o in ("voice", "llm"))
    assert out["sleep_3d"] == {"slept": True, "wake_s": 9.0}
    import json
    script = json.loads((tmp_path / out["folder"].rsplit("/", 1)[1] / "script.json").read_text(encoding="utf-8"))
    assert script["sleep_3d"]["slept"] and all(s["anim"]["engine"] == "blender-gpu" for s in script["scenes"])

