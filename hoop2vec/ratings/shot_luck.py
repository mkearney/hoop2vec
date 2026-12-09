"""Shot-location luck: each team's field-goal points above or below what its shot locations usually yield.

Every located field-goal attempt (``shots`` from the play-by-play ingest) falls in a cell: its zone (rim, short mid,
long mid, corner three, above-the-break three) and its distance from the basket in feet. A cell's expected make rate
comes from earlier seasons only (the two before, shrunk toward the zone's rate), so a game's luck is point-in-time.
The first season with shots uses its own rates; it's never a test season.

``game_luck`` gives, per game and side, made-shot points minus expected points over the located attempts. The Kalman
filter can discount a share of the opponent's luck in its defensive update (``RatingParams.shot_d``), the same way
``luck3_d`` discounts 3-point luck.
"""
from __future__ import annotations

from functools import lru_cache

import numpy as np
import pandas as pd

from ..config import PROC

SHRINK = 200.0   # pseudo-attempts pulling a cell's rate toward its zone's rate
MAX_FT = 30      # distances past this share one cell per zone


def _cells(s: pd.DataFrame) -> pd.DataFrame:
    d = np.sqrt((s["x"].to_numpy(float) - 25) ** 2 + s["y"].to_numpy(float) ** 2)
    s = s.assign(ft=np.minimum(np.round(d), MAX_FT).astype(int), pts=np.where(s["zone"].isin(["c3", "ab3"]), 3, 2))
    return s


def _rates(prev: pd.DataFrame) -> pd.Series:
    z = prev.groupby("zone")["made"].mean()
    c = prev.groupby(["zone", "ft"])["made"].agg(["sum", "count"])
    zr = z.reindex(c.index.get_level_values("zone")).to_numpy()
    return pd.Series((c["sum"].to_numpy() + SHRINK * zr) / (c["count"].to_numpy() + SHRINK), index=c.index), z


@lru_cache(maxsize=2)
def _game_luck_cached(root: str) -> pd.DataFrame:
    base = PROC / "pbp"
    seasons = sorted(int(p.name) for p in base.iterdir() if (p / "shots.parquet").exists()) if base.exists() else []
    frames = {s: _cells(pd.read_parquet(base / str(s) / "shots.parquet", columns=["game_id", "team_id", "x", "y",
                                                                                     "made", "zone"]))
              for s in seasons}
    out = []
    for s in seasons:
        prev = [frames[t] for t in (s - 2, s - 1) if t in frames]
        cell, zone = _rates(pd.concat(prev) if prev else frames[s])
        cur = frames[s]
        key = pd.MultiIndex.from_arrays([cur["zone"], cur["ft"]])
        p = cell.reindex(key).to_numpy()
        p = np.where(np.isnan(p), zone.reindex(cur["zone"]).to_numpy(), p)
        cur = cur.assign(luck=cur["pts"] * (cur["made"].astype(float) - p))
        g = cur.groupby(["game_id", "team_id"])["luck"].agg(["sum", "count"]).reset_index()
        out.append(g)
    if not out:
        return pd.DataFrame(columns=["game_id", "team_id", "luck", "n"])
    return pd.concat(out, ignore_index=True).rename(columns={"sum": "luck", "count": "n"})


def game_luck() -> pd.DataFrame:
    """(game_id, team_id, luck in points, n located attempts) for every game with located shots."""
    return _game_luck_cached(str(PROC))


def attach(games: pd.DataFrame, min_share: float = 0.8) -> pd.DataFrame:
    """Add a_sluck / b_sluck (points) to a games table keyed by event_id and a_id/b_id. A side whose located attempts
    cover less than ``min_share`` of its box-score attempts gets NaN, and the filter falls back to 3-point luck."""
    L = game_luck()
    if L.empty or "event_id" not in games.columns:
        return games
    L = L.set_index(["game_id", "team_id"])
    g = games.copy()
    for side in ("a", "b"):
        key = pd.MultiIndex.from_arrays([g["event_id"].astype(str), g[f"{side}_id"].astype(str)])
        r = L.reindex(key)
        ok = r["n"].to_numpy() >= min_share * g[f"{side}_fga"].to_numpy(float) if f"{side}_fga" in g else True
        g[f"{side}_sluck"] = np.where(ok, r["luck"].to_numpy(), np.nan)
    return g
