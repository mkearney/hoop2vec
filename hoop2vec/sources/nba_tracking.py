"""The NBA's player tracking tables (season totals), saved to history/nba for past seasons.

Since 2013-14 every NBA arena has cameras that follow the players and the ball. The league publishes season totals
built from them: distance run and speed, touches and time of possession, drives, passes and potential assists,
catch-and-shoot and pull-up shooting, rebound chances, shots at the rim allowed while defending, and (from 2015-16)
hustle stats like deflections and contested shots. These are aggregates, not coordinates.

The tables come from stats.nba.com, which drops requests from cloud machines (this container and GitHub's runners
both time out), so the fetch runs from a home connection. Raw responses are kept under
data/nba/raw/nba_stats/tracking/<season>/ and the tidy result goes to history/nba/tracking_<season>.parquet: one row
per NBA player id with every table's columns, prefixed by table ("drives_drives", "defend_lt6_d_fg_pct", ...).

    python -m hoop2vec tracking 2014-2026 --nba
"""
from __future__ import annotations

import gzip
import json
import re
import time

import pandas as pd
import requests

from ..config import HIST, RAW

FIRST_SEASON = 2014     # tracking started in 2013-14
HUSTLE_FIRST = 2016     # hustle stats started in 2015-16
GAP = 1.5               # seconds between requests
DIR = RAW / "nba_stats" / "tracking"
BASE = "https://stats.nba.com/stats/"
HEADERS = {
    # stats.nba.com ignores requests without browser-like headers (it never answers, so they time out)
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/131.0 Safari/537.36",
    "Referer": "https://www.nba.com/",
    "Origin": "https://www.nba.com",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
}
COMMON = dict(College="", Conference="", Country="", DateFrom="", DateTo="", Division="", DraftPick="", DraftYear="",
              GameScope="", Height="", LastNGames=0, LeagueID="00", Location="", Month=0, OpponentTeamID=0,
              Outcome="", PORound=0, PerMode="Totals", PlayerExperience="", PlayerOrTeam="Player", PlayerPosition="",
              SeasonSegment="", SeasonType="Regular Season", StarterBench="", TeamID=0, VsConference="",
              VsDivision="", Weight="")
# (short name, endpoint, extra params)
PT = ["SpeedDistance", "Rebounding", "Possessions", "CatchShoot", "PullUpShot", "Defense", "Drives", "Passing",
      "ElbowTouch", "PostTouch", "PaintTouch", "Efficiency"]
DEFEND = {"all": "Overall", "3pt": "3 Pointers", "2pt": "2 Pointers", "lt6": "Less Than 6Ft", "lt10": "Less Than 10Ft",
          "gt15": "Greater Than 15Ft"}
TABLES = ([(re.sub(r"(?<!^)(?=[A-Z])", "_", m).lower(), "leaguedashptstats", {"PtMeasureType": m}) for m in PT]
          + [(f"defend_{k}", "leaguedashptdefend", {"DefenseCategory": v}) for k, v in DEFEND.items()]
          + [("hustle", "leaguehustlestatsplayer", {})])
ID_COLS = {"player_id", "player_name", "player_last_team_id", "player_last_team_abbreviation", "team_id",
           "team_abbreviation", "close_def_person_id", "player_position", "age", "gp", "g", "w", "l", "min",
           "freq", "nickname"}

_session = requests.Session()
_session.headers.update(HEADERS)
_last = [0.0]


def season_str(season: int) -> str:
    """2026 -> "2025-26"."""
    return f"{season - 1}-{season % 100:02d}"


def fetch(season: int, name: str, endpoint: str, extra: dict) -> dict | None:
    """One table's JSON (cached on disk), or None when the source has nothing for that season."""
    f = DIR / str(season) / f"{name}.json.gz"
    if f.exists():
        with gzip.open(f, "rt", encoding="utf8") as fh:
            return json.load(fh)
    params = dict(COMMON, Season=season_str(season), **extra)
    if endpoint == "leaguedashptdefend":
        params.pop("PlayerOrTeam")
    if endpoint == "leaguehustlestatsplayer":
        params.pop("PlayerOrTeam")
    last = None
    for i in range(4):
        wait = _last[0] + GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            r = _session.get(BASE + endpoint, params=params, timeout=45)
            if r.status_code == 200:
                data = r.json()
                f.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(f, "wt", encoding="utf8") as fh:
                    json.dump(data, fh)
                return data
            last = f"HTTP {r.status_code}"
            if r.status_code in (400, 404):
                break
        except Exception as e:  # stats.nba.com often stalls instead of refusing
            last = repr(e)
        time.sleep(5 * 2 ** i)
    print(f"  {season} {name}: failed ({last})")
    return None


def frame(data: dict) -> pd.DataFrame:
    """The first result set as a DataFrame with lower-case column names."""
    rs = data.get("resultSets") or data.get("resultSet")
    rs = rs[0] if isinstance(rs, list) else rs
    return pd.DataFrame(rs["rowSet"], columns=[c.lower() for c in rs["headers"]])


def season_table(season: int) -> pd.DataFrame:
    """Every table for one season, merged to one row per player."""
    out = None
    for name, endpoint, extra in TABLES:
        if name == "hustle" and season < HUSTLE_FIRST:
            continue
        data = fetch(season, name, endpoint, extra)
        if data is None:
            continue
        d = frame(data)
        if not len(d):
            continue
        pid = "close_def_person_id" if "close_def_person_id" in d else "player_id"
        d = d.rename(columns={pid: "player_id"})
        if "player_last_team_abbreviation" in d:
            d = d.rename(columns={"player_last_team_abbreviation": "team_abbreviation",
                                  "player_last_team_id": "team_id"})
        keep = ["player_id"] + [c for c in d.columns if c not in ID_COLS]
        stats = d[keep].rename(columns={c: f"{name}_{c}" for c in keep if c != "player_id"})
        stats = stats.drop_duplicates("player_id")
        if out is None:
            base = [c for c in ("player_id", "player_name", "team_id", "team_abbreviation", "gp", "min") if c in d]
            out = d[base].drop_duplicates("player_id").merge(stats, on="player_id")
        else:
            out = out.merge(stats, on="player_id", how="outer")
            for c in ("player_name", "team_abbreviation"):
                if c in d:
                    out[c] = out[c].fillna(out["player_id"].map(d.drop_duplicates("player_id").set_index("player_id")[c]))
        print(f"  {season} {name}: {len(d)} players")
    if out is None:
        return pd.DataFrame()
    out.insert(0, "season", season)
    return out


def run(first: int, last: int):
    for s in range(max(first, FIRST_SEASON), last + 1):
        d = season_table(s)
        if not len(d):
            print(f"{s}: nothing fetched")
            continue
        HIST.mkdir(parents=True, exist_ok=True)
        p = HIST / f"tracking_{s}.parquet"
        d.to_parquet(p, compression="zstd", compression_level=19, index=False)
        print(f"{s}: {len(d)} players, {d.shape[1]} columns -> {p}")
