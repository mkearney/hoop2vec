"""The NBA's own play-by-play (hoop2vec/sources/nba_pbp.py): reading its two formats, matching it to ESPN's games and
players, and fixing the box scores ESPN has wrong."""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import floor as FL
from hoop2vec.sources import nba_pbp as N

BOS, CHI = 1610612738, 1610612741                   # ESPN's 2 and 4
HOME, AWAY = [11, 12, 13, 14, 15], [21, 22, 23, 24, 25]


def stats(*rows):
    """Events in the older format: (type, action, clock, (player, team) x 3, what the feed says)."""
    out = []
    for i, (typ, action, clock, who, text) in enumerate(rows):
        p = dict(GAME_ID=20700001, EVENTNUM=i, EVENTMSGTYPE=typ, EVENTMSGACTIONTYPE=action, PERIOD=1, PCTIMESTRING=clock,
                 HOMEDESCRIPTION=text, VISITORDESCRIPTION=None)
        for k, (pid, team) in enumerate([*who, (0, None), (0, None), (0, None)][:3], 1):
            p |= {f"PLAYER{k}_ID": pid, f"PLAYER{k}_TEAM_ID": team}
        out.append(p)
    return pd.DataFrame(out)


OLD = stats(
    (1, 1, "11:40", [(11, BOS), (12, BOS)], "A 25' 3PT Jump Shot (3 PTS) (B 1 AST)"),
    (2, 1, "11:20", [(21, CHI), (0, None), (13, BOS)], "MISS D 5' Layup|C BLOCK (1 BLK)"),
    (4, 0, "11:19", [(22, CHI)], "E REBOUND (Off:1 Def:0)"),
    (5, 1, "11:10", [(22, CHI), (14, BOS)], "E Bad Pass Turnover|F STEAL (1 STL)"),
    (6, 2, "11:00", [(23, CHI), (11, BOS)], "G S.FOUL (P1.T1)"),
    (3, 11, "11:00", [(11, BOS)], "A Free Throw 1 of 2 (4 PTS)"),
    (3, 12, "11:00", [(11, BOS)], "A Free Throw 2 of 2"),          # missed, but the feed doesn't say so
    (4, 0, "10:58", [(24, CHI)], "H REBOUND (Off:0 Def:1)"),
    (6, 11, "10:50", [(23, CHI)], "G T.FOUL (P1.T1)"),             # a technical isn't a personal foul
    (8, 0, "10:40", [(11, BOS), (16, BOS)], "SUB: I FOR A"),
    (5, 11, "10:30", [(BOS, None)], "Celtics Turnover: Shot Clock"),
)


def line(d, pid, *cols):
    return d[d["pid"] == pid].iloc[0][list(cols)].tolist()


def test_events_add_up_to_the_box_score():
    b = N.box(N._stats(pd.concat([OLD, OLD.iloc[[0, 3]]])))        # some files list an event twice
    assert line(b, 11, "pts", "fgm", "fga", "tpm", "ftm", "fta") == [4, 1, 1, 1, 1, 2]
    assert line(b, 12, "ast") + line(b, 13, "blk") + line(b, 14, "stl") == [1, 1, 1]
    assert line(b, 21, "fga", "pts") + line(b, 22, "oreb", "dreb", "tov") == [1, 0, 1, 0, 1]
    assert line(b, 24, "oreb", "dreb") + line(b, 23, "pf") == [0, 1, 1]
    assert line(b, 16, "pts", "fga") == [0, 0]                      # he came in, so he has a line
    assert line(b, 0, "team", "tov") == [BOS, 1]


def test_the_newer_format_reads_the_same_way():
    d = pd.DataFrame([("2pt", "Layup", "", 11, "Made", 12, 0, 0, 0), ("foul", "personal", "double", 11, None, 0, 0, 0, 21),
                      ("foul", "personal", "double", 21, None, 0, 0, 0, 11), ("substitution", "out", "", 11, None, 0, 0, 0, 0),
                      ("substitution", "in", "", 16, None, 0, 0, 0, 0)],
                     columns=["actionType", "subType", "descriptor", "personId", "shotResult", "assistPersonId",
                              "blockPersonId", "stealPersonId", "foulDrawnPersonId"])
    d = d.assign(gameId=1, period=1, clock="PT11M20.50S", teamId=[BOS, BOS, CHI, BOS, BOS])
    e = N._cdn(d)
    assert e["clock"].iloc[0] == 680.5
    b = N.box(e)
    assert line(b, 11, "pts", "pf") + line(b, 21, "pf") + line(b, 12, "ast") == [2, 1, 1, 1]
    assert e[e["what"] == "sub"][["p1", "p2"]].values.tolist() == [[11, 0], [0, 16]]


def test_plays_read_like_espns():
    e = N._stats(OLD)
    e = e.assign(off=N.offensive(e), team=e["team"].map(N.TEAMS))
    team = {str(i): ("2", 0.0) for i in [*HOME, 16]} | {str(i): ("4", 0.0) for i in AWAY}
    five = {"2": [str(i) for i in HOME], "4": [str(i) for i in AWAY]}
    d = pd.DataFrame(FL.plays(N.plays(e, 2, 4), 2, 4, five, team, "nba"))
    assert d["kind"].tolist() == [FL.START, FL.MAKE, FL.MISS, FL.OREB, FL.TOV, FL.FOUL, FL.FT_MAKE, FL.FT_MISS, FL.DREB,
                                  FL.OTHER, FL.TOV]
    assert d.iloc[-1][["hs", "as_"]].tolist() == [4, 0]
    assert d[d["kind"] == FL.TOV][["side", "p1", "p2"]].values.tolist() == [[-1, 22, 14], [1, 0, 0]]
    assert {d.iloc[-2][f"h{i}"] for i in range(1, 6)} == {*HOME}
    assert {d.iloc[-1][f"h{i}"] for i in range(1, 6)} == {16, 12, 13, 14, 15}


def test_a_listed_starter_who_comes_off_the_bench_isnt_one():
    e = N._stats(OLD)
    assert N._starters(e, [11, 12, 13, 14, 23]) == ["11", "12", "13", "14", "23"]
    assert N._starters(e, [11, 12, 13, 14, 16]) == []               # 16 checks in later
    assert N._starters(e, [11, 12, 13, 14, 99]) == []               # 99 never shows up


def test_games_match_on_teams_score_and_order():
    make = lambda g, n: [dict(nba_id=g, playoffs=False, what="shot", team=t, three=False, made=True)  # noqa: E731
                         for t, k in ((BOS, n), (CHI, 1)) for _ in range(k)]
    e = pd.DataFrame(make(1, 3) + make(2, 2) + make(3, 3))
    G = pd.DataFrame({"game_id": [70, 80, 90], "date": ["2008-03-01", "2007-12-01", "2008-01-01"], "season_type": "2",
                      "home_id": [2, 4, 2], "away_id": [4, 2, 4], "home_score": [6, 2, 5], "away_score": [2, 6, 2]})
    assert N.match_games(e, G) == {1: 80, 3: 70, 2: 90}             # game 2's events are a point short


def lines(*rows):
    return pd.DataFrame(rows, columns=["game_id", "team_id", "pid", *N.STATS[:3], "oreb", "dreb", "ast", "pf"])


def test_players_match_on_stat_lines_then_names():
    x = lines((1, 2, 11, 20, 8, 15, 1, 4, 6, 2), (2, 2, 11, 31, 12, 22, 0, 5, 3, 1),       # Flip Murray
              (1, 4, 21, 9, 4, 9, 2, 2, 0, 3), (2, 4, 21, 12, 5, 9, 3, 1, 1, 4),           # gets a second id in game 2
              (3, 2, 12, 10, 5, 15, 0, 4, 6, 2), (3, 4, 22, 18, 7, 20, 1, 7, 1, 0),        # brothers, in a blank game
              (3, 4, 23, 2, 1, 1, 0, 0, 0, 0))                                             # nobody lists him
    who = {11: "Flip Murray", 21: "Corey Brewer", 12: "Jrue Holiday", 22: "Justin Holiday", 23: "New Guy"}
    espn = x.rename(columns={"pid": "athlete_id"}).assign(
        athlete_id=[111, 111, 121, 122, 112, 113, 0], name=["Ronald Murray", "Ronald Murray", "Corey Brewer", "Corey Brewer",
                                                            "Jrue Holiday", "Justin Holiday", ""]).iloc[:6]
    espn.loc[espn["game_id"] == 3, ["pts", "fgm", "fga", "oreb", "dreb", "ast", "pf"]] = 0
    ids = N.match_players(x, espn, who)
    assert ids.to_dict() == {(1, 11): 111, (2, 11): 111, (1, 21): 121, (2, 21): 122, (3, 12): 112, (3, 22): 113,
                             (3, 23): N.UNLISTED + 23}


def test_a_step_back_three_counts_as_one():
    play = lambda text, value, made: {  # noqa: E731
        "period": {"number": 1}, "clock": {"displayValue": "5:00"}, "type": {"text": "Jump Shot"}, "text": text, "team": {"id": "2"},
        "participants": [{"athlete": {"id": "11"}}], "shootingPlay": True, "scoringPlay": made, "scoreValue": value}
    e = N.feed([play("A makes 23-foot step back jumpshot", 3, True), play("A misses 27-foot step back jumpshot", 0, False),
                play("A misses 23-foot jumper", 0, False)])
    assert line(N.box(e.assign(nba_id=1)), 11, "pts", "fga", "tpm", "tpa") == [3, 3, 1, 2]


@pytest.fixture
def season(tmp_path, monkeypatch):
    """Two games in ESPN's tables. The box score of game 1 is blank. Game 2 lists a player twice, under two ids, and its
    team's turnovers are wrong."""
    from hoop2vec import ingest
    zero = dict.fromkeys(N.STATS, 0)
    B = pd.DataFrame([dict(zero, game_id="1", team_id="2", athlete_id="11", name="A", min=0, dnp=False),
                      dict(zero, game_id="1", team_id="2", athlete_id="19", name="Sits", min=0, dnp=True),
                      dict(zero, game_id="2", team_id="2", athlete_id="11", name="A", min=140, pts=9, dnp=False),
                      dict(zero, game_id="2", team_id="2", athlete_id="77", name="A", min=140, pts=9, dnp=False)])
    B = B.assign(pos="G", jersey="1", starter=False)
    T = pd.DataFrame([dict(zero, game_id=g, team_id="2", reb=0, pts=p, tov=1) for g, p in (("1", 0), ("2", 9))])
    B.to_parquet(tmp_path / "player_games.parquet")
    T.to_parquet(tmp_path / "team_games.parquet")
    monkeypatch.setattr(N, "FILL", tmp_path / "box_fill.parquet")
    monkeypatch.setattr(ingest, "season_dir", lambda s: tmp_path)
    x = pd.DataFrame([dict(zero, game_id=1, team_id=2, athlete_id=11, pts=20, oreb=2, dreb=3),
                      dict(zero, game_id=2, team_id=2, athlete_id=11, pts=9), dict(zero, game_id=2, team_id=2, athlete_id=0, tov=14)])
    mins = pd.DataFrame({"game_id": [1, 2], "athlete_id": [11, 11], "min": [31.5, 140.0]})
    ints = {"game_id": "int64", "team_id": int}
    monkeypatch.setattr(N, "build", lambda s: N.wrong_lines(x, mins, B.astype(ints | {"athlete_id": "int64"}), T.astype(ints)))
    monkeypatch.setattr(N, "ProcessPoolExecutor", lambda jobs: __import__("contextlib").nullcontext(
        type("Here", (), {"map": staticmethod(map)})))
    return tmp_path


def test_wrong_box_scores_get_fixed_once(season):
    N.run([2013])
    b = pd.read_parquet(season / "player_games.parquet").set_index(["game_id", "athlete_id"])
    assert b.loc[("1", "11"), ["min", "pts", "oreb"]].tolist() == [32, 20, 2] and not b.loc[("1", "11"), "dnp"]
    assert b.loc[("1", "19"), "dnp"] and b.loc[("2", "77"), "dnp"]
    assert b.loc[("2", "77"), ["min", "pts"]].tolist() == [0, 0] and b.loc[("2", "11"), "pts"] == 9
    t = pd.read_parquet(season / "team_games.parquet").set_index("game_id")
    assert t.loc["1", ["pts", "reb"]].tolist() == [20, 5] and t.loc["2", ["pts", "tov"]].tolist() == [9, 14]
    before = [(season / f"{n}_games.parquet").stat().st_mtime_ns for n in ("team", "player")]
    N.fill(2013)                                                    # already there
    assert [(season / f"{n}_games.parquet").stat().st_mtime_ns for n in ("team", "player")] == before
    assert np.isin(["2", "11"], pd.read_parquet(N.FILL)[["team_id", "athlete_id"]].astype(str)).all()


def test_past_seasons_cards_are_made_again_when_box_scores_get_fixed(tmp_path, monkeypatch):
    from hoop2vec.style import fit, identity
    made = []
    monkeypatch.setattr(N, "FILL", tmp_path / "fill.parquet")
    monkeypatch.setattr(identity, "SITE_DATA", tmp_path)
    monkeypatch.setattr(identity, "load_model", lambda: None)
    monkeypatch.setattr(fit, "build_tables", lambda seasons: ({}, {}))
    monkeypatch.setattr(fit, "publish_history", lambda *a: made.append(a))
    fit.refresh_past()
    assert not made                                              # a league with nothing fixed
    for fixes, times in ((b"a", 1), (b"a", 1), (b"b", 2)):
        N.FILL.write_bytes(fixes)
        fit.refresh_past()
        identity.season_list(current=2027)                       # what a day's refresh writes keeps the note
        assert len(made) == times
