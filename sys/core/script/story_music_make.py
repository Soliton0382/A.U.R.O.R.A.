#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The background music of Aurora's narrated videos, made by Aurora herself (owner, 24 Dec 2026: «usiamo musica
generata da lei così evitiamo rogne» — a public-domain recording of a much-recorded classic was muted by the labels'
claims on their own recordings of the same piece). Run once; again with --again for new takes.

For each mood of config/story_music.json, her music model (ACE-Step 1.5, aud_song.sing) plays an instrumental from a
fixed caption — soft, no drums in front, made to sit under a voice — into the videos' music folder as <mood>-<n>.mp3
with its .song.json beside it (kno_story.pick_music takes only those). The reasoner is out of the GPU for each take
and started again (one GPU, one job): check nvidia-smi first.

    .venv/bin/python sys/core/script/story_music_make.py              # the takes missing, 2 per mood
    .venv/bin/python sys/core/script/story_music_make.py --takes 3    # up to 3 per mood
    .venv/bin/python sys/core/script/story_music_make.py --again      # every take made again
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aurora import aud_song, kno_story, sys_config  # noqa: E402

SECONDS = 90                                   # longer than a video (about a minute); looped by the montage if not
CAPTIONS = {
    "calm": "ambient instrumental, soft felt piano, warm string pad, gentle and reflective, slow, 70 BPM, no vocals, no drums",
    "wonder": "cinematic ambient instrumental, shimmering synth pads, soft strings, celesta, sense of awe, slow build, "
              "80 BPM, no vocals, no drums",
    "melancholy": "melancholic instrumental, solo cello and piano, sparse and reflective, 66 BPM, no vocals, no drums",
    "lively": "light electronic instrumental, plucked synth arpeggio, soft beat in the background, curious and bright, "
              "110 BPM, no vocals",
    "mystery": "dark ambient instrumental, low drones, sparse piano notes, mysterious and open, slow, 70 BPM, no vocals, "
               "no drums",
}


def song(mood: str, n: int) -> dict:
    return {"title": f"Aurora story {mood} {n}", "caption": CAPTIONS[mood], "lyrics": "[instrumental]", "language": "en"}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--takes", type=int, default=2)
    ap.add_argument("--again", action="store_true")
    a = ap.parse_args()
    cfg = sys_config.get()
    out_dir = kno_story.music_dir(cfg)
    out_dir.mkdir(parents=True, exist_ok=True)
    missing = set(kno_story.catalog()["moods"]) - set(CAPTIONS)
    if missing:
        print(f"no caption for the moods {sorted(missing)}: add them to CAPTIONS")
        return 2
    made = 0
    for mood in kno_story.catalog()["moods"]:
        for n in range(1, a.takes + 1):
            target = out_dir / f"{mood}-{n}.mp3"
            if target.is_file() and target.with_suffix(".song.json").is_file() and not a.again:
                continue
            r = aud_song.sing(cfg, song(mood, n), SECONDS, target)
            made += 1
            print(f"{target.name}: {r['seconds']:.0f} s of work")
    print(f"{made} made; the videos' own tracks are in {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
