# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's videos on a schedule and the guard against repeated posts (owner, 2026-10-08)."""
import json
from types import SimpleNamespace

import pytest

from aurora import kno_story, kno_story_auto, sys_approvals, sys_routines, sys_social_guard


def test_a_post_repeating_one_of_the_last_days_is_recognised():
    old = [{"at": "07/10 18:31", "tool": "facebook.publish_post",
            "text": "🧬 La vita ha una «mano» preferita. Molti amminoacidi esistono in due forme speculari… "
                    "https://www.media.inaf.it/2026/10/07/x/\n\nGenerato con IA"}]
    same_link = "Un altro testo sugli amminoacidi https://www.media.inaf.it/2026/10/07/x/"
    reworded = "🧬 La vita ha una «mano» preferita! Molti amminoacidi esistono in due forme speculari e la vita ne usa una"
    other = "🌙 La Luna custodisce un segreto magnetico: il campione di suolo racconta un campo antico"
    drop = ("Generato con IA",)
    assert sys_social_guard.repeat_of(same_link, old, drop)
    assert sys_social_guard.repeat_of(reworded, old, drop)
    assert sys_social_guard.repeat_of(other, old, drop) is None


def test_the_guard_reads_what_went_out_by_aurora_or_approved_by_the_owner(cfg):
    a = sys_approvals.Approvals(cfg)
    act = {"plugin": "facebook", "tool": "publish_post", "arguments": {"message": "Perché il cielo è blu? La luce del sole"
                                                                                  " si diffonde nell'aria e il blu di più"}}
    a.record_auto("facebook.publish_post", "", act, "ok")
    assert sys_social_guard.check(cfg, act["arguments"]["message"]).startswith("REFUSED")
    assert sys_social_guard.check(cfg, "Cos'è un buco nero? Una regione dello spazio da cui nemmeno la luce esce") == ""


def test_a_video_is_made_only_from_public_sources():
    sols = {"a": SimpleNamespace(extra={"origin": "wikipedia", "url": "https://it.wikipedia.org/wiki/Laser"}),
            "b": SimpleNamespace(extra={"origin": "arxiv:2609.38016"}),
            "c": SimpleNamespace(extra={"origin": "patent"}),
            "d": SimpleNamespace(extra={"file": "mio.pdf"})}
    reader = SimpleNamespace(get_many=lambda sids: {s: sols[s] for s in sids if s in sols})
    public = [{"sid": "a", "title": "Laser"}, {"sid": "b", "title": "Paper"},
              {"sid": "w1", "title": "ESA", "source": "https://www.esa.int/kids"}]
    assert kno_story_auto.private_sources(reader, public) == []
    mixed = public + [{"sid": "c", "title": "Brevetto"}, {"sid": "d", "title": "Mio documento"}, {"sid": "x", "title": "?"}]
    assert kno_story_auto.private_sources(reader, mixed) == ["Brevetto", "Mio documento", "?"]


def test_topics_never_repeat_a_video_already_made():
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(
        answer='["Perché il cielo è blu?", "Cosa sono i neutrini?", "Come nasce una stella?"]'))
    assert kno_story_auto.topics(llm, "", ["Perché il cielo è blu?"]) == ["Cosa sono i neutrini?", "Come nasce una stella?"]


def test_a_reply_without_topics_is_asked_again_and_traced():
    # C303: one night the reply gave no topic and was lost; the routine failed with no clue
    replies = iter(["Ecco alcune idee interessanti.", '[{"topic": "Cosa sono le aurore?"}]'])
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=next(replies)))
    events = []
    assert kno_story_auto.topics(llm, "", [], emit=lambda e, p: events.append((e, p))) == ["Cosa sono le aurore?"]
    assert events == [("story.no_topic", {"reply": "Ecco alcune idee interessanti."})]


def test_when_the_only_topic_fails_another_is_asked(cfg, monkeypatch, tmp_path):
    # one new topic in the reply and no source for it: the night ended without a video
    replies = iter(['["Argomento senza fonti?"]', '["Argomento senza fonti?", "Come nasce una cometa?"]'])
    llm = SimpleNamespace(complete=lambda *a, **k: SimpleNamespace(answer=next(replies)))
    asked = []

    def fake_make(pipeline, cfg, topic, emit, accept=None, may_sleep=False):
        asked.append(topic)
        if topic == "Argomento senza fonti?":
            raise ValueError("nessuna fonte")
        return {"folder": str(tmp_path), "video": str(tmp_path / "v.mp4"), "length_s": 40}

    monkeypatch.setattr(kno_story, "make", fake_make)
    host = SimpleNamespace(call=lambda *a, **k: {"ok": False})
    out = kno_story_auto.make(SimpleNamespace(llm=llm), cfg, host, lambda *a: None)
    assert out["topic"] == "Come nasce una cometa?"
    assert asked == ["Argomento senza fonti?", "Come nasce una cometa?"]


def _story(cfg, stamp, topic, auto=True):
    d = cfg.path("AURORA_IMAGE_DIR") / "stories" / stamp
    d.mkdir(parents=True)
    (d / f"aurora-{stamp}.mp4").write_bytes(b"x")
    (d / "script.json").write_text(json.dumps({"topic": topic, "length_s": 40}))
    (d / "post.txt").write_text(f"{topic}\n\nUn testo diverso per ogni video: {topic} spiegato in parole semplici.")
    if auto:
        (d / "auto.json").write_text(json.dumps({"made": 1, "published": None}))


class Host:
    def __init__(self):
        self.calls = []

    def plugins(self):
        man = {"social": {"label": "Facebook", "video": {"tool": "publish_video", "field": "message", "video": "video",
                                                         "format": "format", "default": "AURORA_FACEBOOK_VIDEO_AS"}}}
        return [SimpleNamespace(name="facebook", manifest=man, enabled=True, available=True, missing=[])]

    def call(self, plugin, tool, args, run_id=None):
        self.calls.append((plugin, tool, args))
        return {"ok": True, "text": "published as a Reel: video id 1"}


def test_the_oldest_ready_video_is_published_by_herself_within_the_day_s_number(cfg, monkeypatch):
    monkeypatch.setattr(sys_approvals, "social_auto", lambda c, action: True)
    _story(cfg, "20261008-033000", "Come nasce una stella?")
    _story(cfg, "20261008-043000", "Cosa sono i neutrini?")
    _story(cfg, "20261006-211705", "Fatto a mano dal proprietario", auto=False)
    host = Host()
    out = kno_story_auto.publish(cfg, host, lambda *a: None)
    assert "Come nasce una stella?" in out and host.calls[0][2]["video"] == "aurora-20261008-033000.mp4"
    assert [s["topic"] for s in kno_story_auto.ready(cfg)] == ["Cosa sono i neutrini?"]     # the owner's own: never


def test_beyond_the_day_s_number_the_video_waits_for_the_owner(cfg, monkeypatch):
    monkeypatch.setattr(sys_approvals, "social_auto", lambda c, action: False)
    _story(cfg, "20261008-033000", "Come nasce una stella?")
    host = Host()
    out = kno_story_auto.publish(cfg, host, lambda *a: None)
    assert "approvazione" in out and host.calls == []
    assert sys_approvals.Approvals(cfg).list("pending")[0]["title"] == "facebook.publish_video"
    assert kno_story_auto.ready(cfg) == []                         # waiting: not proposed twice


def test_a_story_routine_makes_or_publishes_and_nothing_else():
    ok = {"kind": "story", "action": "publish", "schedule": {"every": "custom", "times": ["11:00", "17:00"], "group": "all"}}
    assert sys_routines.validate(ok)["action"] == "publish"
    with pytest.raises(ValueError):
        sys_routines.validate({**ok, "action": "delete"})
    with pytest.raises(ValueError):
        sys_routines.validate({**ok, "format": "tiktok"})


def test_only_the_admin_schedules_videos():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "aurora" / "api" / "routines.py").read_text()
    assert 'body.get("kind") == "story" and me() != _admin()' in src


def test_make_checks_the_sources_before_painting(monkeypatch, cfg):
    painted = []
    ans = SimpleNamespace(abstained=False, mode="knowledge", sources=[{"sid": "c", "title": "Brevetto"}], text="x")
    pipe = SimpleNamespace(run=lambda *a, **k: ans, llm=None)
    monkeypatch.setattr("aurora.mdl_image.paint_many", lambda *a, **k: painted.append(1))
    with pytest.raises(ValueError, match="non pubbliche"):
        kno_story.make(pipe, cfg, "Un argomento", lambda *a: None, accept=lambda a: "fonti non pubbliche (Brevetto)")
    assert painted == []


def test_the_models_service_halves_its_batch_when_the_gpu_is_full(cfg):
    """C197: an out-of-memory batch is retried smaller instead of answering 500, and the batch size is restored. In a
    process of its own, as aurora-models is: torch never beside faiss (M145 — on a Mac two OpenMP runtimes in one
    process abort it, and the tests before this one loaded faiss)."""
    import subprocess
    import sys
    from pathlib import Path
    code = f"""
import sys
from pathlib import Path
sys.path.insert(0, "."); sys.path.insert(0, "script")
from aurora import sys_config
sys_config._cached = sys_config.load(Path({str(cfg.env_file)!r}), check_root=False)
import pytest, torch, svc_models as svc
svc.give_back = lambda: None
seen = []
class Model:
    batch = 8
    def encode(self, items):
        seen.append(self.batch)
        if self.batch > 2:
            raise torch.OutOfMemoryError("full")
        return len(items)
m = Model()
assert svc.shrinking(m, m.encode, ["a"] * 5) == 5
assert seen == [8, 4, 2] and m.batch == 8
m.encode = lambda items: (_ for _ in ()).throw(torch.OutOfMemoryError("always"))
with pytest.raises(torch.OutOfMemoryError):
    svc.shrinking(m, m.encode, ["a"])
assert m.batch == 8
print("ok")
"""
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True,
                       text=True, timeout=300)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stderr[-2000:]


def test_a_question_goes_before_the_rest_of_a_harvested_batch(cfg):
    """C219: on a CPU a harvested document held the models' only lock for minutes and the owner's question waited
    behind it; now the batch goes slice by slice and a waiting question takes the next turn."""
    import subprocess
    import sys
    from pathlib import Path
    code = f"""
import sys, threading, time
from pathlib import Path
sys.path.insert(0, "."); sys.path.insert(0, "script")
from aurora import sys_config
sys_config._cached = sys_config.load(Path({str(cfg.env_file)!r}), check_root=False)
import numpy as np, svc_models as svc
svc.QUIET_S = 0.3                                    # the documents' wait after a question, short here
order, first_slice = [], threading.Event()
class Model:
    batch = 8
    def encode(self, items):
        order.append(("docs" if items[0].startswith("d") else "question", len(items)))
        if items[0] == "d" and len(order) == 1:
            first_slice.set(); time.sleep(0.5)       # the question arrives while the first slice runs
        return np.zeros((len(items), 2))
m = Model()
docs = threading.Thread(target=lambda: order.append(("done", len(svc.shrinking(m, m.encode, ["d"] * 20, urgent=False)))))
docs.start(); first_slice.wait()
small = threading.Thread(target=lambda: svc.shrinking(m, m.encode, ["dm", "dm"], urgent=False))  # a memory to index
small.start(); time.sleep(0.1)
assert len(svc.shrinking(m, m.encode, ["q"])) == 1
docs.join(); small.join()
# the question first, then the small batch that came before the import's next slice, then the rest of the import
assert order == [("docs", 8), ("question", 1), ("docs", 2), ("docs", 8), ("docs", 4), ("done", 20)], order
print("ok")
"""
    r = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True,
                       text=True, timeout=300)
    assert r.returncode == 0 and r.stdout.strip().endswith("ok"), r.stderr[-2000:]


@pytest.fixture
def svc(cfg, monkeypatch):
    """svc_models imported against the tests' installation (it reads the settings at import: a clone has no .env)."""
    import importlib
    import sys
    from pathlib import Path
    from aurora import sys_config
    monkeypatch.setattr(sys_config, "_cached", cfg)
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "script"))
    sys.modules.pop("svc_models", None)
    yield importlib.import_module("svc_models")
    sys.modules.pop("svc_models", None)


def test_documents_wait_while_a_question_is_still_asking(svc):
    """C229: between two requests of the same question a document slice no longer takes the device."""
    import threading
    import time
    turns, quiet = svc.Turns(), svc.QUIET_S
    svc.QUIET_S = 0.5
    try:
        turns.take(True)
        turns.give()
        t0 = time.monotonic()
        took = []
        t = threading.Thread(target=lambda: (turns.take(False), took.append(time.monotonic() - t0), turns.give()))
        t.start()
        time.sleep(0.2)
        turns.take(True)                                   # the question's next request: straight in
        assert not took
        turns.give()
        t.join(5)
        assert took and took[0] >= 0.6                     # the documents waited the quiet after the last request
    finally:
        svc.QUIET_S = quiet


def test_on_a_cpu_the_documents_go_in_short_slices(svc):
    """C229: on a CPU a question waits one slice of CPU_SLICE passages, not the model's whole batch."""

    class Model:
        def __init__(self, device):
            self.batch, self.model = 8, type("M", (), {"device": device})()
    assert svc._slice(Model("cpu")) == svc.CPU_SLICE
    assert svc._slice(Model("cuda:0")) == 8


def test_the_animated_hello_and_goodbye_are_used_when_made(cfg):
    """Owner, 2026-10-11: «il ciao e il saluto fossero animati… fatte una volta»: script/story_intro_make.py makes
    them once; without them the still face, as before."""
    from aurora import kno_story as K
    assert K.opening(cfg, "intro") == K.FACE and K.opening(cfg, "outro") == K.FACE
    K.intro_dir(cfg).mkdir(parents=True, exist_ok=True)
    (K.intro_dir(cfg) / "intro.mp4").write_bytes(b"x")
    assert K.opening(cfg, "intro").name == "intro.mp4" and K.opening(cfg, "outro") == K.FACE


def test_a_reply_of_repeats_is_asked_again_naming_them():
    """C543: the model copied topics from the ALREADY MADE list; the same request gave the same reply."""
    asked = []

    def complete(system, user, *a, **k):
        asked.append(user)
        return SimpleNamespace(answer='["Cos\'è un buco nero?"]' if len(asked) == 1 else '["Come nasce una cometa?"]')
    llm = SimpleNamespace(complete=complete)
    assert kno_story_auto.topics(llm, "", ["Cos'è un buco nero?"]) == ["Come nasce una cometa?"]
    assert "ONLY REPEATED" in asked[1] and "Cos'è un buco nero?" in asked[1].split("ONLY REPEATED")[1]


def test_a_ready_video_says_what_happens_next(cfg):
    """C1000: «Video pronto» sent the owner to Approvals, where nothing waits until the publish routine runs."""
    pub = {"kind": "story", "action": "publish", "title": "Pubblica un video", "enabled": True,
           "schedule": {"every": "custom", "times": ["11:00", "17:00"]}}
    cfg.values["AURORA_SOCIAL_AUTONOMY"] = True
    text = kno_story_auto.after_make(cfg, [pub])
    assert "Niente da approvare ora" in text and "«Pubblica un video» (11:00, 17:00)" in text and "Social → Video" in text
    cfg.values["AURORA_SOCIAL_AUTONOMY"] = False
    assert "Approvazioni" in kno_story_auto.after_make(cfg, [pub])
    assert "pubblicalo tu" in kno_story_auto.after_make(cfg, [{**pub, "enabled": False}])


def test_the_ready_video_notification_opens_the_social_page(cfg):
    from aurora import sys_push
    assert sys_push.TEXTS["story.made"][:2] == ("routine", "social")
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "aurora" / "api" / "core_routine_job.py").read_text()
    assert 'event = "story.made"' in src and "kno_story_auto.after_make(" in src


def test_a_single_source_video_made_before_the_checks_waits_for_the_owner(cfg, monkeypatch):
    """C1001: a video already ready when the checks came (one paper behind it) is not published by herself."""
    monkeypatch.setattr(sys_approvals, "social_auto", lambda c, action: True)
    _story(cfg, "20261212-235357", "Come si formano i nodi luminosi?")
    script = cfg.path("AURORA_IMAGE_DIR") / "stories" / "20261212-235357" / "script.json"
    script.write_text(json.dumps({"topic": "Come si formano i nodi luminosi?", "answer": "La premessa è errata: no.",
                                  "scenes": [{"say": "x", "source": [1, 2], "badge": "theorem"}],
                                  "sources": [{"n": 1, "title": "One paper", "source": "legacy:arxiv_One_paper_txt_done"},
                                              {"n": 2, "title": "One paper", "source": "legacy:arxiv_One_paper_txt_done"}]}))
    host = Host()
    out = kno_story_auto.publish(cfg, host, lambda *a: None)
    assert host.calls == [] and "fonti da controllare" in out and "1 independent work" in out
    assert sys_approvals.Approvals(cfg).list("pending")[0]["title"] == "facebook.publish_video"
