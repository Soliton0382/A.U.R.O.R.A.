"""arXiv's API serves no window past 10000 results (it answers 500): in deep mode a category whose next window would
go past it is finished, with no request that can only fail again (self-repair, 21 Dec: physics.data-an at start=9990)."""
from aurora import kno_sources


def _never(*a, **k):
    raise AssertionError("no request may be made past the 10000 window")


def test_deep_past_window_finishes_category_without_request():
    st = {"offsets": {"physics.data-an": 9990}}
    out = kno_sources.arxiv(_never, {"AURORA_ARXIV_API": "https://x"}, "physics",
                            {"categories": ["physics.data-an"]}, st, 10, True, set())
    assert out == []
    assert st["finished"] == ["physics.data-an"] and st["done"] is True
    assert st["offsets"]["physics.data-an"] == 9990
