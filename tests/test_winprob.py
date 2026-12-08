"""In-game win probability (hoop2vec/winprob.py): the game states it learns from (sources/pbp.py game_states), its
features, and the browser copy of each league's model (artifacts/<league>/live_model.json), which has to give the same
answers as the fitted model it came from."""
import json
import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from hoop2vec import winprob as W
from hoop2vec.config import ROOT
from hoop2vec.sources.pbp import game_states, possession_after

FIXTURE = Path(__file__).parent / "smoke" / "fixtures" / "nba_game.json"
LIVE_LEAGUES = ("nba", "mens", "womens")   # the tests run with any league set; each names the league it checks
H, A = "14", "27"


def play(typ, text="", team=None, scoring=False, shooting=False, q=1, clock="10:00", hs=0, as_=0):
    return {"type": {"text": typ}, "text": text, "team": {"id": team} if team else None, "scoringPlay": scoring,
            "shootingPlay": shooting, "period": {"number": q}, "clock": {"displayValue": clock},
            "homeScore": hs, "awayScore": as_}


def test_possession_follows_the_play():
    pa = lambda p, before=None: possession_after(p, before, H, A)  # noqa: E731
    assert pa(play("Jumpball", "X vs. Y (Z gains possession)", H)) == H
    assert pa(play("Jumpball", "Jump Ball won by Michigan", H)) == H                     # college: winner, then loser
    assert pa(play("Jumpball", "Jump Ball lost by Purdue", A)) == H
    assert pa(play("Jump Shot", "makes 3", A, scoring=True, shooting=True)) == H        # a make: the other team's ball
    assert pa(play("Jump Shot", "misses 3", A, shooting=True)) == A                       # a miss: loose until the rebound
    assert pa(play("Defensive Rebound", "rebound", H)) == H
    assert pa(play("Offensive Rebound", "rebound", A)) == A
    assert pa(play("Bad Pass\nTurnover", "bad pass\nturnover", H)) == A
    assert pa(play("Shooting Foul", "shooting foul", H)) == A
    assert pa(play("Offensive Foul", "offensive foul", A)) == H
    assert pa(play("Free Throw - 1 of 2", "makes free throw 1 of 2", A, scoring=True, shooting=True)) == A
    assert pa(play("Free Throw - 2 of 2", "makes free throw 2 of 2", A, scoring=True, shooting=True)) == H
    assert pa(play("Free Throw - 2 of 2", "misses free throw 2 of 2", A, shooting=True)) == A
    assert pa(play("Free Throw - Flagrant 2 of 2", "makes flagrant free throw 2 of 2", A, True, True)) == A
    assert pa(play("Free Throw - Technical", "makes technical free throw", A, True, True), H) == H
    assert pa(play("Full Timeout", "Heat Full timeout", H), A) == A
    assert pa(play("End Period", "End of the 1st Quarter"), A) == A


def test_states_collapse_by_clock_and_start_each_quarter_by_the_rules():
    plays = [play("Jumpball", "tip", H, q=1, clock="12:00"),
             play("Jump Shot", "makes", H, True, True, 1, "11:40", hs=2),
             play("Shooting Foul", "foul", H, q=1, clock="11:20", hs=2),
             play("Free Throw - 1 of 2", "makes free throw 1 of 2", A, True, True, 1, "11:20", hs=2, as_=1),
             play("Free Throw - 2 of 2", "makes free throw 2 of 2", A, True, True, 1, "11:20", hs=2, as_=2),
             play("End Period", "End", None, q=1, clock="0.0", hs=2, as_=2),
             play("Jump Shot", "misses", A, False, True, 2, "11:45", hs=2, as_=2)]
    S = game_states(plays, H, A, "g", league="nba")
    assert [(r["q"], r["clock"], r["hs"], r["as_"], r["poss"]) for r in S] == [
        (1, 720.0, 0, 0, 1),        # tip-off: the home team won the tip
        (1, 700.0, 2, 0, -1),
        (1, 680.0, 2, 2, 1),        # a foul and two free throws at 11:20 are one moment
        (2, 720.0, 2, 2, -1),       # the team that lost the opening tip has the ball in the second quarter
        (2, 705.0, 2, 2, -1)]


def test_college_states_run_by_halves_and_start_each_period_with_nobodys_ball():
    plays = [play("Jumpball", "Jump Ball won by Home", H, q=1, clock="20:00"),
             play("Jumpball", "Jump Ball lost by Away", A, q=1, clock="20:00"),
             play("JumpShot", "makes", H, True, True, 1, "19:40", hs=2),
             play("End Period", "End", None, q=1, clock="0:00", hs=2),
             play("JumpShot", "misses", A, False, True, 2, "19:45", hs=2),
             play("Defensive Rebound", "rebound", H, q=2, clock="19:42", hs=2),
             play("End Period", "End", None, q=2, clock="0:00", hs=2),
             play("JumpShot", "misses", A, False, True, 3, "4:30", hs=2)]
    S = game_states(plays, H, A, "g", league="mens")
    assert [(r["q"], r["clock"], r["poss"]) for r in S] == [
        (1, 1200.0, 1), (1, 1180.0, -1),
        (2, 1200.0, 0),             # the arrow: unknown until the half's first play
        (2, 1185.0, -1), (2, 1182.0, 1),
        (3, 300.0, 0), (3, 270.0, -1)]   # overtime
    W4 = game_states(plays[:4] + [play("JumpShot", "misses", A, False, True, 2, "9:45", hs=2)], H, A, "g", league="womens")
    assert [(r["q"], r["clock"], r["poss"]) for r in W4][-2:] == [(2, 600.0, 0), (2, 585.0, -1)]


def test_states_from_a_recorded_game():
    js = json.loads(FIXTURE.read_text())
    S = pd.DataFrame(game_states(js["plays"], H, A, js["header"]["id"], league="nba"))
    assert S["q"].is_monotonic_increasing
    assert (S.groupby("q")["clock"].diff().dropna() <= 0).all()
    assert (S[["hs", "as_"]].diff().dropna() >= 0).all().all()
    assert set(S["poss"]) <= {-1, 0, 1}
    assert (S["poss"] != 0).mean() > 0.95
    assert S.iloc[-1][["hs", "as_"]].tolist() == [62, 73]


def test_features_scale_the_lead_by_the_time_left():
    assert W.seconds_left([1, 2, 4, 5], [720, 720, 30, 300], league="nba").tolist() == [2880, 2160, 30, 300]
    assert W.seconds_left([1, 2, 3], [1200, 600, 300], league="mens").tolist() == [2400, 600, 300]   # halves, then OT
    assert W.seconds_left([1, 4, 5], [600, 30, 300], league="womens").tolist() == [2400, 30, 300]
    F = W.features([5, 5], [0, 0], [1, 4], [720, 60], [0, 0], 1, league="nba")
    assert F.loc[0, "z"] == pytest.approx(5.0) and F.loc[1, "z"] > F.loc[0, "z"]
    F = W.features([0], [6], [1], [720], [1], 0.5, league="nba")          # at tip-off the forecast counts in full
    assert F.loc[0, "z"] == pytest.approx(6.0) and F.loc[0, "poss_z"] == pytest.approx(W.POSS_PTS)
    assert list(F.columns) == W.FEATURES
    F = W.features([0, 0], [6, 6], [1, 3], [1200, 300], [0, 0], 1, league="mens")
    assert F.loc[0, "z"] == pytest.approx(6.0) and F[["ot"]].to_numpy().ravel().tolist() == [0, 1]


@pytest.fixture(scope="module", params=LIVE_LEAGUES)
def model(request):
    d = ROOT / "artifacts" / request.param
    spec, pkl = d / W.LIVE_PATH.name, d / W.WP_PATH.name
    if not (spec.exists() and pkl.exists()):
        pytest.skip(f"no trained win probability model for {request.param}")
    return request.param, json.loads(spec.read_text()), pickle.loads(pkl.read_bytes())


def _rows(n, rng, lg):
    reg, qlen, _ = W.clock_rules(lg)
    q = rng.integers(1, reg + 2, n)
    clock = np.where(q > reg, rng.uniform(0, W.OTLEN, n), rng.uniform(0, qlen, n))
    return W.features(rng.integers(-25, 26, n), rng.normal(0, 7, n), q, clock, rng.integers(-1, 2, n),
                      rng.choice([0.5, 1.0], n), league=lg)


def test_browser_copy_matches_the_fitted_model(model):
    lg, spec, wp = model
    reg, qlen, game = W.clock_rules(lg)
    assert spec["wp"]["features"] == W.FEATURES and spec["poss_pts"] == W.POSS_PTS and spec["game"] == game
    assert spec.get("periods", 4) == reg and spec.get("period", 720) == qlen   # the NBA copy predates these keys
    X = _rows(300, np.random.default_rng(0), lg)[W.FEATURES].to_numpy()
    want = W.predict(wp, X, spec["temp"])
    got = 1 / (1 + np.exp(-W.forest_predict(spec["wp"], X)))
    assert np.abs(got - want).max() < 1e-4


def test_temperature_finds_the_scale_that_was_applied():
    rng = np.random.default_rng(0)
    z = rng.normal(0, 2, 200_000)
    y = (rng.random(len(z)) < 1 / (1 + np.exp(-0.8 * z))).astype(float)
    assert abs(W.temperature(z, y) - 0.8) < 0.02
    # graded seasons use only earlier seasons' temperature; the first is left as is
    G = pd.DataFrame({"season": np.repeat([2016, 2017], len(z) // 2), "z": z, "y": y})
    p = W.tempered(G)
    first = (G["season"] == 2016).to_numpy()
    assert np.allclose(p[first], 1 / (1 + np.exp(-z[first])))
    assert np.allclose(p[~first], 1 / (1 + np.exp(-W.temperature(z[first], y[first]) * z[~first])))


def test_win_probability_rises_with_the_lead_and_the_ball(model):
    lg, _, wp = model
    reg = W.clock_rules(lg)[0]
    F = W.features([-6, 0, 6, 0, 0], [2] * 5, [reg] * 5, [90] * 5, [0, 0, 0, -1, 1], 1, league=lg)
    p = wp.predict_proba(F[W.FEATURES].to_numpy())[:, 1]
    assert p[0] < p[1] < p[2]
    assert p[3] <= p[1] <= p[4]


def test_pregame_margins_match_games_by_season_and_id(tmp_path, monkeypatch):
    """Men's game ids are the two teams and the date without the year, so the same id comes back in other seasons.
    Each game must get its own season's forecast."""
    from hoop2vec import config
    art, proc = tmp_path / "art", tmp_path / "proc"
    art.mkdir()
    proc.mkdir()
    pd.DataFrame({"season": [2019, 2023], "gid": ["DukeUNC3-9", "DukeUNC3-9"], "mu_blend": [4.0, -2.0]}).to_parquet(
        art / "backtest_games.parquet")
    pd.DataFrame({"season": [2019, 2023], "gid": ["DukeUNC3-9", "DukeUNC3-9"], "event_id": ["401", "402"],
                  "a_id": ["150", "150"]}).to_parquet(proc / "games.parquet")
    monkeypatch.setattr(W, "ARTIFACTS", art)
    monkeypatch.setattr(config, "PROC", proc)
    pre = W.pregame_margins()
    assert pre.loc["401", "mu_blend"] == 4.0 and pre.loc["402", "mu_blend"] == -2.0
