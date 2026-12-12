"""Team shooting luck so far this season, by shot type, and how much of it should carry over.

Field-goal luck uses the same rule as ``hoop2vec/ratings/shot_luck.py``: each located attempt's expected make rate
comes from the two earlier seasons at that zone and distance, so luck is made-shot points minus expected points.
Free-throw luck is each shooter's makes minus what the shooter's rate over the two earlier seasons predicts (shrunk
toward the league rate; rookies get the league rate).

Carry-over: in every earlier season with shots, take each team's first N games (N = the median games played so far
this season) and its remaining games. The slope of rest-of-season luck on first-N luck, both measured against that
season's league average, is the share of early luck that holds up. A slope near zero means it all washes out.

Writes out/shooting_luck_current.csv, out/shooting_luck_carryover.csv, and out/shooting_luck.md.

    HOOP2VEC_LEAGUE=nba python research/shooting_luck.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("HOOP2VEC_LEAGUE", "nba")

from hoop2vec.config import PROC, current_season  # noqa: E402
from hoop2vec.ratings.shot_luck import _cells, _rates  # noqa: E402

ZONES = ["rim", "smid", "lmid", "c3", "ab3"]
PARTS = ZONES + ["ft"]
FT_SHRINK = 75.0          # pseudo-attempts pulling a shooter's free-throw rate toward the league rate
REG = {2, 6}              # ESPN season types: regular season, NBA Cup knockout games
OUT = Path(os.environ.get("OUT", "out"))
BASE = PROC / "pbp"


def read(season: int, table: str, cols=None) -> pd.DataFrame | None:
    f = BASE / str(season) / f"{table}.parquet"
    return pd.read_parquet(f, columns=cols) if f.exists() else None


def season_games(season: int) -> pd.DataFrame:
    g = read(season, "games")
    if "season_type" in g:
        g = g[pd.to_numeric(g["season_type"], errors="coerce").isin(REG)]
    return g[["game_id", "date", "home_id", "away_id", "home_name", "away_name"]].astype(
        {"game_id": str, "home_id": str, "away_id": str})


def fg_luck(season: int, frames: dict) -> pd.DataFrame:
    prev = [frames[t] for t in (season - 2, season - 1) if t in frames]
    cell, zone = _rates(pd.concat(prev))
    cur = frames[season]
    p = cell.reindex(pd.MultiIndex.from_arrays([cur["zone"], cur["ft"]])).to_numpy()
    p = np.where(np.isnan(p), zone.reindex(cur["zone"]).to_numpy(), p)
    cur = cur.assign(luck=cur["pts"] * (cur["made"].astype(float) - p))
    t = cur.pivot_table(index=["game_id", "team_id"], columns="zone", values="luck", aggfunc="sum", fill_value=0.0)
    n = cur.groupby(["game_id", "team_id"]).size().rename("fga_located")
    return t.reindex(columns=ZONES, fill_value=0.0).join(n).reset_index()


def ft_luck(season: int) -> pd.DataFrame | None:
    cols = ["game_id", "team_id", "athlete_id", "ftm", "fta"]
    cur = read(season, "player_games", cols)
    prev = [d for d in (read(t, "player_games", cols) for t in (season - 2, season - 1)) if d is not None]
    if cur is None or not prev:
        return None
    pv = pd.concat(prev)
    lg = pv["ftm"].sum() / pv["fta"].sum()
    by = pv.groupby("athlete_id")[["ftm", "fta"]].sum()
    rate = (by["ftm"] + FT_SHRINK * lg) / (by["fta"] + FT_SHRINK)
    exp = cur["athlete_id"].map(rate).fillna(lg).to_numpy()
    cur = cur.assign(ft=cur["ftm"].fillna(0) - cur["fta"].fillna(0) * exp, fta=cur["fta"].fillna(0))
    return cur.groupby(["game_id", "team_id"])[["ft", "fta"]].sum().reset_index()


def team_games(season: int, frames: dict) -> pd.DataFrame:
    """One row per team per regular-season game: luck by part, total, and the opponent's total."""
    games = season_games(season)
    L = fg_luck(season, frames).astype({"game_id": str, "team_id": str})
    F = ft_luck(season)
    if F is not None:
        L = L.merge(F.astype({"game_id": str, "team_id": str}), on=["game_id", "team_id"], how="left")
    else:
        L["ft"], L["fta"] = np.nan, np.nan
    L = L.merge(games, on="game_id")
    L["opp_id"] = np.where(L["team_id"] == L["home_id"], L["away_id"], L["home_id"])
    L["name"] = np.where(L["team_id"] == L["home_id"], L["home_name"], L["away_name"])
    L["fg"] = L[ZONES].sum(axis=1)
    L["total"] = L["fg"] + L["ft"].fillna(0)
    opp = L[["game_id", "team_id", "total", "fg"]].rename(columns={"team_id": "opp_id", "total": "opp_total",
                                                                   "fg": "opp_fg"})
    L = L.merge(opp, on=["game_id", "opp_id"], how="left")
    L["season"] = season
    return L.drop(columns=["home_id", "away_id", "home_name", "away_name"])


def centered(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    """Per-game means by team, minus the league's per-game mean over the same rows."""
    m = df.groupby("team_id")[cols].mean()
    return m - df[cols].mean()


def carryover(hist: pd.DataFrame, n_first: int, cols: list[str], boot: int = 400) -> pd.DataFrame:
    xs, ys, keys = [], [], []
    for s, d in hist.groupby("season"):
        d = d.sort_values(["date", "game_id"])
        d["k"] = d.groupby("team_id").cumcount()
        if d.groupby("team_id")["k"].max().min() < n_first + 20:
            continue  # short or incomplete season
        first, rest = d[d["k"] < n_first], d[d["k"] >= n_first]
        x, y = centered(first, cols), centered(rest, cols)
        xs.append(x)
        ys.append(y.reindex(x.index))
        keys += [s] * len(x)
    X, Y = pd.concat(xs), pd.concat(ys)
    rng = np.random.default_rng(7)
    rows = []
    for c in cols:
        x, y = X[c].to_numpy(), Y[c].to_numpy()
        ok = ~(np.isnan(x) | np.isnan(y))
        x, y = x[ok], y[ok]
        slope = float(x @ y / (x @ x))
        bs = []
        for _ in range(boot):
            i = rng.integers(0, len(x), len(x))
            bs.append(x[i] @ y[i] / (x[i] @ x[i]))
        rows.append(dict(part=c, slope=slope, lo=float(np.quantile(bs, 0.05)), hi=float(np.quantile(bs, 0.95)),
                         sd_first=float(x.std()), sd_rest=float(y.std()), n=int(len(x))))
    out = pd.DataFrame(rows)
    out.attrs["seasons"] = sorted(set(keys))
    # Does adding up each shot type's carry-over predict a team's total better than one slope on the total?
    sl = out.set_index("part")["slope"]
    ok = X[PARTS].notna().all(axis=1) & Y["total"].notna()
    y = Y.loc[ok, "total"]
    by_part = (X.loc[ok, PARTS] * sl[PARTS]).sum(axis=1)
    one = X.loc[ok, "total"] * sl["total"]
    out.attrs["rmse"] = {k: float(np.sqrt(((y - v) ** 2).mean())) for k, v in
                         (("zero", 0 * y), ("one slope", one), ("by shot type", by_part))}
    return out


def main():
    cur_season = current_season()
    seasons = sorted(int(p.name) for p in BASE.iterdir() if (p / "shots.parquet").exists())
    print("seasons with shots:", seasons)
    frames = {s: _cells(read(s, "shots", ["game_id", "team_id", "x", "y", "made", "zone"])) for s in seasons}
    tg = {s: team_games(s, frames) for s in seasons if s - 1 in frames or s - 2 in frames}
    cur = tg[cur_season]
    cols = PARTS + ["fg", "total", "opp_fg", "opp_total"]

    gp = cur.groupby("team_id").size().rename("gp")
    names = cur.groupby("team_id")["name"].last()
    now = centered(cur, cols).join(gp).join(names)
    n_first = int(gp.median())

    hist = pd.concat([tg[s] for s in tg if s < cur_season and s != 2020], ignore_index=True)  # 2020: bubble season
    co = carryover(hist, n_first, cols)
    slope = co.set_index("part")["slope"]
    for c in cols:
        now[f"{c}_next"] = slope[c] * now[c]
    now["total_next_by_part"] = sum(now[f"{c}_next"] for c in PARTS)
    now = now.sort_values("total", ascending=False)

    OUT.mkdir(parents=True, exist_ok=True)
    now.round(4).to_csv(OUT / "shooting_luck_current.csv")
    co.round(4).to_csv(OUT / "shooting_luck_carryover.csv", index=False)
    last = cur["date"].max()
    md = [f"# Shooting luck, {cur_season} season through {last}", "",
          f"Median games played: {n_first}. Carry-over seasons: {co.attrs['seasons']}.", "",
          f"Rest-of-season total, RMSE per game: {co.attrs['rmse']}", "",
          "## Carry-over (slope of rest-of-season luck on first-N luck)", "", co.round(3).to_string(index=False), "",
          "## Teams (points per game vs league average)", "",
          now[["name", "gp"] + cols + ["total_next", "total_next_by_part"]].round(2).to_string(), ""]
    (OUT / "shooting_luck.md").write_text("\n".join(md))
    print("\n".join(md))


if __name__ == "__main__":
    main()
