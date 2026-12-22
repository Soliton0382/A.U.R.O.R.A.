# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The installers' language question (C1060): the interface languages the WebUI has (webui/i18n/languages.json,
written by i18n_align.py), not only Italian and English. Run with the system's Python before the venv exists, as
sys_domains.py; the same answers in install.sh, the Mac's install.sh and Windows's install.ps1.

    python3 -I sys/core/script/sys_install_lang.py --list               # «1) it_IT Italiano» … one per line
    python3 -I sys/core/script/sys_install_lang.py --default it_IT.UTF-8   # the system's locale -> a code (en_US else)
    python3 -I sys/core/script/sys_install_lang.py --pick de            # a number, a code, «de», «de-DE» -> de_DE
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

LANGUAGES = Path(__file__).resolve().parents[1] / "webui" / "i18n" / "languages.json"


def codes() -> list[tuple[str, str]]:
    return [(r["code"], r["name"]) for r in json.loads(LANGUAGES.read_text(encoding="utf-8"))]


def pick(answer: str, rows: list[tuple[str, str]] | None = None) -> str | None:
    """A number of the list, a code in any case and with - or _, or the language's two letters; None if none."""
    rows = rows or codes()
    a = answer.strip().replace("-", "_")
    if a.isdigit():
        return rows[int(a) - 1][0] if 1 <= int(a) <= len(rows) else None
    for code, name in rows:
        if a.lower() in (code.lower(), code[:2].lower(), name.lower()):
            return code
    return None


def default(locale: str, rows: list[tuple[str, str]] | None = None) -> str:
    """The system's locale (LANG, or Windows's culture name) as one of the codes: its two letters, en_US else."""
    rows = rows or codes()
    loc = locale.split(".")[0].replace("-", "_")
    exact = [c for c, _ in rows if c.lower() == loc.lower()]
    near = [c for c, _ in rows if c[:2].lower() == loc[:2].lower()]
    return (exact or near or ["en_US"])[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--list", action="store_true")
    g.add_argument("--default", metavar="LOCALE")
    g.add_argument("--pick", metavar="ANSWER")
    a = ap.parse_args()
    if a.list:
        for i, (code, name) in enumerate(codes(), 1):
            print(f"{i}) {code} {name}")
        return 0
    if a.default is not None:
        print(default(a.default))
        return 0
    code = pick(a.pick)
    if not code:
        print(f"{a.pick}: " + ", ".join(c for c, _ in codes()), file=sys.stderr)
        return 2
    print(code)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
