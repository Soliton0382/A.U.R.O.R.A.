# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 A.U.R.O.R.A. Project
"""N172 round 2: the hard logic set's answers recomputed by brute force (the ones quick to check here), so the data
the benchmark judges against can never be wrong in silence. Invented problems."""
import itertools
import json
import re
from collections import deque
from pathlib import Path

DATA = json.loads((Path(__file__).parent / "data" / "logic_hard.json").read_text(encoding="utf-8"))


def _q(word):
    return next(d for d in DATA if word in d["q"])


def test_twelve_problems_each_with_a_proof():
    assert len(DATA) == 12 and all(d["q"] and d["expected"] and d["proof"] for d in DATA)


def test_the_six_islanders_have_one_solution():
    names = "ABCDEF"
    st = {"A": lambda v: 6 - sum(v.values()) >= 3, "B": lambda v: v["A"] == v["F"],
          "C": lambda v: (v["D"] + v["E"] + v["F"]) % 2 == 1, "D": lambda v: not (v["B"] and v["C"]),
          "E": lambda v: (not v["D"]) and v["A"], "F": lambda v: v["A"] + v["B"] + v["E"] == 2}
    sols = [v for v in (dict(zip(names, a)) for a in itertools.product([True, False], repeat=6))
            if all(v[n] == f(v) for n, f in st.items())]
    assert len(sols) == 1 and _q("sei abitanti")["expected"].startswith(
        "knights: " + ", ".join(n for n in names if sols[0][n]))


def test_the_numbers():
    inc = sum(1 for t in itertools.combinations(range(1, 10), 6) if sum(t) == 30)
    assert _q("strettamente crescente")["expected"] == str(inc)
    crt = next(k for k in range(1, 10 ** 6) if k % 7 == 3 and k % 9 == 4 and k % 11 == 5 and k % 13 == 0)
    assert _q("divisibile per 13")["expected"] == str(crt)
    sub = sum(1 for t in itertools.combinations(range(1, 21), 4) if sum(t) == 40)
    assert _q("sottoinsiemi")["expected"] == str(sub)
    t = [1, 1]
    for _ in range(2, 11):
        t.append(t[-1] + 2 * t[-2])
    assert _q("striscia")["expected"] == str(t[10])


def test_the_grid_s_shortest_path():
    d = _q("griglia 8×8")
    grid = [ln for ln in d["q"].splitlines() if re.fullmatch(r"[S.#E]{8}", ln)]
    assert len(grid) == 8
    start = next((r, c) for r in range(8) for c in range(8) if grid[r][c] == "S")
    end = next((r, c) for r in range(8) for c in range(8) if grid[r][c] == "E")
    dist, dq = {start: 0}, deque([start])
    while dq:
        r, c = dq.popleft()
        for nr, nc in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if 0 <= nr < 8 and 0 <= nc < 8 and grid[nr][nc] != "#" and (nr, nc) not in dist:
                dist[(nr, nc)] = dist[(r, c)] + 1
                dq.append((nr, nc))
    assert d["expected"] == str(dist[end])


def test_the_cryptarithm():
    d = _q("crittaritmo")
    a, b, r = re.search(r"(\w+) \+ (\w+) = (\w+)", d["q"]).groups()
    letters = sorted(set(a + b + r))
    sols = []
    for digs in itertools.permutations(range(10), len(letters)):
        m = dict(zip(letters, digs))
        if 0 in (m[a[0]], m[b[0]], m[r[0]]):
            continue
        val = lambda w: int("".join(str(m[x]) for x in w))      # noqa: E731
        if val(a) + val(b) == val(r):
            sols.append(val(r))
    assert len(sols) == 1 and d["expected"].startswith(f"{r} = {sols[0]}")
