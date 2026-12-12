"""Partial home court for neutral-site games near one team's home: tune its size on the season-ahead backtest.

    python research/near_home.py FEATURES.parquet BACKTEST_GAMES.parquet OUT_DIR [--seasons 2012-2026] [--nets 3]
                                 [--full PHI,KM]
    python research/near_home.py --report OUT_DIR [--seasons 2012-2026] [--holdout 2]

Set HOOP2VEC_LEAGUE=womens for the women's backtest (seasons 2022-2026).

FEATURES is the per-game table the pipeline writes (data/mens/processed/features.parquet; the edge-research Actions
artifact carries a copy), and BACKTEST_GAMES is a published backtest_games.parquet, used here only for its closing
lines (season, gid, line_a, book). Every test season is predicted by models fit on earlier seasons, as in
hoop2vec/model/backtest.py.

Default (tuning) mode: the linear model is refit for every (share, radius) pair in GRID; the matchup networks are
trained once per season with no near-home term and then predict the test season under each pair. Only ~1 percent of
training games are neutral games near one team's home, so this is close to retraining and much cheaper. --full PHI,KM
retrains both models with that setting, to confirm the pick. Per-season predictions are cached in OUT_DIR.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("HOOP2VEC_LEAGUE", "mens")

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from hoop2vec.config import FIRST_TRAIN_SEASON  # noqa: E402
from hoop2vec.model import backtest as BT  # noqa: E402
from hoop2vec.model import venue  # noqa: E402

GRID = [(0.0, 50.0)] + [(phi, km) for km in (30.0, 50.0, 80.0) for phi in (0.25, 0.5, 0.75, 1.0)]


def tag(phi, km):
    return f"p{phi:g}_k{km:g}"


def season_preds(f, S, nets, full):
    tr = BT.training_view(f[f["season"] < S])
    te = BT.pregame_view(f[f["season"] == S])
    P = te[["season", "date", "gid", "team_a", "team_b", "loc", "is_ncaa", "margin", "a_dist", "b_dist"]].copy()
    grid = [full] if full else GRID
    for phi, km in grid:
        venue.PHI, venue.KM = phi, km
        mu, sg, _ = BT.LinearGame().fit(tr).predict(te)
        P[f"mu_linear_{tag(phi, km)}"], P[f"sg_linear_{tag(phi, km)}"] = mu, sg
    if nets:
        venue.PHI, venue.KM = full if full else (0.0, 50.0)
        net = BT.Net(n_models=nets).fit(tr)
        for phi, km in grid:
            venue.PHI, venue.KM = phi, km
            mu, sg, _ = net.predict(te)
            P[f"mu_net_{tag(phi, km)}"], P[f"sg_net_{tag(phi, km)}"] = np.asarray(mu), np.asarray(sg)
    venue.PHI, venue.KM = 0.0, 0.0
    return P


def honest_blend(P, t):
    """The pipeline's blend column: each season's network weight is chosen on earlier test seasons only."""
    from scipy.stats import norm

    from hoop2vec.pipeline import _best_w
    Q = P.rename(columns={f"{k}_{m}_{t}": f"{k}_{m}" for k in ("mu", "sg") for m in ("net", "linear")})
    mu, sg = np.zeros(len(Q)), np.zeros(len(Q))
    for S in sorted(Q["season"].unique()):
        prev = Q[Q["season"] < S]
        w = _best_w(prev.copy())[0] if prev["season"].nunique() >= 2 else 0.5
        m = (Q["season"] == S).to_numpy()
        sub = Q.loc[m].copy()
        BT.blend(sub, "net", "linear", w, "x")
        mu[m], sg[m] = sub["mu_x"], sub["sg_x"]
    return mu, norm.cdf(mu / sg)


def report(out: Path, lo: int, hi: int, holdout: int, b: float = 0.2463, cut: float = 2.71):
    """Log loss (dev / holdout / affected games), the near team's average miss, and a replay of the bet rule (gap of
    at least ``cut`` points, the -110 break-even for edge slope ``b``) for every (share, radius) pair."""
    P = pd.concat([pd.read_parquet(out / f"grid_{S}.parquet") for S in range(lo, hi + 1)], ignore_index=True)
    y = P["margin"].to_numpy(); win = y > 0; line = P["line_a"].to_numpy()
    dev = (P["season"] <= hi - holdout).to_numpy()
    tags = sorted({c[len("mu_linear_"):] for c in P.columns if c.startswith("mu_linear_")},
                  key=lambda t: (float(t.split("_k")[1]), float(t.split("_k")[0][1:])))
    blends = {t: honest_blend(P, t) for t in tags}
    mu0, p0 = blends["p0_k50"]
    rows = []
    for t in tags:
        phi, km = float(t.split("_k")[0][1:]), float(t.split("_k")[1])
        mu, p = blends[t]
        nr = venue.near(P, km); aff = nr != 0
        miss0 = (nr * (y - mu0))[aff]
        gap = mu - line
        bet = np.isfinite(line) & (np.abs(gap) >= cut) & (np.abs(gap) <= 12)
        cov = np.sign(gap) * (y - line)
        rec = lambda m: f"{int((m & (cov > 0)).sum())}-{int((m & (cov < 0)).sum())}"  # noqa: E731
        rows.append({
            "share": phi, "km": km, "dev": BT.log_loss(win[dev], p[dev]), "holdout": BT.log_loss(win[~dev], p[~dev]),
            "dev_vs_none": BT.paired_ci(y[dev], p[dev], p0[dev])[0], "games": int(aff.sum()),
            "near_ll": BT.log_loss(win[aff], p[aff]), "near_ll_none": BT.log_loss(win[aff], p0[aff]),
            "near_miss": (nr * (y - mu))[aff].mean(), "near_miss_none": miss0.mean(),
            "near_miss_none_se": miss0.std() / np.sqrt(len(miss0)), "shift": (nr * (mu - mu0))[aff].mean(),
            "bets": rec(bet), "bets_against_near": rec(bet & aff & (np.sign(gap) == -nr)),
            "bets_for_near": rec(bet & aff & (np.sign(gap) == nr))})
    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
    print(pd.DataFrame(rows).round(4).to_string(index=False))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+", help="FEATURES BACKTEST_GAMES OUT_DIR, or OUT_DIR with --report")
    ap.add_argument("--seasons", default="2012-2026")
    ap.add_argument("--nets", type=int, default=3)
    ap.add_argument("--full", default=None, help="PHI,KM: retrain both models with this setting")
    ap.add_argument("--report", action="store_true", help="score the cached grid predictions in OUT_DIR")
    ap.add_argument("--holdout", type=int, default=2, help="last seasons scored separately (backtest.HOLDOUT_SEASONS)")
    a = ap.parse_args()
    lo, hi = (int(x) for x in a.seasons.split("-"))
    if a.report:
        report(Path(a.paths[0]), lo, hi, a.holdout)
        return
    a.features, a.backtest_games, a.out = a.paths
    full = tuple(float(x) for x in a.full.split(",")) if a.full else None
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    f = BT.add_derived(pd.read_parquet(a.features))
    f = f[f["played"] & f["margin"].notna() & (f["season"] >= FIRST_TRAIN_SEASON)]
    lines = pd.read_parquet(a.backtest_games, columns=["season", "gid", "line_a", "book"]).drop_duplicates(["season", "gid"])
    for S in range(lo, hi + 1):
        p = out / f"{'full_' + tag(*full) if full else 'grid'}_{S}.parquet"
        if p.exists():
            continue
        P = season_preds(f, S, a.nets, full).merge(lines, on=["season", "gid"], how="left")
        P.to_parquet(p, index=False)
        print(f"{S}: {len(P)} games, {int((venue.near(P, 50) != 0).sum())} neutral games near one team's home",
              flush=True)


if __name__ == "__main__":
    main()
