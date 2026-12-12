# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""😴 Nanna (N183, owner 6 Dec 2026: «un pulsante per metterla a nanna così se serve usare le GPU per altri scopi»):
the sleep ends the answers going and stops the GPU holders in order; while she sleeps nothing starts them again (the
health counts them asleep, svc_llm and svc_models exit at once), every GPU job and every local call is refused with
the reason; the wake starts them again and clears the state; the state is on disk (an API restarted keeps it); only the
admin may ask. No real systemctl, GPU or reasoner: stand-ins injected as in test_modes.py."""
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from aurora import mdl_image, sys_config, sys_features, sys_health, sys_log, sys_sleep

from conftest import write_env

CORE = Path(__file__).resolve().parents[1]


class Done:
    def __init__(self, code=0, err=""):
        self.returncode, self.stdout, self.stderr = code, "", err


@pytest.fixture
def nap(tmp_path, monkeypatch):
    """A machine with a local reasoner and the encoder on a GPU; systemctl, nvidia-smi and the reasoner stand-ins."""
    cfg = sys_config.load(write_env(tmp_path, AURORA_LLM_BACKEND="local", AURORA_EMBEDDER_DEVICE="cuda:1",
                                    AURORA_RERANKER_DEVICE="cuda:1"), check_root=False)
    sys_log.configure(cfg)
    box = {"calls": [], "fail": set(), "used": [20000, 9000], "busy": 0, "slots": True, "llm": True, "lock": ""}

    def run(cmd, **kw):
        box["calls"].append(tuple(cmd[1:]))
        return Done(1, "polkit said no") if tuple(cmd[1:]) in box["fail"] else Done()
    monkeypatch.setattr(sys_sleep, "_run", run)
    monkeypatch.setattr(sys_sleep, "_gpus", lambda: [{"index": i, "used_mib": u, "total_mib": 24576,
                                                      "free_mib": 24576 - u} for i, u in enumerate(box["used"])])
    monkeypatch.setattr(sys_sleep, "_slots_idle", lambda c: box["slots"])
    monkeypatch.setattr(sys_sleep, "_release", lambda: box["calls"].append(("release",)))
    monkeypatch.setattr(sys_sleep, "_llm_ok", lambda c: box["llm"])
    monkeypatch.setattr(sys_sleep, "_health", lambda c: {"level": "ok", "problems": []})
    monkeypatch.setattr(sys_health, "lock_holder", lambda c: box["lock"])
    return cfg, box


def test_the_sleep_waits_for_the_answers_then_stops_the_reasoner_then_the_encoder(nap):
    cfg, box = nap
    seen = []

    def busy():                                     # two answers still open on the first looks, then none
        seen.append(len(box["calls"]))
        return 1 if len(seen) < 3 else 0
    out = sys_sleep.sleep(cfg, busy=busy, by="boss", step=0.01)
    assert seen[:3] == [0, 0, 0]                     # nothing stopped while answers were open
    assert box["calls"] == [("release",), ("stop", "aurora-llm"), ("stop", "aurora-models")]
    assert out["asleep"] and out["phase"] == "asleep" and out["stopped"] == ["aurora-llm", "aurora-models"]
    box["used"] = [300, 400]                         # what nvidia-smi says once they are gone
    s = sys_sleep.status(cfg)
    assert s["freed_mib"] == {"0": 19700, "1": 8600} and s["by"] == "boss" and s["since"] and not s["stuck"]


def test_a_gpu_job_going_stops_the_sleep_before_it_starts(nap):
    cfg, box = nap
    box["lock"] = "song luce since 22:21:00"
    with pytest.raises(sys_sleep.SleepError, match="song luce"):
        sys_sleep.check_start(cfg)
    assert not sys_sleep.asleep(cfg) and box["calls"] == []


def test_a_cloud_reasoner_and_an_encoder_on_the_cpu_leave_nothing_to_stop(tmp_path):
    cfg = sys_config.load(write_env(tmp_path, AURORA_LLM_BACKEND="cloud", AURORA_EMBEDDER_DEVICE="cpu",
                                    AURORA_RERANKER_DEVICE="cpu", AURORA_STT_DEVICE="cpu"), check_root=False)
    assert sys_sleep.gpu_units(cfg) == []


@pytest.mark.parametrize("state", ["inactive", "deactivating", "failed"])
def test_while_asleep_the_health_says_asleep_never_down(nap, monkeypatch, state):
    cfg, _ = nap
    sys_sleep.sleep(cfg, step=0.01)
    monkeypatch.setattr(sys_health, "_unit", lambda u: state if u in ("aurora-llm", "aurora-models") else "active")
    monkeypatch.setattr(sys_health, "_http", lambda url: (False, "refused") if any(
        str(cfg[k]) in url for k in ("AURORA_LLM_PORT", "AURORA_MODELS_PORT")) else (True, "HTTP 200"))
    monkeypatch.setattr(sys_health, "_https", lambda d, p: (True, "HTTP 200"))
    items = {i["name"]: i for i in sys_health.check(cfg)["items"]}
    for unit in ("aurora-llm", "aurora-models"):
        assert items[unit]["level"] == "ok" and "a nanna" in items[unit]["text"]


def _script(name):
    spec = importlib.util.spec_from_file_location(f"{name}_n183", CORE / "script" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_while_asleep_the_reasoner_does_not_start_again(nap, monkeypatch):
    """A restart of aurora-api (Wants=aurora-llm), the morning's fresh restart, a self-repair: svc_llm exits at once."""
    cfg, _ = nap
    sys_sleep.sleep(cfg, step=0.01)
    svc = _script("svc_llm")
    monkeypatch.setattr(svc.sys_config, "get", lambda: cfg)
    monkeypatch.setattr(svc.subprocess, "Popen", lambda *a, **k: pytest.fail("llama-server started while asleep"))
    assert svc.main() == 0
    assert sys_sleep.keeps_off(cfg, "aurora-models") and sys_sleep.keeps_off(cfg, "aurora-llm")


def test_while_asleep_every_gpu_job_and_local_call_is_refused_with_the_reason(nap):
    cfg, _ = nap
    sys_sleep.sleep(cfg, step=0.01)
    with pytest.raises(sys_sleep.Asleep, match="nanna"):
        with mdl_image.gpu_lock(cfg, 0, "dream x"):
            pytest.fail("a GPU job ran while asleep")
    assert mdl_image.gpu_busy(cfg)                   # the natural voice stays off the GPU (mdl_tts.qwen_ready)
    with pytest.raises(sys_features.Missing):        # api/core shows it as the answer, never a cloud model instead
        mdl_image.swap_wait(cfg, 1)
    assert sys_health.gpu_job(cfg).startswith("asleep since")      # long runs, model switches, the fresh restart wait
    from aurora import prj_longrun
    assert prj_longrun.gpu_holder(cfg)
    assert "nanna" in sys_sleep.text(cfg, "it") and "asleep" in sys_sleep.text(cfg, "en")


def test_falling_asleep_lets_the_answers_going_end(nap):
    cfg, _ = nap
    sys_sleep._write(cfg, {"phase": "falling", "units": ["aurora-llm"]})
    mdl_image.swap_wait(cfg, 1)                      # an answer already going: its next call is not cut
    assert "andando a nanna" in sys_sleep.text(cfg, "it")


def test_the_wake_starts_the_encoder_then_the_reasoner_and_clears_the_state(nap):
    cfg, box = nap
    sys_sleep.sleep(cfg, step=0.01)
    box["calls"].clear()
    out = sys_sleep.wake(cfg, step=0.01)
    assert box["calls"] == [("start", "aurora-models"), ("start", "aurora-llm")]
    assert not out["asleep"] and not sys_sleep.asleep(cfg) and out["last_wake"]["healthy"] is True
    assert out["last_wake"]["health"]["level"] == "ok"
    with mdl_image.gpu_lock(cfg, 0, "dream y"):       # GPU jobs allowed again
        pass


def test_a_wake_that_fails_still_clears_the_state_and_says_why(nap):
    cfg, box = nap
    sys_sleep.sleep(cfg, step=0.01)
    box["fail"].add(("start", "aurora-llm"))
    out = sys_sleep.wake(cfg, step=0.01)
    assert not sys_sleep.asleep(cfg)                 # never left asleep by a failure
    assert out["last_wake"]["healthy"] is False and "polkit said no" in out["last_wake"]["errors"][0]


def test_the_state_survives_a_restart_of_the_api(nap, tmp_path):
    """Another process (the API started again, svc_llm, aurora-rem) reads the same state from disk."""
    cfg, _ = nap
    sys_sleep.sleep(cfg, step=0.01)
    code = ("import json; from pathlib import Path; from aurora import sys_config, sys_sleep; c = sys_config.load(Path(r'%s'), "
            "check_root=False); print(json.dumps([sys_sleep.asleep(c), sys_sleep.keeps_off(c, 'aurora-llm'), "
            "sys_sleep.status.__name__]))" % cfg.env_file)
    r = subprocess.run([sys.executable, "-c", code], cwd=CORE, capture_output=True, text=True, timeout=120,
                       env={**os.environ, "AURORA_ENV_FILE": str(cfg.env_file)})
    assert r.returncode == 0, r.stderr[-2000:]
    assert json.loads(r.stdout.strip().splitlines()[-1])[:2] == [True, True]


def test_an_unreadable_state_keeps_the_gpus_free(nap):
    cfg, _ = nap
    f = cfg.path("AURORA_STATUS_DIR") / "asleep.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("{half", encoding="utf-8")
    assert sys_sleep.asleep(cfg) and sys_sleep.keeps_off(cfg, "aurora-llm")


def test_only_the_admin_puts_her_to_sleep_and_wakes_her(tmp_path):
    env = write_env(tmp_path, AURORA_LLM_BACKEND="local", AURORA_EMBEDDER_DEVICE="cuda:0")
    r = subprocess.run([sys.executable, str(CORE / "tests" / "api_sleep.py"), str(tmp_path)], capture_output=True,
                       text=True, timeout=240, env={**os.environ, "AURORA_ENV_FILE": str(env)})
    assert r.returncode == 0, r.stderr[-3000:]
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["guest"] == [403, 403, 403]
    assert out["before"] is False and out["post_sleep"] == 200
    assert out["asleep"] == {"asleep": True, "phase": "asleep", "stopped": ["aurora-llm", "aurora-models"],
                             "freed_mib": {"0": 19500}, "by": "boss"}
    assert out["again"] == 409 and out["post_wake"] == 200
    assert out["awake"] == {"asleep": False, "healthy": True}
    assert out["calls"] == [["stop", "aurora-llm"], ["stop", "aurora-models"], ["start", "aurora-models"],
                            ["start", "aurora-llm"]]
