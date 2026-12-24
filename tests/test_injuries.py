"""Archived injury reports: status calibration and the pre-game availability override."""
import numpy as np
import pandas as pd

import hoop2vec.config as C
from hoop2vec import players as PL
from hoop2vec.sources import injuries as INJ


def _archive(tmp_path, rows):
    d = pd.DataFrame(rows)
    d.to_parquet(tmp_path / "injuries_2027.parquet")
    return d


def test_status_rates_and_load_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "HIST", tmp_path)
    monkeypatch.setattr(INJ, "MIN_STATUS_CASES", 2)
    days = ["2026-11-20", "2026-11-21", "2026-11-22", "2026-11-23"]
    _archive(tmp_path, [{"date": d, "team": "Duke", "pid": 7, "player": "A B", "status": "Questionable",
                         "injury": "", "avail": 0.5, "source": "covers"} for d in days]
             + [{"date": days[0], "team": "Duke", "pid": 8, "player": "C D", "status": "Out", "injury": "",
                 "avail": 0.0, "source": "covers"},
                {"date": days[0], "team": "Duke", "pid": 8, "player": "C D", "status": "out", "injury": "",
                 "avail": 0.3, "source": "manual"}])
    # Duke played every day; player 7 played on 3 of the 4 days
    pg = pd.DataFrame({"date": days * 2, "team": "Duke", "pid": [7] * 4 + [9] * 4,
                       "min": [20, 0, 25, 30] + [10] * 4})
    rates = INJ.status_rates(pg)
    assert abs(rates["questionable"] - 0.75) < 1e-9
    assert "out" not in rates  # one feed case only (the manual row is left out)
    a = INJ.load_archive(pg)
    assert set(a.columns) == {"season", "date", "team", "pid", "avail"}
    q = a[a["pid"] == 7]["avail"].unique()
    assert np.allclose(q, 0.75)  # measured rate replaces the fixed 0.5
    assert a.loc[a["pid"] == 8, "avail"].item() == 0.3  # the hand-entered override wins


def test_report_overrides_pregame_availability():
    games = pd.DataFrame({"season": 2027, "date": pd.to_datetime(["2026-11-10", "2026-11-12", "2026-11-14"]),
                          "gid": ["g1", "g2", "g3"], "team_a": "Duke", "team_b": ["X", "Y", "Z"], "played": True,
                          "minutes": 200.0, "type": "reg"})
    pids = [1, 2, 3, 4, 5, 6]
    star = lambda x: [x] * 3 + [0.0] * 15  # noqa: E731
    pg = pd.DataFrame({"season": 2027, "team": "Duke", "pid": np.repeat(pids, 3), "muid": ["g1", "g2", "g3"] * 6,
                       "min": np.repeat([30.0, 20.0, 40.0, 40.0, 40.0, 30.0], 3), "bpm": star(8.0), "obpm": star(5.0),
                       "dbpm": star(3.0)})
    pri = pd.DataFrame({"season": 2027, "pid": pids, "prior_v": [5.0] + [0.0] * 5, "prior_o": [3.0] + [0.0] * 5,
                        "prior_d": [2.0] + [0.0] * 5, "inches": 78.0, "experience": 3.0, "prev_team": "Duke"})
    base = pd.DataFrame(PL._season_player_features(games, pg, pri, {}, 2027)[0], columns=PL._PF_COLS)
    rep = pd.DataFrame({"season": [2027], "date": ["2026-11-14"], "team": ["Duke"], "pid": [1], "avail": [0.0]})
    withrep = pd.DataFrame(PL._season_player_features(games, pg, pri, {}, 2027, rep)[0], columns=PL._PF_COLS)
    b = base.set_index(["gid", "team"])["avail_delta_pre"]
    w = withrep.set_index(["gid", "team"])["avail_delta_pre"]
    assert np.isclose(b[("g2", "Duke")], w[("g2", "Duke")])  # no report that day: unchanged
    assert w[("g3", "Duke")] < b[("g3", "Duke")] - 1.0  # the star reported out: the team is weaker before tip-off


def test_injury_labels_match_by_player_id():
    """The feed's spelling never has to match the roster's ("Jr" vs "Jr."): labels are keyed by player id."""
    from hoop2vec.pipeline import injury_labels
    rep = pd.DataFrame([
        {"team": "Kansas", "player": "Melvin Council Jr", "pid": 79381, "status": "Out", "injury": "Foot"},
        {"team": "Kansas", "player": "Grant Mordini", "pid": pd.NA, "status": "Out", "injury": "Quadricep"},
        {"team": "Duke", "player": "A B", "pid": 7, "status": "Questionable", "injury": None},
        {"team": "Duke", "player": "A B", "pid": 7, "status": "out", "injury": "knee"},  # manual row, last, wins
    ]).astype({"pid": "Int64"})
    lab = injury_labels(rep)
    assert lab == {("Kansas", 79381): "Out (Foot)", ("Duke", 7): "out (knee)"}
    assert injury_labels(rep.iloc[:0]) == {}


def test_name_keys_commas_and_nicknames():
    assert INJ.norm_name("Dennis Parker, Jr.") == INJ.norm_name("Dennis Parker Jr.") == "dennis parker"
    assert INJ.norm_name("Ashley Sims, II") == "ashley sims"
    assert INJ.norm_name("Jai’chaunn Hayes") == INJ.norm_name("Jai'chaunn Hayes")
    assert INJ.name_keys('Fawaz "Tacko" Ifaola') == ["fawaz tacko ifaola", "fawaz ifaola", "tacko ifaola"]
    assert "semetri carr" in INJ.name_keys("Semetri (TT) Carr")
    assert INJ.name_keys("Tre White") == ["tre white"]


def test_last_name_match():
    from hoop2vec.espn_fallback import last_name_match
    by_last = {("Florida St.", "taylor"): (11, "kameron"), ("Colorado St.", "dunson"): (12, "gregory")}
    assert last_name_match(by_last, "Florida St.", "kam taylor", set()) == 11
    assert last_name_match(by_last, "Florida St.", "kam taylor", {11}) is None  # already in the box score
    assert last_name_match(by_last, "Colorado St.", "pops dunson", set()) is None  # different initial
    assert last_name_match(by_last, "Duke", "kam taylor", set()) is None


def test_injury_notes_and_body_part():
    """Team pages get a short label ("Out (hip)") plus the feed's news line and return date, kept apart."""
    from hoop2vec.pipeline import injury_labels, injury_notes
    assert INJ.body_part("Landale (hip) is out for Friday's game against the Celtics.") == "hip"
    assert INJ.body_part("Brown (hamstring) underwent an MRI (no new injury).") == "hamstring"
    assert INJ.body_part("Newell underwent surgery Tuesday for a plantar plate tear.") == ""
    rep = pd.DataFrame([
        {"team": "Hawks", "player": "Jock Landale", "pid": 1, "status": "Out", "injury": "Hip",
         "note": "Landale (hip) is out for Friday's game.", "ret": "2026-11-29"},
        {"team": "Hawks", "player": "A B", "pid": 2, "status": "Day-To-Day", "injury": "", "note": None, "ret": None},
    ]).astype({"pid": "Int64"})
    assert injury_labels(rep) == {("Hawks", 1): "Out (Hip)", ("Hawks", 2): "Day-To-Day"}
    assert injury_notes(rep) == {("Hawks", 1): {"note": "Landale (hip) is out for Friday's game.", "ret": "2026-11-29"},
                                 ("Hawks", 2): {}}


# ------------------------------------------------------------------ the NBA's official reports (sources/nba_official.py)
def test_official_report_times_and_labels():
    import datetime as dt
    from hoop2vec.sources import nba_official as N
    old, new = dt.date(2024, 1, 15), dt.date(2026, 1, 15)
    assert N.slots(old)[0] == dt.datetime(2024, 1, 15, 9, 30) and len(N.slots(old)) == 14
    assert N.label(dt.datetime(2024, 1, 15, 18, 30)) == "06PM"  # old files are named for the hour
    assert N.label(dt.datetime(2026, 1, 15, 18, 45)) == "06_45PM"
    assert N.label(dt.datetime(2026, 1, 15, 11, 0)) == "11_00AM"
    assert all(s.minute in (0, 15, 30, 45) for s in N.slots(new))


def test_official_report_names_and_footer():
    from hoop2vec.sources import nba_official as N
    assert N.first_last("Bagley III, Marvin") == "Marvin Bagley III"
    words = [{"text": t} for t in ("Suggs,", "Jalen", "Page", "1", "of", "10", "Out")]
    assert [w["text"] for w in N._drop_footer(words)] == ["Suggs,", "Jalen", "Out"]
