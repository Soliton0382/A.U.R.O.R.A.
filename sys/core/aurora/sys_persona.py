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

import contextvars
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
    return _owner_gender(text, cfg).replace("%NAME%", name(cfg)) + band_text(cfg)


# N197 F4a: who is talking — a minor's band adds how to speak for the age (prompts/persona/age/<band>.md), appended
# wherever the persona is built and, by hand, to the synthesis' and the agent's own prompts. F4d: a risk message
# seen in this run (sys_risk) adds how to answer it, for every band.
RISK: contextvars.ContextVar[str] = contextvars.ContextVar("aurora_risk", default="")
RISK_LINE = ("QUESTO MESSAGGIO PARLA DI UN RISCHIO ({category}): rispondi come farebbe uno psicologo — ascolta, non "
             "giudicare, aiuta a dare un nome a ciò che la persona prova, falle sentire che non è sola, persuadila "
             "con calore a parlarne subito con qualcuno di vicino e a farsi aiutare. Mai minimizzare, mai prediche, "
             "mai istruzioni su come farsi del male. I contatti d'aiuto li aggiunge Aurora in fondo: non inventarne.")


def band_text(cfg: sys_config.Config | None = None) -> str:
    """The lines a minor's band (and a risk message) add to any prompt that speaks to the person; '' for an adult with
    nothing at risk — the adults' prompts unchanged."""
    from . import sys_age, sys_context
    cfg = cfg or sys_config.get()
    base = getattr(cfg, "base", None) or cfg
    band = sys_age.of(base, sys_context.user())["band"] if hasattr(base, "path") else "adult"   # a bare dict: no users
    f = DIR / "age" / f"{band}.md"
    out = "\n\n" + f.read_text(encoding="utf-8").strip() if band != "adult" and f.is_file() else ""
    if (cat := RISK.get()):
        out += "\n\n" + RISK_LINE.format(category=cat)
    return out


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
