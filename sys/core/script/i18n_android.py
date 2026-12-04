# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""The Android app's own strings in every interface language (N181): what the web has, the app has.

    python sys/core/script/i18n_android.py            # called by i18n_align.py after the web; alone it does the same

The app's interface is the web's (its WebView reads the phone's language and picks among webui/i18n), but about
seventy sentences are the app's own (sys/app/android/res: pairing, approvals, notifications). values/ is Italian (the
default) and values-en/ English, both by hand; for every other language of webui/i18n, values-<ll>/strings.xml is made
from values-en by the same local model and the same rules as the web (i18n_align.align: per-key hash of the English
in webui/i18n/_src/<code>.android.json, a translation kept only with the same %N$ placeholders). The folder is the
language alone (values-pt, values-zh): a phone in a region not listed still gets its language, not Italian.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

sys.path.insert(0, str(Path(__file__).resolve().parent))
import i18n_align  # noqa: E402

RES = Path(__file__).resolve().parents[2] / "app" / "android" / "res"
HAND = {"it_IT": "values", "en_US": "values-en"}
HEAD = ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Made by sys/core/script/i18n_android.py from values-en (N181): '
        'not by hand; a key whose English changes is translated again. -->\n<resources>\n')


def folder(code: str) -> str:
    return HAND.get(code) or f"values-{code.split('_')[0]}"


def unescape(text: str) -> str:
    """Android's escapes to plain text: \\' \\" \\n \\\\ (aapt2's own rules)."""
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), text)


def escaped(text: str) -> str:
    """Plain text back to a strings.xml value aapt2 takes: backslash, quotes, apostrophe, new line; a leading @ or ?."""
    out = (text.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"').replace("\n", "\\n")
           .replace("\t", "\\t"))
    return escape(("\\" + out) if out[:1] in ("@", "?") else out)


def load(path: Path) -> dict:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return {}
    return {e.get("name"): unescape(e.text or "") for e in root.iter("string") if e.get("translatable") != "false"}


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(HEAD + "".join(f'    <string name="{k}">{escaped(v)}</string>\n' for k, v in data.items())
                   + "</resources>\n", encoding="utf-8")
    tmp.replace(path)


def align(code: str, ask, res: Path = RES, i18n: Path = i18n_align.I18N, limit: int = 0, log=print) -> dict:
    """One language of the app; a key not (yet) translated is written in English — missing, Android would show the
    Italian of values/ — and stays pending (no hash), so the next run asks it again."""
    en = load(res / "values-en" / "strings.xml")
    return i18n_align.align(code, ask, en, i18n, limit, log, path=res / folder(code) / "strings.xml",
                            srcp=i18n / "_src" / f"{code}.android.json", load=load, named=False,
                            save=lambda path, data: save(path, {k: data.get(k, v) for k, v in en.items()}))


def main() -> int:
    if not (RES / "values-en" / "strings.xml").exists():
        print("i18n: no Android app here: skipped")
        return 0
    targets = [c for c in i18n_align.codes() if c not in i18n_align.HAND]
    ask = i18n_align.local_model() if targets else None
    for c in targets:
        r = align(c, ask)
        print(f"i18n: app {folder(c)} +{r['done']} translated, {r['rejected']} refused, {r['left']} still in English")
    return 0


if __name__ == "__main__":
    sys.exit(main())
