"""How accurate, and how jumpy, is the NBA in-game win probability? And would flattening it help?

    python research/wp_calibration.py [--refit] [--fixes]

Rebuilds the season-ahead backtest of winprob.py (each season from 2016 predicted by a model trained only on earlier
seasons), keeps every moment's prediction, then asks four things.

1. Calibration. Moments grouped by predicted chance, overall and by time left, with 95 percent intervals from a
   bootstrap over games (moments in one game aren't independent, so the game is the unit).
2. Spread. A logistic regression of the result on the prediction's log-odds: a slope below 1 means the predictions
   are too extreme and should be flattened, above 1 too timid. Fitted by phase of the game.
3. Jumpiness. A calibrated probability is a martingale: its next move can't be predicted from its last one. On a grid
   of game times we regress each move on the one before it (a negative slope means it overreacts and gives some back),
   and compare the sum of squared small moves with the squared move over the same span (a ratio above 1 means jitter).
4. Fixes, graded season-ahead. Each is fitted on earlier seasons only: one temperature for the log-odds, a
   temperature that depends on time left, damping each move toward the value a minute earlier (with a temperature),
   and the same model with stiffer trees, fewer rounds, recent seasons weighted more, or games weighted equally.

The predictions here are the raw trees' (the backtest before winprob.py's own temperature), which is what the fixes
are graded against.

Predictions go to research/results/nba/wp_oos.parquet (not committed). The summary prints and goes to
research/results/nba/wp_calibration.json.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

os.environ.setdefault("HOOP2VEC_LEAGUE", "nba")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.optimize import minimize  # noqa: E402
from scipy.special import expit, logit  # noqa: E402

from hoop2vec import winprob as W  # noqa: E402
from hoop2vec.config import ARTIFACTS, current_season  # noqa: E402

OUT = ROOT / "research" / "results" / "nba"
OUT.mkdir(parents=True, exist_ok=True)
RNG = np.random.default_rng(0)
PHASES = [(2880, 2160, "Q1"), (2160, 1440, "Q2"), (1440, 720, "Q3"), (720, 300, "Q4 >5 min"), (300, 60, "last 5 min"),
          (60, 0, "last minute")]


def ll(y, p):
    return W._ll(y, p)


# ------------------------------------------------------------------ data
def build_frame() -> pd.DataFrame:
    pre = W.pregame_margins()
    S = W.load_states(range(W.FIRST, current_season()))
    S = S[S["game_id"].isin(pre.index)].reset_index(drop=True)
    F = W.frame(S, pre)
    F["i"] = F.groupby("game_id").cumcount()
    return F


def oos(F: pd.DataFrame, fit=W.fit, feats=W.FEATURES, tag="base") -> np.ndarray:
    """Season-ahead log-odds for every moment from FIRST_TEST on."""
    out = np.full(len(F), np.nan)
    for s in sorted(F["season"].unique()):
        if s < W.FIRST_TEST:
            continue
        tr, te = F["season"] < s, F["season"] == s
        m = fit(F[tr])
        out[te.to_numpy()] = m.decision_function(F.loc[te, feats].to_numpy(float))
        print(f"  [{tag} {s}]", flush=True)
    return out


# ------------------------------------------------------------------ 1. calibration with game bootstrap
def calib_table(G: pd.DataFrame, p: np.ndarray, bins=10, reps=300) -> list[dict]:
    b = np.minimum((p * bins).astype(int), bins - 1)
    g = pd.factorize(G["game_id"])[0]
    ng = g.max() + 1
    key = g * bins + b
    n = np.bincount(key, minlength=ng * bins).reshape(ng, bins)
    sp = np.bincount(key, weights=p, minlength=ng * bins).reshape(ng, bins)
    sy = np.bincount(key, weights=G["y"].to_numpy(float), minlength=ng * bins).reshape(ng, bins)
    gaps = []
    for _ in range(reps):
        w = np.bincount(RNG.integers(0, ng, ng), minlength=ng)[:, None]
        N = (n * w).sum(0)
        gaps.append(((sy * w).sum(0) - (sp * w).sum(0)) / np.maximum(N, 1))
    gaps = np.array(gaps)
    N = n.sum(0)
    out = []
    for k in range(bins):
        if N[k]:
            out.append({"bin": f"{k / bins:.1f}-{(k + 1) / bins:.1f}", "n": int(N[k]), "pred": sp[:, k].sum() / N[k],
                        "obs": sy[:, k].sum() / N[k], "gap": (sy[:, k].sum() - sp[:, k].sum()) / N[k],
                        "lo": float(np.percentile(gaps[:, k], 2.5)), "hi": float(np.percentile(gaps[:, k], 97.5))})
    return out


# ------------------------------------------------------------------ 2. spread: calibration slope
def platt(z, y, w=None):
    """Fit y ~ a + b * z by maximum likelihood. Returns (a, b)."""
    w = np.ones_like(z) if w is None else w

    def f(t):
        q = np.clip(expit(t[0] + t[1] * z), 1e-9, 1 - 1e-9)
        return -(w * (y * np.log(q) + (1 - y) * np.log(1 - q))).sum() / w.sum()
    return minimize(f, [0.0, 1.0], method="BFGS").x


def slope_boot(G, z, mask, reps=100):
    """Calibration slope with a bootstrap over games."""
    d = G.loc[mask, ["game_id", "y"]].assign(z=z[mask])
    a, b = platt(d["z"].to_numpy(), d["y"].to_numpy(float))
    games = d["game_id"].unique()
    gi = pd.factorize(d["game_id"])[0]
    bs = []
    sub = RNG.choice(len(d), size=min(len(d), 400_000), replace=False)   # thin for speed; game weights still apply
    zs, ys, gs = d["z"].to_numpy()[sub], d["y"].to_numpy(float)[sub], gi[sub]
    for _ in range(reps):
        w = np.bincount(RNG.integers(0, len(games), len(games)), minlength=len(games))[gs].astype(float)
        bs.append(platt(zs, ys, w)[1])
    return {"slope": float(b), "intercept": float(a), "lo": float(np.percentile(bs, 2.5)),
            "hi": float(np.percentile(bs, 97.5)), "n": int(mask.sum())}


# ------------------------------------------------------------------ 3. jumpiness on a game-time grid
def grid(G: pd.DataFrame, p: np.ndarray, step=60) -> pd.DataFrame:
    """Each regulation game's win probability at every ``step`` seconds of game time (the last moment at or before)."""
    d = G.loc[G["ot"] == 0, ["game_id", "left", "i", "y"]].assign(p=p[(G["ot"] == 0).to_numpy()])
    d["t"] = W.GAME - d["left"]
    ts = np.arange(0, W.GAME + 1, step)
    rows = []
    for gid, g in d.groupby("game_id", sort=False):
        g = g.sort_values("i")
        k = np.searchsorted(g["t"].to_numpy(), ts, side="right") - 1
        k = np.clip(k, 0, len(g) - 1)
        rows.append(pd.DataFrame({"game_id": gid, "t": ts, "p": g["p"].to_numpy()[k], "y": g["y"].iat[0]}))
    return pd.concat(rows, ignore_index=True)


def jumpiness(Gr: pd.DataFrame, step=60) -> dict:
    Gr = Gr.sort_values(["game_id", "t"])
    P = Gr.pivot(index="game_id", columns="t", values="p").to_numpy()
    y = Gr.groupby("game_id")["y"].first().to_numpy()
    d = np.diff(P, axis=1)
    out = {}
    # lag-1 regression of each move on the one before it, by phase
    for lo_t, hi_t, lab in ((0, 1440, "first half"), (1440, 2520, "Q3 to 6 min left"), (2520, 2880, "last 6 min")):
        cols = [j for j in range(1, d.shape[1]) if lo_t <= j * step < hi_t]
        x, yy = d[:, [c - 1 for c in cols]].ravel(), d[:, cols].ravel()
        beta = float((x * yy).sum() / (x * x).sum())
        # bootstrap over games
        bs = []
        for _ in range(200):
            r = RNG.integers(0, len(d), len(d))
            xb, yb = d[r][:, [c - 1 for c in cols]].ravel(), d[r][:, cols].ravel()
            bs.append((xb * yb).sum() / (xb * xb).sum())
        out[f"lag1_{lab}"] = {"beta": beta, "lo": float(np.percentile(bs, 2.5)), "hi": float(np.percentile(bs, 97.5))}
    # variance ratio: squared move over a block vs sum of squared one-step moves inside it
    for block in (5, 12):
        blocks = [(a, a + block) for a in range(0, P.shape[1] - block, block)]
        big = sum(((P[:, b] - P[:, a]) ** 2).sum() for a, b in blocks)
        small = sum((d[:, a:b] ** 2).sum() for a, b in blocks)
        bs = []
        for _ in range(200):
            r = RNG.integers(0, len(P), len(P))
            bs.append(sum(((P[r, b] - P[r, a]) ** 2).sum() for a, b in blocks)
                      / sum((d[r, a:b] ** 2).sum() for a, b in blocks))
        out[f"variance_ratio_{block * step // 60}min"] = {"ratio": float(big / small), "lo": float(np.percentile(bs, 2.5)),
                                                          "hi": float(np.percentile(bs, 97.5))}
    # whole game: (y - p0)^2 should equal the sum of all squared moves including the last jump to the result
    qv = (d ** 2).sum(1) + (y - P[:, -1]) ** 2
    out["whole_game"] = {"mean_sq_total_move": float(((y - P[:, 0]) ** 2).mean()), "mean_sum_sq_moves": float(qv.mean())}
    return out


# ------------------------------------------------------------------ 4. fixes, season-ahead
def phase_of(left, ot):
    left = np.asarray(left, float)
    k = np.full(len(left), len(PHASES) - 1)
    for j, (hi, lo, _) in enumerate(PHASES):
        k = np.where((left <= hi) & (left > lo), j, k)
    return np.where(np.asarray(ot) > 0, len(PHASES), k)


def recal_season_ahead(G: pd.DataFrame, z: np.ndarray, by_phase: bool) -> np.ndarray:
    """Platt scaling fitted on earlier test seasons' out-of-sample predictions (so the first test season is left
    as is)."""
    out = expit(z).copy()
    ph = phase_of(G["left"], G["ot"]) if by_phase else np.zeros(len(G), int)
    seasons = sorted(G["season"].unique())
    y = G["y"].to_numpy(float)
    for s in seasons[1:]:
        tr, te = (G["season"] < s).to_numpy(), (G["season"] == s).to_numpy()
        for k in np.unique(ph[te]):
            a, b = platt(z[tr & (ph == k)], y[tr & (ph == k)])
            m = te & (ph == k)
            out[m] = expit(a + b * z[m])
    return out


def lagged(G: pd.DataFrame, z: np.ndarray, secs=60) -> np.ndarray:
    """Each moment's log-odds for the home team one game minute earlier (the last moment at or before then, or the
    game's first moment). Overtime moments get their own value back (no damping)."""
    h = (G["offhome"].to_numpy() > 0) if "offhome" in G else np.ones(len(G), bool)
    zh = np.where(h, z, -z)
    reg = (G["ot"].to_numpy() == 0)
    d = pd.DataFrame({"game_id": G["game_id"].to_numpy(), "t": (W.GAME - G["left"].to_numpy(float)), "zh": zh,
                      "row": np.arange(len(G))})[reg]
    q = d.assign(t=d["t"] - secs).sort_values("t")
    ref = d.sort_values("t")[["game_id", "t", "zh"]].rename(columns={"zh": "lag"})
    m = pd.merge_asof(q, ref, on="t", by="game_id", direction="backward", allow_exact_matches=True)
    first = d.groupby("game_id")["zh"].first()
    m["lag"] = m["lag"].fillna(m["game_id"].map(first))
    out = zh.copy()
    out[m["row"].to_numpy()] = m["lag"].to_numpy()
    return np.where(h, out, -out)


def damp_season_ahead(G: pd.DataFrame, z: np.ndarray, zlag: np.ndarray) -> tuple[np.ndarray, dict]:
    """y ~ a * z + c * (z - z one minute ago), fitted on earlier test seasons. A negative c damps each move."""
    from sklearn.linear_model import LogisticRegression
    y = G["y"].to_numpy(int)
    X = np.c_[z, z - zlag]
    out = expit(z).copy()
    fitted = {}
    seasons = sorted(G["season"].unique())
    for s in seasons[1:]:
        tr, te = (G["season"] < s).to_numpy(), (G["season"] == s).to_numpy()
        lr = LogisticRegression(C=1e6, fit_intercept=False, max_iter=200).fit(X[tr], y[tr])
        out[te] = lr.predict_proba(X[te])[:, 1]
        fitted[int(s)] = [float(v) for v in lr.coef_[0]]
    return out, fitted


def paired(G, base, new):
    """Mean log-loss change per moment, with a 95 percent interval from game-level differences."""
    y = G["y"].to_numpy(float)
    d = pd.Series(ll(y, new) - ll(y, base)).groupby(G["game_id"].to_numpy()).agg(["sum", "count"])
    tot, n = d["sum"].sum(), d["count"].sum()
    bs = []
    for _ in range(500):
        r = RNG.integers(0, len(d), len(d))
        bs.append(d["sum"].to_numpy()[r].sum() / d["count"].to_numpy()[r].sum())
    return {"delta": float(tot / n), "lo": float(np.percentile(bs, 2.5)), "hi": float(np.percentile(bs, 97.5))}


def fit_with(**over):
    def f(F):
        from sklearn.ensemble import HistGradientBoostingClassifier
        params = W.PARAMS | {k: v for k, v in over.items() if k not in ("game_weight", "half_life")}
        m = HistGradientBoostingClassifier(**params, monotonic_cst=W.MONO)
        sw = None
        if over.get("game_weight"):
            sw = 1.0 / F.groupby("game_id")["won"].transform("size").to_numpy(float)
            sw *= len(sw) / sw.sum()
        if over.get("half_life"):
            age = F["season"].max() - F["season"].to_numpy(float)
            sw = (1.0 if sw is None else sw) * 0.5 ** (age / over["half_life"])
        m.fit(F[W.FEATURES].to_numpy(float), F["won"].to_numpy(int), sample_weight=sw)
        return m
    return f


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refit", action="store_true", help="rebuild the out-of-sample predictions")
    ap.add_argument("--fixes", action="store_true", help="also grade model-side fixes (slow: one backtest each)")
    a = ap.parse_args()
    path = OUT / "wp_oos.parquet"
    if a.refit or not path.exists():
        F = build_frame()
        F["zo"] = oos(F)
        F.to_parquet(path)
    F = pd.read_parquet(path)
    G = F[F["zo"].notna()].reset_index(drop=True)
    G = G.rename(columns={"won": "y"})
    z = G["zo"].to_numpy()
    p = expit(z)
    y = G["y"].to_numpy(float)
    res = {"states": len(G), "games": int(G["game_id"].nunique()), "log_loss": float(ll(y, p).mean())}
    print(json.dumps(res))

    res["calibration"] = calib_table(G, p)
    ph = phase_of(G["left"], G["ot"])
    labels = [x[2] for x in PHASES] + ["OT"]
    res["calibration_by_phase"] = {labels[k]: calib_table(G[ph == k], p[ph == k], bins=5, reps=200)
                                   for k in range(len(labels)) if (ph == k).any()}
    res["slope"] = {"all": slope_boot(G, z, np.ones(len(G), bool))}
    print("all", res["slope"]["all"], flush=True)
    for k, lab in enumerate(labels):
        if (ph == k).any():
            res["slope"][lab] = slope_boot(G, z, ph == k)
        print(lab, res["slope"].get(lab), flush=True)
    # by season, overall slope
    res["slope_by_season"] = {int(s): float(platt(z[(G["season"] == s).to_numpy()], y[(G["season"] == s).to_numpy()])[1])
                              for s in sorted(G["season"].unique())}

    Gr = grid(G, p)
    res["jumpiness"] = jumpiness(Gr)
    print(json.dumps(res["jumpiness"], indent=1), flush=True)

    fixes = {"temperature (one number)": recal_season_ahead(G, z, False),
             "temperature by phase": recal_season_ahead(G, z, True)}
    damped, coefs = damp_season_ahead(G, z, lagged(G, z))
    fixes["damp each move (fitted on earlier seasons)"] = damped
    res["fixes"] = {k: paired(G, p, v) for k, v in fixes.items()}
    res["damp_coefs"] = coefs
    print("damping", json.dumps(coefs), json.dumps(res["fixes"]), flush=True)
    Gd = grid(G, damped)
    res["fixes"]["damp each move (fitted on earlier seasons)"]["jumpiness"] = jumpiness(Gd)
    print(json.dumps(res["fixes"]["damp each move (fitted on earlier seasons)"], indent=1), flush=True)
    # the fitted temperatures on all test seasons, for the record
    res["fitted_all"] = {"one": [float(x) for x in platt(z, y)]}
    if a.fixes:
        F2 = F.copy()
        for tag, over in (("stiffer trees (leaf 20000)", dict(min_samples_leaf=20000)),
                          ("games weighted equally", dict(game_weight=True)),
                          ("fewer rounds (100)", dict(max_iter=100)),
                          ("recent seasons weighted more (half-life 3)", dict(half_life=3))):
            z2 = oos(F2, fit=fit_with(**over), tag=tag)
            z2 = z2[F2["zo"].notna().to_numpy()]
            res["fixes"][tag] = paired(G, p, expit(z2))
            Gr2 = grid(G, expit(z2))
            res["fixes"][tag]["jumpiness"] = jumpiness(Gr2)
            res["fixes"][tag]["slope_all"] = float(platt(z2, y)[1])
            print(tag, json.dumps(res["fixes"][tag]), flush=True)
    print(json.dumps(res["fixes"], indent=1))
    (OUT / "wp_calibration.json").write_text(json.dumps(res, indent=1, default=float))


if __name__ == "__main__":
    main()
