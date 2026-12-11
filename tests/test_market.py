"""Market snapshots: parsing ESPN's odds, pairing lines with our forecasts, and the per-game table."""
import datetime as dt
import gzip
import json

import pytest

from hoop2vec import market as M

ODDS = {"provider": {"name": "DraftKings"}, "details": "HOU -9.5", "overUnder": 221.5, "spread": -9.5,
        "homeTeamOdds": {"favoriteAtOpen": True},
        "moneyline": {"home": {"close": {"odds": "-438"}, "open": {"odds": "-341"}},
                      "away": {"close": {"odds": "+341"}, "open": {"odds": "EVEN"}}},
        "pointSpread": {"home": {"close": {"line": "-9.5", "odds": "-111"}, "open": {"line": "-8.5", "odds": "-115"}},
                        "away": {"close": {"line": "+9.5", "odds": "-108"}, "open": {"line": "+8.5", "odds": "OFF"}}},
        "total": {"over": {"close": {"line": "o221.5", "odds": "-107"}, "open": {"line": "o220.5", "odds": "-110"}},
                  "under": {"close": {"line": "u221.5", "odds": "-113"}, "open": {"line": "u220.5", "odds": "-110"}}}}


def event(eid, state, home="10", away="21", odds=True, scores=(None, None)):
    comp = {"status": {"type": {"state": state}}, "neutralSite": False,
            "competitors": [{"homeAway": "home", "team": {"id": home, "abbreviation": "HOU"}, "score": scores[0]},
                            {"homeAway": "away", "team": {"id": away, "abbreviation": "PHX"}, "score": scores[1]}]}
    if odds:
        comp["odds"] = [ODDS]
    return {"id": eid, "date": "2026-12-06T20:30Z", "season": {"year": 2027, "type": 2}, "competitions": [comp]}


def test_parse_odds_reads_open_and_current_prices():
    r = M.parse_odds(ODDS)
    assert r["home_spread_open"] == -8.5 and r["home_spread_cur"] == -9.5
    assert r["home_ml_cur"] == -438 and r["away_ml_open"] == 100     # EVEN is +100
    assert r["away_spread_odds_open"] is None                          # OFF the board
    assert r["total_open"] == 220.5 and r["total_cur"] == 221.5
    assert "raw" not in r
    assert "raw" in M.parse_odds({"provider": {"name": "X"}, "someNewField": 1})   # unknown shape: keep it whole


def test_forecast_turned_to_the_home_side():
    f = {"p_a": 0.3, "margin_a": -4.0, "a_espn": "21", "loc": 0, "total": 150.0}
    assert M._home_side(f, "10") == {"p_home": pytest.approx(0.7), "margin_home": 4.0, "total": 150.0}
    assert M._home_side(f, "21")["p_home"] == 0.3
    assert M._home_side({**f, "a_espn": None, "loc": 1}, "10")["margin_home"] == -4.0
    assert M._home_side({**f, "a_espn": None, "loc": 0}, "10")["p_home"] is None   # neutral and no id: unknown
    # each model's margin turns with the blend
    g = {**f, "parts": {"net": -5.0, "linear": -3.0}, "parts_at": "2026-12-06 04:17 UTC"}
    assert M._home_side(g, "10")["parts"] == {"net": 5.0, "linear": 3.0}
    assert M._home_side(g, "21")["parts"] == {"net": -5.0, "linear": -3.0}


def test_snapshot_pairs_lines_with_forecasts(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "OUT", tmp_path)

    def fake_get(url, timeout=30):
        if "scoreboard" in url:
            return {"events": [event("1", "pre"), event("2", "post", odds=False, scores=("101", "99"))]}
        if url.endswith("games.json"):
            return {"upcoming": [{"eid": "1", "team_a": "Suns", "a_espn": "21", "loc": -1, "p_a": 0.25,
                                  "margin": -8.0, "pts_a": 106.0, "pts_b": 114.0}]}
        if url.endswith("meta.json"):
            return {"updated": "2026-12-06 04:17 UTC"}
        if url.endswith("parts.json"):
            return {"updated": "2026-12-06 04:17 UTC", "side": "team_a",
                    "games": {"1": {"a_espn": "21", "loc": -1, "net": -9.0, "linear": -7.0}}}
        raise AssertionError(url)

    monkeypatch.setattr(M, "_get", fake_get)
    p = M.snapshot(now=dt.datetime(2026, 12, 6, 15, 3, tzinfo=dt.timezone.utc), leagues=["nba"])
    rows = [json.loads(x) for x in gzip.open(p, "rt")]
    pre = [r for r in rows if r["state"] == "pre"]
    assert pre and all(r["model_p_home"] == 0.75 and r["model_margin_home"] == 8.0 for r in pre)
    assert pre[0]["model_total"] == 220.0 and pre[0]["model_at"] == "2026-12-06 04:17 UTC"
    assert pre[0]["model_parts_home"] == {"net": 9.0, "linear": 7.0}    # the Suns (team_a) are the visitors
    assert pre[0]["model_parts_at"] == "2026-12-06 04:17 UTC"
    assert any(r["state"] == "post" and r["home_score"] == 101 for r in rows)   # finals on the hourly run
    # a run that isn't the hourly one keeps lines only
    p2 = M.snapshot(now=dt.datetime(2026, 12, 6, 15, 23, tzinfo=dt.timezone.utc), leagues=["nba"])
    assert {json.loads(x)["state"] for x in gzip.open(p2, "rt")} == {"pre"}


def test_games_table_and_closing_line_value():
    import pandas as pd
    base = {"league": "nfl", "event_id": "9", "state": "pre", "season": 2026, "season_type": 2, "home": "ATL",
            "away": "DET", "home_id": "1", "away_id": "8", "provider": "DraftKings", "book_rank": 0,
            "start": "2026-12-06T18:00Z", "home_spread_open": 3.5, "total_open": 47.5, "home_ml_open": 154,
            "away_ml_open": -185, "total_cur": 50, "home_spread_odds_cur": -110, "away_spread_odds_cur": -110,
            "model_p_home": 0.17, "model_margin_home": -11.0, "model_total": 50.2, "model_at": "2026-12-05 18:49 UTC"}
    t = pd.DataFrame([
        {**base, "ts": "2026-12-03T12:00:00Z", "home_spread_cur": 3.5, "home_ml_cur": 154, "away_ml_cur": -185},
        {**base, "ts": "2026-12-06T17:50:00Z", "home_spread_cur": 6.5, "home_ml_cur": 253, "away_ml_cur": -312},
        {**base, "ts": "2026-12-06T18:30:00Z", "home_spread_cur": 9.5, "home_ml_cur": 400, "away_ml_cur": -500},  # after tip
        {"league": "nfl", "event_id": "9", "state": "post", "ts": "2026-12-06T22:00:00Z", "home_score": 13,
         "away_score": 30},
    ])
    t["ts"] = pd.to_datetime(t["ts"], utc=True)
    t["start"] = pd.to_datetime(t["start"], utc=True)
    g = M.games(t)
    assert len(g) == 1
    r = g.iloc[0]
    assert r["bet_spread"] == 3.5 and r["close_home_spread_cur"] == 6.5 and r["n_ticks"] == 2
    assert r["margin"] == -17
    assert 0.2 < r["close_p_home"] < 0.3            # no-vig moneyline probability at the close
    out = M.report(pd.concat([g] * 5, ignore_index=True))
    assert "line moved our way 100%" in out and "mean CLV +3.00 pts" in out


def test_snapshot_without_parts_file(tmp_path, monkeypatch):
    """A site that doesn't publish parts.json yet still gets its forecast saved, without component margins."""
    monkeypatch.setattr(M, "OUT", tmp_path)

    def fake_get(url, timeout=30):
        if "scoreboard" in url:
            return {"events": [event("1", "pre")]}
        if url.endswith("games.json"):
            return {"upcoming": [{"id": "1", "p_home": 0.6, "margin": 2.0, "total": 44.0}]}
        if url.endswith("meta.json"):
            return {"updated": "2026-12-06 04:17 UTC"}
        raise OSError("404")

    monkeypatch.setattr(M, "_get", fake_get)
    p = M.snapshot(now=dt.datetime(2026, 12, 6, 15, 23, tzinfo=dt.timezone.utc), leagues=["nfl"])
    pre = [json.loads(x) for x in gzip.open(p, "rt")]
    assert pre[0]["model_margin_home"] == 2.0 and "model_parts_home" not in pre[0]


def test_games_table_keeps_component_margins():
    import pandas as pd
    base = {"league": "nba", "event_id": "5", "state": "pre", "season": 2027, "season_type": 2, "home": "HOU",
            "away": "PHX", "home_id": "10", "away_id": "21", "provider": "DraftKings", "book_rank": 0,
            "start": "2026-12-06T20:30Z", "home_spread_open": -8.5, "total_open": 220.5, "home_ml_open": -341,
            "away_ml_open": 100, "total_cur": 221.5, "home_ml_cur": -438, "away_ml_cur": 341,
            "home_spread_odds_cur": -110, "away_spread_odds_cur": -110, "model_p_home": 0.75,
            "model_margin_home": 8.0, "model_total": 220.0, "model_at": "x"}
    t = pd.DataFrame([
        {**base, "ts": "2026-12-06T12:00:00Z", "home_spread_cur": -8.5, "model_parts_home": {"net": 9.0, "linear": 7.0}},
        {**base, "ts": "2026-12-06T20:00:00Z", "home_spread_cur": -9.5, "model_parts_home": {"net": 10.0, "linear": 7.5}},
        {"league": "nba", "event_id": "5", "state": "post", "ts": "2026-12-06T23:00:00Z", "home_score": 110,
         "away_score": 100},
    ])
    t["ts"] = pd.to_datetime(t["ts"], utc=True)
    t["start"] = pd.to_datetime(t["start"], utc=True)
    r = M.games(t).iloc[0]
    assert r["bet_parts"] == {"net": 9.0, "linear": 7.0} and r["close_model_parts_home"]["net"] == 10.0


def test_forecast_parts_file():
    import pandas as pd
    from hoop2vec import pipeline as PL
    soon = pd.DataFrame({"eid": ["1", None], "a_espn": ["21", "3"], "loc": [-1, 0], "margin_net": [-9.004, 1.0],
                         "margin_linear": [float("nan"), 2.0]})
    out = PL.forecast_parts(soon, 0.6)
    assert out["side"] == "team_a" and out["w_net"] == 0.6
    assert out["games"] == {"1": {"a_espn": "21", "loc": -1, "net": -9.0, "linear": None}}   # no event id: left out
    assert PL.forecast_parts(pd.DataFrame(), 0.6)["games"] == {}
    json.dumps(out, allow_nan=False)
