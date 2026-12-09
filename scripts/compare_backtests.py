"""Compare two season-ahead backtests game by game (backtest_games.parquet from two runs of the same league).

    python scripts/compare_backtests.py BASE.parquet NEW.parquet [--from 2022] [--models blend,linear,net]

Prints a Markdown table per model: log loss and RMSE by season for both runs, then the pooled change on the seasons
from --from on with a 95 percent bootstrap interval (games paired by season and game id). Negative is better.
"""
from __future__ import annotations

import argparse

import numpy as np
import pandas as pd


def ll(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("new")
    ap.add_argument("--from", dest="first", type=int, default=2022)
    ap.add_argument("--models", default="blend,linear,net")
    a = ap.parse_args()
    keys = ["season", "gid"]
    b, n = pd.read_parquet(a.base), pd.read_parquet(a.new)
    models = [m for m in a.models.split(",") if f"p_{m}" in b and f"p_{m}" in n]
    cols = keys + ["margin"] + [c for m in models for c in (f"p_{m}", f"mu_{m}")]
    extra = [c for c in ("line_a", "book") if c in b]
    d = b[cols + extra].merge(n[cols], on=keys, suffixes=("_base", "_new"))
    d = d[d["margin_base"].notna()]
    y = (d["margin_base"] > 0).astype(float).to_numpy()
    print(f"{len(d)} games in both runs ({len(b)} and {len(n)} in each)\n")
    rng = np.random.default_rng(0)
    for m in models:
        d[f"ll_base"] = ll(y, d[f"p_{m}_base"].to_numpy())
        d[f"ll_new"] = ll(y, d[f"p_{m}_new"].to_numpy())
        d[f"se_base"] = (d["margin_base"] - d[f"mu_{m}_base"]) ** 2
        d[f"se_new"] = (d["margin_base"] - d[f"mu_{m}_new"]) ** 2
        print(f"### {m}\n\n| Season | Games | Log loss, base | Log loss, new | RMSE, base | RMSE, new |")
        print("|---|---|---|---|---|---|")
        for s, x in d.groupby("season"):
            print(f"| {s} | {len(x)} | {x['ll_base'].mean():.4f} | {x['ll_new'].mean():.4f} | "
                  f"{np.sqrt(x['se_base'].mean()):.3f} | {np.sqrt(x['se_new'].mean()):.3f} |")
        r = d[d["season"] >= a.first]
        if len(r):
            diff = (r["ll_new"] - r["ll_base"]).to_numpy()
            boot = [diff[rng.integers(0, len(diff), len(diff))].mean() for _ in range(2000)]
            lo, hi = np.percentile(boot, [2.5, 97.5])
            rm = np.sqrt(r["se_new"].mean()) - np.sqrt(r["se_base"].mean())
            print(f"\nSeasons {a.first} on ({len(r)} games): log loss change {diff.mean():+.4f} "
                  f"(95 percent interval {lo:+.4f} to {hi:+.4f}), RMSE change {rm:+.3f} points.\n")


if __name__ == "__main__":
    main()
