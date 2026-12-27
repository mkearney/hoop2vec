"""Team colors and logos where the feed doesn't have them (teamcolors.py, games.team_meta)."""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import games
from hoop2vec.teamcolors import COLORS, college_colors

NEW, OLD = "https://a.espncdn.com/i/teamlogos/wnba/500/hou.png", "https://a.espncdn.com/i/teamlogos/wnba/500/con.png"
DONE = pd.DataFrame({"home_id": ["18", "4"], "home_location": ["Connecticut", "Houston"], "home_name": ["Connecticut Sun", "Houston Comets"],
                     "home_abbr": ["CON", "HOU"], "season": 2026, "neutral": "False", "city": ["Uncasville", "Houston"], "state": ["CT", "TX"]})


@pytest.fixture(autouse=True)
def no_map(monkeypatch):
    """team_meta also looks up where each city is, in a list it downloads. Nothing here needs that."""
    monkeypatch.setattr(games.geo, "geocode", lambda city, state: None)


def table(rows):
    return pd.DataFrame(rows, columns=["team", "espn_id", "location", "name", "abbr", "color", "alt_color", "logo"])


def test_colors_are_hex():
    assert all(c is None or (len(c) == 6 and int(c, 16) >= 0) for pair in COLORS.values() for c in pair)
    assert college_colors("2900", "000000", None) == ("512873", None)      # St. Thomas isn't black
    assert college_colors("150", "00539b", "ffffff") == ("00539b", "ffffff")


def test_a_franchise_that_moved_keeps_its_own_logo_and_color(monkeypatch):
    monkeypatch.setattr(games, "PRO_LEAGUE", True)
    monkeypatch.setattr(games, "LEAGUE", "wnba")
    comets = ("Comets", "4", "Houston", "Houston Comets", "HOU", "ce0e2d", "0c2340", NEW)
    cw = pd.DataFrame({"team": ["Sun", "Comets"], "espn_id": ["18", "4"]})
    m = games.team_meta(cw, DONE, table([comets, ("Sun", "18", "Connecticut", "Connecticut Sun", "CON", "f05023", "0a2240", OLD)])).set_index("team")
    assert (m.loc["Sun", "logo"], m.loc["Sun", "color"], m.loc["Sun", "city"]) == (OLD, "f05023", "Uncasville")
    m = games.team_meta(cw, DONE, table([comets])).set_index("team")       # a list without them: never a college's logo
    assert m.loc["Sun", "logo"] == OLD and m.loc["Comets", "logo"] == NEW


def test_colleges_listed_as_black_get_their_colors(monkeypatch):
    monkeypatch.setattr(games, "PRO_LEAGUE", False)
    cw = pd.DataFrame({"team": ["St. Thomas", "Duke"], "espn_id": ["2900", "150"]})
    have = table([("St. Thomas", "2900", "St. Thomas", "St. Thomas Tommies", "UST", "000000", np.nan, "x"), ("Duke", "150", "Duke", "Duke Blue Devils", "DUKE", "00539b", "ffffff", "y")])
    m = games.team_meta(cw, DONE, have).set_index("team")
    assert m.loc["St. Thomas", "color"] == "512873" and m.loc["Duke", "color"] == "00539b"
