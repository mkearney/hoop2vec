"""Heights, classes, and career years from ESPN's player pages (espn_data.py)."""
import numpy as np
import pandas as pd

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
