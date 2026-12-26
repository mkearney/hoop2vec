"""Live updates: the scoreboard check, the overlay used by the Pages deploy, and the completed-season memo."""
import datetime as dt
import json

import numpy as np
import pandas as pd

from hoop2vec import live, memo


def _event(gid, completed, season_type=2):
    return {"id": gid, "season": {"type": season_type},
            "competitions": [{"status": {"type": {"completed": completed}}}]}


def test_new_games_are_finished_games_not_yet_published(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "LIVE", tmp_path)
    monkeypatch.setattr(live, "in_season", lambda now=None: True)
    boards = {dt.date(2026, 11, 25): [_event("1", True), _event("2", True)],
              dt.date(2026, 11, 26): [_event("3", True), _event("4", False)]}
    monkeypatch.setattr(live, "_scoreboard", lambda day: {"events": boards.get(day, [])})
    now = dt.datetime(2026, 11, 26, 21, 0, tzinfo=live.EASTERN)
    assert live.finished_games(now) == ["1", "2", "3"]
    monkeypatch.setattr(live, "finished_games", lambda now=None: ["1", "2", "3"])
    assert live.new_games() == ["1", "2", "3"]           # nothing published yet: catch up
    (tmp_path / live.LEAGUE).mkdir()
    (tmp_path / live.LEAGUE / "seen.json").write_text(json.dumps({"games": ["1", "2"]}))
    assert live.new_games() == ["3"]
    (tmp_path / live.LEAGUE / "seen.json").write_text(json.dumps({"games": ["1", "2", "3"]}))
    assert live.new_games() == []
    monkeypatch.setenv("HOOP2VEC_LIVE_FORCE", "1")       # manual run
    assert live.new_games() == ["1", "2", "3"]


def test_pro_preseason_games_dont_count(monkeypatch):
    monkeypatch.setattr(live, "PRO_LEAGUE", True)
    monkeypatch.setattr(live, "_scoreboard", lambda day: {"events": [_event("9", True, 1), _event("8", True, 3)]})
    assert live.finished_games(dt.datetime(2026, 4, 20, tzinfo=live.EASTERN)) == ["8"]


def _tip(gid, start, teams=("10", "21"), state="pre", season_type=2, **kw):
    return {"id": gid, "date": start, "season": {"type": season_type}, "competitions": [
        {"status": {"type": {"state": state, "completed": state == "post"}},
         "competitors": [{"team": {"id": t}} for t in teams], **kw}]}


def test_pro_games_get_a_refresh_before_tip_off(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "LIVE", tmp_path)
    monkeypatch.setattr(live, "PRO_LEAGUE", True)
    monkeypatch.setattr(live, "in_season", lambda now=None: True)
    monkeypatch.setattr(live, "team_changes", lambda now=None: {})
    board = [_tip("1", "2026-12-26T00:00Z")]
    monkeypatch.setattr(live, "_scoreboard", lambda day: {"events": board if day == dt.date(2026, 12, 25) else []})
    at = lambda h, m, d=25: dt.datetime(2026, 12, d, h, m, tzinfo=dt.timezone.utc)  # noqa: E731
    d = tmp_path / live.LEAGUE
    d.mkdir()

    def refreshed(begun):
        (d / "seen.json").write_text(json.dumps({"games": [], "from": begun, "at": "2026-12-25 23:59 UTC"}))

    refreshed("2026-12-25 04:10 UTC")                  # last night
    assert live.pregame_due(at(22, 30)) == []          # 90 minutes out: too early
    assert live.pregame_due(at(22, 46)) == ["1"]       # past the first mark (22:45)
    assert live.pregame_due(at(23, 50)) == []          # 10 minutes out: it couldn't finish in time
    refreshed("2026-12-25 22:36 UTC")
    assert live.pregame_due(at(23, 0)) == []           # begun a few minutes before the mark: good enough
    assert live.pregame_due(at(23, 26)) == ["1"]       # the second mark (23:25)
    refreshed("2026-12-25 23:27 UTC")
    assert live.pregame_due(at(23, 40)) == []
    refreshed("2026-12-25 04:10 UTC")
    for other in (_tip("1", "2026-12-26T00:00Z", state="in"), _tip("1", "2026-12-26T00:00Z", season_type=1),
                  _tip("1", "2026-12-26T00:00Z", timeValid=False)):
        board[:] = [other]
        assert live.pregame_due(at(23, 0)) == []       # started, preseason, no start time yet
    board[:] = [_tip("1", "2026-12-26T00:00Z")]
    (d / "seen.json").write_text(json.dumps({"games": [], "at": "2026-12-25 22:50 UTC"}))   # a file from before "from"
    assert live.pregame_due(at(23, 0)) == []
    (d / "seen.json").unlink()
    assert live.pregame_due(at(23, 0)) == ["1"]        # no live publish at all
    monkeypatch.setattr(live, "PRO_LEAGUE", False)
    assert live.pregame_due(at(23, 0)) == []           # college games need a conference that posts reports


def test_injury_news_calls_for_a_refresh_once(tmp_path, monkeypatch):
    monkeypatch.setattr(live, "LIVE", tmp_path)
    monkeypatch.setattr(live, "PRO_LEAGUE", True)
    monkeypatch.setattr(live, "in_season", lambda now=None: True)
    monkeypatch.setattr(live, "_scoreboard", lambda day: {"events": [_tip("1", "2026-12-26T00:00Z"),
                                                                    _tip("2", "2026-12-26T03:00Z", ("5", "6"))]})
    changed = {"21": "2026-12-25T21:30:10Z", "5": "2026-12-25T21:30:10Z"}
    monkeypatch.setattr(live, "team_changes", lambda now=None: {live.LEAGUE: changed})
    d = tmp_path / live.LEAGUE
    d.mkdir()
    now = dt.datetime(2026, 12, 25, 21, 31, tzinfo=dt.timezone.utc)
    (d / "seen.json").write_text(json.dumps({"games": [], "from": "2026-12-25 20:00 UTC", "at": "2026-12-25 20:05 UTC"}))
    assert live.pregame_due(now) == ["1"]              # 2.5 hours out; the other game is more than 3 away
    (d / "seen.json").write_text(json.dumps({"games": [], "from": "2026-12-25 21:32 UTC", "at": "2026-12-25 21:36 UTC"}))
    assert live.pregame_due(now + dt.timedelta(minutes=10)) == []


def test_overlay_uses_live_data_only_when_newer(tmp_path, monkeypatch):
    site, lv = tmp_path / "docs", tmp_path / "live"
    monkeypatch.setattr(live, "SITE_ROOT", site)
    monkeypatch.setattr(live, "LIVE", lv)

    def put(root, lg, updated, games):
        d = root / lg / "data"
        d.mkdir(parents=True)
        (d / "meta.json").write_text(json.dumps({"updated": updated}))
        (d / "games.json").write_text(games)

    put(site, "mens", "2026-11-26 10:30 UTC", "committed")
    put(lv, "mens", "2026-11-26 23:50 UTC", "live")        # later in the day: live wins
    put(site, "nba", "2026-11-27 10:40 UTC", "committed")
    put(lv, "nba", "2026-11-27 04:10 UTC", "live")         # last night's live vs this morning's daily
    assert live.overlay() == ["mens"]
    assert (site / "mens" / "data" / "games.json").read_text() == "live"
    assert (site / "nba" / "data" / "games.json").read_text() == "committed"


def test_memo_reuses_only_identical_inputs(tmp_path, monkeypatch):
    monkeypatch.setattr(memo, "DIR", tmp_path)
    df = pd.DataFrame({"a": [1.0, 2.0], "b": ["x", "y"]})
    calls = []

    def fn():
        calls.append(1)
        return df["a"].sum()

    assert memo.cached("step-2020", (df, [1, 2]), fn) == 3.0
    assert memo.cached("step-2020", (df.copy(), [1, 2]), fn) == 3.0   # same inputs: from disk
    assert len(calls) == 1
    df2 = df.assign(a=[1.0, 2.5])
    assert memo.cached("step-2020", (df2, [1, 2]), lambda: df2["a"].sum()) == 3.5
    assert len(list(tmp_path.glob("step-2020.*.pkl"))) == 1             # the old result is replaced
    assert memo.key(df, np.arange(3)) != memo.key(df, np.arange(4))
    assert memo.key(df) != memo.key(df.astype({"a": "float32"}))


def test_today_is_the_eastern_date_not_the_runners_utc_date(monkeypatch):
    from hoop2vec import config

    class Clock(dt.datetime):  # 01:30 UTC on Dec 3 = 8:30 p.m. Eastern on Dec 2 (Ohio St. at Nebraska, in progress)
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 12, 3, 1, 30, tzinfo=dt.timezone.utc).astimezone(tz)

    monkeypatch.delenv("HOOP2VEC_TODAY", raising=False)
    monkeypatch.setattr(config.dt, "datetime", Clock)
    assert config.today() == dt.date(2026, 12, 2)


def test_upcoming_keeps_last_nights_unplayed_games(monkeypatch):
    from hoop2vec import predict as PR
    monkeypatch.setattr(PR, "today", lambda: dt.date(2026, 12, 3))
    monkeypatch.setattr(PR, "predict_pairs", lambda bundle, state, pairs: pd.DataFrame(
        {"team_a": pairs["team_a"].to_numpy(), "team_b": pairs["team_b"].to_numpy()}))
    games = pd.DataFrame({"team_a": ["Ohio St.", "A", "B"], "team_b": ["Nebraska", "B", "A"], "loc": -1,
                          "date": pd.to_datetime(["2026-12-02", "2026-12-01", "2026-12-03"]), "played": False,
                          "type": "conf", "gid": ["g1", "g2", "g3"], "v_lat": 0.0, "v_lon": 0.0, "city": "", "state": ""})
    state = pd.DataFrame({"season": 2027}, index=["Ohio St.", "Nebraska", "A", "B"])
    up = PR.upcoming(None, state, games)
    assert list(up["gid"]) == ["g1", "g3"]  # last night's game stays; two nights ago (postponed) drops


def test_upcoming_games_get_rest_days_from_the_schedule(monkeypatch):
    from hoop2vec import predict as PR
    monkeypatch.setattr(PR, "today", lambda: dt.date(2026, 12, 3))
    seen = {}
    monkeypatch.setattr(PR, "predict_pairs", lambda bundle, state, pairs: seen.setdefault("pairs", pairs.copy()))
    # A played on the 2nd and plays again on the 3rd (a back-to-back); B last played on the 30th
    games = pd.DataFrame({"team_a": ["A", "B", "A"], "team_b": ["D", "E", "B"], "loc": 1,
                          "date": pd.to_datetime(["2026-12-02", "2026-11-30", "2026-12-03"]),
                          "played": [True, True, False], "type": "conf", "gid": ["g1", "g2", "g3"], "v_lat": 0.0,
                          "v_lon": 0.0, "city": "", "state": ""})
    state = pd.DataFrame({"season": 2027}, index=["A", "B", "D", "E"])
    PR.upcoming(None, state, games)
    p = seen["pairs"]
    assert list(p["gid"]) == ["g3"] and p["rest_a"].iloc[0] == 1 and p["rest_b"].iloc[0] == 3
    r = PR.schedule_rest(games)
    assert np.isnan(r["rest_a"].iloc[0]) and np.isnan(r["rest_b"].iloc[1])


def test_college_live_pages_go_to_top_25_and_tournament_games(monkeypatch):
    from hoop2vec import config, pipeline
    monkeypatch.setattr(config, "PRO_LEAGUE", False)
    d = pd.Timestamp
    games = pd.DataFrame([
        # gid, date, type, is_ncaa, team_a, team_b, played, event_id
        ("g1", d("2026-12-01"), "nonconf", False, "Duke", "Elon", True, 1.0),       # Duke was 20th going in
        ("g2", d("2026-12-03"), "nonconf", False, "Duke", "Elon", True, 2.0),       # Duke was 30th going in
        ("g3", d("2026-12-01"), "conf", False, "Elon", "Towson", True, 3.0),
        ("g4", d("2027-03-10"), "conftourney", False, "Elon", "Towson", False, 4.0),
        ("g5", d("2027-03-20"), "post", True, "Elon", "Towson", False, 5.0),
        ("g6", d("2027-03-20"), "post", False, "Elon", "Towson", False, 6.0),        # the NIT
        ("g7", d("2026-12-06"), "conf", False, "Elon", "Duke", False, 7.0),         # Duke is 24th today
        ("g8", d("2026-12-06"), "conf", False, "Elon", "Towson", False, None)],     # no ESPN game: no page
        columns=["gid", "date", "type", "is_ncaa", "team_a", "team_b", "played", "event_id"])
    rank = pd.Series({"Duke": 24, "Elon": 200, "Towson": 150})
    hist = {"dates": ["2026-11-30", "2026-12-02"], "ranks": {"Duke": [20, 30], "Elon": [210, 205]}}
    assert pipeline.live_events(games, rank, hist) == {"g1": "1", "g4": "4", "g5": "5", "g7": "7"}
    monkeypatch.setattr(config, "PRO_LEAGUE", True)                                  # the pros: every game
    assert set(pipeline.live_events(games, rank, hist)) == {f"g{k}" for k in range(1, 8)}


def test_check_reports_whether_any_league_is_in_season(monkeypatch):
    def fake(outs):
        it = iter(outs)
        return lambda *a, **k: type("R", (), {"returncode": 0, "stdout": next(it) + "\n", "stderr": ""})()

    monkeypatch.setattr(live.subprocess, "run", fake(["new 3", "none", "off-season", "off-season"]))
    assert live.check_all() == (["mens"], True)
    monkeypatch.setattr(live.subprocess, "run", fake(["off-season"] * 4))
    assert live.check_all() == ([], False)          # no league in season: the chain of runs stops
    monkeypatch.setattr(live.subprocess, "run", fake(["error", "off-season", "off-season", "off-season"]))
    assert live.check_all() == ([], True)           # a failed check keeps it going


def test_upcoming_tournament_and_playoff_games_get_the_training_flags(monkeypatch):
    """features.build marks NCAA tournament games (college) and playoff games (pros) with is_ncaa, and counts them as
    postseason. Upcoming games must carry the same flags, or the network sees a game type it never trained on."""
    from hoop2vec import predict as PR
    monkeypatch.setattr(PR, "today", lambda: dt.date(2027, 3, 19))
    seen = {}
    monkeypatch.setattr(PR, "predict_pairs", lambda bundle, state, pairs: seen.setdefault("pairs", pairs.copy()))
    games = pd.DataFrame({"team_a": ["A", "C", "E"], "team_b": ["B", "D", "F"], "loc": 0,
                          "date": pd.to_datetime(["2027-03-19"] * 3), "played": False,
                          "type": ["post", "post", "conftourney"], "is_ncaa": [True, False, False],
                          "gid": ["ncaa", "nit", "ct"], "v_lat": 0.0, "v_lon": 0.0, "city": "", "state": ""})
    state = pd.DataFrame({"season": 2027}, index=list("ABCDEF"))
    PR.upcoming(None, state, games)
    p = seen["pairs"].set_index("gid")
    assert p["is_ncaa"].tolist() == [True, False, False]
    assert p["is_post"].tolist() == [1.0, 1.0, 0.0] and p["is_conftourney"].tolist() == [0.0, 0.0, 1.0]
    # a playoff game the pros' games table marks with is_ncaa only still counts as postseason, as in training
    games = games.assign(type=["conf", "conf", "conf"], is_ncaa=[True, False, None])
    seen.clear()
    PR.upcoming(None, state, games)
    p = seen["pairs"].set_index("gid")
    assert p["is_ncaa"].tolist() == [True, False, False] and p["is_post"].tolist() == [1.0, 0.0, 0.0]


def test_this_seasons_graded_forecasts_centre_with_the_means_known_that_day(monkeypatch):
    from hoop2vec import predict as PR
    got = {}

    def fake(models, norm, smeans, df, feats=None, row_means=None):
        got["row_means"] = row_means
        return np.zeros(len(df)), np.ones(len(df)), np.full(len(df), 0.5)
    monkeypatch.setattr(PR.TR, "predict_df", fake)
    df = pd.DataFrame({"x": [1, 2]})
    rm = pd.DataFrame({"eff_o": [100.0, 101.0]})
    PR.blend_predict({"nets": (None, None, None), "w_net": 1.0}, df, row_means=rm)
    assert got["row_means"] is rm


def test_todays_injuries_fade_for_games_further_out(monkeypatch):
    from hoop2vec import predict as PR
    monkeypatch.setattr(PR, "today", lambda: dt.date(2026, 12, 20))
    monkeypatch.setattr(PR, "AVAIL_FADE_DAYS", 17.0)
    f = PR.avail_fade(pd.to_datetime(["2026-12-19", "2026-12-20", "2027-01-06", "2027-03-19"]))
    assert f[0] == f[1] == 1.0  # last night's late game and tonight's keep the whole list
    assert abs(f[2] - np.exp(-1)) < 1e-9 and f[3] < 0.01
    monkeypatch.setattr(PR, "AVAIL_FADE_DAYS", None)
    assert PR.avail_fade(pd.to_datetime(["2027-03-19"])) == 1.0  # leagues without a measured fade
