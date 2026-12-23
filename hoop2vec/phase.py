"""Which part of the season a game's player stats count for, in the pros: the regular season or the postseason.

It follows the leagues' own records (and ESPN's pages): the playoffs are the postseason, and two kinds of games count
for neither, the NBA's play-in and a cup's championship game (the NBA Cup, the WNBA Commissioner's Cup). Cup games
before the championship are regular-season games. College players have one line a season, tournaments included, as in
the NCAA's records, so every college game is "reg".

The split only changes the stats the site shows. Ratings, forecasts, and player priors still learn from every game.
"""
from __future__ import annotations

import pandas as pd

from .config import PRO_LEAGUE, RAW

REG, POST, OTHER = "reg", "post", "other"
CUP_FINAL = r"(?:In-Season Tournament|\bCup) Championship"
CUP_FINALS = {"401353913"}      # one ESPN didn't label: the WNBA's in 2021


def label(games: pd.DataFrame) -> pd.Series:
    """The phase of each game (game_id, season_type, note), from ESPN's season type (2 regular season, 3 playoffs,
    5 play-in) and its note."""
    if not PRO_LEAGUE:
        return pd.Series(REG, index=games.index)
    st = pd.to_numeric(games["season_type"], errors="coerce").fillna(2)
    note = games["note"].fillna("").astype(str) if "note" in games else pd.Series("", index=games.index)
    cup = note.str.contains(CUP_FINAL, case=False) | games["game_id"].astype(str).isin(CUP_FINALS)
    return st.map({2: REG, 3: POST}).fillna(OTHER).mask(cup, OTHER)


def of_games(season: int) -> pd.Series:
    """Game id (a string) -> phase, for every game on a season's schedule (the ingest's, which keeps ESPN's notes)."""
    if not PRO_LEAGUE:
        return pd.Series(dtype=object)
    f = RAW / "pbp_schedule" / f"{season}.parquet"
    if not f.exists():          # without it, the playoffs would count as regular season
        from .ingest import load_schedule
        load_schedule(season, refresh_recent=False)
    g = pd.read_parquet(f).dropna(subset=["game_id"]).drop_duplicates("game_id", keep="last")
    return pd.Series(label(g).to_numpy(), index=g["game_id"].astype(str))


def tag(game_ids: pd.Series, season: int) -> pd.Series:
    """The phase of each row, from its game id. A game that isn't on the schedule counts as regular season."""
    m = of_games(season)
    return game_ids.astype(str).map(m).fillna(REG) if len(m) else pd.Series(REG, index=game_ids.index)
