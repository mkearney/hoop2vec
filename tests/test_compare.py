"""Other sites' ratings for the men's compare view (hoop2vec/compare.py): the parsers and the join to our teams."""
import pandas as pd

from hoop2vec import compare

TR_HTML = b"""<html><body>
<select><option value="423" data-logo-url="/images/logos-teams/ncaa/250/356.png?v=1">Illinois</option>
<option value="615" data-logo-url="/images/logos-teams/ncaa/250/2197.png?v=1">E Illinois</option></select>
<table><tr><th>Rank</th></tr>
<tr class="div_428 team_423"><td>1</td><td><a href="#">Illinois</a> <small>(10-1)</small></td><td>31.6</td></tr>
<tr class="div_441 team_615"><td>300</td><td><a href="#">E Illinois</a></td><td>-12.4</td></tr>
<tr class="div_1 team_999"><td>301</td><td>Nobody</td><td>1.0</td></tr>
</table></body></html>"""

HASLAM_XML = b"""<?xml version="1.0"?><mydata>
<mr rk="1" t="Illinois" id="356" oe="142.1" de="91.6"/><mr rk="300" t="E Illinois" id="2197" oe="98.0" de="110.5"/>
<mr rk="301" t="Broken" id="1" oe="" de="100"/></mydata>"""

BPI = {"teams": [{"team": {"id": "356"}, "categories": [{"name": "bpi", "values": [28.4, 1.0]}]},
                 {"team": {"id": "2197"}, "categories": [{"name": "resume", "values": [4.0]}]}]}


def test_parse_tr_maps_site_ids_to_espn():
    assert compare.parse_tr(TR_HTML) == {"356": 31.6, "2197": -12.4}


def test_parse_haslam_margin():
    got = compare.parse_haslam(HASLAM_XML)
    assert set(got) == {"356", "2197"} and abs(got["356"] - 50.5) < 1e-9


def test_parse_bpi_skips_teams_without_bpi():
    assert compare.parse_bpi(BPI) == {"356": 28.4}


def test_build_joins_names_and_ids_and_drops_thin_sites():
    teams = pd.DataFrame({"espn_id": ["356", "2197"]}, index=["Illinois", "Eastern Illinois"])
    got = {"trank": {"by": "team", "vals": {"Illinois": 36.3, "Eastern Illinois": -10.0}},
           "bpi": {"by": "espn", "vals": {"356": 28.4}},   # one of two teams: left out
           "tr": {"by": "espn", "vals": {"356": 31.6, "2197": -12.4}}}
    d = compare.build(teams, got, "2026-12-17 12:00 UTC", 2027)
    assert [s["key"] for s in d["sites"]] == ["trank", "tr"]
    assert d["teams"]["Eastern Illinois"] == {"trank": -10.0, "tr": -12.4}


COOPER_CSV = b"""rank,team_id,team_name,team_short,team_code,conf,rating
1,illinois,Illinois,Illinois,ILL,Big Ten,2298.0
2,brighamyoung,BYU,BYU,BYU,Big 12,2014.0
3,michiganstate,Michigan St.,Michigan St.,MSU,Big Ten,2035.0
4,nowhere,Nowhere U,Nowhere,NOW,None,1500.0
"""


def test_parse_cooper_matches_school_slugs():
    meta = pd.DataFrame({"team": ["Illinois", "BYU", "Michigan St."], "location": ["Illinois", "BYU", "Michigan State"],
                         "name": ["Illinois Fighting Illini", "BYU Cougars", "Michigan State Spartans"]})
    assert compare.parse_cooper(COOPER_CSV, meta) == {"Illinois": 2298.0, "BYU": 2014.0, "Michigan St.": 2035.0}


def test_build_keeps_a_top_n_site_and_marks_it():
    teams = pd.DataFrame({"espn_id": [str(i) for i in range(100)]}, index=[f"T{i}" for i in range(100)])
    top = {f"T{i}": 2000.0 - i for i in range(25)}
    d = compare.build(teams, {"cooper": {"by": "team", "vals": top}}, "2026-12-17 12:00 UTC", 2027)
    assert d["sites"] == [{"key": "cooper", "name": "COOPER", "abbr": "COOP", "unit": "Elo-style rating", "top": 25}]
    thin = {f"T{i}": 2000.0 - i for i in range(10)}   # a short list means the source changed: left out
    assert compare.build(teams, {"cooper": {"by": "team", "vals": thin}}, "x", 2027)["sites"] == []


KENPOM = [{"TeamName": "Illinois", "AdjEM": 33.1, "RankAdjEM": 1}, {"TeamName": "Michigan State", "AdjEM": 25.0},
          {"TeamName": "Nowhere U", "AdjEM": -30.0}, {"TeamName": "Broken"}]


def test_parse_kenpom_matches_by_name_then_slug(capsys):
    meta = pd.DataFrame({"team": ["Illinois", "Michigan St."], "location": ["Illinois", "Michigan State"]})
    assert compare.parse_kenpom(KENPOM, meta) == {"Illinois": 33.1, "Michigan St.": 25.0}
    assert compare.parse_kenpom({"data": KENPOM}, meta) == {"Illinois": 33.1, "Michigan St.": 25.0}
    assert "Nowhere U" in capsys.readouterr().out


def test_fetch_skips_kenpom_without_a_key(monkeypatch):
    monkeypatch.delenv("KENPOM_API_KEY", raising=False)
    called = []
    monkeypatch.setattr(compare, "kenpom", lambda season: called.append(season) or {})
    monkeypatch.setattr(compare, "trank", lambda season: {"Illinois": 30.0})
    monkeypatch.setattr(compare, "cached_bytes", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    monkeypatch.setattr(compare, "cooper_csv", lambda: (_ for _ in ()).throw(RuntimeError("offline")))
    got = compare.fetch(2027)
    assert called == [] and list(got) == ["trank"]
