"""How fast today's availability stops applying to later games (predict.AVAIL_FADE_DAYS).

    python research/avail_fade.py [FEATURES.parquet]

FEATURES is the per-game table the pipeline writes (default data/mens/processed/features.parquet).

For every team game t, avail_delta_pre is the pre-game availability estimate: what the site would have shown that
morning. Pair it with the same team's realized availability (avail_delta, who actually played) in each of its next
30 games. "Today" is a random day between the team's previous game and game t, so the days ahead match what the site
sees on any given day. The share of the estimate that still holds d days ahead is cov(realized at d, estimate) over
cov(realized at game t, estimate). Fit exp(-d / tau) to it, weighting each day by its number of pairs.

Men's games from 2008-09 through 2026-12-19: tau = 17.1 days. Ratios: 1.0 at 0-1 days, 0.82 at 3, 0.61 at 7, 0.41 at
14, 0.17 at 30, 0.05 at 60. A pure exponential fits as well as one with a flat start.
"""
import sys

import numpy as np
import pandas as pd
from scipy.optimize import least_squares

path = sys.argv[1] if len(sys.argv) > 1 else "data/mens/processed/features.parquet"
f = pd.read_parquet(path)
f = f[f["played"] & (f["season"] >= 2009)]
cols = ["season", "date", "team", "real", "pre"]
L = pd.concat([f[["season", "date", "team_a", "a_avail_delta", "a_avail_delta_pre"]].set_axis(cols, axis=1),
               f[["season", "date", "team_b", "b_avail_delta", "b_avail_delta_pre"]].set_axis(cols, axis=1)])
L = L.dropna().sort_values(["season", "team", "date"]).reset_index(drop=True)
L["date"] = pd.to_datetime(L["date"])
g = L.groupby(["season", "team"])
gap = g["date"].diff().dt.days

rng = np.random.default_rng(0)
rows = []
for k in range(30):
    nxt = g[["real", "date"]].shift(-k)
    d = pd.DataFrame({"pre": L["pre"], "real": nxt["real"], "days": (nxt["date"] - L["date"]).dt.days,
                      "gap": gap}).dropna()
    d["t"] = d["days"] + np.floor(rng.random(len(d)) * d["gap"].clip(1, 7))  # days from "today"
    rows.append(d)
E = pd.concat(rows)
base = np.cov(E.loc[E["days"] == 0, "real"], E.loc[E["days"] == 0, "pre"])[0, 1]
E["b"] = E["t"].clip(upper=80).astype(int)
r = E.groupby("b").apply(lambda x: pd.Series({"n": len(x), "ratio": np.cov(x["real"], x["pre"])[0, 1] / base}))
x, y, w = r.index.to_numpy(float), r["ratio"].to_numpy(), np.sqrt(r["n"].to_numpy())
tau = least_squares(lambda p: w * (np.exp(-x / p[0]) - y), [15.0]).x[0]
print(f"tau = {tau:.1f} days")
for d in (0, 1, 3, 7, 14, 21, 30, 45, 60):
    print(f"  {d:>2} days: measured {r['ratio'].get(d, np.nan):.2f}, fit {np.exp(-d / tau):.2f}")
