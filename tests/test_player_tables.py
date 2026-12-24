"""Heights, classes, and career years from ESPN's player pages (espn_data.py)."""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import espn_data as E


def rows(*r):
    return pd.DataFrame(r, columns=["pid", "season"]).assign(athlete_id=lambda d: d["pid"].astype(str))


def test_career_years_count_seasons_played():
    """ESPN's years of experience are 0 for a rookie and 2 a season later, so most veterans came out a year too old."""
    p = rows((1, 2008), (1, 2008), (1, 2009), (2, 2008), (2, 2010), (3, 2010), (3, 2011))
    vets = pd.DataFrame({"pid": [1], "name": ["Old Pro"], "first": [2004]})
    # 1 had played four seasons before the data starts, 2 missed a season, and 3 came in with the 2010 class
    assert E.career_years(p, vets).tolist() == ["5", "5", "6", "R", "2", "R", "2"]


def test_college_classes_count_back_from_when_the_page_was_read():
    p = rows((1, 2025), (1, 2026), (1, 2027), (2, 2023), (2, 2024), (3, 2027), (4, 2027))
    ath = pd.DataFrame({"exp": [3.0, 4.0, 1.0, np.nan], "asof": [2027.0, 2027.0, 2026.0, 2027.0]}, index=["1", "2", "3", "4"])
    # 1 is a junior now, 2 was a senior when they left in 2024, and 3's page is a year old
    assert E.college_classes(p, ath).tolist()[:6] == ["Fr", "So", "Jr", "Jr", "Sr", "So"]
    assert E.college_classes(p, ath).isna().tolist() == [False] * 6 + [True]


def test_this_seasons_college_pages_are_read_again_each_season(monkeypatch, tmp_path):
    f, asked = tmp_path / "athletes.parquet", []
    pd.DataFrame({"athlete_id": ["1", "2"], "height": [70.0, 72.0], "exp": [1.0, 3.0], "pos": ["G", "F"]}).to_parquet(f)
    monkeypatch.setattr(E, "ATHLETES", f)
    monkeypatch.setattr(E, "HIST", tmp_path)

    class Page:
        def __init__(self, a):
            self.a = a

        def json(self):
            return {"height": 71, "experience": {"years": 2}, "position": {"abbreviation": "G"}}

    def get(url, **k):
        a = url.rsplit("/", 1)[1]
        asked.append(a)
        if a == "9":
            raise OSError("no page")
        return Page(a)
    monkeypatch.setattr(E, "get", get)
    monkeypatch.setattr(E, "current_season", lambda: 2027)
    assert E.athletes(["1", "2"], now=["1"])["exp"].tolist() == [1.0, 3.0] and not asked   # read this season
    monkeypatch.setattr(E, "current_season", lambda: 2028)
    a = E.athletes(["1", "2", "3"], now=["1"])
    assert sorted(asked) == ["1", "3"]                    # 2 has left, so their page can't change
    assert a.loc["1", ["exp", "asof"]].tolist() == [2.0, 2028.0] and a.loc["2", "exp"] == 3.0
    asked.clear()
    E.athletes(["1", "2", "3"], now=["1", "3"])
    assert not asked


def test_short_players_keep_their_heights():
    """Women's players under 5'6" had blank heights in the draft model, and so did the NBA's Earl Boykins."""
    from hoop2vec import prospects as P
    lo, hi = E.HT_RANGE
    assert lo <= 63 and hi >= 84
    assert P.HT_RANGE[0] <= (62 if P.WOMENS else 66)


def test_a_year_out_doesnt_make_a_player_a_newcomer():
    """JuJu Watkins and Tyrese Haliburton each missed a whole season, then came back with a newcomer's starting value."""
    from hoop2vec import players as PL
    star = dict(pid=1, team="A", bpm=9.0, obpm=6.0, dbpm=3.0, mpg=34.0, gp=33, cls="So")
    ps = pd.DataFrame([{**star, "season": 2020, "cls": "Fr", "bpm": 5.0}, {**star, "season": 2021},
                       {**star, "season": 2022, "pid": 2}, {**star, "season": 2023, "team": "B"}]).assign(rec_rank=np.nan)
    pg = pd.DataFrame([(2023, 1, "B"), (2023, 2, "A"), (2023, 3, "A")], columns=["season", "pid", "team"])
    p = PL.player_priors(ps, pg.assign(cls="Sr", inches=74.0)).set_index("pid")
    assert p.loc[1, "prior_v"] == p.loc[2, "prior_v"] > 6       # the same season, a year earlier
    assert p.loc[1, "prev_team"] == "A" and p.loc[1, "p_mins"] == 34 * 33
    assert p.loc[3, "prior_v"] < 0 and pd.isna(p.loc[3, "prev_team"])


def test_the_best_recruits_start_above_the_line_for_the_rest():
    """A straight line through every recruiting score started the top few men's recruits almost three points too low."""
    from hoop2vec import players as PL
    cur, value = PL.current_season(), lambda x: 0.05 * x - 5 + np.clip(x - PL.REC_BEND, 0, None)
    old = pd.DataFrame([dict(season=s, pid=1000 * (cur - s) + x, rec_rank=float(x)) for s in range(cur - 3, cur) for x in range(101)])
    old = old.assign(bpm=value(old["rec_rank"]), team="A", mpg=30.0, gp=30, cls="Fr").assign(obpm=lambda d: d["bpm"], dbpm=0.0)
    now = pd.DataFrame({"season": cur, "pid": [1, 2, 3], "rec_rank": [60.0, 95.0, 99.0], "team": "A"})
    p = PL.player_priors(pd.concat([old, now]), pd.concat([old, now])[["season", "pid", "team"]].assign(cls="Fr", inches=78.0))
    assert p[p["season"] == cur].sort_values("pid")["prior_v"].tolist() == pytest.approx(value(now["rec_rank"]).tolist())


def test_a_college_newcomers_value_starts_from_the_team_they_joined():
    """Past newcomers did better on good teams, so the site's Value starts there. The forecasts keep one start for all."""
    from hoop2vec import players as PL
    if not PL.NEWCOMER_LINE:
        pytest.skip("college only")
    cur = PL.current_season()
    old = pd.DataFrame([dict(season=s, pid=100 * (cur - s) + 10 * t + i, team=f"T{t}", bpm=t - 5.0)
                        for s in range(cur - 3, cur) for t in range(10) for i in range(8)])
    old = old.assign(obpm=old["bpm"] / 2, dbpm=old["bpm"] / 2, mpg=30.0, gp=30, cls="Fr", rec_rank=np.nan)
    now = pd.DataFrame([(1, "T9"), (2, "T9"), (3, "T0"), (4, "New to Division I"), (190, "T9")], columns=["pid", "team"])
    pri = PL.player_priors(old, pd.concat([old[["season", "pid", "team"]], now.assign(season=cur)]).assign(cls="Fr", inches=72.0))
    p = pri[pri["season"] == cur].set_index("pid")
    assert (p.loc[[1, 2, 3, 4], "prior_v"] == -4.5).all()
    assert p.loc[[1, 2, 3, 4], "show_v"].tolist() == pytest.approx([4, 4, -5, PL.NEW_TEAM / 5])
    assert p.loc[190, "show_v"] == p.loc[190, "prior_v"]            # played last season

    lp = pd.DataFrame({"pid": [1, 2, 190], "minutes": [300.0, 50.0, 300.0], "team_games": 10, "k": 300.0,
                       "prior": p.loc[[1, 2, 190], "prior_v"].to_numpy(), "value": [0.0, -4.0, 5.0]})
    lp = lp.assign(prior_o=0.6 * lp["prior"], prior_d=0.4 * lp["prior"], o_value=0.6 * lp["value"], d_value=0.4 * lp["value"])
    before = lp.copy()
    v = PL.newcomer_values({"T9": lp}, cur, pri)["T9"]
    # 1 plays 30 minutes a game and is half prior. 2 plays 5, so half the difference counts, and is mostly prior.
    assert v["value"].tolist() == pytest.approx([8.5 / 2, -4 + 8.5 / 2 * 300 / 350, 5.0])
    assert (v["o_value"] + v["d_value"]).tolist() == pytest.approx(v["value"].tolist())
    pd.testing.assert_frame_equal(lp, before)


def test_recruits_go_to_the_right_college_player():
    """The feed's college ids can belong to a namesake, and it has full names where box scores have nicknames."""
    from hoop2vec.sources import recruits as RC
    R = pd.DataFrame([(2025, "a", "11", "Haley Jones", "1", 98.0, 1.0),        # the id is the other Haley Jones's
                      (2024, "b", "11", "Haley Jones", "2", 90.0, 102.0),
                      (2025, "c", None, "Alivia McGill", "2", 96.0, np.nan),    # plays as Liv
                      (2025, "d", None, "Ana Smith", "1", 95.0, np.nan), (2025, "e", None, "Bea Smith", "1", 95.0, np.nan),
                      (2025, "f", "15", "Married Later", None, 94.0, np.nan),   # only the id finds her
                      (2020, "g", None, "Too Old", "1", 98.0, 1.0),
                      (2025, "h", None, "Dee Young", "1", 93.0, np.nan)], columns=RC.COLS)   # never played
    ps = pd.DataFrame([(2026, 10, "Haley Jones", "Stanford"), (2026, 11, "Haley Jones", "Air Force"),
                       (2026, 12, "Liv McGill", "Air Force"), (2027, 12, "Liv McGill", "Texas"),
                       (2026, 13, "Cat Smith", "Stanford"), (2026, 14, "Too Old", "Stanford"), (2026, 15, "New Name", "Texas"),
                       (2025, 16, "Alivia McGill", "Texas"), (2019, 17, "Someone Else", "Texas"), (2026, 18, "Kay Young", "Texas")],
                      columns=["season", "pid", "player", "team"]).assign(cls="Fr")
    school = {"1": "Stanford", "2": "Air Force"}
    s = RC.match(ps, R, school)
    assert s[10] == 100 and s[11] == 100.0          # first in 2025 and the only one in 2024
    assert s[12] == pytest.approx(99.8) and s[15] == pytest.approx(99.2)
    # either Smith could be Cat, Too Old finished high school in 2020, and 16 was in college before Liv got there
    assert not {13, 14, 16, 17, 18} & set(s.index)
    # later namesakes and transfers change nothing
    late = pd.DataFrame([(2027, 20, "Haley Jones", "Stanford", "Fr"), (2027, 21, "Kim McGill", "Air Force", "Fr"),
                         (2027, 18, "Kay Young", "Stanford", "So")], columns=ps.columns)
    pd.testing.assert_series_equal(RC.match(pd.concat([ps, late]), R, school), s)
    assert RC.score(R)[[3, 4]].tolist() == pytest.approx([99.5, 99.5])   # third and fourth, so 3.5


def test_recruiting_scores_only_use_what_was_known_that_season(monkeypatch):
    from hoop2vec import espn_data as E
    from hoop2vec.sources import recruits as RC
    R = pd.DataFrame([(2025, "a", None, "Early Bird", "1", 98.0, 1.0), (2024, "b", None, "Kennady Mack", "1", 95.0, 1.0)],
                     columns=RC.COLS)
    monkeypatch.setattr(E, "LEAGUE", "womens")
    monkeypatch.setattr(E, "team_directory", lambda: pd.DataFrame({"espn_id": ["1"], "team": ["Stanford"]}))
    monkeypatch.setattr(RC, "classes", lambda first, last: R[R["year"].between(first, last)])
    ps = pd.DataFrame([(2025, 1, "Early Bird"), (2025, 2, "Kennedy Mack"), (2026, 1, "Early Bird"), (2026, 3, "Kennady Mack")],
                      columns=["season", "pid", "player"]).assign(team="Stanford", cls="Fr")
    s = E.recruiting(ps)["rec_rank"]
    # she enrolled before her class was out, and the other one came back under a new id, spelled right this time
    assert np.isnan(s[0]) and s[1:].tolist() == [100, 100, 100]
    then = E.recruiting(ps[ps["season"] == 2025])["rec_rank"]
    pd.testing.assert_series_equal(then, s[:2])


def test_a_recruiting_class_is_only_read_once(monkeypatch, tmp_path):
    from hoop2vec.sources import recruits as RC
    asked = []

    def get(url, **k):
        year, page = int(url.split("/recruiting/")[1].split("/")[0]), int(url.split("page=")[1])
        asked.append((year, page))
        if year == 2026:
            raise OSError("not yet")
        a = {"id": f"{year}{page}", "fullName": f"Player {page}"} | ({"alternateId": "7"} if page == 1 else {})
        to = [{"status": {"description": st}, "team": {"$ref": f"http://x/seasons/{year}/teams/{t}?lang=en"}}
              for st, t in (("Offered", 5), ("Signed", 6))]
        x = {"athlete": a, "grade": 90 + page, "schools": to, "attributes": [{"name": "rank", "value": 0}]}
        return type("Page", (), {"json": lambda self: {"pageCount": 2, "items": [x, {**x, "athlete": {**a, "id": "0"}, "grade": 0}]}})()
    monkeypatch.setattr(RC, "get", get)
    monkeypatch.setattr(RC, "OUT", tmp_path / "recruits.parquet")
    R = RC.classes(2024, 2026)
    assert R[["year", "rid", "espn_id", "grade"]].values.tolist() == [[2024, "20242", "6", 92], [2024, "20241", "6", 91],
                                                                      [2025, "20252", "6", 92], [2025, "20251", "6", 91]]
    assert R["rank"].isna().all()                   # 0 means unranked, and a grade of 0 means not graded
    asked.clear()
    assert len(RC.classes(2024, 2026)) == 4 and asked == [(2026, 1)]
