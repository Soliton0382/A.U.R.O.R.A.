# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N197 F5c, decision 2: for a minor the 🛟 assistance is «parental control» — on by default, without an end, turned
off per profile by the admin. Invented family (boss the admin, pico 7, mira 11, nova 15, an adult ada)."""
from aurora import sys_assist as S

from test_n197_f3a_limits import family  # noqa: F401


def test_every_minor_is_under_parental_control_by_default_an_adult_is_not(cfg, family):
    family.add("ada", "user", "pw-ada-1234")
    for name in ("pico", "mira", "nova"):
        g = S.granted(cfg, name, now=1000.0)
        assert S.parental(cfg, name) and g["parental"] and g["until"] == 1000.0 + S.PARENTAL_SPAN
    assert not S.parental(cfg, "ada") and S.granted(cfg, "ada") is None
    assert not S.parental(cfg, "boss") and not S.parental(cfg, "nobody")


def test_the_parent_enters_at_any_time_and_the_window_never_ends(cfg, family):
    S.enter(cfg, "dev1", "pico", now=1000.0)
    far = 1000.0 + 400 * 86400                                   # a year later: still in
    s = S.acting(cfg, "dev1", now=far)
    assert s["user"] == "pico" and s["parental"] and s["until"] > far
    assert S.expire(cfg, now=far) == [] and S.inside(cfg, "pico")


def test_a_minor_s_own_window_ending_does_not_put_the_parent_out(cfg, family):
    g = S.grant(cfg, "mira", 8, now=1000.0)
    S.enter(cfg, "dev1", "mira", now=1000.0)
    assert S.expire(cfg, now=g["until"] + 1) == []               # nothing to tell: parental control goes on
    assert S.acting(cfg, "dev1", now=g["until"] + 1)["parental"]


def test_turned_off_the_parent_leaves_and_needs_the_minor_s_window(cfg, family):
    S.enter(cfg, "dev1", "nova", now=1000.0)
    assert S.set_parental(cfg, "nova", False, now=1001.0) == ["dev1"]
    assert not S.parental(cfg, "nova") and S.acting(cfg, "dev1", now=1002.0) is None
    try:
        S.enter(cfg, "dev1", "nova", now=1003.0)
        raise AssertionError("entered without a window")
    except PermissionError:
        pass
    S.grant(cfg, "nova", 8, now=1004.0)                          # the minor opens one: as for anyone
    S.enter(cfg, "dev1", "nova", now=1005.0)
    assert S.set_parental(cfg, "nova", False, now=1006.0) == []  # their own window open: the parent stays
    assert S.set_parental(cfg, "nova", True, now=1007.0) == [] and S.parental(cfg, "nova")
    assert S._load(cfg)["parental_off"] == {} and "nova" in S._load(cfg)["parental_on"]


def test_at_a_school_or_a_company_the_admin_turns_it_on_per_profile(cfg, family, monkeypatch):
    """F7, decision 6: the default follows who runs this Aurora."""
    import dataclasses
    for kind, default in (("family", True), ("school", False), ("company", False)):
        assert S.by_default(dataclasses.replace(cfg, values={**cfg.values, "AURORA_INSTALL_KIND": kind})) is default
    monkeypatch.setattr(S, "by_default", lambda base: False)
    assert not S.parental(cfg, "pico") and S.granted(cfg, "pico") is None
    S.set_parental(cfg, "pico", True)
    assert S.parental(cfg, "pico") and not S.parental(cfg, "mira")


def test_an_unreadable_store_is_no_entry(cfg, family, monkeypatch):
    from aurora import sys_age

    def broken(*a, **k):
        raise OSError("store unreadable")
    monkeypatch.setattr(sys_age, "of", broken)
    assert not S.parental(cfg, "pico") and S.granted(cfg, "pico") is None
