"""College conferences' availability reports: reading them, when to ask, and how they enter the forecasts."""
import datetime as dt
import json

import pandas as pd
import pytest

import hoop2vec.config as C
from hoop2vec import live
from hoop2vec.sources import conference_reports as CR
from hoop2vec.sources import injuries as INJ

NOW = dt.datetime(2027, 1, 2, 17, 0, tzinfo=dt.timezone.utc)      # noon in New York
META = pd.DataFrame({"team": ["Northern Iowa", "Drake", "USC"], "location": ["Northern Iowa", "Drake", "USC"]})
PLAYERS = pd.DataFrame({"team": ["Northern Iowa"] * 3 + ["Drake"], "pid": [1, 2, 3, 4],
                        "player": ["Al One", "Bo Two", "Cy Three", "Di Four"]})


def _report(kind="Game Day", day="2027-01-02", rows=(("#1 Al One", "Out"), ("F #22 Bo Two", "Questionable"))):
    return {"ReportType": kind, "publishDate": day, "postedTime": f"{day} 11:30", "footer": {"date": day, "time": "13:00"},
            "games": [{"teamDisplayName": "UNI", "rows": [{"name": n, "status": s} for n, s in rows]},
                      {"teamDisplayName": "Drake", "rows": []}]}


def _event(gid, start, confs=("18", "18"), state="pre"):
    return {"id": gid, "date": start, "season": {"type": 2}, "competitions": [
        {"status": {"type": {"state": state, "completed": state == "post"}},
         "competitors": [{"team": {"id": str(i), "conferenceId": c}} for i, c in enumerate(confs)]}]}


@pytest.fixture
def college(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "HIST", tmp_path)
    monkeypatch.setattr(CR, "DIR", tmp_path / "raw")
    monkeypatch.setattr(live, "LIVE", tmp_path)
    monkeypatch.setattr(live, "PRO_LEAGUE", False)
    monkeypatch.setattr(live, "in_season", lambda now=None: True)
    monkeypatch.setattr(live, "_scoreboard", lambda day: {"events": [_event("1", "2027-01-02T19:00Z")]})
    return tmp_path


def test_reading_the_reports_up_now():
    d = CR.parse_current({"12": _report(), "13": _report("Report Pending"), "_nextReportDate": "2027-01-05"})
    assert d["team"].tolist() == ["UNI", "UNI", "UNI", "Drake"]       # each team's first row has no player
    assert d["player"].dropna().tolist() == ["Al One", "Bo Two"] and set(d["report"]) == {"Game Day"}
    assert CR.parse_current({}).empty
    assert [CR.player_name(x) for x in ("G/F #0 Jo Q. O'Neal Jr.", "#12 Di Four", "Cy Three")] == [
        "Jo Q. O'Neal Jr.", "Di Four", "Cy Three"]


def test_past_games_take_the_last_status_before_the_game():
    row = {"Team": "UNI", "Player": "Al One", "Week": "Sat, 02 Jan 2027 00:00:00 GMT"}
    d = CR.parse_archive([{**row, "Initial": "Questionable", "Game Day": "Out"}, {**row, "Player": "Bo Two", "Initial": "Doubtful"},
                          {**row, "Player": "Cy Three", "Initial": "-", "Gameday": "Available"}, {**row, "Player": "D", "Initial": "-"}])
    assert d.values.tolist() == [["2027-01-02", "UNI", "Al One", "Out"], ["2027-01-02", "UNI", "Bo Two", "Doubtful"],
                                 ["2027-01-02", "UNI", "Cy Three", "Available"]]
    m = CR.match(d, META, PLAYERS)
    assert set(m["team"]) == {"Northern Iowa"} and m["pid"].tolist() == [1, 2, 3]


def test_we_ask_a_few_times_a_day():
    tip = dt.datetime(2027, 1, 2, 19, 0, tzinfo=dt.timezone.utc)
    at = lambda h, m: dt.datetime(2027, 1, 2, h, m, tzinfo=dt.timezone.utc)  # noqa: E731
    assert CR.due(None, at(11, 0), [tip])
    assert not CR.due(at(11, 0), at(14, 0), [tip]) and CR.due(at(11, 0), at(15, 0), [tip])   # 4 hours old
    assert not CR.due(at(15, 0), at(17, 30), [tip]) and CR.due(at(15, 0), at(17, 35), [tip])  # the last report is out
    assert not CR.due(at(17, 36), at(18, 0), [tip]) and CR.due(at(17, 36), at(18, 15), [tip])  # one more, if it was late


def test_todays_reports_become_an_injury_list(college, monkeypatch):
    asked = []
    monkeypatch.setattr(CR, "fetch", lambda what, conf: asked.append((what, conf)) or {
        "1": _report("Initial"), "2": _report("Initial", "2027-01-03", (("#3 Cy Three", "Out"),))})
    d = CR.current(NOW)
    assert asked == [("publish", "MVC")]                               # the only conference with a game to play
    assert d["team"].tolist() == ["Northern Iowa"] * 3 + ["Drake"]     # tomorrow's game can wait
    assert d["player"].dropna().tolist() == ["Al One", "Bo Two"]
    CR.current(NOW + dt.timedelta(minutes=20))
    assert len(asked) == 1                                             # the kept answer
    CR.current(NOW + dt.timedelta(minutes=40))
    assert len(asked) == 2                                             # 80 minutes before the game

    def down(what, conf):
        raise RuntimeError("down")
    monkeypatch.setattr(CR, "fetch", down)
    assert len(CR.current(NOW + dt.timedelta(minutes=80))) == 4        # still the last answer we got
    monkeypatch.setattr(live, "_scoreboard", lambda day: {"events": [_event("1", "2027-01-02T19:00Z", ("18", "8"))]})
    assert CR.current(NOW).empty                                       # nonconference games have no report


def test_a_teams_own_report_replaces_the_news_list(college, monkeypatch):
    news = pd.DataFrame([("Al One", "Northern Iowa", "Questionable", "Knee", "2027-01-01"),
                         ("Cy Three", "Northern Iowa", "Out", "Foot", "2027-01-01"), ("Di Four", "Drake", "Out", "Hip", "2027-01-01")],
                        columns=INJ.FEED)
    own = pd.DataFrame([(None, "Northern Iowa", None, "", "2027-01-02"), ("Al One", "Northern Iowa", "Out", "", "2027-01-02"),
                        ("Bo Two", "Northern Iowa", "Available", "", "2027-01-02")], columns=INJ.FEED)
    monkeypatch.setattr(INJ, "feeds", lambda: [("covers", news), ("conference", own)])
    monkeypatch.setattr(INJ, "today", lambda: dt.date(2027, 1, 2))
    out, rep = INJ.availability(META, PLAYERS, {"conference: available": 0.8, "available": 1.0})
    # Three isn't on their team's report, so the news site's word on them is dropped; Drake didn't file one
    assert out == {("Northern Iowa", 1): 0.0, ("Northern Iowa", 2): 0.8, ("Drake", 4): 0.0}
    assert rep[["player", "status", "injury"]].values.tolist() == [["Di Four", "Out", "Hip"], ["Al One", "Out", "Knee"]]
    # once the team has played that day, the report is spent
    pg = pd.DataFrame({"date": pd.to_datetime(["2027-01-02"]), "team": ["Northern Iowa"], "pid": [2], "min": [30.0]})
    assert INJ.availability(META, PLAYERS, None, pg)[0] == {("Northern Iowa", 1): 0.5, ("Northern Iowa", 3): 0.0, ("Drake", 4): 0.0}


def test_conference_statuses_are_measured_apart(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "HIST", tmp_path)
    monkeypatch.setattr(INJ, "MIN_STATUS_CASES", 2)
    days = ["2026-01-02", "2026-01-03"]
    rows = [{"date": d, "team": t, "pid": p, "player": "x", "status": "Questionable", "injury": "", "avail": 0.5, "source": s}
            for d in days for t, p, s in (("Drake", 4, "conference"), ("Drake", 5, "covers"), ("USC", 6, "covers"))]
    pd.DataFrame(rows).to_parquet(tmp_path / "injuries_2026.parquet")
    pg = pd.DataFrame({"season": 2026, "date": pd.NaT, "muid": ["DrakeUSC1-2", "DrakeUSC1-3"] * 2, "team": ["Drake"] * 2 + ["USC"] * 2,
                       "pid": [4, 4, 9, 9], "min": 30.0})      # the men's past seasons carry the date in the game id
    assert INJ.status_rates(pg) == {"conference: questionable": 1.0, "questionable": 0.0}
    a = INJ.load_archive(pg)
    assert dict(zip(a["pid"], a["avail"])) == {4: 1.0, 6: 0.0}         # Drake filed, so the news site's row on 5 goes


def test_out_for_a_half_and_out_for_the_season():
    assert INJ.status_value("Out - (1st Half)", {"conference: out": 0.01}, "conference") == 0.5
    assert INJ.status_value("Exempt", {"conference: out": 0.01}, "conference") == 0.01


def test_the_archive_keeps_other_lists_and_todays_rows(college, monkeypatch):
    monkeypatch.setattr(CR, "HIST", college)
    monkeypatch.setattr(CR, "today", lambda: dt.date(2027, 1, 3))
    keep = {"team": "Drake", "player": "Di Four", "pid": 4, "status": "Out", "injury": "", "avail": 0.0, "asof": None}
    pd.DataFrame([{**keep, "date": "2027-01-02", "source": "covers"}, {**keep, "date": "2027-01-02", "source": "conference"},
                  {**keep, "date": "2027-01-03", "source": "conference"}]).to_parquet(college / "injuries_2027.parquet")
    new = pd.DataFrame({"date": ["2027-01-02", "2027-01-03"], "team": "Northern Iowa", "player": "Al One", "status": "Out", "pid": 1})
    monkeypatch.setattr(CR, "season_rows", lambda season, refresh: new)
    assert CR.update(2027) == 1
    d = pd.read_parquet(college / "injuries_2027.parquet")
    assert d[["date", "team", "source"]].values.tolist() == [
        ["2027-01-02", "Drake", "covers"], ["2027-01-02", "Northern Iowa", "conference"], ["2027-01-03", "Drake", "conference"]]


def test_conference_games_get_a_refresh_after_the_last_report(college, monkeypatch):
    at = lambda h, m: dt.datetime(2027, 1, 2, h, m, tzinfo=dt.timezone.utc)  # noqa: E731
    d = college / live.LEAGUE
    d.mkdir()

    def refreshed(begun):
        (d / "seen.json").write_text(json.dumps({"games": [], "from": begun, "at": begun}))

    refreshed("2027-01-02 17:30 UTC")
    assert live.pregame_due(at(17, 34)) == []           # the last report comes out 90 minutes before the 19:00 game
    assert live.pregame_due(at(17, 35)) == ["1"]        # and a refresh begun at 17:30 may have missed it
    refreshed("2027-01-02 17:36 UTC")
    assert live.pregame_due(at(18, 10)) == [] and live.pregame_due(at(18, 15)) == ["1"] and live.pregame_due(at(18, 50)) == []
    for confs in (("18", "8"), ("44", "44")):           # a nonconference game, and a conference that posts nothing
        monkeypatch.setattr(live, "_scoreboard", lambda day: {"events": [_event("1", "2027-01-02T19:00Z", confs)]})
        assert live.pregame_due(at(18, 20)) == []
