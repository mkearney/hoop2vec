"""Games and rosters as the ratings read them: who counts, when, and what happens when a box score is missing."""
import datetime as dt

import numpy as np
import pandas as pd

from hoop2vec import espn_data, games as GM, ingest, players as PL
from hoop2vec.config import GAME_MINUTES
from hoop2vec.ratings import efficiency as EF, kalman as KAL
from hoop2vec.sources.espn import standings_entries


def test_forfeits_and_games_that_were_called_off():
    g = pd.DataFrame({"played": [True, True, False, False, False], "pts_a": [2, 71, 0, 0, 0], "pts_b": [0, 60, 0, 0, 0],
                      "date": pd.to_datetime(["2026-12-01", "2026-12-01", "2026-12-01", "2026-12-09", "2026-12-12"])})
    assert GM.forfeits(g).tolist() == [True, False, False, False, False]
    # yesterday's may still be going, and Saturday's hasn't started
    assert GM.called_off(g, dt.date(2026, 12, 10)).tolist() == [False, False, True, False, False]


def test_standings_by_division_keep_every_team():
    flat = {"standings": {"entries": ["a", "b"]}}
    split = {"children": [{"standings": {"entries": ["c"]}}, {"standings": {"entries": ["d", "e"]}}]}
    assert standings_entries(flat) == ["a", "b"] and standings_entries(split) == ["c", "d", "e"]


def test_only_a_season_in_one_city_is_a_bubble():
    n = espn_data.BUBBLE
    bubble = pd.DataFrame({"season": 2020, "city": "Orlando", "team_b": [f"T{i}" for i in range(n)], "loc": -1})
    usual = pd.DataFrame({"season": 2021, "city": "Los Angeles", "team_b": ["Lakers", "Clippers"] * n, "loc": -1})
    g = pd.concat([bubble, usual], ignore_index=True).assign(type="conf")
    assert espn_data.bubbles(g).tolist() == [True] * n + [False] * (2 * n)


def _games(poss):
    d = pd.date_range("2024-11-05", periods=len(poss), freq="3D")
    return pd.DataFrame({"game_id": [f"g{i}" for i in range(len(poss))], "season": 2025, "date": d, "home_id": "A",
                         "away_id": "B", "home_score": 80.0, "away_score": 60.0, "neutral": True, "poss": poss,
                         "minutes": float(GAME_MINUTES)})


def test_a_game_without_a_box_score_still_moves_the_ratings():
    known, blank = (KAL.RatingEngine(KAL.RatingParams()) for _ in range(2))
    a = known.run(_games([68.0, 68.0, 68.0]))
    b = blank.run(_games([68.0, np.nan, 68.0]))
    assert b["k_oA"].iloc[2] > b["k_oA"].iloc[1]                    # a 20-point win counts for something
    assert np.isclose(a["k_oA"].iloc[2], b["k_oA"].iloc[2], atol=0.2)
    assert b["k_tA"].iloc[2] == b["k_tA"].iloc[1]                   # but it says nothing about pace


def test_a_season_start_counts_players_once_they_show_up(monkeypatch):
    games = pd.DataFrame({"season": 2025, "gid": ["g1", "g2", "g3"],
                          "date": pd.to_datetime(["2024-11-05", "2024-11-08", "2024-11-12"])})
    game = lambda gid, pids, team="A": [dict(season=2025, team=team, muid=gid, pid=p, min=float(GAME_MINUTES)) for p in pids]  # noqa: E731
    pg = pd.DataFrame(game("g1", [1, 2]) + game("g2", [1, 2, 3, 4, 5]) + game("g3", [1, 2, 3, 6, 7]) + game("g1", [7], "B"))
    # g1 lists two of A's five players, so its first full box score is g2. Player 6 came later, and 7 played for B first.
    known = lambda: PL.rosters_known(pg, games).query("team == 'A'").set_index("pid")["since"].dt.day.to_dict()  # noqa: E731
    monkeypatch.setattr(PL, "LATE_ARRIVALS", True)
    assert known() == {1: 5, 2: 5, 3: 5, 4: 5, 5: 5, 6: 13}
    monkeypatch.setattr(PL, "LATE_ARRIVALS", False)
    assert known() == {1: 5, 2: 5, 3: 5, 4: 5, 5: 5}


def test_returning_minutes_and_roster_strength_grow_as_players_show_up():
    last = pd.DataFrame({"season": 2024, "team": ["A", "A", "B"], "pid": [1, 2, 3], "min": [60.0, 40.0, 100.0]})
    known = pd.DataFrame({"season": 2025, "team": "A", "pid": [1, 2, 3],
                          "since": pd.to_datetime(["2024-11-04", "2024-11-20", "2024-12-01"])})
    c = KAL.continuity(last, known)
    assert c["returning"].round(9).tolist() == [0.6, 1.0, 1.0] and c["transfer_in"].tolist() == [0.0, 0.0, 1.0]
    pri = pd.DataFrame({"season": 2025, "pid": [1, 2, 3], "prior_v": [0.0, 5.0, 9.0], "prior_o": 1.0, "prior_d": [0.0, 5.0, 9.0]})
    s = PL.start_strength(known, pri)
    assert s["since"].tolist() == known["since"].tolist() and np.allclose(s["roster_o"], 5.0)
    assert (s["roster_d"].diff().dropna() > 0).all()


def test_learning_about_a_season_start_late_ends_up_where_knowing_it_would_have():
    n = 8
    last = _games([68.0] * 3).assign(season=2024, date=lambda d: d["date"] - pd.DateOffset(years=1), game_id=["x1", "x2", "x3"])
    g = pd.concat([last, _games([68.0] * n).assign(away_id=[f"B{i}" for i in range(n)])], ignore_index=True)
    row = lambda o, since: dict(season=2025, team_id="A", since=pd.Timestamp(since), o=o, d=0.0)  # noqa: E731
    run = lambda *rows: KAL.RatingEngine(KAL.RatingParams(prior_w=1.0, cap=1e6)).run(g, prior=pd.DataFrame(rows))["k_oA"][3:]  # noqa: E731
    low, high = run(row(-4.0, "2024-11-05")), run(row(4.0, "2024-11-05"))
    late = run(row(-4.0, "2024-11-05"), row(4.0, g["date"].iloc[3 + 4]))
    assert np.allclose(late[:4], low[:4]) and np.allclose(late[4:], high[4:]) and (high - low > 0.5).all()


def test_players_missing_from_a_partial_box_score_werent_absent():
    n = 5
    games = pd.DataFrame({"season": 2025, "date": pd.date_range("2024-11-05", periods=n + 1, freq="2D"),
                          "gid": [f"g{j}" for j in range(n + 1)], "team_a": "A", "team_b": "Opp",
                          "played": [True] * n + [False], "minutes": 5.0 * GAME_MINUTES, "type": "reg"})
    pg = pd.DataFrame([dict(season=2025, team="A", pid=p, muid=f"g{j}", min=float(GAME_MINUTES), bpm=v, obpm=v, dbpm=0.0)
                       for p, v in zip(range(5), [9.0, 0, 0, 0, 0]) for j in range(n)])
    pri = pd.DataFrame({"season": 2025, "pid": range(5), "prior_v": 0.0, "prior_o": 0.0, "prior_d": 0.0, "inches": 78.0,
                        "experience": 3.0, "prev_team": "A"})
    run = lambda x: pd.DataFrame(PL._season_player_features(games, x, pri, {}, 2026)[0],  # noqa: E731
                                 columns=PL._PF_COLS).set_index(["gid", "team"])
    partial = pg[~((pg["muid"] == "g3") & (pg["pid"] < 3))]         # the star and two others aren't listed in g3
    full, part = run(pg), run(partial)
    assert full.loc[("g3", "A"), "avail_delta"] == part.loc[("g3", "A"), "avail_delta"] == 0
    assert part.loc[("g4", "A"), "avail_delta_pre"] == 0
    assert part.loc[("g4", "A"), "star"] > 0


def test_opening_day_ratings_are_last_years_level_plus_the_prior():
    teams = ["A", "B"]
    prior = pd.DataFrame({"team": teams} | {f"{s}_{x}": [2.0, -2.0] for s in EF.STATS for x in "od"})
    none = pd.DataFrame(columns=["season", "date", "gid", "team", "opp", "loc", "poss", *EF.STATS]).astype(
        {"date": "datetime64[ns]", "loc": float, "poss": float} | {s: float for s in EF.STATS})
    base = {s: 100.0 for s in EF.STATS} | {"hca": 1.5}
    day = EF.season_snapshots(none, teams, prior, [pd.Timestamp("2024-11-04")], base=base).set_index("team")
    assert day.loc["A", "eff_o"] == 102 and day.loc["B", "eff_o"] == 98 and day.loc["A", "hca"] == 1.5
    # a prior that changes on November 10, when more of A's roster is known
    prior = pd.concat([prior.assign(since=pd.Timestamp("2024-11-04")),
                       prior[prior["team"] == "A"].assign(eff_o=5.0, since=pd.Timestamp("2024-11-10"))])
    days = EF.season_snapshots(none, teams, prior, pd.to_datetime(["2024-11-09", "2024-11-10"]), base=base)
    assert days.loc[days["team"] == "A", "eff_o"].tolist() == [102, 105]
    assert days.loc[days["team"] == "B", "eff_o"].tolist() == [98, 98]


def test_games_stored_without_a_box_score_are_asked_for_again():
    t = pd.DataFrame({"game_id": [1, 1, 2, 2, 3, 3], "fga": [60, 55, np.nan, np.nan, 0, 0]})
    assert ingest._blank({"team_games": t}) == {"2", "3"} and ingest._blank({"team_games": None}) == set()
