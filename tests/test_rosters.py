"""Trades: today's rosters move a player to his new team's live state before he plays for it (players.apply_rosters)."""
import numpy as np
import pandas as pd

from hoop2vec import players as PL


def _season(n_played=4):
    dates = pd.date_range("2026-11-01", periods=n_played + 1, freq="2D")
    games = pd.concat([pd.DataFrame({"season": 2027, "date": dates, "gid": [f"{t}{j}" for j in range(n_played + 1)],
                                     "team_a": t, "team_b": "Opp", "played": [True] * n_played + [False],
                                     "minutes": 200.0, "type": "reg"}) for t in ("A", "B")], ignore_index=True)
    # A: player 1 is the star (+8); B: player 11 is below average (-4). Five players, 40 minutes each, every game.
    vals = {1: 8.0, 2: 0.0, 3: 0.0, 4: 0.0, 5: 0.0, 11: -4.0, 12: 0.0, 13: 0.0, 14: 0.0, 15: 0.0}
    pg = pd.DataFrame([{"season": 2027, "team": "A" if p < 10 else "B", "pid": p, "muid": f"{'A' if p < 10 else 'B'}{j}",
                        "min": 40.0, "bpm": v, "obpm": v / 2, "dbpm": v / 2}
                       for p, v in vals.items() for j in range(n_played)])
    pri = pd.DataFrame({"season": 2027, "pid": list(vals), "prior_v": list(vals.values()),
                        "prior_o": [v / 2 for v in vals.values()], "prior_d": [v / 2 for v in vals.values()],
                        "inches": 78.0, "experience": 3.0, "prev_team": ["A" if p < 10 else "B" for p in vals]})
    return games, pg, pri


def _run(games, pg, pri, rosters=None):
    rows, live = PL._season_player_features(games, pg, pri, {}, 2027, None, rosters)
    return pd.DataFrame(rows, columns=PL._PF_COLS).set_index(["gid", "team"]), live


ROSTER = {"A": [1, 2, 3, 4, 5], "B": [11, 12, 13, 14, 15]}


def _rosters(d):
    return pd.DataFrame([{"team": t, "pid": p} for t, ps in d.items() for p in ps])


def test_unchanged_rosters_change_nothing():
    games, pg, pri = _season()
    base, _ = _run(games, pg, pri)
    same, _ = _run(games, pg, pri, _rosters(ROSTER))
    pd.testing.assert_frame_equal(base, same)


def test_trade_moves_player_before_he_plays():
    games, pg, pri = _season()
    base, _ = _run(games, pg, pri)
    traded, live = _run(games, pg, pri, _rosters({"A": [11, 2, 3, 4, 5], "B": [1, 12, 13, 14, 15]}))
    assert 1 in set(live["B"]["pid"]) and 1 not in set(live["A"]["pid"])
    assert 11 in set(live["A"]["pid"]) and 11 not in set(live["B"]["pid"])
    # the star's 8 points move with him: A loses about 12 (8 - -4) per 100, B gains it
    for t, sign in (("A", -1), ("B", 1)):
        d = traded.loc[("__live__", t), "roster"] - base.loc[("__live__", t), "roster"]
        assert sign * d > 8
        assert np.isclose(traded.loc[(f"{t}4", t), "roster"], traded.loc[("__live__", t), "roster"])  # next game
        assert np.isclose(traded.loc[(f"{t}0", t), "roster"], base.loc[(f"{t}0", t), "roster"])  # past games stay
    assert np.isclose(traded.loc[("__live__", "A"), "avail_delta"], 0.0, atol=1e-6)  # gone, not injured



def test_fill_minutes_takes_from_the_bench():
    f = PL.fill_minutes(np.array([0.8, 0.7, 0.6, 0.6, 0.5, 0.4, 0.3, 0.1, 0.8, 0.7]), 5.0)
    assert np.isclose(f.sum(), 5.0)
    assert np.allclose(f[:5], [0.8, 0.7, 0.6, 0.6, 0.5])  # starters keep their minutes
    assert f[7] == 0.0 and np.isclose(f[6], 0.0) and np.isclose(f[5], 0.3)
    short = PL.fill_minutes(np.array([0.8, 0.8, 0.8, 0.8]), 5.0)
    assert np.allclose(short, 1.0)  # capped at a full game


def test_player_who_played_for_both_teams_counts_once():
    games, pg, pri = _season()
    # player 1 played A's first two games, then B's last two (B's player 15 sat those)
    pg = pg[~((pg["pid"] == 1) & pg["muid"].isin(["A2", "A3"])) & ~((pg["pid"] == 15) & pg["muid"].isin(["B2", "B3"]))]
    extra = pd.DataFrame([{"season": 2027, "team": "B", "pid": 1, "muid": f"B{j}", "min": 40.0, "bpm": 8.0,
                           "obpm": 4.0, "dbpm": 4.0} for j in (2, 3)])
    pg = pd.concat([pg, extra], ignore_index=True)
    _, before = _run(games, pg, pri)
    assert 1 in set(before["A"]["pid"]) and 1 in set(before["B"]["pid"])
    _, live = _run(games, pg, pri, _rosters({"A": [2, 3, 4, 5], "B": [1, 11, 12, 13, 14, 15]}))
    assert 1 not in set(live["A"]["pid"])
    p1 = live["B"].set_index("pid").loc[1]
    assert p1["games"] == 4 and p1["minutes"] == 160  # his whole season
    assert np.isclose(p1["value"], (8.0 * PL.K_MIN + 8.0 * 160) / (PL.K_MIN + 160))
    # he played every game while on a team, so he counts as a full-time player
    assert np.isclose(p1["share"], 1.0)


def test_team_missing_from_rosters_is_left_alone():
    games, pg, pri = _season()
    base, _ = _run(games, pg, pri)
    out, live = _run(games, pg, pri, _rosters({"B": [11, 12, 13, 14, 15]}))
    pd.testing.assert_frame_equal(base, out)
    assert set(live["A"]["pid"]) == set(ROSTER["A"])


def test_waived_player_leaves():
    games, pg, pri = _season()
    _, live = _run(games, pg, pri, _rosters({"A": [2, 3, 4, 5], "B": ROSTER["B"]}))
    assert set(live["A"]["pid"]) == {2, 3, 4, 5}


def test_season_box_follows_todays_team():
    from hoop2vec.pipeline import _season_box
    box = pd.DataFrame({"team": ["Clippers", "Clippers", "Pelicans", "Nets"], "athlete_id": ["7", "8", "9", "9"],
                        "name": ["A", "B", "C", "C"], "g": [20, 20, 4, 22], "min": [600.0, 400.0, 120.0, 700.0],
                        "pts": [300, 100, 60, 400], "ts": [60.0, 50.0, 70.0, 50.0]})
    live = {"Nuggets": pd.DataFrame({"pid": [7]}), "Clippers": pd.DataFrame({"pid": [8]}),
            "Pelicans": pd.DataFrame({"pid": [9]})}
    out = _season_box(box, live).set_index("athlete_id")
    assert len(out) == 3
    assert out.loc["7", "team"] == "Nuggets"  # traded, hasn't played for Denver yet
    assert out.loc["9", "team"] == "Pelicans" and out.loc["9", "g"] == 26 and out.loc["9", "pts"] == 460
    assert np.isclose(out.loc["9", "ts"], (70 * 120 + 50 * 700) / 820)
