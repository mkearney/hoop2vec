"""How often each current NBA coach's team wins from every in-game win chance, under that coach.

    HOOP2VEC_LEAGUE=nba python research/coach_wp/run.py OUT_DIR

Every moment of every game gets the in-game win probability (winprob.py) the way the backtest grades it: each season
from 2016 is predicted by a model trained only on earlier seasons, its log-odds scaled by a temperature fitted on earlier
graded seasons. The current season uses the published pregame forecasts (docs/nba/data/games.json) as the model's
pregame input; earlier seasons use the backtest's (artifacts/nba/backtest_games.parquet).

coaches_nba.csv lists each current coach's team and first season there. For a coach who took over during a season,
start_reg_games is how many of that season's regular-season games were theirs (the team's last N).

Writes bins.csv (coach, 5-point win-probability bin, moments, mean predicted chance, share won) and coaches.csv (games,
moments, wins, and the average gap between result and prediction).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("HOOP2VEC_LEAGUE", "nba")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from hoop2vec import winprob as W  # noqa: E402
from hoop2vec.config import current_season  # noqa: E402
from hoop2vec.ingest import season_dir  # noqa: E402

HERE = Path(__file__).resolve().parent
BINS = np.linspace(0, 1, 21)


def games_table(seasons) -> pd.DataFrame:
    out = []
    for s in seasons:
        f = season_dir(s) / "games.parquet"
        if f.exists():
            g = pd.read_parquet(f, columns=["game_id", "date", "season_type", "home_id", "away_id", "home_name"])
            out.append(g.assign(season=s))
    g = pd.concat(out, ignore_index=True)
    for c in ("game_id", "home_id", "away_id"):
        g[c] = g[c].astype(str).str.replace(r"\.0$", "", regex=True)
    return g.drop_duplicates("game_id")


def current_pregame(games: pd.DataFrame) -> pd.Series:
    """The published pregame margin for the home team, by game id, for this season's finished games."""
    js = json.loads((ROOT / "docs/nba/data/games.json").read_text())
    r = pd.DataFrame(js["recent"]).dropna(subset=["pred_margin"])
    r["id"] = r["id"].astype(str)
    r = r.merge(games[["game_id", "home_name"]], left_on="id", right_on="game_id")
    a_home = [str(a) in str(h) for a, h in zip(r["team_a"], r["home_name"])]
    return pd.Series(np.where(a_home, r["pred_margin"], -r["pred_margin"]), index=r["id"])


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    cur = current_season()
    seasons = range(W.FIRST, cur + 1)
    S = W.load_states(seasons)
    G = games_table(seasons)
    S["game_id"] = S["game_id"].astype(str)
    pre = W.pregame_margins()
    S = S[S["game_id"].isin(pre.index) | (S["season"] == cur)].reset_index(drop=True)
    pre_home = W.home_margins(S, pre)
    now = (S["season"] == cur).to_numpy()
    cp = current_pregame(G)
    pre_home[now] = S.loc[now, "game_id"].map(cp).to_numpy(float)
    keep = ~np.isnan(pre_home)
    S, pre_home = S[keep].reset_index(drop=True), pre_home[keep]
    print(f"states {len(S):,}, games {S['game_id'].nunique():,}, this season {S.loc[S['season'] == cur, 'game_id'].nunique()}")
    F = W.frame(S, pre_home)

    # season-ahead predictions, as in winprob.backtest
    rows = []
    for s in sorted(F["season"].unique()):
        if s < W.FIRST_TEST:
            continue
        tr, te = F[F["season"] < s], F[F["season"] == s]
        m = W.fit(tr)
        rows.append(pd.DataFrame({"season": s, "game_id": te["game_id"].to_numpy(), "idx": te.index.to_numpy(),
                                  "y": te["won"].to_numpy(), "z": m.decision_function(te[W.FEATURES].to_numpy(float))}))
        print(f"  season {s}: {len(te):,} states", flush=True)
    P = pd.concat(rows, ignore_index=True)
    P["p"] = W.tempered(P)
    P = P.merge(G[["game_id", "date", "season_type", "home_id", "away_id"]], on="game_id")

    C = pd.read_csv(HERE / "coaches_nba.csv", dtype={"team_id": str})
    bins, summ = [], []
    for c in C.itertuples():
        g = G[((G["home_id"] == c.team_id) | (G["away_id"] == c.team_id)) & (G["season"] >= c.start_season)]
        if pd.notna(c.start_reg_games):
            first = g[(g["season"] == c.start_season) & (g["season_type"] == 2)].sort_values("date")
            drop = first["game_id"].iloc[:max(len(first) - int(c.start_reg_games), 0)]
            g = g[~g["game_id"].isin(drop)]
        x = P[P["game_id"].isin(g["game_id"])].copy()
        if x.empty:
            continue
        home = (x["home_id"] == c.team_id).to_numpy()
        x["tp"] = np.where(home, x["p"], 1 - x["p"])
        x["ty"] = np.where(home, x["y"], 1 - x["y"])
        x["bin"] = np.clip(np.digitize(x["tp"], BINS) - 1, 0, 19)
        b = x.groupby("bin").agg(n=("ty", "size"), games=("game_id", "nunique"), p=("tp", "mean"), won=("ty", "mean"))
        bins.append(b.reset_index().assign(coach=c.coach, team=c.team))
        gw = x.groupby("game_id")["ty"].first()
        summ.append(dict(coach=c.coach, team=c.team, games=len(gw), wins=int(gw.sum()), moments=len(x),
                         first=str(x["date"].min()), last=str(x["date"].max()),
                         first_season=int(x["season"].min()), gap=float((x["ty"] - x["tp"]).mean())))
    pd.concat(bins).to_csv(out / "bins.csv", index=False)
    pd.DataFrame(summ).sort_values("gap", ascending=False).to_csv(out / "coaches.csv", index=False)
    print(pd.DataFrame(summ).sort_values("gap", ascending=False).to_string())


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "research/results/nba/coach_wp"))
