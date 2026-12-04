# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""C958's server leftovers (C981–C984): what a reader could still meet in the other language — the health checks'
Italian names (kept as the alerts' keys, C526, shown by a label in the reader's language), the link and file verdicts
kept a day under the first reader's language, the simulator's formula errors and five aria-labels fixed in English."""
import re
from pathlib import Path

from aurora import sec_linkcheck as L
from aurora import sys_health, sys_lang

CORE = Path(__file__).resolve().parents[1]
WEB = CORE / "webui"


def test_c981_each_italian_check_name_has_a_label_in_the_reader_s_language(monkeypatch):
    src = (CORE / "aurora" / "sys_health.py").read_text(encoding="utf-8")
    named = set(re.findall(r'\badd\("([^"]+)"', src))
    italian = {"disco", "funzioni", "configurazione", "firma del codice"}
    assert italian <= named and set(sys_health.LABELS) == italian
    monkeypatch.setattr(sys_health, "_t", lambda it, en, cfg=None: en)
    assert [sys_health._t(*sys_health.LABELS[n]) for n in sorted(italian)] == \
        ["configuration", "disk", "code signature", "features"]
    for js in ("status.js", "today.js"):                                 # the pages show the label, the key stays
        assert "label || " in (WEB / "js" / "modules" / js).read_text(encoding="utf-8")


def test_c982_a_verdict_kept_a_day_is_kept_per_language(cfg, monkeypatch):
    v = {"sha256": "ab", "blocked": False, "level": "clean", "reasons": ["URLhaus: non presente"], "checked": ["urlhaus"],
         "at": __import__("time").time()}
    monkeypatch.setattr(sys_lang, "reader", lambda cfg=None: "it")
    L._keep(cfg, "file:ab", v)
    assert L._cached(cfg, "file:ab")["reasons"] == ["URLhaus: non presente"]
    monkeypatch.setattr(sys_lang, "reader", lambda cfg=None: "en")
    assert L._cached(cfg, "file:ab") is None                             # asked again, in English, for this reader


def test_c983_the_formula_errors_follow_the_reader():
    src = (WEB / "js" / "modules" / "project_sim_expr.js").read_text(encoding="utf-8")
    throws = re.findall(r"throw new Error\((.{0,4})", src)
    assert len(throws) == 7 and all(t.startswith("t(\"") for t in throws)


def test_c984_no_aria_label_fixed_in_english():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for label in ("search the menu", "language"):
        tag = next(m for m in re.findall(r"<[^>]+>", html) if f'aria-label="{label}"' in m)
        assert "data-i18n-aria=" in tag
    assert "[data-i18n-aria]" in (WEB / "js" / "i18n.js").read_text(encoding="utf-8")
    for js, word in (("astro_mount.js", "mount"), ("astro_mount.js", "sky"), ("astro_live.js", "guiding")):
        assert f'aria-label="{word}"' not in (WEB / "js" / "modules" / js).read_text(encoding="utf-8")
