"""The edge model: the slope of result-minus-line on forecast-minus-line, and the season-by-season replay."""
import numpy as np
import pandas as pd

from hoop2vec import edge as E


def games(n=6000, b=0.3, seed=0):
    rng = np.random.default_rng(seed)
    gap = rng.normal(0, 3, n)
    return gap, b * gap + rng.normal(0, 11, n), np.repeat(np.arange(2015, 2027), n // 12)


def test_slope_and_record():
    gap, resid, _ = games(60000)
    b, se = E.slope(gap, resid)
    assert abs(b - 0.3) < 4 * se and se < 0.03
    r = E.record(np.array([1, 1, -1, -1, 1]), np.array([3.0, -2.0, -1.0, 4.0, 0.0]))   # the last one is a push
    assert (r["n"], r["w"], r["l"]) == (4, 2, 2) and np.isclose(r["roi"], (2 * 100 / 110 - 2) / 4, atol=1e-4)


def test_fit_market_replays_only_with_earlier_seasons():
    gap, resid, season = games()
    m = E.fit_market(gap, resid, season)
    assert 0.2 < m["b"] < 0.4 and 10 < m["sd"] < 12
    assert m["replay"]["seasons"] == [2018, 2026]              # the first three seasons only train
    assert m["replay"]["bets"]["win"] > m["replay"]["picks"]["win"] > 0.5
    flat = E.fit_market(gap, resid - 0.5 * gap, season)        # the line knows more than we do
    assert flat["b"] == 0.0 and flat["replay"]["bets"]["n"] == 0


def frame(n, seasons, book=False, seed=0):
    rng = np.random.default_rng(seed)
    line = rng.normal(0, 8, n)
    mu = line + rng.normal(0, 3, n)
    return pd.DataFrame({"season": rng.choice(seasons, n), "line_a": line, "mu_blend": mu,
                         "margin": line + 0.3 * (mu - line) + rng.normal(0, 11, n), "book": book})


def test_only_sportsbook_lines_count_and_small_leagues_borrow():
    P = pd.concat([frame(4000, [2016, 2017, 2018, 2019]),               # seasons with the books' close
                   frame(500, [2024, 2025], seed=1),                    # a consensus line: left out
                   frame(300, [2027], book=True, seed=2)])              # a single book's close: counts
    t = E.table(P)
    assert len(t) == 300 and set(t["season"]) == {2027}             # only a single book's own close
    t = E.table(P, close_seasons=range(2014, 2024))                  # the books' median close, on request
    assert len(t) == 4300 and set(t["season"]) == {2016, 2017, 2018, 2019, 2027}
    own = E.fit(pd.concat([P, frame(2500, [2027], book=True, seed=4)]), "mens", "2026-12-07")
    assert "borrowed" not in own["spread"] and 0.15 < own["spread"]["b"] < 0.45
    small = E.fit(frame(300, [2027], book=True, seed=3), "womens", "2026-12-07", sibling=own)
    assert small["spread"]["borrowed"] == "mens" and small["spread"]["b"] == own["spread"]["b"]
    assert small["spread"]["n"] == 300 and small["spread"]["sd"] != own["spread"]["sd"]     # its own spread and cap
    assert "spread" not in E.fit(P.iloc[:0], "wnba", "2026-12-07")                          # no lines, no sibling: nothing
