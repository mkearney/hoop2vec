"""The draft, success, and pro comps models (prospects.py, comps.py): what goes in, and that nothing from after a draft
reaches that draft's forecasts."""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import comps as CP
from hoop2vec import prospects as P

NUM = ["gp", "mpg", "twopa", "tpa", "tpm", "fta", "ftm", "ortg", "usg", "efg", "ts", "orb_pct", "drb_pct", "ast_pct",
       "to_pct", "blk_pct", "stl_pct", "ftr", "pfr", "bpm", "obpm", "dbpm", "gbpm", "porpag", "dporpag", "drtg", "ast_tov",
       "pts_pg", "trb_pg", "ast_pg", "stl_pg", "blk_pg", "min_pct", "rec_rank", "rim_a", "rim_m", "mid_a", "dunk_m"]
CLS = ["Fr", "So", "Jr", "Sr"]


def row(pid, season, player, team="Ohio St.", cls="Fr", dob="2003-01-01", pick=np.nan, **k):
    return {"pid": pid, "season": season, "player": player, "team": team, "cls": cls, "dob": dob, "pick": pick,
            **{"ht": "6-6", "role": "Wing G", "conf": "B10"}, **k}


def draft(*picks):
    return pd.DataFrame(picks, columns=["year", "pick", "name", "bbref_id", "college"])


# ------------------------------------------------------------------ the college table
def test_placeholder_birthdays_count_as_unknown():
    """The source writes October 15 when it doesn't know a birthday. Read as real ages, those made this season's
    freshmen look a year younger than they are."""
    c = pd.DataFrame([row(1, 2027, "A", dob="2007-10-15"), row(2, 2027, "B", dob="2007-10-16"),
                      row(3, 2027, "C", cls="Sr", dob="2008-01-20"), row(4, 2027, "D", dob=None)])
    assert P.birthdays(c).notna().tolist() == [False, True, False, False]


def test_unknown_ages_are_the_usual_one_and_spread_out_for_training(monkeypatch):
    if P.WOMENS:
        pytest.skip("the women's data has no birthdays")
    monkeypatch.setattr(P, "team_context", lambda s: pd.DataFrame({"season": list(s), "team": "Ohio St.", "team_em": 0.0, "conf_em": 0.0}))
    rng = np.random.default_rng(0)
    c = pd.DataFrame([row(i, 2020, f"P{i}", dob="2000-10-15" if i % 2 else f"2000-{1 + i % 9:02d}-03") for i in range(200)])
    c = P.attach_picks(c.assign(**{k: rng.uniform(1, 30, 200) for k in NUM}), draft())
    X = P.features(c)
    assert X["age_known"].tolist() == [i % 2 == 0 for i in X["pid"]]
    assert (X.loc[~X["age_known"], "age"] == P.USUAL_AGE[1]).all()
    spread = P._spread_ages(X, 0)
    assert spread.loc[~X["age_known"], "age"].isin(X.loc[X["age_known"], "age"]).all()       # no spike left to spot
    assert spread.loc[X["age_known"], "age"].equals(X.loc[X["age_known"], "age"])


def test_a_year_out_keeps_the_season_before_it(monkeypatch):
    monkeypatch.setattr(P, "team_context", lambda s: pd.DataFrame({"season": list(s), "team": "Ohio St.", "team_em": 0.0, "conf_em": 0.0}))
    c = pd.DataFrame([row(1, 2020, "Hurt In 2021"), row(1, 2022, "Hurt In 2021", cls="So"), row(2, 2021, "Always There"),
                      row(2, 2022, "Always There", cls="So")])
    c = P.attach_picks(c.assign(**{k: np.arange(1.0, 5) for k in NUM}), draft())
    X = P.features(c).set_index(["pid", "season"])
    assert X["prev_bpm"].isna().tolist() == [True, False, True, False]
    assert X.loc[(1, 2022), "prev_bpm"] == X.loc[(1, 2020), "r_bpm"]


def test_a_new_id_for_a_returning_player_joins_the_old_one():
    c = pd.DataFrame([row(1, 2024, "Al Jones"), row(2, 2025, "Al Jones", cls="So"),                        # same team
                      row(3, 2024, "Bo Smith"), row(4, 2025, "Bo Smith", team="Duke", cls="So"),           # same birthday
                      row(5, 2024, "Cy Young", cls="Sr"), row(6, 2025, "Cy Young"),                        # a new freshman
                      row(7, 2024, "Di Lee", dob="2003-10-15"), row(8, 2025, "Di Lee", team="Duke", cls="So", dob="2003-10-15")])
    assert P.join_split_ids(c)["pid"].tolist() == [2, 2, 4, 4, 5, 6, 7, 8]


def test_picks_come_from_the_real_draft():
    c = pd.DataFrame([
        row(1, 2020, "Jalen Johnson", team="Duke"), row(2, 2020, "Jalen Johnson", team="Wake Forest"),     # namesakes
        row(3, 2020, "Lazaria Spearman", team="Tennessee"),                                               # goes by another name
        row(4, 2019, "Left Early", team="USC"),                                                           # drafted a year later
        row(5, 2020, "Came Back", team="Purdue"), row(5, 2021, "Came Back", team="Kansas"),               # picked, then returned
        row(6, 2021, "New Kid", team="Duke", pick=12.0)])                                                 # no results for 2021 yet
    dr = draft((2020, 20, "Jalen Johnson", "johnsja05", "Duke"), (2020, 31, "Zee Spearman", "spearze01", "Tennessee"),
               (2020, 38, "Left Early", "earlyle01", "USC"), (2020, 59, "Came Back", None, "Purdue"),
               (2020, 1, "Someone Abroad", "abroaso01", ""))
    out = P.attach_picks(c, dr)
    got = out.set_index(["pid", "season"])[["pick", "draft_year"]]
    assert got.loc[(1, 2020)].tolist() == [20, 2020] and got.loc[(2, 2020)].isna().all()
    assert got.loc[(3, 2020)].tolist() == [31, 2020]
    assert got.loc[(4, 2019)].tolist() == [38, 2020]                # not a pick of the 2019 draft
    assert got.loc[(5, 2021)].tolist() == [59, 2020]                # not a pick of the 2021 draft, and not on its board
    assert got.loc[(6, 2021)].tolist() == [12, 2021]                # until then, the source's own pick
    assert dict(out.attrs["link"].to_numpy()) == {1: "johnsja05", 3: "spearze01", 4: "earlyle01"}


def test_picks_dont_go_to_the_wrong_player():
    c = pd.DataFrame([row(1, 2020, "Jeffery Taylor", team="Vanderbilt", cls="Sr"), row(2, 2020, "Tyshawn Taylor", team="Kansas", cls="Sr"),
                      row(3, 2018, "Malachi Flynn", team="Washington St.", pick=29.0),       # his 2020 pick, on a 2018 season
                      row(3, 2020, "Malachi Flynn", team="San Diego St.", cls="Jr", pick=29.0)])
    dr = draft((2018, 29, "Someone Else", "elseso01", ""), (2020, 29, "Malachi Flynn", "flynnma01", "San Diego State"),
               (2020, 31, "Jeff Taylor", "tayloje03", "Vanderbilt"), (2020, 41, "Tyshawn Taylor", "taylotr02", "Kansas"))
    out = P.attach_picks(c, dr)
    assert dict(out.attrs["link"].to_numpy()) == {1: "tayloje03", 2: "taylotr02", 3: "flynnma01"}
    assert out["pick"].tolist() == [31, 41, 29, 29] and (out["draft_year"] == 2020).all()


def test_nba_careers_match_on_debut_birthday_and_college():
    col = pd.DataFrame([row(1, 2008, "Kevin Love", team="UCLA", dob="1988-10-15"), row(2, 2010, "Ishmael Smith", team="Wake Forest", cls="Sr", dob="1988-10-15"),
                        row(3, 2010, "Chris Johnson", team="LSU", dob="1985-07-15", cls="Sr"), row(4, 2008, "Joe Smith", team="Rice", dob="1988-02-01")])
    nba = pd.DataFrame([(2009, "loveke01", "Kevin Love", 20), (2009, "smithjo03", "Joe Smith", 33), (2011, "smithis01", "Ish Smith", 22),
                        (2013, "johnsch05", "Chris Johnson", 22)], columns=["season", "bbref_id", "name", "age"])
    who = pd.DataFrame([("loveke01", 2009, "1988-09-07", "UCLA"), ("smithis01", 2011, "1988-07-05", "Wake Forest"),
                        ("johnsch05", 2013, "1990-04-29", "Dayton")], columns=["bbref_id", "first", "born", "colleges"])
    who["born"] = pd.to_datetime(who["born"])
    if P.WOMENS:
        pytest.skip("men's rules")
    # Love debuted in the data's first season, Smith goes by Ish, and the others share names with other players
    assert dict(P.match_nba(col, nba, who).to_numpy()) == {1: "loveke01", 2: "smithis01"}
    assert dict(P.match_nba(col, nba).to_numpy()) == {3: "johnsch05"} or P.match_nba(col, nba).empty


def test_back_in_college_after_years_away_isnt_a_miss_in_the_pros(monkeypatch):
    now = P.current_season()
    c = pd.DataFrame([row(1, now - 7, "Gone"), row(2, now - 7, "Came Back"), row(2, now, "Came Back", cls="So")])
    c = P.attach_picks(c.assign(**{k: 10.0 for k in NUM}), draft())
    nba = pd.DataFrame([(s, "someone01", "Someone Else", 25) for s in range(now - 8, now)], columns=["season", "bbref_id", "name", "age"])
    nba = nba.assign(mp=100.0, ws=1.0, vorp=0.0, bpm=0.0, g=10)
    who = pd.DataFrame({"bbref_id": ["someone01"], "first": [now - 8], "born": pd.to_datetime(["1990-01-01"]), "colleges": [""]})
    ctx = pd.DataFrame({"season": [now], "team": "Ohio St.", "team_em": 0.0, "conf_em": 0.0})
    for name, out in [("college", c), ("nba_seasons", nba), ("pro_players", who), ("team_context", ctx)]:
        monkeypatch.setattr(P, name, lambda *a, out=out, **k: out)
    T = P.build_table()[0]
    assert P.success_rows(T)["pid"].tolist() == [1]


# ------------------------------------------------------------------ the draft model
def classes(seasons, n=400, seed=0):
    """Made-up prospect rows: the best scores each season get drafted."""
    rng, out = np.random.default_rng(seed), []
    for s in seasons:
        D = pd.DataFrame({c: rng.normal(size=n) for c in P.FEATURES}).assign(season=s, pid=1000 * s + np.arange(n))
        D["cls_n"], D["age_known"] = rng.integers(1, 5, n), rng.random(n) > 0.3
        order = (D["r_bpm"] + 0.5 * D["ht"] + rng.normal(0, 0.5, n)).rank(ascending=False)
        out.append(D.assign(pick_now=order.where(order <= 40), last=s))
    return pd.concat(out, ignore_index=True)


def test_draft_chances_nest_and_add_up_to_a_usual_draft(monkeypatch):
    monkeypatch.setattr(P, "TREE_FITS", 2)    # enough to average, and quick
    D = classes(range(2012, 2018))
    now = D[D["season"] == 2017].drop(columns="pick_now")
    model = P.DraftModel().fit(D[D["season"] < 2017])
    out = model.predict(now)
    p = out[[f"p{k}" for k in P.THRESHOLDS]].to_numpy()
    assert (np.diff(p, axis=1) >= -1e-12).all()
    assert np.allclose(p.sum(0), [min(k, 40) for k in P.THRESHOLDS], atol=1e-6)
    # an odd season doesn't change that, and neither does one wild stat
    wild = now.assign(r_bpm=now["r_bpm"] - 2)
    wild.loc[wild.index[0], "r_ftr"] = 1e4
    q = model.predict(wild)
    assert abs(q[P.K_LOT].sum() - P.THRESHOLDS[1]) < 1e-6
    assert abs(q.iloc[0][P.K_LOT] - out.iloc[0][P.K_LOT]) < 0.9


# ------------------------------------------------------------------ nothing from after a draft reaches its forecast
def test_comps_test_uses_only_pro_seasons_played_by_the_draft():
    """Changing what happened in the pros after a draft can't change what the comps test projected at that draft."""
    rng, seasons = np.random.default_rng(1), range(2009, 2020)
    T = classes(seasons, n=60, seed=3).assign(final=True, mpg=20.0, role=None, team="X")
    T["bbref_id"] = "b" + T["pid"].astype(str)
    link, last = T[["pid", "bbref_id"]], T.set_index("pid")["season"]
    nba = []
    for r in T.itertuples():
        for s in range(r.season + P.OFFSET, r.season + P.OFFSET + P.WINDOW):
            nba.append({"season": s, "bbref_id": r.bbref_id, "name": r.bbref_id, "pos": "SF", "mp": 900.0, "ws": 1.0,
                        **{d: 0.2 + 0.05 * r.r_bpm + rng.normal(0, 0.05) for d in CP.NBA_DIMS}})
    nba = pd.DataFrame(nba)
    seen, fit = [], CP.Translator.fit
    test_class = 2016

    def watch(self, X, Y):
        seen.append((int(X["season"].max()), len(X), float(Y.to_numpy().sum())))
        return fit(self, X, Y)

    def run(n):
        seen.clear()
        with pytest.MonkeyPatch.context() as m:
            m.setattr(CP.Translator, "fit", watch)
            CP.validate(T[T["season"] <= test_class], n, link, last[last <= test_class], first=test_class)
        return seen[-1]

    later = nba["season"] + P.OUTCOME_LAG > test_class
    assert later.any()
    changed = nba.copy()
    changed.loc[later, CP.NBA_DIMS] *= 3.0
    assert run(nba) == run(changed)
    assert run(nba)[0] < test_class
