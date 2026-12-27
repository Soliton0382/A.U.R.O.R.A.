# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""📘 The printer's manual read for its maintenance — invented manual text: the passages kept (upkeep, not assembly),
the model held to the passages (a quote not in them dropped, an interval only when the quote states it), the chosen
proposals become own checks with the manual's how-to, a link to this machine refused."""
import json

import pytest

from aurora import prt_maint, prt_manual as M

PAGES = ["Welcome to your new printer.",
         "Wipe the rails every 50 hours with a dry cloth.\n\nRegularly clean the fan grille to remove dust.",
         "Use the Allen key to remove 4 screws and unbox the frame, then clean the packaging away.",
         "Apply grease to the lead screws as needed."]


class FakeLLM:
    def __init__(self, items):
        self.items = items

    def complete(self, system, prompt, max_tokens):
        return type("C", (), {"answer": "here you are:\n" + json.dumps(self.items)})()


def test_passages_keep_upkeep_and_skip_assembly():
    found = M.passages(PAGES)
    assert [p["page"] for p in found] == [2, 2, 4]
    assert all("unbox" not in p["text"] for p in found)


def test_the_model_is_held_to_the_passages():
    items = [{"key": "rails", "it": "Binari", "en": "Rails", "how_it": "panno", "how_en": "cloth", "page": 2,
              "quote": "Wipe the rails every 50 hours with a dry cloth."},
             {"key": "fan", "it": "Ventola", "en": "Fan", "page": 2, "quote": "Regularly clean the fan grille to remove dust."},
             {"key": "belts", "it": "Cinghie", "en": "Belts", "page": 3, "quote": "Tension the belts every 200 hours."},  # invented
             {"key": "screw", "it": "Vite", "en": "Screw", "page": 4, "quote": "Apply grease to the lead screws as needed.",
              "every_h": 30}]                                                                          # an interval of its own
    got = {p["key"]: p for p in M.proposals(FakeLLM(items), M.passages(PAGES))}
    assert set(got) == {"rails", "fan", "screw"}
    assert got["rails"]["every_h"] == 50.0 and got["fan"]["every_h"] is None and got["screw"]["every_h"] is None


def test_accepted_checks_carry_the_manual_s_words(cfg):
    props = M.proposals(FakeLLM([{"key": "fan", "it": "Ventola", "en": "Fan", "how_it": "Pulire la griglia",
                                  "how_en": "Clean the grille", "page": 2,
                                  "quote": "Regularly clean the fan grille to remove dust."}]), M.passages(PAGES))
    M._put(cfg, "u", "p1", url="https://example.org/m.pdf", status="read", proposals=props)
    st = M.accept(cfg, "u", "p1", "lan_mqtt", ["fan"])
    own = next(c for c in st["checks"] if c["key"] == "own:Ventola")
    assert own["how_it"] == "Pulire la griglia" and own["source"] == "manual p. 2" and own["every_h"] is None
    with pytest.raises(M.Invalid):
        M.accept(cfg, "u", "p1", "lan_mqtt", ["nothing"])
    assert prt_maint.configure(cfg, "u", "p1", "lan_mqtt", {"checks": {"own:Ventola": 40}})["checks"]


@pytest.mark.parametrize("url", ["http://example.org/m.pdf", "https://127.0.0.1/m.pdf", "ftp://x/y"])
def test_a_link_to_this_machine_or_not_https_is_refused(cfg, url):
    with pytest.raises(M.Invalid):
        M.set_url(cfg, "u", "p1", url)


def test_a_quote_must_be_the_manual_s_whole_words():
    # C1162: 60 true letters then an invented interval, or a quote of punctuation, are not the manual's words
    items = [{"key": "rails", "it": "Binari", "en": "Rails", "page": 2,
              "quote": "Wipe the rails every 50 hours with a dry cloth, and replace them every 5000 hours."},
             {"key": "dots", "it": "Punti", "en": "Dots", "page": 2, "quote": "... !!! ..."}]
    assert M.proposals(FakeLLM(items), M.passages(PAGES)) == []
