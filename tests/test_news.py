"""The injury news log: what counts as a change, the saved state, and what the live check reads from it."""
import datetime as dt
import gzip
import json

import pytest

from hoop2vec import news as N

T0 = dt.datetime(2026, 12, 25, 21, 0, tzinfo=dt.timezone.utc)
STEP = dt.timedelta(minutes=10)


def player(pid, name, status, date="2026-12-25T20:00Z"):
    return {"id": f"entry-{pid}", "status": status, "date": date, "shortComment": f"{name} is {status}.",
            "athlete": {"displayName": name, "position": {"abbreviation": "G"},
                        "links": [{"href": f"https://www.espn.com/nba/player/_/id/{pid}/x"}]}}


def feed(**teams):
    return {"injuries": [{"id": k[1:], "displayName": f"Team {k[1:]}", "injuries": v} for k, v in teams.items()]}


@pytest.fixture
def espn(monkeypatch):
    now = {"js": feed()}
    monkeypatch.setattr(N, "fetch", lambda league: now["js"])
    monkeypatch.setattr(N, "LEAGUES", ("nba",))
    monkeypatch.delenv("HOOP2VEC_NEWS", raising=False)
    return now


def rows(f):
    with gzip.open(f, "rt") as fh:
        return [json.loads(x) for x in fh]


def test_the_first_read_is_a_baseline_then_changes_are_logged(tmp_path, espn):
    espn["js"] = feed(t1=[player(7, "A B", "Day-To-Day"), player(8, "C D", "Out")], t2=[player(9, "E F", "Out")])
    assert N.run(T0, tmp_path) is None                                        # nothing to compare with yet
    assert N.team_changes(T0, tmp_path) == {}
    assert N.run(T0 + STEP, tmp_path) is None                                 # nothing changed
    espn["js"] = feed(t1=[player(7, "A B", "Out")], t2=[player(9, "E F", "Out"), player(10, "G H", "Day-To-Day")])
    f = N.run(T0 + 2 * STEP, tmp_path)
    assert f == tmp_path / "changes" / "2026" / "12" / "25" / "212000Z.jsonl.gz"
    got = {r["player"]: (r["old"], r["new"], r["team_id"], r["player_id"]) for r in rows(f)}
    assert got == {"A B": ("Day-To-Day", "Out", "1", "7"), "G H": (None, "Day-To-Day", "2", "10"),
                   "C D": ("Out", None, "1", "8")}                            # C D dropped off the list
    assert all(r["ts"] == "2026-12-25T21:20:00Z" and r["league"] == "nba" and r["source"] == "espn" for r in rows(f))
    assert N.team_changes(T0 + 3 * STEP, tmp_path) == {"nba": {"1": "2026-12-25T21:20:00Z", "2": "2026-12-25T21:20:00Z"}}
    assert N.team_changes(T0 + dt.timedelta(hours=9), tmp_path) == {}         # old news


def test_the_newest_entry_about_a_player_counts():
    js = feed(t1=[player(7, "A B", "Out", "2026-12-24T20:00Z"), player(7, "A B", "Active"),
                  {"status": "Out", "athlete": {"displayName": "No Link"}}, {"status": None, "athlete": {}}])
    d = N.listed(js)
    assert d["7"]["status"] == "Active" and d["1:No Link"]["status"] == "Out" and len(d) == 2


def test_a_bad_read_changes_nothing(tmp_path, espn, capsys):
    espn["js"] = feed(t1=[player(i, f"P {i}", "Out") for i in range(10)])
    N.run(T0, tmp_path)
    espn["js"] = feed(t1=[player(1, "P 1", "Out")])                           # 9 of 10 gone at once: not believable
    assert N.run(T0 + STEP, tmp_path) is None and "down from 10" in capsys.readouterr().err
    espn["js"] = feed(t1=[player(i, f"P {i}", "Out") for i in range(9)])      # the next good read picks up from before
    assert [r["player"] for r in rows(N.run(T0 + 2 * STEP, tmp_path))] == ["P 9"]


def test_a_league_out_of_season_is_skipped(tmp_path, espn):
    espn["js"] = feed(t1=[player(7, "A B", "Out")])
    assert N.run(dt.datetime(2026, 8, 1, tzinfo=dt.timezone.utc), tmp_path) is None and not (tmp_path / "state").exists()


def test_the_refresh_job_gets_the_news_from_the_check_job(tmp_path, monkeypatch):
    monkeypatch.setenv("HOOP2VEC_NEWS", '{"nba": {"1": "2026-12-25T21:20:00Z"}}')
    assert N.team_changes(T0, tmp_path) == {"nba": {"1": "2026-12-25T21:20:00Z"}}
    monkeypatch.setenv("HOOP2VEC_NEWS", "")                                    # the output is blank when a check fails
    assert N.team_changes(T0, tmp_path) == {}
