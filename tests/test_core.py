"""Fast checks of the properties the models rely on (run: python -m pytest -q)."""
import numpy as np
import pandas as pd
import torch

from hoop2vec import players as PL
from hoop2vec.model import linear as LIN
from hoop2vec.model.net import MatchupNet


def test_network_is_antisymmetric():
    torch.manual_seed(0)
    net = MatchupNet(d_team=12).eval()
    xa, xb = torch.randn(64, 12), torch.randn(64, 12)
    ctx = torch.randn(64, 7)
    mu_ab, s_ab = net(xa, xb, ctx)
    mu_ba, s_ba = net(xb, xa, MatchupNet.swap_ctx(ctx))
    assert torch.allclose(mu_ab, -mu_ba, atol=1e-5)
    assert torch.allclose(s_ab, s_ba, atol=1e-5)


def test_linear_model_is_antisymmetric():
    rng = np.random.default_rng(0)
    n = 2000
    X = pd.DataFrame({c: rng.normal(size=n) for c in LIN.CORE})
    X["poss"] = 68.0
    X["y"] = 3 * X["k_margin"] + 2 * X["loc"] + rng.normal(scale=10, size=n)
    m = LIN.GameModel(use_style=False).fit(X)
    flip = X.copy()
    for c in LIN.CORE:
        flip[c] = -flip[c]
    assert np.allclose(m.predict_mu(X), -m.predict_mu(flip))


def test_linear_model_reads_back_to_backs_and_models_saved_before_them():
    rng = np.random.default_rng(1)
    n = 3000
    rest = pd.DataFrame({"a_rest": rng.integers(1, 6, n), "b_rest": rng.integers(1, 6, n)}).astype(float)
    df = pd.DataFrame({"k_margin": rng.normal(scale=8, size=n), "a_adjem": 0.0, "b_adjem": 0.0, "loc": 0.0,
                       "a_dist": 0.0, "b_dist": 0.0, "a_avail_delta": 0.0, "b_avail_delta": 0.0, **rest})
    X = LIN.frame(df)
    assert set(X.loc[(df["a_rest"] == 1) & (df["b_rest"] > 1), "b2b"]) == {1.0}
    assert set(X.loc[(df["a_rest"] == 1) & (df["b_rest"] == 1), "b2b"]) == {0.0}
    X["y"] = X["k_margin"] - 2 * X["b2b"] + rng.normal(scale=6, size=n)
    m = LIN.GameModel(use_style=False).fit(X)
    assert -2.6 < m.coefficients()["b2b"] < -1.4
    # a model pickled before b2b existed has no core_ and six core columns: it still predicts from those
    old = LIN.GameModel(use_style=False)
    old.cols_, old.coef_, old.mu_, old.sd_, old.icpt_, old.s0_ = (
        [c for c in LIN.CORE if c != "b2b"], np.r_[1.0, 0, 0, 0, 0, 0], np.zeros(6), np.ones(6), 0.0, 10.0)
    assert np.allclose(old.predict_mu(X), X["k_margin"])


def test_near_home_share_moves_only_neutral_games_and_flips_with_the_teams(monkeypatch):
    from hoop2vec.model import train as TR
    from hoop2vec.model import venue
    km = np.array([[20, 1200], [1200, 20], [20, 25], [20, 1200], [np.nan, 1200]])  # A's and B's km to the venue
    df = pd.DataFrame({"loc": [0.0, 0.0, 0.0, 1.0, 0.0], "a_dist": np.log1p(km[:, 0]), "b_dist": np.log1p(km[:, 1]),
                       "is_ncaa": False, "is_conftourney": 0.0, "is_post": 0.0, "same_conf": 0.0, "day": 30.0})
    assert list(venue.near(df, 50)) == [1, -1, 0, 0, 0]  # both near, a true home game, or a missing distance: 0
    monkeypatch.setattr(venue, "PHI", 0.0)
    assert list(venue.site_loc(df)) == list(df["loc"])  # off: the site input is unchanged
    monkeypatch.setattr(venue, "PHI", 0.5)
    monkeypatch.setattr(venue, "KM", 50.0)
    assert list(venue.site_loc(df)) == [0.5, -0.5, 0.0, 1.0, 0.0]
    swap = df.assign(loc=-df["loc"], a_dist=df["b_dist"], b_dist=df["a_dist"])
    assert np.allclose(venue.site_loc(swap), -venue.site_loc(df))
    ctx = TR.ctx_matrix(df)
    assert list(ctx[:, 0]) == [0.5, -0.5, 0.0, 1.0, 0.0] and list(ctx[:, 1]) == [1, 1, 1, 0, 1]  # still neutral
    assert list(LIN.frame(df.assign(k_margin=0.0, a_adjem=0.0, b_adjem=0.0, a_rest=4.0, b_rest=4.0,
                                    a_avail_delta=0.0, b_avail_delta=0.0))["loc"]) == [0.5, -0.5, 0.0, 1.0, 0.0]


def test_network_inputs_add_the_back_to_back_flag_after_rest():
    from hoop2vec.features import TEAM_FEATS
    from hoop2vec.model import train as TR
    names = TR.input_names(True)
    assert len(names) == len(TEAM_FEATS) + 1 and names[names.index("rest") + 1] == "b2b"
    assert TR.input_names(False) == list(TEAM_FEATS)
    df = pd.DataFrame({f"a_{c}": 0.0 for c in TEAM_FEATS} | {"season": 2026}, index=range(3))
    df["a_rest"] = [1.0, 2.0, 12.0]
    sm = pd.DataFrame({c: [0.0] for c in TR.CENTER_SEASON}, index=[2026])
    x = TR.team_matrix(df, "a", sm, b2b=True)
    i = names.index("rest")
    assert x.shape[1] == len(names) and list(x[:, i]) == [1, 2, 10] and list(x[:, i + 1]) == [1, 0, 0]
    assert TR.team_matrix(df, "a", sm, b2b=False).shape[1] == len(TEAM_FEATS)
    # networks saved before the flag take one input fewer, and predictions follow their width
    assert TR.has_b2b([MatchupNet(len(names))]) and not TR.has_b2b([MatchupNet(len(TEAM_FEATS))])


def test_expected_shares_follow_prior_value():
    v = np.array([1.0, 5.0, -2.0, 3.0, 0.0, -4.0, 2.0, -1.0, 4.0])
    s = PL.expected_shares(v)
    assert abs(s.sum() - 5.0) < 1e-9
    order = np.argsort(-v)
    assert np.all(np.diff(s[order]) <= 1e-12)


def test_deleak_replaces_final_ratings_with_pregame():
    """Synthetic Torvik-like game values = raw + 0.5 own final + 0.5 opp final -> after de-leaking they track pre-game."""
    rng = np.random.default_rng(1)
    teams = [f"T{i}" for i in range(40)]
    fin = pd.Series(rng.normal(scale=8, size=40), index=teams)
    rows, pg = [], []
    for g in range(3000):
        a, b = rng.choice(40, 2, replace=False)
        ta, tb = teams[a], teams[b]
        pre_a, pre_b = fin[ta] + rng.normal(scale=4), fin[tb] + rng.normal(scale=4)
        pts_a, pts_b = 70 + rng.normal(scale=8), 70 + rng.normal(scale=8)
        gid = f"g{g}"
        rows.append(dict(gid=gid, season=2020, team_a=ta, team_b=tb, pts_a=pts_a, pts_b=pts_b, poss=70.0, played=True,
                         a_k_o=pre_a / 2, a_k_d=-pre_a / 2, b_k_o=pre_b / 2, b_k_d=-pre_b / 2, k_mu=100.0))
        for t, o, me, op in ((ta, tb, pts_a, pts_b), (tb, ta, pts_b, pts_a)):
            raw_o, raw_d = 100 * me / 70 - 100, 100 - 100 * op / 70
            for k in range(5):
                pg.append(dict(season=2020, muid=gid, team=t, pid=k, min=40.0,
                               obpm=(0.5 * raw_o + 0.25 * fin[t] + 0.25 * fin[o]) / 5,
                               dbpm=(0.5 * raw_d + 0.25 * fin[t] + 0.25 * fin[o]) / 5))
    games = pd.DataFrame(rows)
    kpre = games[["season", "gid", "a_k_o", "a_k_d", "b_k_o", "b_k_d", "k_mu"]]
    conf = pd.DataFrame({"season": 2020, "team": teams, "t_adjoe": 100 + fin.values / 2, "t_adjde": 100 - fin.values / 2})
    pg = pd.DataFrame(pg)
    out = PL.deleak_bpm(pg, games, kpre, conf)
    team = out.groupby(["muid", "team"])["obpm"].mean().reset_index().merge(games, left_on="muid", right_on="gid")
    own_fin = team["team"].map(fin).to_numpy()
    resid = team["obpm"].to_numpy()
    # after de-leaking, the game value should carry ~no weight on the team's own final rating beyond its pre-game one
    own_pre = np.where(team["team"] == team["team_a"], team["a_k_o"] * 2, team["b_k_o"] * 2)
    X = np.c_[np.ones(len(team)), own_pre, own_fin]
    b = np.linalg.lstsq(X, resid, rcond=None)[0]
    assert abs(b[2]) < 0.02 < abs(b[1])


def test_draft_probabilities_are_cumulative():
    """P(pick <= 5) <= P(pick <= 14) <= P(pick <= 30) <= P(pick <= 60) for every player."""
    from hoop2vec import prospects as PR
    rng = np.random.default_rng(2)
    n = 3000
    D = pd.DataFrame({c: rng.normal(size=n) for c in PR.FEATURES})
    score = D["r_bpm"] + 0.5 * D["rec"]
    pick = np.where(score > 2.2, np.ceil(rng.uniform(1, 60, n)), np.nan)
    D["pick_now"] = pick
    out = PR.DraftModel("logit").fit(D).predict(D)
    P = out[[f"p{k}" for k in PR.THRESHOLDS]].to_numpy()
    assert np.all(np.diff(P, axis=1) >= -1e-12)


def test_prospect_features_leave_seasons_without_shot_data_missing(monkeypatch):
    """Torvik has no shot locations before 2010, and ESPN seasons without play-by-play sum them to zero. Either way
    the rates stay missing instead of saying nobody shot at the rim."""
    from hoop2vec import prospects as PR
    monkeypatch.setattr(PR, "team_context", lambda seasons: pd.DataFrame(
        {"season": list(seasons), "team": "X", "team_em": 0.0, "conf_em": 0.0}))
    rng = np.random.default_rng(5)
    n = 40
    num = ["gp", "mpg", "twopa", "tpa", "tpm", "fta", "ftm", "ortg", "usg", "efg", "ts", "orb_pct", "drb_pct", "ast_pct",
           "to_pct", "blk_pct", "stl_pct", "ftr", "pfr", "bpm", "obpm", "dbpm", "gbpm", "porpag", "dporpag", "drtg",
           "ast_tov", "pts_pg", "trb_pg", "ast_pg", "stl_pg", "blk_pg", "min_pct", "rec_rank"]
    frames = []
    for s, shots in ((2009, np.nan), (2010, 0.0), (2011, None)):
        f = pd.DataFrame({c: rng.uniform(1, 30, n) for c in num})
        f = f.assign(season=s, pid=range(n), player="P", team="X", conf="C", cls="Fr", ht="6-6", role="Wing G",
                     dob="2003-01-01", pick=np.nan)
        for c in ("rim_a", "rim_m", "mid_a", "dunk_m"):
            f[c] = rng.uniform(1, 30, n) if shots is None else shots
        frames.append(f)
    X = PR.features(pd.concat(frames, ignore_index=True)).assign(season=lambda d: d["season"])
    for k in ("r_rim_rate", "r_rim_pct", "r_mid_rate", "r_dunk40"):
        by_season = X.groupby("season")[k].apply(lambda v: v.notna().mean())
        assert by_season[2009] == 0 and by_season[2010] == 0 and by_season[2011] == 1, k
    assert X["r_usg"].notna().all()


def test_sanitize_makes_json_safe():
    import json
    from hoop2vec.prospects import _sanitize
    x = _sanitize({"a": np.float64("nan"), "b": [np.int64(3), np.float32(1.23456)], "c": np.bool_(True)})
    assert json.loads(json.dumps(x, allow_nan=False)) == {"a": None, "b": [3, 1.2346], "c": True}


def test_translator_recovers_a_linear_mapping():
    """College features -> NBA profile: a clean linear signal should be recovered almost exactly."""
    from hoop2vec import comps as CP
    from hoop2vec.prospects import FEATURES
    rng = np.random.default_rng(3)
    n = 1500
    X = pd.DataFrame({c: rng.normal(size=n) for c in FEATURES})
    Y = pd.DataFrame({d: 2.0 * X[FEATURES[i]] + 10 + rng.normal(scale=0.1, size=n) for i, d in enumerate(CP.NBA_DIMS)})
    tm = CP.Translator(alpha=1.0).fit(X, Y)
    pred = tm.to_raw(tm.predict_z(X))
    for d in CP.NBA_DIMS:
        assert np.corrcoef(pred[d], Y[d])[0, 1] > 0.99


def test_league_relative_subtracts_the_minutes_weighted_league_average():
    from hoop2vec import comps as CP
    nba = pd.DataFrame({"season": [2020, 2020, 2021], "mp": [3000.0, 1000.0, 500.0], "pos": ["PG", "SF-PF", "C"],
                        **{d: [0.4, 0.2, 0.3] for d in CP.NBA_DIMS}})
    n = CP.league_relative(nba)
    # 2020 league average = (0.4 * 3000 + 0.2 * 1000) / 4000 = 0.35; 2021 has one player
    assert np.allclose(n[f"rel_{CP.NBA_DIMS[0]}"], [0.05, -0.15, 0.0])
    assert np.allclose(n["posn"], [1.0, 3.5, 5.0])


def test_era_center_reads_each_season_against_its_own_average():
    from hoop2vec import comps as CP
    from hoop2vec.prospects import FEATURES
    T = pd.DataFrame({c: [1.0, 3.0, 10.0, 14.0] for c in FEATURES})
    T["mpg"], T["season"] = 20.0, [2010, 2010, 2020, 2020]
    X = CP.era_center(T, CP.season_means(T))
    assert np.allclose(X["r_tpa40"], [-1.0, 1.0, -2.0, 2.0])
    assert np.allclose(X["mpg"], 0.0)


def test_plays_like_matches_style_not_the_shrunken_projection():
    """A ridge projection sits nearer the middle than real players. Matched as is, it lands on central (ordinary)
    players; StyleSpace rescales it to the spread of real profiles first, and finds the right player."""
    from hoop2vec import comps as CP
    rng = np.random.default_rng(4)
    n, k = 300, len(CP.NBA_DIMS)
    truth = rng.normal(size=(n, k))
    pool = pd.DataFrame(truth, columns=CP.REL).assign(posn=np.nan)
    shrunk = 0.5 * truth + rng.normal(scale=0.05, size=(n, k))

    class Projection:  # stands in for a fitted Translator: each player's projection is half their real profile
        def predict_z(self, X):
            return shrunk[X.index]

    sp = CP.StyleSpace(Projection(), pd.DataFrame(index=range(n)), pool)
    q = sp.query(shrunk)
    hits = np.mean([np.argmin(sp.dist(q[i], None)) == i for i in range(n)])
    as_is = [np.argmin(((truth[:, sp.idx] - shrunk[i, sp.idx]) ** 2).sum(1)) for i in range(n)]
    assert hits > 0.9
    assert np.mean(np.array(as_is) == np.arange(n)) < 0.6
    norm = np.linalg.norm(truth[:, sp.idx], axis=1)
    assert norm[as_is].mean() < norm.mean()  # the old way picked central players


def test_prior_learns_program_level_from_older_seasons(monkeypatch):
    from hoop2vec import features as F
    from hoop2vec.ratings import efficiency as EF
    rng = np.random.default_rng(1)
    n = 300
    teams = [f"t{i}" for i in range(n)]
    program = rng.normal(scale=6, size=n)  # lasts across seasons; each season adds its own noise
    final = {}
    for s in range(2010, 2021):
        df = pd.DataFrame({"team": teams})
        for st in EF.STATS:
            for side in ("o", "d"):
                df[f"{st}_{side}"] = rng.normal(size=n)
        df["eff_o"] = program + rng.normal(scale=4, size=n)
        final[s] = df
    roster0 = pd.DataFrame({"season": np.repeat(list(final), n), "team": teams * len(final),
                            "roster_o": rng.normal(size=n * len(final)), "roster_d": rng.normal(size=n * len(final))})
    past = {s: f for s, f in final.items() if s < 2020}
    err = {}
    for k in (1, 3):
        monkeypatch.setattr(F, "PRIOR_SEASONS", k)
        coefs = F.fit_priors(past, roster0)
        assert coefs["eff_o"]["cols"][:3] == ["prev_eff_o", "roster_o", "roster_d"]
        assert len(coefs["eff_o"]["cols"]) == 2 + k
        prior = F.make_prior(2020, final, roster0, coefs, teams)
        truth = final[2020]["eff_o"] - final[2020]["eff_o"].mean()
        err[k] = float(np.mean((prior["eff_o"] - truth) ** 2))
        if k == 3:  # the two older seasons carry real weight
            b = dict(zip(coefs["eff_o"]["cols"], coefs["eff_o"]["beta"]))
            assert b["prev2_eff_o"] > 0.15 and b["prev3_eff_o"] > 0.15
    assert err[3] < err[1]


def test_closing_lines_replace_opening_consensus():
    from hoop2vec import lines as L
    odds = {"items": [{"provider": {"name": "Opening"}, "spread": 4.0}, {"provider": {"name": "consensus"}, "spread": 4.0},
                      {"provider": {"name": "BOVADA.lv"}, "spread": -2.5}, {"provider": {"name": "5Dimes.eu"}, "spread": -2.0},
                      {"provider": {"name": "BETONLINE.ag"}, "spread": -2.5},
                      {"provider": {"name": "Caesars - Live Odds"}, "spread": 9.5}]}
    assert L.book_close(odds) == -2.5
    assert L.book_close({"items": [{"provider": {"name": "consensus"}, "spread": 3.0}]}) is None
    swapped = {"items": [{"provider": {"name": "Westgate"}, "spread": -14.0}, {"provider": {"name": "teamrankings"}, "spread": 14.0}]}
    assert L.book_close(swapped) is None
    lines = pd.DataFrame({"event_id": ["1", "2", "3"], "home_line": [4.0, -6.0, 18.0], "provider": "consensus"})
    out = L.apply_close(lines, pd.DataFrame({"event_id": ["1", "3"], "home_line": [-2.5, np.nan]}))
    assert out["home_line"].tolist()[:2] == [-2.5, -6.0] and np.isnan(out["home_line"].iloc[2])
    assert lines["home_line"].tolist() == [4.0, -6.0, 18.0]


def test_projected_total_counts_both_sides_and_is_symmetric():
    from hoop2vec.predict import projected_total
    df = pd.DataFrame({"a_eff_o": [120.0, 105.0], "a_eff_d": [95.0, 105.0], "a_adjt": [70.0, 68.0],
                       "b_eff_o": [95.0, 105.0], "b_eff_d": [110.0, 105.0], "b_adjt": [66.0, 68.0]})
    swap = df.rename(columns=lambda c: ("b" if c[0] == "a" else "a") + c[1:])
    t = projected_total(df, 105.0)
    assert np.allclose(t, projected_total(swap, 105.0))           # swapping the teams leaves the total alone
    assert np.isclose(t[1], 2 * 105.0 * 68 / 100)                  # two average teams: twice the league average
    assert np.isclose(t[0], ((120 + 110 - 105) + (95 + 95 - 105)) * 68 / 100)


def test_sportsbook_flag_leaves_out_rating_sites():
    from hoop2vec import lines as L
    assert [L.is_book(x) for x in ("DraftKings", "Draft Kings", "consensus", "teamrankings", "numberfire", "", None,
                                   np.nan, pd.NA)] == [True, True] + [False] * 7


def test_success_backtest_trains_only_on_classes_with_pro_results_in():
    """A class is a training class for draft year Y only once its whole pro outcome window was played by Y's draft."""
    from hoop2vec import prospects as P
    last = pd.Series(np.arange(2008, 2024))
    known = last[P.known_by(last, 2020)]
    assert known.max() == 2020 - P.OFFSET - P.WINDOW + 1 - P.OUTCOME_LAG
    assert not P.known_by(pd.Series([2019]), 2020).any()        # last year's class has no pro results yet


def test_kalman_shot_luck_discounts_only_the_defense():
    """shot_d moves the defensive update by the opponent's shot luck; games without it fall back to 3-point luck."""
    import pandas as pd

    from hoop2vec.ratings.kalman import RatingEngine, RatingParams

    g = pd.DataFrame({"game_id": ["g1"], "season": [2026], "date": pd.to_datetime(["2026-01-01"]),
                      "home_id": ["A"], "away_id": ["B"], "home_score": [110.0], "away_score": [100.0],
                      "neutral": [True], "poss": [100.0], "minutes": [48.0],
                      "home_sluck": [10.0], "away_sluck": [0.0]})
    e0, e1 = RatingEngine(RatingParams()), RatingEngine(RatingParams(shot_d=1.0))
    e0.run(g); e1.run(g.assign(home_sluck=[float("nan")]))
    assert e1.state["d"][1] == e0.state["d"][1]          # no shot data: same as without the setting
    e2 = RatingEngine(RatingParams(shot_d=1.0)); e2.run(g)
    assert e2.state["o"][0] == e0.state["o"][0]          # offense keeps its full result
    assert e2.state["d"][1] < e0.state["d"][1]           # B's defense is blamed less for A's hot shooting


def test_display_values_swap_box_for_lineup_values(monkeypatch):
    """The site's men's values replace this season's box plus/minus with the lineup-fitted value, under the same
    prior and prior weight; players without a lineup value, and the forecast frames, are left as they were."""
    from hoop2vec import lineup_values as LV
    lp = pd.DataFrame({"pid": [1, 2], "value": [1.0, -1.0], "o_value": [0.5, -0.5], "d_value": [0.5, -0.5],
                       "minutes": [300.0, 300.0], "prior": [2.0, 0.0], "prior_o": [1.0, 0.0], "prior_d": [1.0, 0.0],
                       "k": [300.0, 300.0]})
    monkeypatch.setattr(LV, "current_values", lambda *a: pd.DataFrame(
        {"pid": [1], "l_obpm": [4.0], "l_dbpm": [2.0], "l_poss": [500.0]}))
    live = {"A": lp}
    shown = PL.display_values(live, 2027, None, None)
    a = shown["A"].set_index("pid")
    assert a.at[1, "value"] == (2.0 * 300 + 300 * 6.0) / 600
    assert a.at[1, "o_value"] == (1.0 * 300 + 300 * 4.0) / 600
    assert a.at[2, "value"] == -1.0
    assert live["A"].at[0, "value"] == 1.0


def test_lineup_blend_moves_off_the_box_prior_only_with_lineup_evidence():
    from hoop2vec import rapm as RP
    rng = np.random.default_rng(0)
    pool = [str(i) for i in range(20)]
    true_d = {p: 0.0 for p in pool}
    true_d["0"] = 4.0                    # a defender the box score doesn't see
    rows = []
    for _ in range(20000):
        five = rng.choice(pool, 5, replace=False)
        d = sum(true_d[p] for p in five)
        rows.append({"lineup": "|".join(sorted(five)), "off_poss": 5.0, "def_poss": 5.0,
                     "pts_for": 5.5, "pts_against": 5.0 * (1.10 - d / 100) + rng.normal(0, 0.5)})
    L = pd.DataFrame(rows).assign(mu=100.0, mo=0.0, md=0.0, opp_o=0.0, opp_d=0.0, home=0.0)
    prior = pd.DataFrame({"o": 0.0, "d": 0.0}, index=pool)
    strong = RP.fit_blend(L, prior, lam=1e9)
    assert np.allclose(strong["d"], 0.0, atol=1e-3)               # an endless pull leaves the box value
    fit = RP.fit_blend(L, prior, lam=2000.0)
    assert fit.loc["0", "d"] > 2.0                                # lineups lift the hidden defender
    assert abs(fit["d"].drop("0")).max() < 1.0
    shifted = RP.fit_blend(L.assign(pts_against=L["pts_against"] + 0.5), prior, lam=2000.0)
    assert np.allclose(shifted["d"], fit["d"], atol=1e-6)         # a level shift goes to the intercept


def test_play_credit_moves_value_between_teammates(monkeypatch):
    from hoop2vec import rapm as RP
    from hoop2vec import wpa as W
    pb = pd.DataFrame({"season": 2026, "game_id": ["7"] * 4 + ["8"] * 2, "athlete_id": ["1", "2", "3", "4", "1", "3"],
                       "on_poss": [100.0, 50.0, 100.0, 50.0, 100.0, 100.0]})
    credit = pd.DataFrame({"season": 2026, "game_id": 7, "athlete_id": [1, 2, 3], "off": [6.0, 1.0, 2.0],
                           "def": [1.0, 0.0, 1.0]})
    monkeypatch.setattr(W, "play_credit", lambda seasons: credit)
    monkeypatch.setattr(RP, "PLAY_CREDIT", 1.0)
    c = RP.play_credit(pb)
    assert c["c_o"].tolist() == [6.0, 1.0, 2.0, 0.0, 0.0, 0.0]        # nothing for player 4, who made no plays
    assert c["c_poss"].tolist() == [100.0, 50.0, 100.0, 50.0, 0.0, 0.0]   # game 8 has no play-by-play
    pb = pb.join(c)
    r = RP.credit_rates(pb)
    assert np.allclose(r["o"], [6 - 3, 2 - 3, 2 - 3, 0 - 3])           # per 100, above the average player's 9 in 300
    w = pb.groupby("athlete_id")["c_poss"].sum()
    assert np.allclose([(r[k] * w).sum() for k in ("o", "d")], 0)


def test_college_play_credit_keeps_team_totals(monkeypatch):
    from hoop2vec import espn_data as E
    from hoop2vec import wpa as W
    pb = pd.DataFrame({"season": 2026, "muid": ["E1"] * 3 + ["E2"] * 2, "team": "A", "game_id": ["1"] * 3 + ["2"] * 2,
                       "min": [40.0, 20.0, 20.0, 30.0, 10.0], "obpm": [8.0, 2.0, -4.0, 1.0, 3.0], "dbpm": 1.0})
    pb["w"] = pb["min"] / pb.groupby("muid")["min"].transform("sum")
    credit = pd.DataFrame({"off": [0.0, 3.0, 0.0, np.nan, np.nan], "def": [0.0] * 3 + [np.nan] * 2})
    monkeypatch.setattr(W, "box_credit", lambda p: credit)
    monkeypatch.setattr(E, "BOX_SHARE", 0.5)
    was = pb.copy()
    E._add_play_credit(pb, pd.DataFrame({"gid": ["E1", "E2"], "poss": 80.0}))
    total = lambda d, c: (d[c] * d["w"]).groupby(d["muid"]).sum()  # noqa: E731
    assert np.allclose(total(pb, "obpm"), total(was, "obpm")) and np.allclose(pb["dbpm"], 1.0)
    # half the box value, 3 points in 40 possessions for the second player, and 2 back for each to keep the total
    per100 = 100 * 3 / (20 / E.GAME_MINUTES * 80)
    back = 0.5 * 3.5 - per100 * 0.25
    assert np.allclose(pb["obpm"][:3], [4 + back, 1 + per100 + back, -2 + back])
    assert pb["obpm"][3:].tolist() == [1.0, 3.0]                       # no play-by-play, no change
    assert np.allclose(pb["bpm"], pb["obpm"] + pb["dbpm"])
