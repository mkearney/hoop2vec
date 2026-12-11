"""Build one table of backtest games with closing spreads, for the bet-filter study (research/bet_filter.md).

Every row is a game from a season-ahead backtest: our forecast, the closing spread, the result, and the facts about
the game a filter could use. Everything is from team_a's side (in football, team_a is the home team). Rolling
features use only games before this one.

    python research/bet_filter/build.py --mens PATH --nba PATH --hike2vec PATH [--out PATH]

--mens and --nba are backtest_games.parquet files (the backtest workflow and the Dec 2026 edge-research run upload
them as artifacts; they aren't committed). --hike2vec is a checkout of the hike2vec repository, whose backtests are.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

BASKET_COMPS = ["mu_elo", "mu_efficiency", "mu_kalman", "mu_linear", "mu_net"]
FOOT_COMPS = ["elo", "points", "kalman", "linear", "net"]


def basketball(path: str, league: str) -> pd.DataFrame:
    P = pd.read_parquet(path)
    book = P["book"].fillna(False).astype(bool)
    # 2014-2023: the books' median close (lines.CLOSE_SEASONS); 2026 on: one sportsbook's close
    close_ok = P["season"].between(2014, 2023) | book
    out = pd.DataFrame({
        "league": league, "season": P["season"].astype(int), "date": pd.to_datetime(P["date"]),
        "wk": np.nan, "gid": P["gid"].astype(str), "team_a": P["team_a"].astype(str), "team_b": P["team_b"].astype(str),
        "loc_a": P["loc"].astype(int), "post": P["is_ncaa"].fillna(False).astype(bool),
        "forecast_a": P["mu_blend"].astype(float), "line_a": P["line_a"].where(close_ok).astype(float),
        "margin_a": P["margin"].astype(float), "sd_fc": P["sg_blend"].astype(float),
        "single_book": book,
    })
    C = P[BASKET_COMPS].to_numpy(float)
    out["comp_sd"] = C.std(axis=1)
    out["comps"] = list(C)
    return out


def football(repo: Path, league: str) -> pd.DataFrame:
    sys.path.insert(0, str(repo))
    from hike2vec import edge
    bt = pd.read_pickle(repo / "artifacts" / league / "backtest.pkl")
    lines = pd.read_parquet(repo / "history" / league / "lines.parquet")
    close = pd.read_parquet(repo / "history" / league / "lines_close.parquet")
    t = edge.table(bt, lines, close)
    hl = t["gap_spread"] - t["blend"]                     # home line, negative = home favored
    single = t["season"] >= 2024
    out = pd.DataFrame({
        "league": league, "season": t["season"].astype(int), "date": pd.NaT, "wk": t["wk"].astype(float),
        "gid": t["event_id"].astype(str), "team_a": t["a_team"].astype(str), "team_b": t["b_team"].astype(str),
        "loc_a": np.where(t["stype"] == 3, 0, 1), "post": t["stype"] == 3,
        "forecast_a": t["blend"].astype(float), "line_a": -hl.astype(float), "margin_a": t["margin"].astype(float),
        "sd_fc": t["sigma"].astype(float), "single_book": single & hl.notna(),
    })
    if league == "nfl":
        # nflverse's closing spread fills the seasons ESPN's odds lists miss (2012-13, 2024, most of 2025). Where
        # both exist they agree to the half point in 98 percent of games.
        g = pd.read_csv(repo / "research" / "expectations" / "games.csv.gz")
        g = g[g["espn"].notna()].assign(gid=lambda x: x["espn"].astype("int64").astype(str))
        g = g.drop_duplicates("gid").set_index("gid")
        nv = out["gid"].map(g["spread_line"]).astype(float)
        out["line_src_nflverse"] = out["line_a"].isna() & nv.notna()
        out["line_a"] = out["line_a"].fillna(nv)
        out["single_book"] = out["single_book"] & ~out["line_src_nflverse"]
        out["loc_a"] = np.where(out["gid"].map(g["location"]).eq("Neutral"), 0, 1)
        out["rest_a"] = out["gid"].map(g["home_rest"]).astype(float)
        out["rest_b"] = out["gid"].map(g["away_rest"]).astype(float)
        out["div_game"] = out["gid"].map(g["div_game"]).astype(float)
        out = out.drop(columns="line_src_nflverse")
    C = t[FOOT_COMPS].to_numpy(float)
    out["comp_sd"] = C.std(axis=1)
    out["comps"] = list(C)
    return out


def rolling(df: pd.DataFrame) -> pd.DataFrame:
    """Per team, from games before this one in the same season: games played, rest days, the model's average miss
    (result minus our forecast) and the line's average miss over the last 5 games, and the season so far."""
    df = df.reset_index(drop=True).assign(row=lambda x: np.arange(len(x)))
    order = df["date"].astype("int64") if df["date"].notna().all() else df["wk"]
    a = pd.DataFrame({"row": df["row"], "side": "a", "team": df["team_a"], "season": df["season"], "t": order,
                      "date": df["date"], "miss": df["margin_a"] - df["forecast_a"], "ats": df["margin_a"] - df["line_a"]})
    b = pd.DataFrame({"row": df["row"], "side": "b", "team": df["team_b"], "season": df["season"], "t": order,
                      "date": df["date"], "miss": -(df["margin_a"] - df["forecast_a"]), "ats": -(df["margin_a"] - df["line_a"])})
    L = pd.concat([a, b]).sort_values(["season", "team", "t", "row"]).reset_index(drop=True)
    g = L.groupby(["season", "team"], sort=False)
    L["gp"] = g.cumcount()
    L["miss5"] = g["miss"].transform(lambda s: s.shift(1).rolling(5, min_periods=3).mean())
    L["miss_season"] = g["miss"].transform(lambda s: s.shift(1).expanding(min_periods=3).mean())
    L["ats5"] = g["ats"].transform(lambda s: s.shift(1).rolling(5, min_periods=3).mean())
    if df["date"].notna().all():
        L["rest"] = g["date"].transform(lambda s: s.diff().dt.days).clip(upper=7)
    cols = ["gp", "miss5", "miss_season", "ats5"] + (["rest"] if "rest" in L else [])
    for side in ("a", "b"):
        x = L[L["side"] == side].set_index("row")[cols]
        for c in cols:
            if c == "rest" and f"rest_{side}" in df:
                continue
            df[f"{c}_{side}"] = df["row"].map(x[c])
    return df.drop(columns="row")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mens", required=True)
    ap.add_argument("--nba", required=True)
    ap.add_argument("--hike2vec", required=True)
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "results" / "bet_filter_games.parquet"))
    a = ap.parse_args()
    parts = [basketball(a.mens, "mens"), basketball(a.nba, "nba"),
             football(Path(a.hike2vec), "nfl"), football(Path(a.hike2vec), "cfb")]
    out = pd.concat([rolling(p) for p in parts], ignore_index=True)
    out["comps"] = out["comps"].apply(lambda v: [float(x) for x in v])
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(a.out, index=False)
    lined = out[out["line_a"].notna()]
    print(lined.groupby("league").agg(games=("gid", "size"), first=("season", "min"), last=("season", "max"),
                                      single_book=("single_book", "sum")).to_string())


if __name__ == "__main__":
    main()
