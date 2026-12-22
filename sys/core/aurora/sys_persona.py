# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""Who the assistant is for each user (owner, 2026-10-05): her name, her character, her gender — chosen at install and
in each user's settings; the owner's Aurora stays as she is.

prompts/persona/base.md holds what every character shares (honesty about the vault, the logs, acting); a character
(prompts/persona/<id>.md) is the "who you are" paragraph: aurora (the many-souled scientist), philosopher, empathic,
practical. %NAME% is AURORA_ASSISTANT_NAME; {feminine|masculine} words follow AURORA_ASSISTANT_GENDER; %OWNER% stays
for sys_config.personal, which every model client applies (before the masking, C132).
"""
from __future__ import annotations

import re
from pathlib import Path

from . import sys_config

DIR = Path(__file__).resolve().parents[1] / "prompts" / "persona"
CHARACTERS = ("aurora", "philosopher", "empathic", "practical")
GENDER = re.compile(r"\{([^{}|]*)\|([^{}|]*)\}")


def name(cfg: sys_config.Config | None = None) -> str:
    return str((cfg or sys_config.get())["AURORA_ASSISTANT_NAME"] or "Aurora").strip()[:40] or "Aurora"


def identity(cfg: sys_config.Config | None = None) -> str:
    cfg = cfg or sys_config.get()
    who = str(cfg["AURORA_PERSONALITY"])
    who = who if who in CHARACTERS else "aurora"
    text = (DIR / "base.md").read_text(encoding="utf-8").replace("{CHARACTER}", (DIR / f"{who}.md").read_text(encoding="utf-8").strip())
    male = str(cfg["AURORA_ASSISTANT_GENDER"]) == "male"
    text = GENDER.sub(lambda m: m.group(2) if male else m.group(1), text)
    return _owner_gender(text, cfg).replace("%NAME%", name(cfg))


# How to address the user (C1011): never guessed by the model. The persona speaks of the assistant in her gender and
# the user's name is masked on the way to a cloud model, so «l'Amica di %OWNER%» was mirrored onto a man («amica mia»);
# a correction he gave lived only as an episodic memory and was lost a few days later. One fixed line, in every prompt
# that carries the identity, right after «CHI PARLA»; the gender is no private datum, so it survives the masking.
OWNER_LINE = {
    # C1047 (the gender's words checked in every interface language): the examples are Italian, the rule holds in the
    # language of the answer (German «mein Freund», French «mon ami»…), never Italian words in another language
    "male": "%OWNER% è un uomo: rivolgiti a lui sempre al maschile («amico mio», «caro»), mai al femminile, "
            "in qualunque lingua tu risponda e qualunque forma trovi nei ricordi.",
    "female": "%OWNER% è una donna: rivolgiti a lei sempre al femminile («amica mia», «cara»), mai al maschile, "
              "in qualunque lingua tu risponda e qualunque forma trovi nei ricordi.",
}


def _owner_gender(text: str, cfg: sys_config.Config) -> str:
    line = OWNER_LINE.get(str(cfg.values.get("AURORA_OWNER_GENDER") or "unspecified"))
    if not line:
        return text
    head, sep, rest = text.partition("\nCHI PARLA:")
    if not sep:
        return text.rstrip("\n") + "\n" + line + "\n"
    first, nl, tail = rest.partition("\n")
    return head + sep + first + "\n" + line + nl + tail
