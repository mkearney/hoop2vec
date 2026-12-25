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
                         "injury": "", "avail": 0.5, "source": "espn"} for d in days]
             + [{"date": days[0], "team": "Duke", "pid": 8, "player": "C D", "status": "Out", "injury": "",
                 "avail": 0.0, "source": "espn"},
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


def test_a_listing_ends_when_the_player_plays(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(C, "HIST", tmp_path)
    meta = pd.DataFrame({"team": ["Virginia"], "location": ["Virginia"]})
    players = pd.DataFrame({"team": "Virginia", "pid": [1, 2, 3, 4], "player": ["A One", "B Two", "C Three", "D Four"]})
    pg = pd.DataFrame({"date": pd.to_datetime(["2026-12-20", "2026-12-20", "2026-12-16", "2026-12-20"]),
                       "team": "Virginia", "pid": [1, 2, 3, 4], "min": [36.0, 0.0, 20.0, 30.0]})
    listed = pd.DataFrame([(n, "Virginia", "Out", "knee", "2026-12-16") for n in ("A One", "B Two", "C Three")]
                          + [("D Four", "Virginia", "Out", "knee", None)], columns=INJ.FEED)
    monkeypatch.setattr(INJ, "feeds", lambda: [("covers", listed)])
    out, rep = INJ.availability(meta, players, None, pg)
    # 1 played after the listing; 2 sat; 3 played on the listing's own day; 4's listing has no date
    assert out == {("Virginia", 2): 0.0, ("Virginia", 3): 0.0, ("Virginia", 4): 0.0}
    assert list(rep["player"]) == ["B Two", "C Three", "D Four"] and "has played since: 1" in capsys.readouterr().out
    assert INJ.last_played(pg) == {1: "2026-12-20", 3: "2026-12-16", 4: "2026-12-20"}
    assert INJ.availability(meta, players)[0][("Virginia", 1)] == 0.0     # without box scores, the listing stands


def test_a_last_name_alone_never_benches_a_teammate(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "HIST", tmp_path)
    meta = pd.DataFrame({"team": ["Clippers"], "location": ["LA"]})
    players = pd.DataFrame({"team": "Clippers", "pid": [1, 2], "player": ["Baba Miller", "Nik Khamenia"]})
    listed = pd.DataFrame([("Jordan Miller", "Clippers", "Out"), ("Nikolas Khamenia", "Clippers", "Out")],
                          columns=["player", "team", "status"])
    monkeypatch.setattr(INJ, "feeds", lambda: [("espn", listed)])
    out, rep = INJ.availability(meta, players)
    assert out == {("Clippers", 2): 0.0}               # Nikolas is Nik; Jordan Miller is someone else, who hasn't played
    assert rep["pid"].isna().tolist() == [True, False]


def test_outdated_covers_rows_leave_the_archive(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "HIST", tmp_path)
    days = ["2026-12-16", "2026-12-17", "2026-12-18", "2026-12-19", "2026-12-20"]
    row = lambda d, pid, st="Out", src="covers", asof=None: {  # noqa: E731
        "date": d, "team": "Duke", "pid": pid, "player": "x", "status": st, "injury": "", "avail": 0.0, "source": src,
        "asof": asof}
    _archive(tmp_path, [row(d, 7) for d in days] + [row(d, 8, src="espn") for d in days]
             + [row(days[4], 9, asof="2026-12-10"), row(days[4], 10, asof="2026-12-19")])
    played = pd.DataFrame({"date": pd.to_datetime([days[1]] * 4), "team": "Duke", "pid": [7, 8, 9, 10], "min": 20.0})
    a = INJ.load_archive(played)
    # 7 played on the 17th: the listing still stood that day (it was wrong), and it's spent from the 18th on
    assert sorted(a.loc[a["pid"] == 7, "date"]) == days[:2]
    assert (a["pid"] == 8).sum() == 5                      # only the Covers page goes stale this way
    assert (a["pid"] == 9).sum() == 0 and (a["pid"] == 10).sum() == 1     # a saved listing date decides it
    assert len(INJ.load_archive()) == 12                   # no box scores, nothing dropped


def test_listing_dates_and_the_stale_list_warning(monkeypatch):
    import datetime as dt
    from hoop2vec import live
    day = dt.date(2026, 12, 25)
    assert INJ.listing_date("Out - Knee ( \n Tue, Dec 8)", day) == "2026-12-08"
    assert INJ.listing_date("Out - Knee (Tue, Dec 30)", day) == "2025-12-30"      # never in the future
    assert INJ.listing_date("Questionable - Undisclosed", day) is None
    assert INJ._eastern_date("2026-12-20T02:43Z") == "2026-12-19" and INJ._eastern_date(None) is None
    df = pd.DataFrame({"asof": ["2026-12-16", None, "2026-10-19"]})
    monkeypatch.setattr(live, "in_season", lambda now=None: True)
    assert "since 2026-12-16 (9 days)" in INJ.stale_warning("covers", df, day)
    assert INJ.stale_warning("covers", df, dt.date(2026, 12, 18)) is None
    assert "no dated entries" in INJ.stale_warning("covers", df.iloc[:0], day)
    monkeypatch.setattr(live, "in_season", lambda now=None: False)
    assert INJ.stale_warning("covers", df, day) is None


def test_the_official_report_beats_espn(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "HIST", tmp_path)
    monkeypatch.setattr(INJ, "today", lambda: pd.Timestamp("2026-12-25").date())
    meta = pd.DataFrame({"team": ["Suns", "Rockets"], "name": ["Phoenix Suns", "Houston Rockets"]})
    players = pd.DataFrame({"team": ["Suns"] * 4 + ["Rockets"], "pid": [1, 2, 3, 4, 5],
                            "player": ["A One", "B Two", "C Three", "D Four", "E Five"]})
    pg = pd.DataFrame({"date": pd.to_datetime(["2026-12-25"]), "team": ["Rockets"], "pid": [5], "min": [30.0]})
    espn = pd.DataFrame([("A One", "Suns", "Day-To-Day", "Ankle", "One (ankle) is questionable.", "2026-12-27"),
                         ("B Two", "Suns", "Out", "Knee", "Two (knee) is out.", None),
                         ("C Three", "Suns", "Out", "Hip", "Three (hip) is out.", None)],
                        columns=["player", "team", "status", "injury", "note", "ret"])
    nba = pd.DataFrame([("A One", "Phoenix Suns", "Out", "Left Ankle"), ("B Two", "Phoenix Suns", "Available", "Knee"),
                        ("D Four", "Phoenix Suns", "Questionable", "Illness"),
                        ("E Five", "Houston Rockets", "Out", "Rest")], columns=["player", "team", "status", "injury"])
    monkeypatch.setattr(INJ, "feeds", lambda: [("espn", espn), ("nba", nba)])
    out, rep = INJ.availability(meta, players, None, pg)
    assert out == {("Suns", 1): 0.0, ("Suns", 2): 1.0, ("Suns", 3): 0.0, ("Suns", 4): 0.5}   # Houston already played
    r = rep.set_index("pid")
    assert sorted(r.index) == [1, 3, 4]                                # available: nothing to report
    assert (r.loc[1, "status"], r.loc[1, "injury"], r.loc[1, "ret"]) == ("Out", "Ankle", "2026-12-27")
    assert r.loc[1, "note"] is None or pd.isna(r.loc[1, "note"])       # ESPN's line said questionable
    assert r.loc[3, "note"] == "Three (hip) is out." and r.loc[4, "injury"] == "Illness"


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


def test_todays_official_report_becomes_an_injury_list(monkeypatch):
    import datetime as dt
    from hoop2vec.sources import nba_official as N
    rep = pd.DataFrame([("PHX@HOU", "Phoenix Suns", "Bagley III, Marvin", "Out", "Injury/Illness - Left Knee; Soreness"),
                        ("PHX@HOU", "Houston Rockets", "Copeland, Quadir", "Out", "G League - Two-Way")],
                       columns=["matchup", "team_name", "player_raw", "status", "reason"])
    asked = []
    monkeypatch.setattr(N, "latest_before", lambda t: asked.append(t) or (t, b""))
    monkeypatch.setattr(N, "parse", lambda b: (None, rep))
    d = N.current(dt.datetime(2026, 12, 25, 23, 50, tzinfo=dt.timezone.utc))
    assert asked == [dt.datetime(2026, 12, 25, 18, 50)]                # Eastern time, the reports' clock
    assert d.to_dict("records")[0] == {"player": "Marvin Bagley III", "team": "Phoenix Suns", "status": "Out",
                                       "injury": "Left Knee"}
    assert d["injury"][1] == "G League" and N.reason_label("") == "" and N.reason_label("Rest") == "Rest"
    monkeypatch.setattr(N, "latest_before", lambda t: None)
    assert N.current().empty                                           # nothing posted yet today
