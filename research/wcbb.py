"""Women's college diagnostics from a season-ahead backtest (research/wcbb.md).

    HOOP2VEC_LEAGUE=womens python research/wcbb.py [BACKTEST_GAMES] [FEATURES]

Defaults: artifacts/womens/backtest_games.parquet (written by `python -m hoop2vec backtest --womens`) and
data/womens/processed/features.parquet. Prints, for the blend:
  1. calibration: how often favorites in each band of stated win chance actually won
  2. by predicted margin: the margin's spread, and the spread that would make the win chances right
  3. the favorite's margin against the forecast, by spread size, in and out of conference play
  4. the win-probability scale fit on each season, and on earlier seasons only
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize_scalar
from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[1]


def log_loss(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def best_scale(z, y):
    return minimize_scalar(lambda s: log_loss(y, norm.cdf(z / s)), bounds=(0.7, 1.3), method="bounded").x


def main(bt_path, feat_path):
    P = pd.read_parquet(bt_path)
    f = pd.read_parquet(feat_path, columns=["season", "gid", "same_conf"])
    P = P.merge(f, on=["season", "gid"], how="left")
    mu, sg, y = P["mu_blend"].to_numpy(float), P["sg_blend"].to_numpy(float), P["margin"].to_numpy(float)
    p = norm.cdf(mu / sg)  # unscaled, to show what the scale fixes
    fav = np.where(mu >= 0, 1.0, -1.0)
    D = pd.DataFrame({"season": P["season"], "pf": np.maximum(p, 1 - p), "won": (fav * y > 0).astype(float),
                      "fm": fav * mu, "fy": fav * y, "sg": sg, "same_conf": P["same_conf"]})
    D["resid"] = D["fy"] - D["fm"]

    print("1. Favorites by stated win chance (unscaled)")
    t = D.groupby(pd.cut(D["pf"], [.5, .6, .7, .8, .9, .95, .98, .99, 1.0001]), observed=True).agg(
        games=("won", "size"), stated=("pf", "mean"), won=("won", "mean"))
    print(t.round(3).to_string(), "\n")

    print("2. By predicted margin: margin spread vs the spread the win rate implies")
    g = D.groupby(pd.cut(D["fm"], [0, 3, 6, 9, 12, 15, 18, 22, 26, 32, 80]), observed=True)
    t = g.agg(games=("won", "size"), margin=("fm", "mean"), won=("won", "mean"), model_sigma=("sg", "mean"),
              resid_sd=("resid", "std"))
    t["implied_sigma"] = t["margin"] / norm.ppf(t["won"].clip(upper=0.999))
    print(t.round(2).to_string(), "\n")

    print("3. Favorite's margin minus forecast, by spread size and game type")
    D["type"] = np.where(D["same_conf"] == 1, "conference", "non-conference")
    t = D.groupby([pd.cut(D["fm"], [0, 10, 20, 30, 80]), "type"], observed=True)["resid"].mean().unstack()
    print(t.round(2).to_string(), "\n")

    print("4. Win-probability scale: fit on each season / on earlier seasons only")
    z, w = mu / sg, (y > 0).astype(float)
    p_wf = np.empty(len(P))
    for s in sorted(D["season"].unique()):
        m, before = (D["season"] == s).to_numpy(), (D["season"] < s).to_numpy()
        own = best_scale(z[m], w[m])
        prior = best_scale(z[before], w[before]) if before.any() else 1.0
        p_wf[m] = norm.cdf(z[m] / prior)
        print(f"  {s}: own {own:.3f}, from earlier seasons {prior:.3f}")
    print(f"  log loss: unscaled {log_loss(w, p):.5f}, scaled {log_loss(w, p_wf):.5f}")


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0] if a else ROOT / "artifacts/womens/backtest_games.parquet",
         a[1] if len(a) > 1 else ROOT / "data/womens/processed/features.parquet")
