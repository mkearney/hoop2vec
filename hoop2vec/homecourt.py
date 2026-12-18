"""Inputs for each team's own home edge (ratings/kalman.py, hv > 0).

The dynamic rating learns a home edge for every team from its home results against its road results. Before a team
has a record, the edge starts from a prior built on two things known before the season:

* Last season's home crowd: the average log attendance of the team's home games (play-by-play game summaries), as
  a z-score among that season's teams. 2020-21 is skipped (empty arenas), so 2021-22 uses 2019-20. Teams with no
  attendance on record get 0, the average.
* Altitude: the home city's elevation above the league's average arena, in km. A visiting team that lives near sea
  level plays a mile up at Air Force, Wyoming, Colorado State, Utah State, and BYU, among others.

Elevations come from OpenTopoData's SRTM 90 m dataset at each team's home city and are kept in
artifacts/<league>/elevation.csv (``python -m hoop2vec elevation`` refreshes it).
"""
from __future__ import annotations

import json
import time
import urllib.request

import numpy as np
import pandas as pd

from .config import ARTIFACTS, PROC, USER_AGENT

ELEV = ARTIFACTS / "elevation.csv"
NO_CROWDS = (2021,)  # most arenas were empty or capped; that season's attendance says nothing about the next


def fetch_elevations() -> pd.DataFrame:
    """Elevation (m) of every team's home city in team_meta.csv, 100 locations a request, one request a second."""
    meta = pd.read_csv(ARTIFACTS / "team_meta.csv").dropna(subset=["lat", "lon"]).drop_duplicates("team")
    rows = []
    for i in range(0, len(meta), 100):
        chunk = meta.iloc[i:i + 100]
        locs = "|".join(f"{a:.5f},{b:.5f}" for a, b in zip(chunk["lat"], chunk["lon"]))
        req = urllib.request.Request(f"https://api.opentopodata.org/v1/srtm90m?locations={locs}",
                                     headers={"User-Agent": USER_AGENT})
        res = json.loads(urllib.request.urlopen(req, timeout=60).read())["results"]
        rows += [(t, r.get("elevation")) for t, r in zip(chunk["team"], res)]
        time.sleep(1.1)
    out = pd.DataFrame(rows, columns=["team", "elev_m"])
    out.to_csv(ELEV, index=False)
    return out


def attendance() -> pd.DataFrame:
    """Average log attendance of each team's home games, per (season, team), from the play-by-play game tables."""
    cw = pd.read_csv(ARTIFACTS / "crosswalk.csv", dtype={"espn_id": str})
    id2team = dict(zip(cw["espn_id"], cw["team"]))
    frames = []
    for f in sorted((PROC / "pbp").glob("*/games.parquet")):
        g = pd.read_parquet(f, columns=["season", "home_id", "neutral", "attendance"])
        g = g[(~g["neutral"].fillna(False).astype(bool)) & (pd.to_numeric(g["attendance"], errors="coerce") > 0)]
        frames.append(pd.DataFrame({"season": g["season"].astype(int), "team": g["home_id"].astype(str).map(id2team),
                                    "log_att": np.log(pd.to_numeric(g["attendance"]))}))
    if not frames:
        return pd.DataFrame(columns=["season", "team", "log_att", "n"])
    a = pd.concat(frames).dropna(subset=["team"])
    return a.groupby(["season", "team"])["log_att"].agg(["mean", "size"]).rename(
        columns={"mean": "log_att", "size": "n"}).reset_index()


def covariates(games: pd.DataFrame) -> dict:
    """{(season, team): (attendance z from last season, altitude above the average team in km)}."""
    teams = pd.concat([games[["season", "team_a"]].rename(columns={"team_a": "team"}),
                       games[["season", "team_b"]].rename(columns={"team_b": "team"})]).drop_duplicates()
    if "type" in games:
        d1 = games[games["type"] != "nond1"]
        d1t = set(d1["team_a"]) | set(d1["team_b"])
        teams = teams[teams["team"].isin(d1t)]
    a = attendance()
    a = a[(a["n"] >= 5) & ~a["season"].isin(NO_CROWDS)]
    a["z"] = a.groupby("season")["log_att"].transform(lambda x: (x - x.mean()) / x.std())
    z = {}
    for k in (2, 1):  # last season's crowds, else the season before (known before this one)
        z.update({(s + k, tm): v for s, tm, v in zip(a["season"], a["team"], a["z"])})
    t = teams.copy()
    t["z"] = [z.get((s, tm), np.nan) for s, tm in zip(t["season"], t["team"])]
    if ELEV.exists():
        e = pd.read_csv(ELEV).set_index("team")["elev_m"]
        el = t["team"].map(e)
        t["alt"] = (el - el.groupby(t["season"]).transform("mean")).fillna(0.0) / 1000.0
    else:
        t["alt"] = 0.0
    t["z"] = t["z"].fillna(0.0)
    return {(s, tm): (z, al) for s, tm, z, al in zip(t["season"], t["team"], t["z"], t["alt"])}
