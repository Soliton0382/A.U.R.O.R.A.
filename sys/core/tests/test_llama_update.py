# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N193 (owner, 21 Dec: «llama.cpp lo teniamo aggiornato con la sicurezza di non rompere niente»): the weekly check of
llama.cpp — fetched, built apart, tried at a quiet moment with Aurora asleep, promoted only when it starts, answers
right and is not slower, the way back by itself after a switch that does not answer, the owner told; caught up after
the nights off (N139); nothing tried while the GPU or the owner are busy. The real sys_sleep with systemctl and the
reasoner stood in for (as test_story_sleep.py); git, cmake, gio and the two engines stood in for too."""
import os
import shutil
import time
from pathlib import Path

import pytest

from aurora import sys_config, sys_health, sys_llama_swap as S, sys_llama_trial as T, sys_llama_update as U, sys_log, sys_sleep

from conftest import write_env

OLD, NEW = "a" * 40, "b" * 40
REAL_MISSING = U.missing                     # before the fixture stands it in
REAL_COPY = U._copy_bin
DAY = 86400


class Done:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


class Shell:
    """git, cmake (nice/ionice in front), gio trash: what Aurora runs, answered from memory."""

    def __init__(self, trash: Path):
        self.calls, self.trash = [], trash
        self.head, self.remote = OLD, NEW
        self.fetch_fails = self.build_fails = False

    def __call__(self, argv, **kw):
        a = list(argv)
        self.calls.append(a)
        self.env = kw.get("env") or getattr(self, "env", None)
        if a[:1] == ["nice"]:
            a = a[6:]
        if a[0] == "git":
            sub = a[5:]
            if sub[0] == "fetch":
                return Done(1, "", "fatal: unable to access github") if self.fetch_fails else Done()
            if sub[:2] == ["rev-parse", "FETCH_HEAD"] or (sub[0] == "rev-parse" and sub[1].startswith("refs/tags/")):
                return Done(0, self.remote + "\n")
            if sub[0] == "for-each-ref":                  # C1113: the releases, the newest first (one too young)
                import time as _t
                return Done(0, f"b9999 {'f' * 40} {int(_t.time())}\nb9000 {self.remote} {int(_t.time()) - 3 * 86400}\n")
            if sub[:2] == ["rev-parse", "HEAD"]:
                return Done(0, self.head + "\n")
            if sub[0] == "log":
                return Done(0, "2026-12-21\n")
            if sub[0] == "checkout":
                self.head = sub[-1]
                return Done()
        if a[0] == "cmake":
            if "--build" not in a:
                return Done()
            if self.build_fails:
                return Done(2, "", "error: nvcc failed")
            out = Path(a[a.index("--build") + 1]) / "bin"
            out.mkdir(parents=True, exist_ok=True)
            f = out / a[a.index("--target") + 1]
            f.write_text(f"built {self.head}", encoding="utf-8")
            f.chmod(0o775)
            return Done()
        if a[:2] == ["gio", "trash"]:
            p = Path(a[2])
            shutil.move(str(p), str(self.trash / f"{p.name}.{len(self.calls)}"))
            return Done()
        raise AssertionError(f"unexpected command {argv}")


@pytest.fixture
def box(tmp_path, monkeypatch):
    cfg = sys_config.load(write_env(tmp_path, AURORA_LLM_BACKEND="local", AURORA_EMBEDDER_DEVICE="cpu",
                                    AURORA_RERANKER_DEVICE="cpu", AURORA_STT_DEVICE="cpu"), check_root=False)
    sys_log.configure(cfg)
    live = U.prod(cfg) / "bin"
    live.mkdir(parents=True)
    for name in ("llama-server", "llama-quantize"):
        (live / name).write_text("built by hand", encoding="utf-8")
        (live / name).chmod(0o775)
    (U.src(cfg) / ".git").mkdir(parents=True)
    (tmp_path / "trash").mkdir()
    b = {"cfg": cfg, "shell": Shell(tmp_path / "trash"), "told": [], "systemctl": [], "engines": {}, "seen": [],
         "answers": [], "live": live}
    monkeypatch.setattr(U, "_run", b["shell"])
    monkeypatch.setattr(U, "missing", lambda c: "")
    monkeypatch.setattr(U, "_arch", lambda: "120")
    monkeypatch.setattr(S, "ANSWER_GAP_S", 0)

    def systemctl(cmd, **kw):
        b["systemctl"].append(tuple(cmd[1:]))
        return Done()
    monkeypatch.setattr(sys_sleep, "_run", systemctl)
    monkeypatch.setattr(sys_sleep, "_gpus", lambda: [])
    monkeypatch.setattr(sys_sleep, "_slots_idle", lambda c: True)
    monkeypatch.setattr(sys_sleep, "_release", lambda: None)
    monkeypatch.setattr(sys_sleep, "_llm_ok", lambda c: True)
    monkeypatch.setattr(sys_sleep, "_health", lambda c: {"level": "ok", "problems": []})
    monkeypatch.setattr(sys_health, "lock_holder", lambda c: "")

    def engine(c, root, label):
        b["seen"].append((label, Path(root), (sys_sleep.state(c) or {}).get("by"),
                          (Path(root) / "bin" / "llama-server").read_text(encoding="utf-8")))
        return dict(b["engines"][label])
    monkeypatch.setattr(T, "run_engine", engine)
    monkeypatch.setattr(T, "production_answers", lambda c: b["answers"].pop(0) if b["answers"] else (True, "391"))
    return b


def speed(pp=5086.0, tg=115.75, spread=0.005, right=True):
    return {"prompt_tps": pp, "gen_tps": tg, "prompt_spread": spread, "gen_spread": spread, "answer": "391" if right
            else "17 times 23 is 401", "right": right, "load_s": 4.1}


def tick(b, busy=lambda: None, **kw):
    return U.tick(b["cfg"], busy=busy, tell=lambda ev, p: b["told"].append((ev, p["text"])), **kw)


def dated(b):
    return sorted(p.name for p in b["live"].parent.iterdir() if U.DATED.match(p.name))


def test_promoted_when_not_slower_with_the_flags_of_production_and_aurora_awake_after(box):
    box["engines"] = {"current": speed(), "candidate": speed(5120.0, 116.2)}
    out = tick(box)
    assert out["status"] == "promoted"
    assert (box["live"] / "llama-server").read_text() == f"built {NEW}"          # the candidate is bin now
    assert (box["live"] / U.MARK).read_text().strip() == NEW
    assert (box["live"] / "llama-quantize").exists()                               # the owner's tools built too
    copy = box["live"].parent / dated(box)[0]
    assert (copy / "llama-server").read_text() == "built by hand"                  # the way back kept
    # both engines measured while she slept for this trial (the official sleep), the current one first
    assert [(s[0], s[2]) for s in box["seen"]] == [("current", U.BY), ("candidate", U.BY)]
    assert box["seen"][1][3] == f"built {NEW}" and box["seen"][0][3] == "built by hand"
    assert ("stop", "aurora-llm") in box["systemctl"] and box["systemctl"][-1] == ("start", "aurora-llm")
    assert not sys_sleep.asleep(box["cfg"])
    st = U.load(box["cfg"])
    assert st["current"]["commit"] == NEW and "candidate" not in st and st["last"]["verdict"] == "promoted"
    ev, text = box["told"][-1]
    assert ev == "engine.updated" and OLD[:9] in text and NEW[:9] in text and "115.75" in text and "116.2" in text
    calls = [c for c in box["shell"].calls if "cmake" in c and "--fresh" in c][0]
    assert calls[:6] == ["nice", "-n", "19", "ionice", "-c", "3"]
    assert {"-DGGML_CUDA=ON", "-DCMAKE_CUDA_ARCHITECTURES=120", "-DCMAKE_INSTALL_RPATH=$ORIGIN",
            "-DCMAKE_BUILD_WITH_INSTALL_RPATH=ON"} <= set(calls)
    assert str(U.src(box["cfg"]) / "build-trial") in calls                         # a build folder of its own
    env = box["shell"].env                                                         # C1043: the commit embedded
    assert env["GIT_CONFIG_KEY_0"] == "safe.directory" and env["GIT_CONFIG_VALUE_0"] == str(U.src(box["cfg"]))
    builds = [c for c in box["shell"].calls if "--build" in c]
    assert all(c[c.index("-j") + 1] == str(U.JOBS) for c in builds)
    gits = [c for c in box["shell"].calls if c[0] == "git"]
    assert all(c[1:3] == ["-c", f"safe.directory={U.src(box['cfg'])}"] for c in gits)   # never a config changed


def test_kept_out_when_slower_and_production_untouched(box):
    box["engines"] = {"current": speed(), "candidate": speed(5080.0, 110.0)}          # writing −5 %
    out = tick(box)
    assert out["status"] == "kept" and out["verdict"] == "slower"
    assert (box["live"] / "llama-server").read_text() == "built by hand" and dated(box) == []
    assert not (U.trial_root(box["cfg"]) / "bin").exists()                         # the candidate in the trash
    ev, text = box["told"][-1]
    assert ev == "engine.kept" and ("writing" in text or "scrittura" in text) and "110" in text
    assert not sys_sleep.asleep(box["cfg"])
    assert tick(box, force=True)["status"] == "known"                              # the same commit: not built again


def test_kept_out_when_it_does_not_start(box):
    box["engines"] = {"current": speed(), "candidate": {"error": "candidate: did not start (exit 1)"}}
    out = tick(box)
    assert out["status"] == "kept" and out["verdict"] == "not_started"
    assert (box["live"] / "llama-server").read_text() == "built by hand"
    assert "did not start" in box["told"][-1][1] and not sys_sleep.asleep(box["cfg"])


def test_kept_out_when_it_answers_wrong(box):
    box["engines"] = {"current": speed(), "candidate": speed(right=False)}
    assert tick(box)["verdict"] == "wrong_answer"
    assert (box["live"] / "llama-server").read_text() == "built by hand"


def test_back_by_itself_when_the_switched_engine_does_not_answer(box):
    box["engines"] = {"current": speed(), "candidate": speed(5120.0, 116.2)}
    box["answers"] = [(False, "")] * S.ANSWER_TRIES + [(True, "391")]
    out = tick(box)
    assert out["status"] == "rolled_back"
    assert (box["live"] / "llama-server").read_text() == "built by hand"          # the dated copy is bin again
    assert dated(box) == []
    assert any(p.name.startswith("bin.rejected-") for p in (box["shell"].trash).iterdir())   # trashed, not deleted
    assert box["told"][-1][0] == "engine.rolled_back"
    assert box["systemctl"].count(("start", "aurora-llm")) == 2 and not sys_sleep.asleep(box["cfg"])
    assert U.load(box["cfg"])["candidate"]["phase"] == "kept"


def test_caught_up_after_the_nights_off_and_not_before_a_week(box):
    now = time.time()
    U.save(box["cfg"], {"checked": now - 2 * DAY, "current": {"commit": OLD}})
    assert not U.wanted(box["cfg"], now)
    assert tick(box, now=now)["status"] == "not_due" and box["shell"].calls == []
    U.save(box["cfg"], {"checked": now - 8 * DAY, "current": {"commit": OLD}})     # off for nights, on by day
    assert U.wanted(box["cfg"], now)
    box["shell"].remote = OLD
    assert tick(box, now=now)["status"] == "up_to_date"
    assert U.load(box["cfg"])["checked"] == now and not U.wanted(box["cfg"], now)


def test_nothing_tried_while_the_owner_or_the_gpu_is_busy(box, monkeypatch):
    box["engines"] = {"current": speed(), "candidate": speed(5120.0, 116.2)}
    out = tick(box, busy=lambda: "a person asked in the last 10 minutes")
    assert out["status"] == "waiting" and box["seen"] == [] and box["systemctl"] == []
    cand = U.load(box["cfg"])["candidate"]
    assert cand["phase"] == "built" and cand["attempts"] == 0 and U.wanted(box["cfg"])
    monkeypatch.setattr(sys_health, "lock_holder", lambda c: "painting since 10:00")    # a GPU job
    assert tick(box)["status"] == "waiting" and box["seen"] == [] and box["systemctl"] == []
    assert U.load(box["cfg"])["candidate"]["attempts"] == 0
    monkeypatch.setattr(sys_health, "lock_holder", lambda c: "")
    sys_sleep._write(box["cfg"], {"phase": "asleep", "by": "admin", "units": ["aurora-llm"]})   # lent to the owner
    assert "asleep" in tick(box)["why"] and box["seen"] == []
    sys_sleep._file(box["cfg"]).unlink()
    assert tick(box)["status"] == "promoted"                                        # the quiet moment came


def test_a_noisy_trial_decides_nothing_then_gives_up(box):
    box["engines"] = {"current": speed(spread=0.05), "candidate": speed(spread=0.05)}
    for _ in range(U.MAX_ATTEMPTS - 1):
        assert tick(box)["status"] == "retry"
    out = tick(box)
    assert out["status"] == "kept" and out["verdict"] == "noisy"
    assert (box["live"] / "llama-server").read_text() == "built by hand"


def test_a_build_that_fails_is_told_and_production_untouched(box):
    box["shell"].build_fails = True
    out = tick(box)
    assert out["status"] == "build_failed" and box["told"][-1][0] == "engine.kept"
    assert (box["live"] / "llama-server").read_text() == "built by hand" and box["systemctl"] == []


def test_c1063_a_copy_that_fails_is_a_failed_build_and_not_rebuilt_every_minute(box, monkeypatch):
    def refused(src, dst):
        raise shutil.Error([(str(src), str(dst), "[Errno 1] Operation not permitted")])
    monkeypatch.setattr(U, "_copy_bin", refused)
    out = tick(box)
    assert out["status"] == "build_failed" and "copy into llama.cpp-trial" in out["why"]
    assert box["told"][-1][0] == "engine.kept" and (box["live"] / "llama-server").read_text() == "built by hand"
    builds = sum(1 for c in box["shell"].calls if "cmake" in c)
    assert tick(box, now=time.time() + 120)["status"] == "not_due"   # before: phase «building» left, rebuilt each minute
    assert tick(box, now=time.time() + 8 * DAY)["status"] == "known"  # due again: the failed commit is not rebuilt
    assert sum(1 for c in box["shell"].calls if "cmake" in c) == builds
    monkeypatch.setattr(U, "_copy_bin", REAL_COPY)                       # the copy works again (the fault was Aurora's)
    box["engines"] = {"current": speed(), "candidate": speed()}          # the trial the retry leads to (all stood in)
    assert tick(box, force=True)["status"] != "known"                    # by hand: tried again
    assert sum(1 for c in box["shell"].calls if "cmake" in c) > builds


def test_c1063_a_leftover_the_trash_refuses_stops_the_build_said(box, monkeypatch):
    t = U.trial_root(box["cfg"])
    (t / "bin.new").mkdir(parents=True)
    monkeypatch.setattr(U, "trash", lambda p: f"gio trash {p.name}: refused")
    out = tick(box)
    assert out["status"] == "build_failed" and "gio trash bin.new" in out["why"]


def test_c1063_the_copy_keeps_links_and_modes_without_the_folder_s_metadata(tmp_path):
    src = tmp_path / "bin"
    src.mkdir()
    (src / "libx.so.1.0").write_text("x", encoding="utf-8")
    (src / "libx.so").symlink_to("libx.so.1.0")
    (src / "llama-server").write_text("s", encoding="utf-8")
    (src / "llama-server").chmod(0o750)
    U._copy_bin(src, tmp_path / "out")
    o = tmp_path / "out"
    assert os.readlink(o / "libx.so") == "libx.so.1.0" and (o / "llama-server").stat().st_mode & 0o777 == 0o750


def test_an_unreachable_upstream_waits_a_week(box):
    box["shell"].fetch_fails = True
    assert tick(box)["status"] == "unreachable"
    assert not U.wanted(box["cfg"])


def test_only_the_last_two_dated_copies_stay(box):
    base = box["live"].parent
    for d in ("bin.2026-10-01", "bin.2026-11-23", "bin.2026-12-21", "bin.previous"):
        (base / d).mkdir()
    assert U.tidy(box["cfg"]) == ["bin.2026-10-01"]
    assert sorted(p.name for p in base.iterdir()) == ["bin", "bin.2026-11-23", "bin.2026-12-21", "bin.previous"]


def test_off_does_nothing(box, monkeypatch):
    monkeypatch.setitem(box["cfg"].values, "AURORA_LLAMA_UPDATE", False)
    assert tick(box)["status"] == "off" and not U.wanted(box["cfg"]) and box["shell"].calls == []


def test_a_trial_cut_by_a_restart_wakes_her_and_checks_a_switch_made(box):
    box["engines"] = {"current": speed(), "candidate": speed(5120.0, 116.2)}
    tick(box, busy=lambda: "later")                                                # built, waiting
    sys_sleep._write(box["cfg"], {"phase": "asleep", "by": U.BY, "units": ["aurora-llm"]})
    assert S.at_start(box["cfg"], lambda ev, p: box["told"].append((ev, p["text"]))) == "woken"
    assert not sys_sleep.asleep(box["cfg"])
    U.promote(box["cfg"], "2026-12-21")                                            # the restart came after the switch
    sys_sleep._write(box["cfg"], {"phase": "asleep", "by": U.BY, "units": ["aurora-llm"]})
    assert S.at_start(box["cfg"], lambda ev, p: box["told"].append((ev, p["text"]))) == "promoted"
    assert U.load(box["cfg"])["current"]["commit"] == NEW and not sys_sleep.asleep(box["cfg"])
    assert S.at_start(box["cfg"], lambda ev, p: None) == ""                       # not ours: nothing


def test_compare_holds_its_tolerance_at_the_edge():
    old = speed(5000.0, 100.0)
    assert T.compare(old, speed(4851.0, 97.01), 0.03)[0] == "ok"
    assert T.compare(old, speed(5000.0, 96.9), 0.03)[0] == "slower"
    assert T.compare(old, speed(4800.0, 100.0), 0.03)[0] == "slower"
    assert T.compare({"error": "x"}, speed(), 0.03)[0] == "inconclusive"
    assert T.compare(speed(right=False), speed(right=False), 0.03)[0] == "inconclusive"


def test_the_trial_engine_runs_production_s_flags_on_another_port(box):
    port = T.free_port(box["cfg"])
    assert port not in (8088, int(box["cfg"]["AURORA_LLM_PORT"]), int(box["cfg"]["AURORA_API_PORT"]))
    root = U.trial_root(box["cfg"])
    cmd = T.command(box["cfg"], root, port)
    prod = T._svc_llm().command(box["cfg"])
    assert cmd[0] == str(root / "bin" / "llama-server")
    assert cmd[cmd.index("--port") + 1] == str(port) and cmd[cmd.index("--host") + 1] == "127.0.0.1"
    strip = lambda c: [x for i, x in enumerate(c[1:], 1) if c[i - 1] not in ("--port", "--host") and x not in ("--port", "--host")]   # noqa: E731
    assert strip(cmd) == strip(prod)                                               # the model, context, split, cache…


def test_the_right_answer_is_read_loosely():
    assert T.right("391") and T.right("The answer is 391.") and not T.right("401")


def test_missing_says_what_is_lacking(box):
    cfg = box["cfg"]
    shutil.move(str(U.src(cfg) / ".git"), str(U.src(cfg) / "git-moved"))
    assert "source checkout" in REAL_MISSING(cfg) or "Linux" in REAL_MISSING(cfg)
    assert os.path.basename(U.NVCC) == "nvcc"


def test_measure_drops_the_warm_up_and_takes_the_median(monkeypatch):
    rows = iter([(4150.0, 115.0), (5086.0, 115.3), (5128.0, 115.9), (5051.0, 115.7)])     # the first: the warm-up
    sent = []

    class R:
        def __init__(self, body):
            self.body = body

        def raise_for_status(self):
            return self

        def json(self):
            return self.body

    def post(url, json=None, timeout=None):
        sent.append((url.rsplit("/", 1)[-1], json))
        if url.endswith("/completion"):
            pp, tg = next(rows)
            return R({"timings": {"prompt_per_second": pp, "predicted_per_second": tg, "prompt_n": 3137}})
        return R({"choices": [{"message": {"content": "391"}}]})
    monkeypatch.setattr(T, "_post", post)
    m = T.measure(12345)
    assert m["prompt_tps"] == 5086.0 and m["gen_tps"] == 115.7 and m["right"]
    assert m["gen_spread"] == round((115.9 - 115.3) / 115.7, 4)
    body = sent[0][1]
    assert body["temperature"] == 0 and body["ignore_eos"] and body["cache_prompt"] is False
    assert sent[-1][1]["temperature"] == 0 and sent[-1][1]["chat_template_kwargs"] == {"enable_thinking": False}


def test_c1113_only_a_release_two_days_old_is_built(box, monkeypatch):
    """C1113 (audit 26 Dec): the default branch's newest commit was built and promoted; now an aged release tag."""
    sha, _ = U.fetch(box["cfg"])
    assert sha == box["shell"].remote                    # b9000 (3 days), never b9999 (a minute old)
    fetched = [c for c in box["shell"].calls if c[:1] == ["git"] and c[5:6] == ["fetch"]][-1]
    assert "HEAD" not in fetched and any("refs/tags/b*" in x for x in fetched)
