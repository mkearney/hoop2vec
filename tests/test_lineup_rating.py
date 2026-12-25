"""NBA: past games follow midseason trades the way the live state does, and the lineup rating uses tonight's expected
minutes (players.FOLLOW_TRADES, players.LINEUP)."""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import players as PL

N = 8
STARS = {1: 8.0, 11: -4.0}


@pytest.fixture(autouse=True)
def switched_on(monkeypatch):
    monkeypatch.setattr(PL, "FOLLOW_TRADES", True)
    monkeypatch.setattr(PL, "LINEUP", True)


def _season(plays):
    """Teams A and B play every other day. ``plays``: {(pid, game number): (team, minutes)}; 0 minutes is a game someone
    sat out."""
    dates = pd.date_range("2026-11-01", periods=N + 1, freq="2D")
    games = pd.concat([pd.DataFrame({"season": 2027, "date": dates, "gid": [f"{t}{j}" for j in range(N + 1)], "team_a": t,
                                     "team_b": "Opp", "played": [True] * N + [False], "minutes": 200.0, "type": "reg"})
                       for t in ("A", "B")], ignore_index=True)
    rows = pd.DataFrame([{"season": 2027, "team": t, "pid": p, "muid": f"{t}{j}", "min": float(m), "bpm": STARS.get(p, 0.0),
                          "obpm": STARS.get(p, 0.0) / 2, "dbpm": STARS.get(p, 0.0) / 2}
                         for (p, j), (t, m) in plays.items()])
    pids = sorted({p for p, _ in plays})
    v = [STARS.get(p, 0.0) for p in pids]
    pri = pd.DataFrame({"season": 2027, "pid": pids, "prior_v": v, "prior_o": np.divide(v, 2), "prior_d": np.divide(v, 2),
                        "inches": 78.0, "experience": 3.0, "prev_team": ["A" if p < 10 else "B" for p in pids]})
    return games, rows[rows["min"] > 0], pri, rows.loc[rows["min"] == 0, PL._SAT_COLS]


def _run(games, pg, pri, sat, cur=2028, reports=None, rosters=None):
    out, live = PL._season_player_features(games, pg, pri, {}, cur, reports, rosters, sat)
    return pd.DataFrame(out, columns=PL._PF_COLS).set_index(["gid", "team"]), live


def _base():
    return {(p, j): ("A" if p < 10 else "B", 40) for p in (1, 2, 3, 4, 5, 11, 12, 13, 14, 15) for j in range(N)}


def _traded():
    """Player 1 leaves A for B after three games and plays from B's fifth game on, taking the bench's minutes."""
    plays = _base()
    plays.update({(p, j): ("B", m) for p, m in ((15, 30), (16, 10)) for j in range(4)})
    for j in range(3, N):
        plays[(1, j)] = ("B", 40 if j >= 4 else 0)
        plays[(6, j)] = ("A", 40)
        if j >= 4:
            plays[(15, j)] = plays[(16, j)] = ("B", 0)
    return plays


def test_a_trade_moves_the_season_along():
    s = _season(_traded())
    f, _ = _run(*s)
    # sat out for B in game 3, so from game 4 on both teams know
    assert f.loc[("A3", "A"), "roster"] > 4 and np.isclose(f.loc[("A4", "A"), "roster"], 0, atol=1e-9)
    assert f.loc[("B3", "B"), "roster"] < 0 < f.loc[("B4", "B"), "roster"]
    assert f.loc[("A4", "A"), "avail_delta_pre"] >= 0               # gone, not injured
    # a report the morning of game 3 tells us a game sooner
    rep = pd.DataFrame({"season": [2027], "date": ["2026-11-07"], "team": ["B"], "pid": [1], "avail": [0.0]})
    r, _ = _run(*s, reports=rep)
    assert np.isclose(r.loc[("A3", "A"), "roster"], 0, atol=1e-9) and r.loc[("B3", "B"), "roster"] > 0
    assert r.loc[("B3", "B"), "lineup"] < 0                                        # but out tonight


def test_past_games_and_todays_rosters_agree(monkeypatch):
    s = _season(_traded())
    now = pd.DataFrame([("A", p) for p in (2, 3, 4, 5, 6)] + [("B", p) for p in (1, 11, 12, 13, 14, 15, 16)], columns=["team", "pid"])
    past, _ = _run(*s, cur=2027)
    live, _ = _run(*s, cur=2027, rosters=now)
    pd.testing.assert_frame_equal(past, live)
    monkeypatch.setattr(PL, "FOLLOW_TRADES", False)
    before, _ = _run(*s, cur=2027)
    assert abs(before.loc[("__live__", "A"), "roster"] - past.loc[("__live__", "A"), "roster"]) > 1


def test_later_games_change_nothing():
    games, pg, pri, sat = _season(_traded())
    full, _ = _run(games, pg, pri, sat)
    for j in range(1, N):
        keep = [f"{t}{i}" for t in "AB" for i in range(j)]
        cut, _ = _run(games.assign(played=games["gid"].isin(keep)), pg[pg["muid"].isin(keep)], pri, sat[sat["muid"].isin(keep)])
        for t in "AB":
            pd.testing.assert_frame_equal(cut.loc[[(f"{t}{i}", t) for i in range(j)]], full.loc[[(f"{t}{i}", t) for i in range(j)]])


def test_lineup_follows_recent_minutes_and_injuries():
    plays = _base()
    for j in range(3, N):  # the star loses those minutes to player 6
        plays[(1, j)], plays[(6, j)] = ("A", 0), ("A", 40)
    f, _ = _run(*_season(plays))
    a = f.xs("A", level="team").loc[[f"A{j}" for j in range(N)]]
    assert 8 <= a["lineup"].iloc[2] < 10 and (a["lineup"].diff().iloc[4:] < 0).all()
    assert a["lineup"].iloc[-1] < 0.5 < a["roster"].iloc[-1]
    assert np.allclose(a["lineup"], a["lineup_o"] + a["lineup_d"])
    s = _season(_base())
    rep = pd.DataFrame({"season": [2027], "date": ["2026-11-07"], "team": ["A"], "pid": [1], "avail": [0.0]})
    base, _ = _run(*s)
    hurt, _ = _run(*s, reports=rep)
    assert base.loc[("A3", "A"), "lineup"] > 8 and np.isclose(hurt.loc[("A3", "A"), "lineup"], 0)
    assert np.isclose(hurt.loc[("A4", "A"), "lineup"], base.loc[("A4", "A"), "lineup"])


def test_switches_off_changes_nothing(monkeypatch):
    s = _season(_traded())
    monkeypatch.setattr(PL, "FOLLOW_TRADES", False)
    monkeypatch.setattr(PL, "LINEUP", False)
    f, _ = _run(*s)
    assert f["lineup"].isna().all() and f.loc[("A7", "A"), "roster"] > 1      # A still counts player 1's three games
