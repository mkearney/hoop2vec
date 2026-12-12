"""Prop-bet study (research/props.md): season-ahead projections of each player's points, rebounds, assists, threes,
and points + rebounds + assists, from features.py.

One LightGBM regression per stat. A season's projections come from a model trained only on earlier seasons (2011 on;
2010 has no prior season), so nothing in a projection knows that season's results. The features are the player's
recent minutes and per-game lines, last season's line, rest, games missed, the injury report before tip-off (2022 on),
and the game's spread and total.

    python research/props/model.py <features.parquet> <out.parquet> [first test season, default 2022]
"""
import sys

import lightgbm as lgb
import numpy as np
import pandas as pd

STATS = ["pts", "reb", "ast", "tpm", "pra"]
BASE = ["min_s", "min_l", "min_last", "start_last", "start_rate", "gp", "rest", "missed", "pmin", "pgp", "fga_s", "fta_s",
        "tpa_s", "tov_s", "fga_l", "fta_l", "tpa_l", "vac_min", "vac_pts", "q_min", "n_out", "self_q", "team_spread",
        "total_line", "home", "playoff"]
PARAMS = {"objective": "poisson", "learning_rate": 0.05, "num_leaves": 31, "min_data_in_leaf": 200,
          "feature_fraction": 0.8, "bagging_fraction": 0.8, "bagging_freq": 1, "lambda_l2": 1.0, "verbose": -1,
          "seed": 7}
ROUNDS = 700


def design(q: pd.DataFrame, st: str) -> pd.DataFrame:
    X = pd.DataFrame(index=q.index)
    for c in BASE:
        X[c] = q[c] if c in q else np.nan
    X["playoff"] = (q["season_type"] != 2).astype(int)
    X["rest"] = q["rest"].clip(upper=10)
    X["missed"] = q["missed"].clip(lower=0, upper=10)
    for k in ("s", "l"):
        X[f"{st}_{k}"] = q[f"{st}_{k}"]
        X[f"{st}_rate_{k}"] = q[f"{st}_{k}"] / q[f"min_{k}"].clip(lower=1)
    X[f"p{st}"] = q[f"p{st}"]
    X[f"p{st}_rate"] = q[f"p{st}"] / q["pmin"].clip(lower=1)
    return X


def run(q: pd.DataFrame, first_test: int = 2022) -> pd.DataFrame:
    q = q[q["season"] >= 2011].copy()
    out = q[["game_id", "athlete_id", "team_id", "season", "date", "min"] + STATS].copy()
    for st in STATS:
        X, y = design(q, st), q[st].astype(float)
        out[f"proj_{st}"] = np.nan
        for S in sorted(q["season"].unique()):
            if S < first_test:
                continue
            tr, te = q["season"] < S, q["season"] == S
            m = lgb.train(PARAMS, lgb.Dataset(X[tr], y[tr]), ROUNDS)
            out.loc[te, f"proj_{st}"] = m.predict(X[te])
            print(st, S, "MAE", round(float(np.abs(out.loc[te, f"proj_{st}"] - y[te]).mean()), 3), flush=True)
    return out


if __name__ == "__main__":
    q = pd.read_parquet(sys.argv[1])
    run(q, int(sys.argv[3]) if len(sys.argv) > 3 else 2022).to_parquet(sys.argv[2], index=False)
