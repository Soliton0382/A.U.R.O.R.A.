# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Animated scenes for Aurora's science videos (N184, step 2; owner, 12 Dec: «video animati, non collage»).

A scene becomes a short silent clip, drawn frame by frame on the CPU (Pillow + numpy, piped to ffmpeg), as long as
its voice. The kind comes from a small fixed set, and nothing on screen is invented (the lesson's «no fiction»):
 figures   the numbers its source states, as written there (rising into place, never a counter through values the
           source does not write), each with its unit and the source's own words around it
 equation  a relation written in its source (revealed left to right)
 terms     up to four key terms the planner names, each found in the scene's words or its source
 steps     two to five stages of a procedure the planner names, in order, EVERY one found in the scene's words or its
           source (one missing and the proposal falls whole), drawn as a chain lighting up in turn (step 3)
 kenburns  her own painting with a slow pan or zoom: the default when nothing can be computed truthfully
The source of a scene = the ANSWER's sentences that cite the scene's sources ([n]; the answer is already verified
against the vault's chunks) plus any chunk text the sources carry. The planner may propose a kind («anim»): choose()
validates it deterministically and downgrades it (figures/equation/terms → kenburns) when its content is not in the
source. No cartesian plots, no axes (the lesson: physical scenes, never academic plots). Every clip carries the
scene's honesty badge (🟢 theorem, 🔵 literature, 🟡 illustration, drawn as a coloured dot and its word) and a short
source line; end_card() lists the references (title, DOI when the vault keeps one, what kind of work it is).
"""
from __future__ import annotations

import hashlib
import re
import subprocess
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import kno_story_lesson

W, H, FPS = 1080, 1920, 30                     # kno_story's montage size
KINDS = ("figures", "equation", "terms", "steps", "kenburns")
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
BADGE = {"theorem": ("teorema", (46, 170, 80)), "literature": ("letteratura", (60, 130, 230)),
         "illustration": ("illustrazione", (235, 190, 40))}
KIND_IT = {"journal": "rivista", "preprint": "preprint, non revisionato", "encyclopedia": "enciclopedia"}
MATCH = 0.35                                   # a source sentence states the scene when it shares this share of words
MAX_FIGURES, MAX_TERMS, MAX_STEPS = 3, 4, 5
TOP = 0.20                                     # overlays start here: under the badge and the source line
COUNT_S = 0.9                                  # a number fades and rises into place for this long
DIM = 0.42                                     # the painting behind figures, equations and terms: darkened
# what the planner may add to a scene (kno_story.SYS_SCENES); one line, the local model's room is small
HINT = ('Optional "anim": what the scene shows animated, only from the ANSWER: {"kind": "figures", "values": [numbers '
        'written in the ANSWER]} or {"kind": "equation", "equation": "a relation written in the ANSWER"} or {"kind": '
        '"terms", "terms": [up to 4 key words]} or {"kind": "steps", "steps": [2-5 stages the ANSWER names, in order]} '
        'or {"kind": "kenburns"} (the painting, slowly moving).')
CITE = re.compile(r"\[([\d,\s]+)\]")
NUM = re.compile(r"(?<![\w.,^])(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)(?:\^[-−]?\d+|[⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+)?(?![\w^])")
MATHY = re.compile(r"[\d^_+\-−*/·()²³⁰-⁹A-ZΑ-Ωα-ω√∫∑]")
SMALL = set("e a o i il la lo le gli di da in un una uno è per con come che chi del della dei delle degli nel nella "
            "nei al alla ai sul sulla tra fra fino circa più meno sono era erano ha hanno ma se non anche già "
            "and or of is to the an at on as by than with from was were are".split())
UNIT = re.compile(r"\s?(%|°[CK]?|[^\W\d_]{1,14}[☉⊕]?)")


# ---- what the source says ----------------------------------------------------------------------------------------

def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]


def cited(answer: str, nums: list[int], sources: list[dict] | None = None) -> list[str]:
    """The source sentences of a scene: the ANSWER's sentences citing any of `nums`, markers removed, plus the text
    a source carries («text»/«chunk», when the caller has it)."""
    want, out = set(nums or []), []
    for s in _sentences(re.sub(r"\*+", "", answer or "")):
        marks = {int(x) for m in CITE.findall(s) for x in re.findall(r"\d+", m)}
        if marks & want:
            out.append(re.sub(r"\s+(?=[.,;:])", "", CITE.sub("", s)).strip())
    for src in sources or []:
        if src.get("n") in want:
            for key in ("text", "chunk"):
                out += _sentences(str(src.get(key) or ""))
    return out


def _values(tok: str) -> set[float]:
    """The values a number written in a source can mean (Italian 1.000,5 or 1,5; English 1.5)."""
    out = set()
    sup = str.maketrans("⁻⁰¹²³⁴⁵⁶⁷⁸⁹", "-0123456789")
    if m := re.fullmatch(r"(.+?)(?:\^([-−]?\d+)|([⁻⁰¹²³⁴⁵⁶⁷⁸⁹]+))", tok):      # 10^6, 10⁶: a power
        exp = int((m.group(2) or m.group(3).translate(sup)).replace("−", "-"))
        return {b ** exp for b in _values(m.group(1)) if abs(exp) < 300}
    for cand in (tok.replace(".", "").replace(",", "."), tok.replace(",", "."), tok.replace(",", "")):
        try:
            out.add(float(cand))
        except ValueError:
            pass
    return out


def numbers(sentence: str) -> list[dict]:
    """The numbers a sentence writes: {"token", "unit", "context"} (the source's own words around it)."""
    out = []
    for m in NUM.finditer(sentence):
        unit = UNIT.match(sentence, m.end())
        u = unit.group(1) if unit else ""
        if re.fullmatch(r"\d", m.group(0)) and not (u == "%" or u.startswith("°") or (u.isalpha() and u.lower() not in SMALL)):
            continue                             # a bare digit (a count, an item number) says nothing on its own
        before = sentence[:m.start()].split()[-4:]
        after = sentence[m.end():].split()[:3]
        unit_ok = u == "%" or u.startswith("°") or (u.rstrip("☉⊕").isalpha() and u.lower() not in SMALL and len(u) <= 12)
        out.append({"token": m.group(0), "unit": u if unit_ok else "",
                    "context": re.sub(r"\s+([,;:.])", r"\1", re.sub(r"[()\[\]]", "", " ".join(before + [m.group(0)] + after))).strip(" ,;:")})
    return out


def equations(sentence: str) -> list[str]:
    """Relations written in a sentence: a short left side, «=» (≈ ∝ ≤ ≥), then the right side's math tokens (each
    with a digit, a symbol, a capital or a Greek letter, or one or two letters that are not a word)."""
    out = []
    for m in re.finditer(r"\s*(=|≈|∝|≤|≥)\s*", sentence):
        left = re.search(r"([^\s,;:(]{1,20})$", sentence[:m.start()])
        right = []
        for tok in sentence[m.end():].split():
            core = tok.rstrip(".,;:")
            if not core or not (MATHY.search(core) or (len(core) <= 2 and core.isalpha() and core.lower() not in SMALL)):
                break
            right.append(core)
            if core != tok:
                break
        if left and right and re.search(r"[A-Za-zΑ-ω]", left.group(1)):
            eq = f"{left.group(1)} {m.group(1)} {' '.join(right)}"
            if len(eq) <= 48 and eq not in out:
                out.append(eq)
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s).lower()


def choose(scene: dict, answer: str, sources: list[dict] | None = None) -> dict:
    """The scene's animation, validated: {"kind", payload, "why"}. The planner's «anim» stands only when its content
    is in the source; else what the source itself offers (an equation, then numbers, in sentences that state the
    scene), else Ken Burns."""
    src = cited(answer, scene.get("source", []), sources)
    score = {s: kno_story_lesson.overlap(s, scene.get("say", "")) for s in src}
    near = sorted((s for s in src if score[s] >= MATCH), key=lambda s: -score[s])      # the closest statement first
    spec = scene.get("anim") if isinstance(scene.get("anim"), dict) else {}
    want, why = str(spec.get("kind", "")).lower(), ""
    if want == "figures":
        found = _figures(src, spec.get("values"))
        if found:
            return {"kind": "figures", "figures": found, "why": "planner's numbers, all in the source"}
        why = "planner's numbers not in the source"
    elif want == "equation":
        eq = str(spec.get("equation") or "").strip()
        if eq and len(eq) <= 60 and any(_norm(eq) in _norm(s) for s in src):
            return {"kind": "equation", "equation": eq, "why": "planner's equation, written in the source"}
        why = "planner's equation not in the source"
    elif want == "terms":
        text = (scene.get("say", "") + " " + " ".join(src)).lower()
        terms = [str(t).strip() for t in (spec.get("terms") or []) if isinstance(t, (str, int, float))]
        terms = [t for t in terms if 0 < len(t) <= 32 and len(t.split()) <= 4 and t.lower() in text][:MAX_TERMS]
        if terms:
            return {"kind": "terms", "terms": terms, "why": "planner's terms, in the scene or its source"}
        why = "planner's terms not in the scene or its source"
    elif want == "steps":
        if found := _steps(scene.get("say", "") + " " + " ".join(src), spec.get("steps")):
            return {"kind": "steps", "steps": found, "why": "planner's steps, all in the scene or its source"}
        why = "planner's steps not all in the scene or its source"
    elif want == "kenburns":
        return {"kind": "kenburns", "why": "planner's choice"}
    elif want:
        why = f"unknown kind «{want[:20]}»"
    for s in near:
        if eqs := equations(s):
            return {"kind": "equation", "equation": eqs[0], "why": (why + "; " if why else "") + "an equation in the source"}
        if found := _figures([s], None):
            return {"kind": "figures", "figures": found, "why": (why + "; " if why else "") + "numbers in the source"}
    return {"kind": "kenburns", "why": why or "nothing computable in the source"}


def _steps(text: str, wanted) -> list[str]:
    """The planner's stages, in its order: 2..MAX_STEPS short ones, each written in `text`; else [] (all or none)."""
    if not isinstance(wanted, list) or not 2 <= len(wanted) <= MAX_STEPS:
        return []
    low = re.sub(r"\s+", " ", text.lower())
    out = []
    for w in wanted:
        st = re.sub(r"\s+", " ", str(w).strip()) if isinstance(w, (str, int, float)) else ""
        if not (0 < len(st) <= 40 and len(st.split()) <= 5 and st.lower() in low) or st in out:
            return []
        out.append(st)
    return out


def _figures(sentences: list[str], wanted) -> list[dict]:
    """Numbers from the source sentences: those the planner named (each must be there, or none counts), or all."""
    found = [n for s in sentences for n in numbers(s)]
    if wanted is None:
        out = found
    else:
        want = [w for w in (wanted if isinstance(wanted, list) else [wanted]) if isinstance(w, (int, float, str))]
        out = []
        for w in want:
            vals = _values(str(w).strip()) if isinstance(w, str) else {float(w)}
            hit = next((n for n in found if vals & _values(n["token"])), None)
            if not hit:
                return []                        # one number not in the source: the planner's spec falls whole
            out.append(hit)
    seen, uniq = set(), []
    for n in out:
        if n["token"] not in seen:
            seen.add(n["token"])
            uniq.append(n)
    return uniq[:MAX_FIGURES]


# ---- drawing -----------------------------------------------------------------------------------------------------

def _font(size: int, bold: bool = True):
    try:
        return ImageFont.truetype(FONT_BOLD if bold else FONT, size)
    except OSError:                              # another system (Mac, Windows): Pillow's own font
        return ImageFont.load_default(size)


def _wrap(text: str, font, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        nxt = f"{cur} {w}".strip()
        if font.getlength(nxt) <= width or not cur:
            cur = nxt
        else:
            lines.append(cur)
            cur = w
    return lines + ([cur] if cur else [])


def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def _background(picture: Path | None, size: tuple[int, int], dim: float) -> Image.Image:
    """The painting, scaled once to 125 % of the frame (room for the pan), or a dark field without one."""
    w, h = size
    big = (w * 5 // 4, h * 5 // 4)
    if picture and Path(picture).is_file():
        img = Image.open(picture).convert("RGB")
        r = max(big[0] / img.width, big[1] / img.height)
        img = img.resize((max(big[0], round(img.width * r)), max(big[1], round(img.height * r))), Image.LANCZOS)
        img = img.crop(((img.width - big[0]) // 2, (img.height - big[1]) // 2,
                        (img.width - big[0]) // 2 + big[0], (img.height - big[1]) // 2 + big[1]))
    else:
        y = np.linspace(0, 1, big[1])[:, None, None]
        img = Image.fromarray((np.array([12, 18, 36]) * (1 - y) + np.array([30, 24, 60]) * y)
                              .repeat(big[0], axis=1).astype(np.uint8))
    if dim < 1:
        img = Image.fromarray((np.asarray(img, dtype=np.float32) * dim).astype(np.uint8))
    return img


def _camera(seed: int, t: float, big: tuple[int, int], size: tuple[int, int]) -> tuple[float, float, float, float]:
    """The Ken Burns box at time t (0..1): one of four moves, chosen by the scene."""
    bw, bh = big
    w, h = size
    e = _ease(t)
    move = seed % 4
    if move == 0:                                # slow zoom in, centre
        z = 1.0 + 0.2 * e
    elif move == 1:                              # slow zoom out
        z = 1.2 - 0.2 * e
    else:
        z = 1.08
    cw, ch = bw / z, bh / z
    cx, cy = bw / 2, bh / 2
    if move == 2:                                # pan left to right
        cx = cw / 2 + (bw - cw) * e
    elif move == 3:                              # pan bottom to top
        cy = bh - ch / 2 - (bh - ch) * e
    return (cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2)


def _badge(d: ImageDraw.ImageDraw, badge: str, line: str, w: int) -> None:
    word, colour = BADGE.get(badge, BADGE["literature"])
    f, fs = _font(34), _font(26, bold=False)
    tw = f.getlength(word)
    d.rounded_rectangle((30, 34, 30 + 74 + tw, 94), radius=30, fill=(0, 0, 0, 150))
    d.ellipse((46, 48, 78, 80), fill=colour)
    d.text((90, 64), word, font=f, fill=(255, 255, 255), anchor="lm")
    if line:
        for i, ln in enumerate(_wrap(line, fs, w - 80)[:2]):
            d.text((34, 112 + 34 * i), ln, font=fs, fill=(225, 225, 225), stroke_width=2, stroke_fill=(0, 0, 0))


def _pretty(token: str) -> str:
    """10^6 as 10⁶ on screen: the same number, the way it is printed."""
    return re.sub(r"\^([-−]?\d+)", lambda m: m.group(1).translate(str.maketrans("-−0123456789", "⁻⁻⁰¹²³⁴⁵⁶⁷⁸⁹")), token)


def _overlay(d: ImageDraw.ImageDraw, plan: dict, t: float, seconds: float, size: tuple[int, int]) -> None:
    """Everything drawn stays between the badge (top ~10 %) and the middle of the frame: the captions of a long
    sentence take the lower half (M464 frames)."""
    w, h = size
    kind = plan["kind"]
    top = int(h * TOP)
    if kind == "figures":
        figs = plan["figures"]
        fb, fu, fc = _font(120), _font(56), _font(34, bold=False)
        step = min(1.2, max(0.4, seconds * 0.6 / max(1, len(figs))))
        y = top + 60
        for i, f in enumerate(figs):
            frac = (t - 0.4 - i * step) / COUNT_S
            if frac <= 0:
                break
            # the source's own token from the first frame: no counter passing through values it never wrote
            a, rise = int(255 * _ease(frac)), int(40 * (1 - _ease(frac)))
            token = _pretty(f["token"])
            unit = f" {f['unit']}" if f["unit"] else ""
            x = w // 2 - (fb.getlength(token) + fu.getlength(unit)) / 2
            d.text((x, y + rise), token, font=fb, fill=(255, 255, 255, a), anchor="ls")
            d.text((x + fb.getlength(token), y + rise), unit, font=fu, fill=(255, 220, 120, a), anchor="ls")
            for j, ln in enumerate(_wrap(f"«{f['context']}»", fc, w - 160)[:2]):
                d.text((w // 2, y + rise + 44 + 40 * j), ln, font=fc, fill=(220, 220, 220, a), anchor="mm")
            y += 230
    elif kind == "equation":
        fe = _font(84)
        lines = _wrap(plan["equation"], fe, w - 120)
        n = int(sum(len(x) for x in lines) * _ease((t - 0.3) / max(0.8, min(2.5, seconds * 0.5))))
        y = top + 200
        for ln in lines:
            part, n = ln[:max(0, n)], n - len(ln)
            d.text((w // 2 - fe.getlength(ln) / 2, y), part, font=fe, fill=(255, 255, 255, 255), anchor="lm")
            y += 110
    elif kind == "terms":
        terms = plan["terms"]
        ft = _font(62)
        step = max(0.5, seconds * 0.6 / max(1, len(terms)))
        for i, term in enumerate(terms):
            frac = (t - 0.3 - i * step) / 0.6
            if frac <= 0:
                break
            a, dx = int(255 * _ease(frac)), int(60 * (1 - _ease(frac)))
            y = top + 40 + i * 125
            d.rounded_rectangle((90 + dx, y - 6, 106 + dx, y + 64), radius=6, fill=(255, 200, 90, a))
            d.text((140 + dx, y + 29), _wrap(term, ft, w - 220)[0], font=ft, fill=(255, 255, 255, a), anchor="lm")
    elif kind == "steps":                        # a chain of boxes, each lit in turn, joined by a line
        steps = plan["steps"]
        fs = _font(48)
        step = max(0.5, seconds * 0.6 / max(1, len(steps)))
        gap = min(150, int(h * 0.42) // max(1, len(steps)))
        for i, label in enumerate(steps):
            frac = (t - 0.3 - i * step) / 0.6
            lit = _ease(frac)
            y = top + 30 + i * gap
            edge = (int(90 + 165 * lit), int(150 + 75 * lit), int(230 + 25 * lit), 255)
            d.rounded_rectangle((w // 10, y, w - w // 10, y + max(1, gap - 40)), radius=18, fill=(10, 20, 40, 170),
                                outline=edge, width=4)
            d.text((w // 2, y + (gap - 40) // 2), _wrap(label, fs, w - w // 4)[0], font=fs, anchor="mm",
                   fill=(255, 255, 255, int(90 + 165 * lit)))
            if i and lit > 0:
                d.line((w // 2, y - 40, w // 2, y - 40 + int(40 * lit)), fill=(120, 180, 255, 255), width=5)


def source_line(scene: dict, sources: list[dict]) -> str:
    by_n = {s.get("n"): s for s in sources or []}
    first = next((by_n[n] for n in scene.get("source", []) if n in by_n), None)
    if not first:
        return ""
    kind = first.get("reliability") or kno_story_lesson.reliability(first)
    title = str(first.get("title") or first.get("source") or "")
    title = title if len(title) <= 70 else title[:70].rsplit(" ", 1)[0] + "…"
    return (f"Fonte: {title}" + (f" ({KIND_IT[kind]})" if kind in KIND_IT else "")) if title else ""


def _encode(frames, out: Path, size: tuple[int, int], fps: int) -> int:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
           "-crf", "20", "-pix_fmt", "yuv420p", str(out)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    n = 0
    try:
        for frame in frames:
            p.stdin.write(frame.tobytes())
            n += 1
        p.stdin.close()
        err = p.stderr.read().decode(errors="replace")
        if p.wait(timeout=600) != 0:
            raise RuntimeError(f"ffmpeg: {err.strip()[-500:]}")
    finally:
        if p.poll() is None:
            p.kill()
    return n


def render(plan: dict, picture: Path | None, seconds: float, out: Path, badge: str = "", line: str = "",
           seed: int = 0, size: tuple[int, int] = (W, H), fps: int = FPS) -> dict:
    """The scene's silent clip (`seconds` long, the voice goes on at the montage): {"kind", "frames", "render_s"}."""
    t0 = time.time()
    w, h = size
    kind = plan.get("kind") if plan.get("kind") in KINDS else "kenburns"
    bg = _background(picture, size, 1.0 if kind == "kenburns" else DIM)
    total = max(1, int(round(seconds * fps)))

    def frames():
        for i in range(total):
            t = i / fps
            frame = bg.resize(size, Image.BILINEAR, box=_camera(seed, i / max(1, total - 1), bg.size, size))
            layer = Image.new("RGBA", size, (0, 0, 0, 0))
            d = ImageDraw.Draw(layer)
            if kind != "kenburns":
                _overlay(d, {**plan, "kind": kind}, t, seconds, size)
            if badge or line:
                _badge(d, badge, line, w)
            frame.paste(layer, (0, 0), layer)
            yield frame

    n = _encode(frames(), out, size, fps)
    return {"kind": kind, "frames": n, "render_s": round(time.time() - t0, 2)}


def references(sources: list[dict]) -> list[str]:
    """One line per independent work behind the video: its title, its DOI when the vault keeps one, its kind."""
    out, order = [], {id(s): i for i, s in enumerate(sources or [])}
    for group in sorted(kno_story_lesson.works(sources or []), key=lambda g: min(order[id(s)] for s in g)):
        s = group[0]
        title = str(s.get("title") or s.get("source") or "").strip()
        if len(title) > 90:                              # cut on a word, never mid-word
            title = title[:90].rsplit(" ", 1)[0] + "…"
        if not title:
            continue
        kind = s.get("reliability") or kno_story_lesson.reliability(s)
        doi = str(s.get("doi") or "").strip()
        out.append(title + (f" — {KIND_IT[kind]}" if kind in KIND_IT else "") + (f" — doi:{doi}" if doi else ""))
    return out


def end_card(refs: list[str], seconds: float, out: Path, size: tuple[int, int] = (W, H), fps: int = FPS) -> dict:
    """The closing card: «Fonti» and every reference, still, `seconds` long."""
    t0 = time.time()
    w, h = size
    img = _background(None, size, 1.0).resize(size, Image.BILINEAR)
    d = ImageDraw.Draw(img)
    fh, fr = _font(72), _font(36, bold=False)
    d.text((w // 2, 260), "Fonti", font=fh, fill=(255, 255, 255), anchor="mm")
    y = 400
    for i, ref in enumerate(refs[:8], 1):
        for j, ln in enumerate(_wrap(f"{i}. {ref}", fr, w - 160)[:4]):
            d.text((80, y), ln, font=fr, fill=(230, 230, 230))
            y += 48
        y += 30
    d.text((w // 2, h - 260), "Contenuti dalle fonti · immagini generate con IA", font=_font(30, bold=False),
           fill=(190, 190, 190), anchor="mm")
    n = _encode((img for _ in range(max(1, int(round(seconds * fps))))), out, size, fps)
    return {"kind": "endcard", "frames": n, "render_s": round(time.time() - t0, 2)}


def seed_of(text: str) -> int:
    return int(hashlib.sha256(text.encode()).hexdigest()[:8], 16)
