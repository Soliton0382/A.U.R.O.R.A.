# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""🔎 The reviewer of «Progetta da foto» (ROADMAP N189 F2): a second look at a designed version, apart from the
designer — the geometric checks (prt_design_check) say the file keeps its own promises, the reviewer says whether
those promises are the right ones.

    review(llm, photos, preview, measures, params, checks, lang)
        → {"verdict": "matches" | "differs" | "unknown", "points": [...], "looked": photos seen}

With photos, the local model sees them and the version's preview (Aurora's drawing of the STL) side by side: shape,
holes, proportions, what is missing or extra; and it compares the user's written measures with the part's named
dimensions. Without photos, the same comparison in words only. ADVISORY: the verdict is shown on the version, never
used to reject it (a local vision model reads a render worse than a photo); «apply» on the page turns the points into
a correction the user can edit first. The photos go to the local model only (mdl_router: a picture cannot be masked),
so the reviewer is never the cloud's.
"""
from __future__ import annotations

import io
import re

MOST_POINTS = 6

REVIEW = """You review a part designed for 3D printing, before it is printed. {what}
The user's written measures and description:
{measures}
The part's named dimensions (mm):
{params}
What Aurora measured on the part's mesh:
{checks}
Compare: does the part have the right shape, the holes and slots in the right number and place, the right proportions,
nothing missing or extra; is every measure the user wrote in the dimensions with the same value. Ignore colours,
lighting and the background.
Reply in {lang}: the first line exactly `VERDICT: matches` or `VERDICT: differs`; then at most {most} short lines
starting with «- », each a concrete difference and how to correct it (a number when you can). No other text."""

VERDICT = re.compile(r"VERDICT\s*:\s*(matches|differs)", re.I)


def _jpeg(png: bytes) -> bytes:
    """The preview as the vision model takes it (JPEG), on white."""
    from PIL import Image
    with Image.open(io.BytesIO(png)) as im:
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, mask=im.split()[3])
        buf = io.BytesIO()
        bg.save(buf, "JPEG", quality=90)
    return buf.getvalue()


def parse(text: str) -> dict:
    """The verdict and the points out of the reviewer's answer; «unknown» without a VERDICT line."""
    text = str(text or "")
    m = VERDICT.search(text)
    points = [ln.strip()[2:].strip()[:300] for ln in text.splitlines()
              if ln.strip().startswith(("- ", "* ", "• ")) and len(ln.strip()) > 3][:MOST_POINTS]
    verdict = m.group(1).lower() if m else "unknown"
    if verdict == "matches" and points and all(re.search(r"\b(none|nessun[ao]?|niente)\b", p, re.I) for p in points):
        points = []                                         # «- none» is no point
    return {"verdict": verdict, "points": points}


def review(llm, photos: list[tuple[str, bytes]], preview: bytes | None, *, measures: str, params: list[dict],
           checks: list[dict], lang: str) -> dict:
    from .prt_design_scad import language
    values = "\n".join(f"- {p['name']} = {p['value']:g}" + (f" ({p['note']})" if p.get("note") else "")
                       for p in params) or "(none named)"
    measured = "\n".join(f"- {'ok' if c.get('ok') else 'WRONG'}: {c.get('what')}: {c.get('said')}"
                         for c in checks or []) or "(nothing checked)"
    seen = bool(photos) and preview is not None
    what = (f"The first {len(photos)} image(s) are the user's photos of the real object or of the place it must fit; "
            "the LAST image is Aurora's drawing of the designed part (grey, isometric)." if seen else
            "There are no photos: compare in words only.")
    prompt = REVIEW.format(what=what, measures=(measures or "").strip()[:3000] or "(none written)", params=values,
                           checks=measured, lang=language(lang), most=MOST_POINTS)
    if seen:
        text = llm.see_many([*photos, ("the designed part", _jpeg(preview))], prompt, max_tokens=900)
    else:
        text = llm.complete("You are a careful reviewer of mechanical parts.", prompt, 900).answer
    return parse(text) | {"looked": len(photos) if seen else 0}
