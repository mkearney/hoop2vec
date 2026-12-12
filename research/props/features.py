"""Prop-bet study (research/props.md): pre-game features for every NBA player-game, from box scores before that game
and the injury report before tip-off.

Inputs: data/processed/pbp/<season>/{games,player_games}.parquet (the pipeline's play-by-play ingest), the tip-off
table from tipoffs.py, and history/nba/injuries_<season>.parquet (the league's injury reports, 2022 on).

Every feature for a game uses only earlier games and reports fetched before that game's tip-off. Rows are player-games
where the player got on the floor, since a prop on a player who doesn't play is void.

    python research/props/features.py <pbp dir> <tipoffs.parquet> <out.parquet> [game_lines.parquet]
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
STATS = ["pts", "reb", "ast", "tpm", "pra"]
HL = {"s": 4.0, "l": 15.0}       # EWMA half-lives in games: short and long


def load(pbp: Path, seasons) -> pd.DataFrame:
    frames = []
    for s in seasons:
        d = pbp / str(s)
        if not (d / "player_games.parquet").exists():
            continue
        p = pd.read_parquet(d / "player_games.parquet",
                            columns=["game_id", "team_id", "athlete_id", "starter", "dnp", "min", "pts", "oreb", "dreb",
                                     "ast", "tpm", "tpa", "fga", "fta", "tov"])
        g = pd.read_parquet(d / "games.parquet", columns=["game_id", "date", "season_type", "home_id", "away_id",
                                                          "home_line", "total_line"])
        p = p.merge(g, on="game_id")
        p["season"] = s
        frames.append(p)
    p = pd.concat(frames, ignore_index=True)
    for c in ("game_id", "team_id", "athlete_id", "home_id", "away_id"):
        p[c] = p[c].astype(str)
    p = p[p["season_type"].isin([2, 3, 5])]
    p["min"] = pd.to_numeric(p["min"], errors="coerce").fillna(0.0)
    p["played"] = (p["min"] > 0) & ~p["dnp"].fillna(False).astype(bool)
    p["reb"] = p["oreb"].fillna(0) + p["dreb"].fillna(0)
    p["pra"] = p["pts"].fillna(0) + p["reb"] + p["ast"].fillna(0)
    p["date"] = pd.to_datetime(p["date"])
    p["home"] = (p["team_id"] == p["home_id"]).astype(int)
    p["opp_id"] = np.where(p["home"] == 1, p["away_id"], p["home_id"])
    return p.sort_values(["athlete_id", "date", "game_id"]).reset_index(drop=True)


def _ewm_prev(x: pd.Series, by: pd.Series, hl: float) -> pd.Series:
    """EWMA of earlier rows within each group (the current row excluded)."""
    return x.groupby(by).transform(lambda s: s.shift(1).ewm(halflife=hl, ignore_na=True).mean())


def player_features(p: pd.DataFrame) -> pd.DataFrame:
    """Rolling minutes and per-minute rates from the player's earlier games (played games only)."""
    q = p[p["played"]].copy()
    key = q["athlete_id"] + "_" + q["season"].astype(str)
    q["gp"] = q.groupby(key).cumcount()                     # games already played this season
    for k, hl in HL.items():
        q[f"min_{k}"] = _ewm_prev(q["min"], key, hl)
        for st in STATS + ["fga", "fta", "tpa", "tov"]:
            q[f"{st}_{k}"] = _ewm_prev(q[st].astype(float), key, hl)
    q["min_last"] = q.groupby(key)["min"].shift(1)
    q["start_last"] = q.groupby(key)["starter"].shift(1).astype(float)
    q["start_rate"] = q.groupby(key)["starter"].transform(lambda s: s.astype(float).shift(1).ewm(halflife=4).mean())
    q["rest"] = q.groupby("athlete_id")["date"].diff().dt.days
    # last season's per-game line (prior for the first games of a season)
    ps = q.groupby(["athlete_id", "season"]).agg(pmin=("min", "mean"), **{f"p{st}": (st, "mean") for st in STATS},
                                                 pgp=("min", "size")).reset_index()
    ps["season"] += 1
    q = q.merge(ps, on=["athlete_id", "season"], how="left")
    return q


def team_context(p: pd.DataFrame, q: pd.DataFrame) -> pd.DataFrame:
    """Team games missed: how many of the team's games since the player's last appearance he sat out."""
    tg = p[["team_id", "date", "game_id"]].drop_duplicates().sort_values(["team_id", "date"])
    tg["team_n"] = tg.groupby("team_id").cumcount()
    q = q.merge(tg[["team_id", "game_id", "team_n"]], on=["team_id", "game_id"], how="left")
    q = q.sort_values(["athlete_id", "date", "game_id"])
    prev = q.groupby("athlete_id")["team_n"].shift(1)
    same_team = q.groupby("athlete_id")["team_id"].shift(1) == q["team_id"]
    q["missed"] = np.where(same_team, q["team_n"] - prev - 1, np.nan)
    return q


def injuries(p: pd.DataFrame, q: pd.DataFrame, tips: pd.DataFrame) -> pd.DataFrame:
    """Minutes and points the team loses to players listed Out or Doubtful on the last report before tip-off, counting
    only players in the recent rotation (played in one of the team's last three games)."""
    rep = []
    for f in sorted((ROOT / "history" / "nba").glob("injuries_*.parquet")):
        r = pd.read_parquet(f, columns=["pid", "status", "date", "fetched"])
        rep.append(r)
    rep = pd.concat(rep, ignore_index=True).dropna(subset=["pid"])
    rep["pid"] = rep["pid"].astype(str)
    f = rep["fetched"].astype(str)
    et = pd.to_datetime(f.where(f.str.endswith(" ET")).str.replace(" ET", ""), errors="coerce").dt.tz_localize(
        "America/New_York", ambiguous="NaT", nonexistent="NaT")
    utc = pd.to_datetime(f.where(f.str.endswith("Z")), errors="coerce", utc=True).dt.tz_convert("America/New_York")
    rep["at"] = et.fillna(utc)
    rep["date"] = pd.to_datetime(rep["date"])
    rep = rep.dropna(subset=["at"])
    out_status = rep["status"].isin(["Out", "Doubtful", "Suspension"])
    rep["out"], rep["q"] = out_status.astype(int), (rep["status"] == "Questionable").astype(int)

    g = q[["game_id", "team_id", "date"]].drop_duplicates().merge(tips[["game_id", "start"]], on="game_id", how="left")
    g["tip"] = pd.to_datetime(g["start"], utc=True).dt.tz_convert("America/New_York")
    g["date"] = pd.to_datetime(g["tip"].dt.date)      # the games table's date is the UTC date; reports use Eastern
    # the latest report for the game's date fetched before tip-off (each fetch is the full league list)
    r = rep.merge(g[["game_id", "date", "tip"]].drop_duplicates("game_id"), on="date")
    r = r[r["at"] < r["tip"]]
    r = r[r["at"] == r.groupby("game_id")["at"].transform("max")].drop_duplicates(["game_id", "pid"])
    # recent rotation: each player's minutes EWMA and team as of his last three team games
    rot = q[["athlete_id", "team_id", "team_n", "min_s", "min", "pts_s", "pts", "date"]].copy()
    # after a game, his updated short EWMA (approx: blend in that game's minutes)
    a = 1 - 0.5 ** (1 / HL["s"])
    rot["min_after"] = np.where(rot["min_s"].isna(), rot["min"], (1 - a) * rot["min_s"] + a * rot["min"])
    rot["pts_after"] = np.where(rot["pts_s"].isna(), rot["pts"], (1 - a) * rot["pts_s"] + a * rot["pts"])
    gg = q[["game_id", "team_id", "team_n"]].drop_duplicates()
    rows = []
    for k in (1, 2, 3):
        x = gg.assign(team_n=gg["team_n"] - k).merge(rot, on=["team_id", "team_n"])
        rows.append(x[["game_id", "team_id", "athlete_id", "min_after", "pts_after", "team_n"]].assign(k=k))
    rr = pd.concat(rows).sort_values("k").drop_duplicates(["game_id", "team_id", "athlete_id"])
    rr = rr.merge(r[["game_id", "pid", "out", "q"]].rename(columns={"pid": "athlete_id"}), on=["game_id", "athlete_id"],
                  how="left")
    rr["out"], rr["q"] = rr["out"].fillna(0), rr["q"].fillna(0)
    t = rr.assign(vmin=rr["min_after"] * rr["out"], vpts=rr["pts_after"] * rr["out"], qmin=rr["min_after"] * rr["q"])
    t = t.groupby(["game_id", "team_id"]).agg(vac_min=("vmin", "sum"), vac_pts=("vpts", "sum"), q_min=("qmin", "sum"),
                                              n_out=("out", "sum")).reset_index()
    have = set(r["game_id"])          # games with a report before tip; others get NaN
    q = q.merge(t, on=["game_id", "team_id"], how="left")
    for c in ("vac_min", "vac_pts", "q_min", "n_out"):
        q.loc[~q["game_id"].isin(have), c] = np.nan
    own = r[["game_id", "pid", "q"]].rename(columns={"pid": "athlete_id", "q": "self_q"})
    q = q.merge(own, on=["game_id", "athlete_id"], how="left")
    q.loc[q["game_id"].isin(have), "self_q"] = q.loc[q["game_id"].isin(have), "self_q"].fillna(0)
    return q


def market(q: pd.DataFrame, extra: pd.DataFrame | None = None) -> pd.DataFrame:
    """The game's closing spread from the player's team's side and the total. The games table has them for most
    seasons; 2023-24 and 2024-25 have none there, so ``extra`` (game_id, home_line, total_line, derived from the prop
    boards' team totals) fills them."""
    q["home_line"] = pd.to_numeric(q["home_line"], errors="coerce")
    q["total_line"] = pd.to_numeric(q["total_line"], errors="coerce")
    if extra is not None and len(extra):
        e = extra.set_index("game_id")
        miss = q["home_line"].isna()
        q.loc[miss, "home_line"] = q.loc[miss, "game_id"].map(e["home_line"])
        miss = q["total_line"].isna()
        q.loc[miss, "total_line"] = q.loc[miss, "game_id"].map(e["total_line"])
    q["team_spread"] = np.where(q["home"] == 1, q["home_line"], -q["home_line"])
    return q


def build(pbp: Path, tips_path: Path, extra_path: Path | None = None, seasons=range(2010, 2028)) -> pd.DataFrame:
    p = load(pbp, seasons)
    tips = pd.read_parquet(tips_path)
    tips["game_id"] = tips["game_id"].astype(str)
    q = player_features(p)
    q = team_context(p, q)
    q = injuries(p, q, tips)
    extra = pd.read_parquet(extra_path) if extra_path and Path(extra_path).exists() else None
    q = market(q, extra)
    return q


if __name__ == "__main__":
    out = build(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[4]) if len(sys.argv) > 4 else None)
    out.to_parquet(sys.argv[3], index=False)
    print(out.shape)
