"""Where hoop2vec beats T-Rank, and whether an S-shaped calibration of the blend would help (men's).

    python research/trank_split.py [RUN]        RUN: a research/experiment.py run with the network (default baseline)

Reads the run's predictions (research/results/mens/RUN.parquet) and T-Rank's stored pre-game probabilities
(data/mens/processed/games.parquet), then prints the blend's log loss against T-Rank split by how close the game was
(the average of both systems' odds, so neither system picks the buckets), by month, and by roster continuity in
November and December, plus each system's calibration by phase. Last, a season-ahead test of bending the blend's
normal curve: p = Phi(a z + b z^3) with z = mu / sigma, fit separately for the first 30 days of a season and the
rest, each season on earlier test seasons only (the plain curve until two exist).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["HOOP2VEC_LEAGUE"] = "mens"

from hoop2vec import players as PL  # noqa: E402
from hoop2vec.config import FIRST_SEASON, PROC, current_season, season_start  # noqa: E402
from hoop2vec.model import backtest as BT  # noqa: E402
from hoop2vec.ratings import kalman as KAL  # noqa: E402


def ll(p, y):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def report(D, lab, m):
    s = D.loc[m]
    se = s["d"].std(ddof=1) / np.sqrt(len(s))
    print(f"  {lab:<22} n={len(s):6d}  hoop2vec {s['l_h'].mean():.4f}  T-Rank {s['l_t'].mean():.4f}  "
          f"difference {s['d'].mean():+.4f} (se {se:.4f})")


def bend(z, w):
    return z * (w[0] + w[1] * np.clip(z, -4, 4) ** 2)


def fit_bend(z, y):
    f = lambda w: -np.mean(np.log(np.clip(np.where(y > 0, norm.cdf(bend(z, w)), 1 - norm.cdf(bend(z, w))), 1e-9, 1)))
    return minimize(f, [1.0, 0.0], bounds=[(0.3, 3.0), (-0.006, 0.5)], method="L-BFGS-B").x


def main():
    run = sys.argv[1] if len(sys.argv) > 1 else "baseline"
    P = pd.read_parquet(ROOT / "research" / "results" / "mens" / f"{run}.parquet")
    G = pd.read_parquet(PROC / "games.parquet", columns=["season", "gid", "team_a", "team_b", "torvik_p_a"])
    D = P.merge(G, on=["season", "gid"], how="left")
    D = D[D["torvik_p_a"].notna()].copy()
    D["y"] = (D["margin"] > 0).astype(float)
    tv = D["torvik_p_a"].clip(BT.TORVIK_CLIP, 1 - BT.TORVIK_CLIP)
    D["l_h"], D["l_t"] = ll(D["p_blend"], D["y"]), ll(tv, D["y"])
    D["d"] = D["l_h"] - D["l_t"]
    print(f"{run}: {len(D):,} games with T-Rank odds, {D['season'].min()}-{D['season'].max()} (negative = hoop2vec better)")
    report(D, "all", np.ones(len(D), bool))
    avg = (D["p_blend"] + tv) / 2
    fav = np.maximum(avg, 1 - avg)
    print("By closeness (average of both systems' odds for the favorite):")
    for lo, hi in [(.5, .65), (.65, .8), (.8, .95), (.95, 1.01)]:
        report(D, f"{int(lo * 100)} to {min(int(hi * 100), 100)} percent", (fav >= lo) & (fav < hi))
    mo = D["date"].dt.month
    print("By month:")
    for lab, m in [("November", mo == 11), ("December", mo == 12), ("January", mo == 1), ("February", mo == 2),
                   ("March and April", mo.isin([3, 4]))]:
        report(D, lab, m)
    pg = PL.load_player_games(list(range(FIRST_SEASON, current_season())), refresh_current=False)
    dates = pd.read_parquet(PROC / "games.parquet", columns=["season", "gid", "date"])
    ret = KAL.continuity(pg, PL.rosters_known(pg, dates)).drop_duplicates(["season", "team_id"])  # opening rosters
    ret = ret.set_index(["season", "team_id"])["returning"]
    cmin = np.minimum([ret.get(k, np.nan) for k in zip(D["season"], D["team_a"])],
                      [ret.get(k, np.nan) for k in zip(D["season"], D["team_b"])])
    q = np.nanquantile(cmin, [.25, .5, .75])
    early = mo.isin([11, 12]).to_numpy()
    print(f"November and December, by the lower team's returning minutes (quartiles {np.round(q, 2)}):")
    for lab, m in [("lowest quarter", cmin < q[0]), ("second", (cmin >= q[0]) & (cmin < q[1])),
                   ("third", (cmin >= q[1]) & (cmin < q[2])), ("highest quarter", cmin >= q[2])]:
        report(D, lab, early & m)
    print("Calibration, favorite's side (said / won), bins 50-60-70-80-90-97-100 percent:")
    for ph, m in [("November", mo == 11), ("December on", mo != 11)]:
        for nm, p in [("hoop2vec", D["p_blend"]), ("T-Rank", tv)]:
            s, y = p[m].to_numpy(), D.loc[m, "y"].to_numpy()
            pf, won = np.maximum(s, 1 - s), np.where(s >= .5, y, 1 - y)
            cells = [f"{pf[k].mean():.3f}/{won[k].mean():.3f}" for lo, hi in
                     [(.5, .6), (.6, .7), (.7, .8), (.8, .9), (.9, .97), (.97, 1.01)] if (k := (pf >= lo) & (pf < hi)).any()]
            print(f"  {ph:<12}{nm:<9}" + "  ".join(cells))

    # season-ahead S-curve calibration of the blend, all backtest games
    day = (P["date"] - pd.to_datetime(P["season"].map(season_start))).dt.days.to_numpy()
    z = (P["mu_blend"] / P["sg_blend"]).to_numpy()
    y = (P["margin"] > 0).to_numpy(float)
    s = P["season"].to_numpy()
    p_cal = norm.cdf(z)
    for S in sorted(np.unique(s)):
        prev = s < S
        if len(np.unique(s[prev])) < 2:
            continue
        for e in (True, False):
            tr, te = prev & ((day < 30) == e), (s == S) & ((day < 30) == e)
            p_cal[te] = norm.cdf(bend(z[te], fit_bend(z[tr], y[tr])))
    hold = np.isin(s, sorted(np.unique(s))[-2:])
    print("S-curve calibration of the blend, season-ahead (log loss, blend then calibrated):")
    for lab, m in [("dev seasons", ~hold), ("holdout", hold), ("first 30 days", day < 30)]:
        d, lo, hi = BT.paired_ci(P["margin"][m], p_cal[m], P["p_blend"][m].to_numpy())
        print(f"  {lab:<14} {BT.log_loss(y[m] > 0, P['p_blend'][m]):.5f} -> {BT.log_loss(y[m] > 0, p_cal[m]):.5f}"
              f"  difference {d:+.5f} [{lo:+.5f}, {hi:+.5f}]")


if __name__ == "__main__":
    main()
