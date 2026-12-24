"""Box scores that can't be right get fixed, and ones that only look odd are left alone (boxes.py)."""
import numpy as np
import pandas as pd

from hoop2vec import boxes


def _season():
    """One game, 70-60. Each team has five players with the same line, and each team's line is their total."""
    games = pd.DataFrame({"game_id": ["g"], "home_id": ["1"], "home_score": [70], "away_id": ["2"], "away_score": [60]})
    lines = {"1": dict(fgm=5, fga=12, tpm=2, tpa=5, ftm=2, fta=3), "2": dict(fgm=5, fga=11, tpm=1, tpa=4, ftm=1, fta=2)}
    rest = dict(ast=3, stl=1, blk=1, pf=3, oreb=2, dreb=5, tov=2)
    P = pd.DataFrame([{"game_id": "g", "team_id": t, "athlete_id": f"{t}{i}", "min": 40.0, "pts": 14 if t == "1" else 12,
                       **line, **rest} for t, line in lines.items() for i in range(5)])
    T = P.groupby(["game_id", "team_id"], as_index=False)[boxes.STATS].sum()
    T["oreb"], T["dreb"], T["tov"] = T["oreb"] + 3, T["dreb"] + 2, T["tov"] + 1     # a team's own rebounds and turnovers
    T["reb"] = T["oreb"] + T["dreb"]
    return games, T.astype({c: float for c in [*boxes.STATS, "reb"]}), P


def test_right_box_scores_are_left_alone():
    games, T, P = _season()
    t, p, n = boxes.mend(games, T, P)
    assert n == 0 and t.equals(T) and p.equals(P)
    T.loc[0, "ast"] += boxes.SLACK      # scorers disagree by a few
    assert boxes.mend(games, T, P)[2] == 0


def test_a_blank_team_line_is_added_up_from_its_players():
    games, T, P = _season()
    blank = T.copy()
    blank.loc[1, [*boxes.STATS, "reb"]] = np.nan
    t, _, n = boxes.mend(games, blank, P)
    assert n == 1 and t.loc[1, "fga"] == 55 and t.loc[1, "reb"] == 35
    pd.testing.assert_series_equal(t.loc[0], T.loc[0])


def test_a_team_line_that_misses_its_score_is_replaced():
    games, T, P = _season()
    bad = T.copy()
    bad.loc[0, ["fgm", "tov"]] = [15.0, 61.0]
    t, _, n = boxes.mend(games, bad, P)
    assert n == 1 and t.loc[0, "fgm"] == 25 and t.loc[0, "tov"] == 10


def test_a_number_typed_over_another_keeps_its_last_two_digits():
    games, T, P = _season()
    typo = P.copy()
    typo.loc[0, "fga"] = 1012
    _, p, n = boxes.mend(games, T, typo)
    assert n == 1 and p.loc[0, "fga"] == 12


def test_a_box_score_with_missing_players_never_changes_the_team():
    games, T, P = _season()
    bad = T.copy()
    bad.loc[0, "tov"] = 61.0
    t, _, n = boxes.mend(games, bad, P.drop(index=0))       # four of the five players are listed
    assert n == 0 and t.equals(bad)
