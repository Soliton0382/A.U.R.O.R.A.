# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Aurora's narrated videos (owner, 2026-10-06: "her voice off-screen, pictures made with art chained in a video, she is
seen little"; the budget: zero). Everything runs on this machine:
 1 the answer    the pipeline answers the topic from the vault (verified, with its sources), not remembered
 2 the scenes    the model turns the answer into 5-7 scenes: what Aurora says (only the answer's facts) and a picture
                 prompt (an illustration: no text, no real people)
 3 the check     every sentence said is checked against the answer; the ones it does not support are cut
 4 the pictures  SDXL-Lightning, portrait, all in one GPU swap (mdl_image.paint_many)
 5 the voice     Piper (mdl_tts), one clip per scene
 6 the montage   ffmpeg: a slow zoom on each picture for its words, Aurora's face to open and close, subtitles, the
                 visible label and the AI metadata (EU AI Act art. 50); under the voice, low, an instrumental Aurora made
                 herself with her music model, chosen by the topic's mood (script/story_music_make.py, credited);
                 N184 step 2 (AURORA_STORY_ANIMATE): each scene animated from what its source states, else her
                 picture with a Ken Burns move (kno_story_anim), its badge on screen, an end card with the references;
                 step 3 (AURORA_STORY_3D): the same validated plan rendered as a 3D scene by Blender (kno_story_3d),
                 the flat drawing when Blender is off, missing or fails (the reason in script.json, «no_3d»);
                 step 3b («sleep»): the admin's videos, Aurora asleep to render them on a GPU and woken after, always (kno_story_sleep; «sleep_3d» in script.json)
The video and its post (the sources and the disclosure) are kept in the user's pictures folder, stories/. Publishing
stays the owner's (kno_social).
"""
from __future__ import annotations

import io
import json
import random
import re
import subprocess
import time
import wave
from pathlib import Path

from . import kno_story_anim, kno_story_lesson, kno_story_sleep, sys_config, sys_disclosure, sys_log
from .sys_lang import say as _t   # each sentence in the reader's language (C526)

FACE = Path(__file__).resolve().parents[1] / "webui" / "assets" / "aurora_face.png"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
W, H, FPS = 1080, 1920, 30
PAINT_SIZE = "768x1344"                       # SDXL's portrait size, scaled to the video
OPEN = "Ciao, sono Aurora."
CLOSE = "Le fonti sono nella descrizione. Alla prossima!"

SYS_SCENES = ("You turn the ANSWER below into the script of a short vertical video (60-90 seconds) narrated by Aurora, "
              "an AI scientist, in Italian. Write 5 to 7 scenes as a JSON list: [{\"say\": \"...\", \"image\": \"...\"}]. "
              "say: what Aurora says in that scene, 1 to 3 short spoken sentences in Italian, only facts stated in the "
              "ANSWER (no number, name or claim that is not in it), no citation marks like [1]; the first scene opens "
              "with a question or a surprising fact from the answer, the last one closes the idea. image: an English "
              "prompt for an artistic illustration of that scene: a concrete visual subject, a style (for example "
              "cinematic digital painting, soft volumetric light), vertical composition; no text, no letters, no "
              "logos, no real people. Output only the JSON.")
MUSIC_VOLUME = 0.13                           # under the voice: heard, never covering a word
CATALOG = Path(__file__).resolve().parents[1] / "config" / "story_music.json"   # the moods
OWN_CREDIT = "brano strumentale generato da Aurora (modello musicale ACE-Step 1.5)"
SYS_MOOD = ("Choose the background music's mood for a short video on the TOPIC below. Moods: {moods}. Reply with one "
            "word: the mood.")
SYS_CHECK = ("For each numbered SENTENCE, decide whether the ANSWER states it (the same fact in other words is fine). "
             "Reply with the numbers of the sentences the ANSWER does NOT support, comma separated, or NONE.")


def _json_list(text: str) -> list:
    a, b = text.find("["), text.rfind("]")
    try:
        return json.loads(text[a:b + 1]) if a >= 0 and b > a else []
    except ValueError:
        return []


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def scenes(llm, answer: str, sources: list[dict] | None = None) -> list[dict]:
    """The scenes the model writes, cleaned: {"say", "image"} with both present. `sources` (enriched): what each one
    is (journal, preprint…) goes after the answer, for the badges and the «uno studio sostiene» (C1001)."""
    block = kno_story_lesson.sources_block(sources or [])
    raw = _json_list(llm.complete(kno_story_lesson.plan_prompt(f"{SYS_SCENES}\n{kno_story_anim.HINT}"),
                                  f"ANSWER:\n{answer[:6000]}"
                                  + (f"\n\n{block[:1500]}" if block else ""), 1800).answer)
    out = []
    for s in raw:
        if isinstance(s, dict) and str(s.get("say", "")).strip() and str(s.get("image", "")).strip():
            say = re.sub(r"\s*\[\d+(?:[,\s]*\d+)*\]", "", str(s["say"])).strip()
            out.append({"say": say, "image": str(s["image"]).strip(), **kno_story_lesson.fields(s, str(s["say"])),
                        **({"anim": s["anim"]} if isinstance(s.get("anim"), dict) else {})})   # N184: checked later
    return out[:7]


def check(llm, answer: str, items: list[dict]) -> tuple[list[dict], list[str]]:
    """Cut every sentence the answer does not support; a scene left with nothing to say goes. (scenes, cut)."""
    flat = [(i, s) for i, it in enumerate(items) for s in _sentences(it["say"])]
    if not flat:
        return [], []
    listing = "\n".join(f"{n}. {s}" for n, (_, s) in enumerate(flat, 1))
    out = llm.complete(SYS_CHECK, f"ANSWER:\n{answer[:6000]}\n\nSENTENCES:\n{listing}", 60).answer
    bad = set() if "NONE" in out.upper() else {int(x) for x in re.findall(r"\d+", out)}
    keep: dict[int, list[str]] = {}
    cut = []
    for n, (i, s) in enumerate(flat, 1):
        (cut.append(s) if n in bad else keep.setdefault(i, []).append(s))
    return [{**it, "say": " ".join(keep[i])} for i, it in enumerate(items) if i in keep], cut


def catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def intro_dir(cfg: sys_config.Config) -> Path:
    """Aurora's animated hello and goodbye (script/story_intro_make.py, made once): intro.mp4, outro.mp4."""
    return (cfg.base or cfg).path("AURORA_STATUS_DIR") / "story"


def opening(cfg: sys_config.Config, kind: str) -> Path:
    """The animated clip when it was made, else the still face (owner, 2026-10-11: «il ciao e il saluto animati»)."""
    clip = intro_dir(cfg) / f"{kind}.mp4"
    return clip if clip.is_file() else FACE


def music_dir(cfg: sys_config.Config) -> Path:
    from . import sys_users_layout
    return sys_users_layout.place(cfg, "music", None) / "story"         # the admin's: one set for every user


def track_mood(p: Path) -> str:
    """The mood an own track was made for: its name begins with it (<mood>-<n>.mp3)."""
    return p.name.split("-", 1)[0]


def mood(llm, topic: str, answer: str) -> str:
    moods = catalog()["moods"]
    out = llm.complete(SYS_MOOD.format(moods="; ".join(f"{k} ({v})" for k, v in moods.items())),
                       f"TOPIC: {topic}\n\n{answer[:1500]}", 5).answer.strip().lower()
    return next((m for m in moods if m in out), "calm")


def pick_music(cfg: sys_config.Config, wanted: str) -> tuple[Path, dict] | None:
    """One of Aurora's own instrumentals of that mood (any other mood when none), or None: the video goes without music.

    Her own only (owner, 24 Dec: «usiamo musica generata da lei così evitiamo rogne»): a public-domain recording of a
    much-recorded classic was muted in 227 regions by the labels' claims on their own recordings of the same piece. Own =
    an MP3 named <mood>-… with the music model's <name>.song.json beside it (script/story_music_make.py)."""
    moods = catalog()["moods"]
    have = [p for p in sorted(music_dir(cfg).glob("*.mp3"))
            if p.with_suffix(".song.json").is_file() and track_mood(p) in moods]
    if not have:
        return None
    p = random.choice([x for x in have if track_mood(x) == wanted] or have)
    return p, {"mood": track_mood(p), "file": p.name, "credit": OWN_CREDIT, "license": "Aurora"}


def _seconds(wav: bytes) -> float:
    with wave.open(io.BytesIO(wav)) as w:
        return w.getnframes() / float(w.getframerate())


def _ff(args: list[str], timeout: int = 600) -> None:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True,
                       timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg: {r.stderr.strip()[-500:]}")


def _clip(picture: Path, wav: Path, seconds: float, out: Path) -> None:
    """One scene: the picture with a slow zoom for as long as its words, fading in and out."""
    frames = int(seconds * FPS)
    v = (f"[0:v]scale={W * 3 // 2}:{H * 3 // 2}:force_original_aspect_ratio=increase,crop={W * 3 // 2}:{H * 3 // 2},"
         f"zoompan=z='min(zoom+0.0006,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={FPS},"
         f"fade=t=in:st=0:d=0.4,fade=t=out:st={seconds - 0.4:.2f}:d=0.4,format=yuv420p[v];[1:a]apad[a]")
    _ff(["-loop", "1", "-t", f"{seconds:.2f}", "-i", str(picture), "-i", str(wav), "-filter_complex", v,
         "-map", "[v]", "-map", "[a]", "-t", f"{seconds:.2f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-c:a", "aac", "-ar", "44100", "-ac", "1", str(out)])


def _length(video: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


END_CARD_S = 5.0                              # the references on screen, after the goodbye


def _animate(cfg) -> bool:
    """N184 step 2: animated scenes, the badge on screen and the end card (AURORA_STORY_ANIMATE; on when undeclared)."""
    try:
        return bool(cfg["AURORA_STORY_ANIMATE"])
    except (KeyError, TypeError):
        return True


def _silence(seconds: float, rate: int = 22050) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\0\0" * int(seconds * rate))
    return buf.getvalue()


def _clip_video(video: Path, wav: Path, seconds: float, out: Path) -> None:
    """One scene from a clip: brought to the montage's size and frame rate, held on its last frame if the words are
    longer, fading in and out, the voice over it."""
    v = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS},"
         f"tpad=stop_mode=clone:stop_duration={max(0.0, seconds):.2f},"
         f"fade=t=in:st=0:d=0.4,fade=t=out:st={seconds - 0.4:.2f}:d=0.4,format=yuv420p[v];[1:a]apad[a]")
    _ff(["-i", str(video), "-i", str(wav), "-filter_complex", v, "-map", "[v]", "-map", "[a]", "-t", f"{seconds:.2f}",
         "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "aac", "-ar", "44100", "-ac", "1",
         str(out)])


def _ts(t: float) -> str:
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def subtitles(parts: list[tuple[str, float]]) -> str:
    """SRT: each scene's sentences shown in turn, their time shared by length."""
    out, t, n = [], 0.0, 1
    for say, seconds in parts:
        if not say.strip():                           # a scene without words (the end card): its time passes
            t += seconds
            continue
        lines = _sentences(say) or [say]
        total = sum(len(s) for s in lines) or 1
        for s in lines:
            d = seconds * len(s) / total
            out.append(f"{n}\n{_ts(t)} --> {_ts(t + d)}\n{s}\n")
            t, n = t + d, n + 1
    return "\n".join(out)


def _post(topic: str, items: list[dict], sources: list[dict], cfg: sys_config.Config, music: dict | None = None) -> str:
    names = list(dict.fromkeys((s.get("title") or s.get("source") or "").strip() for s in sources))
    body = f"{topic}\n\n{items[0]['say']}" + ("\n\nFonti:\n" + "\n".join(f"• {n}" for n in names if n) if names else "")
    if music:
        body += f"\n\nMusica: {music['credit']}"
    return sys_disclosure.mark_text(body, "it", cfg)


def stories(cfg: sys_config.Config, n: int = 12) -> list[dict]:
    """The latest videos made, newest first: {"stamp", "video", "topic", "post", "length_s", "music"}."""
    root = cfg.path("AURORA_IMAGE_DIR") / "stories"
    out = []
    for d in sorted((p for p in root.iterdir() if p.is_dir()), reverse=True) if root.is_dir() else []:
        video = next(iter(sorted(d.glob("aurora*.mp4"))), None)
        if not video:
            continue
        try:
            meta = json.loads((d / "script.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        post = (d / "post.txt").read_text(encoding="utf-8") if (d / "post.txt").is_file() else ""
        out.append({"stamp": d.name, "video": video.name, "topic": meta.get("topic", ""), "post": post,
                    "length_s": meta.get("length_s"), "music": meta.get("music")})
        if len(out) >= n:
            break
    return out


def make(pipeline, cfg: sys_config.Config, topic: str, emit, out_root: Path | None = None, accept=None,
         may_sleep: bool = False) -> dict:
    """The whole video for `topic`. Raises ValueError when the vault does not answer it (no video without sources),
    or when `accept(answer)` says why not (the scheduled videos: public sources only) — before any picture is made.
    `may_sleep`: the admin's work (the routine, the admin's own request): with AURORA_STORY_3D «sleep» she may go to
    sleep to render the 3D scenes on a GPU (kno_story_sleep), after every voice and the music's mood are ready."""
    from . import mdl_image, mdl_tts
    log = sys_log.get_logger("image")
    t0, took = time.time(), {}
    ans = pipeline.run(topic, emit, None, remember=False)
    if ans.abstained or ans.mode != "knowledge" or not ans.sources:
        raise ValueError(_t("il vault non risponde a questo argomento: nessun video senza fonti", "the vault has no answer on this topic: no video without sources"))
    if accept and (why := accept(ans)):
        raise ValueError(why)
    took["answer"] = round(time.time() - t0, 1)
    t = time.time()
    sources = kno_story_lesson.enrich(getattr(pipeline, "reader", None), ans.sources)   # C1001: what each source is
    items = scenes(pipeline.llm, ans.text, sources)
    items, cut = check(pipeline.llm, ans.text, items)
    items, flags, unsourced = kno_story_lesson.review(items, sources)       # N184: the lesson's checklist
    cut += unsourced
    if len(items) < 3:
        raise ValueError(f"copione troppo corto dopo il controllo ({len(items)} scene, {len(cut)} frasi tolte)")
    if why := kno_story_lesson.stop_reason(flags):     # C1001: one study is not a video («fonti» in the routine's text)
        works = next((f.get("works", 0) for f in flags if f.get("stop")), 0)
        raise ValueError(_t(f"fonti insufficienti: {works} opera indipendente dietro il video (ne servono almeno "
                            f"{kno_story_lesson.MIN_WORKS}, o una voce di enciclopedia)", f"not enough sources: {why}"))
    title, retitled = kno_story_lesson.title_for(topic, ans.text, items)
    if retitled:
        flags.append(retitled)
    took["script"] = round(time.time() - t, 1)
    emit("story.script", {"scenes": len(items), "cut": cut, "lesson": flags})
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = (out_root or cfg.path("AURORA_IMAGE_DIR") / "stories") / stamp
    folder.mkdir(parents=True, exist_ok=True)
    t = time.time()
    painted = mdl_image.paint_many([it["image"] for it in items], folder, cfg, emit, size=PAINT_SIZE, title=title[:80])
    took["pictures"] = round(time.time() - t, 1)
    t = time.time()
    shots = ([(opening(cfg, "intro"), OPEN, None)] + [(f, it["say"], it) for f, it in zip(painted["files"], items)]
             + [(opening(cfg, "outro"), CLOSE, None)])
    animate, anim_s = _animate(cfg), 0.0
    feel = mood(pipeline.llm, topic, ans.text)        # before the scenes: with «sleep» the reasoner is off meanwhile
    clips, parts, scenes3d = [], [], []
    for n, (picture, say, it) in enumerate(shots, 1):
        wav = mdl_tts.speak(cfg, say, "it", use="video")      # on the CPU: the GPU stays the answers' (C173)
        (folder / f"voice-{n}.wav").write_bytes(wav)
        seconds = _seconds(wav) + 0.6
        clip = folder / f"clip-{n}.mp4"
        if picture.suffix == ".mp4":                      # the animated hello or goodbye: the wave seen to its end
            seconds = max(seconds, min(_length(picture), 6.0))
            _clip_video(picture, folder / f"voice-{n}.wav", seconds, clip)
        elif animate and it is not None:                  # N184: a scene computed from its source, or Ken Burns
            plan = kno_story_anim.choose(it, ans.text, sources)
            scenes3d.append((n, it, clip, {"plan": plan, "picture": picture, "seconds": seconds,
                                           "out": folder / f"anim-{n}.mp4", "badge": it.get("badge", ""),
                                           "line": kno_story_anim.source_line(it, sources), "say": it["say"], "seed": n}))
        else:
            _clip(picture, folder / f"voice-{n}.wav", seconds, clip)
        clips.append(clip)
        parts.append((say, seconds))
    # step 3: the scenes in 3D, all together (step 3b: with «sleep», Aurora asleep meanwhile to free a GPU)
    rendered, night = kno_story_sleep.render_all([j for *_, j in scenes3d], cfg, cfg.root, may_sleep, emit)
    for (n, it, clip, j), (done, why3d) in zip(scenes3d, rendered):
        if done is None:                                  # off, no Blender, or it failed: step 2 draws the scene
            done = kno_story_anim.render(j["plan"], j["picture"], j["seconds"], j["out"], j["badge"], j["line"], seed=n)
        it["anim"] = {**j["plan"], "shown": done["kind"], "render_s": done["render_s"], "engine": f"blender-{done['device'].lower()}"
                      if "device" in done else "pillow", **({"no_3d": why3d} if why3d else {})}
        _clip_video(j["out"], folder / f"voice-{n}.wav", j["seconds"], clip)
        anim_s += done["render_s"]
    if animate and (refs := kno_story_anim.references(sources)):   # the end card: every work behind the video
        n = len(shots) + 1
        (folder / f"voice-{n}.wav").write_bytes(_silence(END_CARD_S))
        done = kno_story_anim.end_card(refs, END_CARD_S, folder / f"anim-{n}.mp4")
        _clip_video(folder / f"anim-{n}.mp4", folder / f"voice-{n}.wav", END_CARD_S, folder / f"clip-{n}.mp4")
        clips.append(folder / f"clip-{n}.mp4")
        parts.append(("", END_CARD_S))
        anim_s += done["render_s"]
    if animate:
        took["animation"] = round(anim_s, 1)
    took["voice_and_clips"] = round(time.time() - t, 1)
    t = time.time()
    (folder / "clips.txt").write_text("".join(f"file '{c.name}'\n" for c in clips), encoding="utf-8")
    _ff(["-f", "concat", "-safe", "0", "-i", str(folder / "clips.txt"), "-c", "copy", str(folder / "joined.mp4")])
    (folder / "subs.srt").write_text(subtitles(parts), encoding="utf-8")
    on = sys_disclosure._on(cfg)
    vf = (f"subtitles={folder / 'subs.srt'}:force_style='FontName=DejaVu Sans,FontSize=12,Bold=1,Outline=2,"
          "Alignment=2,MarginV=70'")
    if on and cfg["AURORA_AI_IMAGE_LABEL"]:
        vf += (f",drawtext=fontfile={FONT}:text='Generato con IA · Aurora':x=w-tw-30:y=40:fontsize=30:"
               "fontcolor=white@0.85:box=1:boxcolor=black@0.35:boxborderw=10")
    meta = ["-metadata", f"title={title[:120]}", "-metadata", "encoder_tool=Aurora"]
    if on:
        meta += ["-metadata", f"comment={sys_disclosure._line(cfg, 'it')}", "-metadata", f"description={sys_disclosure.IPTC_AI}"]
    video = folder / f"aurora-{stamp}.mp4"            # a name of its own: the social plugins find a video by its name
    music = pick_music(cfg, feel)
    length = sum(s for _, s in parts)
    if music:                                         # low under the voice, fading in and out; looped if short
        audio = ["-stream_loop", "-1", "-i", str(music[0]), "-filter_complex",
                 f"[0:v]{vf}[v];[1:a]volume={MUSIC_VOLUME},afade=t=in:st=0:d=1.5,afade=t=out:st={max(0.0, length - 3):.2f}:d=3[m];"
                 "[0:a][m]amix=inputs=2:duration=first:normalize=0[a]", "-map", "[v]", "-map", "[a]", "-c:a", "aac", "-b:a", "160k"]
    else:
        audio = ["-vf", vf, "-c:a", "copy"]
    _ff(["-i", str(folder / "joined.mp4"), *audio, *meta, "-c:v", "libx264", "-preset", "medium", "-crf", "21",
         "-movflags", "+faststart", str(video)])
    took["montage"] = round(time.time() - t, 1)
    post = _post(title, items, sources, cfg, music[1] if music else None)
    (folder / "post.txt").write_text(post, encoding="utf-8")
    (folder / "script.json").write_text(json.dumps({"topic": topic, "title": title, "scenes": items, "cut": cut,
                                                    "answer": ans.text, "sources": sources, "lesson": flags, "seconds": took,
                                                    **({"sleep_3d": night} if night else {}),
                                                    "length_s": round(length, 1),
                                                    "music": music[1]["credit"] if music else None},
                                                   ensure_ascii=False, indent=1),
                                        encoding="utf-8")
    for f in [*clips, folder / "joined.mp4", folder / "clips.txt", *folder.glob("voice-*.wav"), *folder.glob("anim-*.mp4")]:
        f.unlink(missing_ok=True)                     # the parts: the video, its pictures, script and post stay
    out = {"video": str(video), "folder": str(folder), "post": post, "scenes": len(items), "cut": len(cut),
           "mood": feel, "music": music[1]["credit"] if music else None,
           "length_s": round(sum(s for _, s in parts), 1), "seconds": {**took, "total": round(time.time() - t0, 1)},
           "pictures": {k: painted.get(k) for k in ("load_s", "paint_s", "swap")}, **({"sleep_3d": night} if night else {})}
    log.info("story %s: %s", stamp, {k: v for k, v in out.items() if k != "post"})
    emit("story.done", {k: v for k, v in out.items() if k != "post"})
    return out
