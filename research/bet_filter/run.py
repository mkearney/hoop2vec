"""Does a second model, a bet filter, pick better bets than one shrinkage factor on the gap? (research/bet_filter.md)

Every game gets one pick: our side of the closing spread (the side our forecast likes). The question is which picks
to bet. The baseline is the edge model the sites use: one slope b per league, P(win) = Phi(b * |gap| / sd), bet when
the expected return at -110 is positive. The filters add situational features (spread size, favorite or underdog,
home or away, time of season, postseason, how much our component models disagree, rest, each team's recent misses)
and team effects.

Walk-forward: each season is predicted by models fit only on earlier seasons (all four leagues pooled, at least three
earlier seasons with lines in the tested league). Tuning (ridge penalty, boosting rounds) uses the last training season
as a validation set.

    python research/bet_filter/run.py [--games research/results/bet_filter_games.parquet] [--boot 1000]
"""
from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from scipy import sparse
from scipy.special import ndtr
from sklearn.linear_model import Ridge

PAY = 100 / 110
BREAK_EVEN = 1 / (1 + PAY)          # 0.5238
LEAGUES = ["mens", "nba", "nfl", "cfb"]
MIN_TRAIN = 3
SIT = ["pick_fav", "abs_line", "pick_home", "pick_away", "post", "early", "gp_min", "comp_sd", "agree",
       "miss5_pick", "miss5_opp", "ats5_pick", "ats5_opp", "miss_season_pick", "miss_season_opp",
       "rest_diff", "b2b_pick", "b2b_opp", "sd_fc"]
ROOT = Path(__file__).resolve().parents[1]
warnings.filterwarnings("ignore", category=FutureWarning)
warnings.filterwarnings("ignore", message=".*Categorical.*")


def pick_table(D: pd.DataFrame) -> pd.DataFrame:
    """One row per game with a line, from our pick's side."""
    d = D[D["line_a"].notna()].copy().reset_index(drop=True)
    gap = d["forecast_a"] - d["line_a"]
    d["side"] = np.sign(gap)
    d = d[d["side"] != 0].reset_index(drop=True)
    s = d["side"].to_numpy()
    d["gap"] = (d["forecast_a"] - d["line_a"]).abs()
    d["y"] = s * (d["margin_a"] - d["line_a"])               # points our side beat the line by
    d["win"] = (d["y"] > 0).astype(float)
    d["push"] = d["y"] == 0
    d["pick_line"] = s * d["line_a"]                         # > 0: we're on the favorite
    d["pick_fav"] = (d["pick_line"] > 0).astype(float)
    d["abs_line"] = d["line_a"].abs()
    loc = s * d["loc_a"]
    d["pick_home"], d["pick_away"] = (loc > 0).astype(float), (loc < 0).astype(float)
    d["post"] = d["post"].astype(float)
    a = s > 0
    for c in ("gp", "miss5", "miss_season", "ats5", "rest"):
        d[f"{c}_pick"] = np.where(a, d[f"{c}_a"], d[f"{c}_b"])
        d[f"{c}_opp"] = np.where(a, d[f"{c}_b"], d[f"{c}_a"])
    gp = np.minimum(d["gp_pick"], d["gp_opp"])
    d["gp_min"] = np.where(d["league"].isin(["nfl", "cfb"]), d["wk"] - 1, gp).clip(max=30)
    d["early"] = (d["gp_min"] < 4).astype(float)
    C = np.vstack(d["comps"].to_numpy())
    d["agree"] = (np.sign(C - d["line_a"].to_numpy()[:, None]) == s[:, None]).mean(axis=1)
    d["rest_diff"] = (d["rest_pick"] - d["rest_opp"]).clip(-3, 3)
    d["b2b_pick"] = (d["rest_pick"] == 1).astype(float).where(d["rest_pick"].notna())
    d["b2b_opp"] = (d["rest_opp"] == 1).astype(float).where(d["rest_opp"].notna())
    d["pick_team"] = d["league"] + ":" + np.where(a, d["team_a"], d["team_b"])
    d["opp_team"] = d["league"] + ":" + np.where(a, d["team_b"], d["team_a"])
    d["cluster"] = d["league"] + ":" + d["season"].astype(str) + ":" + np.where(
        d["date"].notna(), d["date"].astype(str), d["wk"].astype(str))
    return d


# ---------------------------------------------------------------- models: each returns P(win) for the test rows

def slope(g, y):
    sxx = float((g * g).sum())
    return float((g * y).sum() / sxx) if sxx > 0 else 0.0


def league_params(tr: pd.DataFrame) -> dict:
    """b, sd, and cap per league from training rows (cap: 99th percentile of the gap)."""
    out = {}
    for lg, x in tr.groupby("league"):
        out[lg] = {"b": max(slope(x["gap"].to_numpy(), x["y"].to_numpy()), 0.0), "sd": float(x["y"].std()),
                   "cap": float(np.ceil(x["gap"].quantile(0.99)))}
    return out


def base(tr, te, prm):
    b = te["league"].map(lambda l: prm[l]["b"])
    sd = te["league"].map(lambda l: prm[l]["sd"])
    cap = te["league"].map(lambda l: prm[l]["cap"])
    return pd.Series(ndtr(b * np.minimum(te["gap"], cap) / sd), index=te.index)


def components(tr, te, prm):
    """One slope per component model's gap from the line, per league (through the origin, from our pick's side)."""
    out = pd.Series(np.nan, index=te.index)
    for lg, x in te.groupby("league"):
        t = tr[tr["league"] == lg]
        def X(d):
            C = np.vstack(d["comps"].to_numpy()) - d["line_a"].to_numpy()[:, None]
            return C * d["side"].to_numpy()[:, None]
        beta = Ridge(alpha=100.0, fit_intercept=False).fit(X(t), t["y"]).coef_
        out.loc[x.index] = ndtr(X(x) @ beta / prm[lg]["sd"])
    return out


class Design:
    """Ridge design: per-league intercept and gap slope, then each situational feature and its product with the gap
    (features standardized on the training rows, missing values at the training mean)."""

    def __init__(self, tr, prm):
        self.prm = prm
        X = tr[SIT].astype(float)
        self.mu, self.sd = X.mean(), X.std().replace(0, 1).fillna(1)

    def __call__(self, d):
        cap = d["league"].map(lambda l: self.prm[l]["cap"]).to_numpy()
        g = np.minimum(d["gap"].to_numpy(), cap)
        cols = []
        for lg in LEAGUES:
            I = (d["league"] == lg).to_numpy(float)
            cols += [I, I * g]
        Z = ((d[SIT].astype(float) - self.mu) / self.sd).fillna(0.0).to_numpy()
        return np.column_stack(cols + [Z, Z * g[:, None]])


def split_valid(tr):
    """Last training season of each league as validation (time order kept)."""
    last = tr.groupby("league")["season"].transform("max")
    return tr[tr["season"] < last], tr[tr["season"] == last]


def ridge_fit(tr, prm, alphas=(1, 10, 100, 1e3, 1e4, 1e5)):
    a_tr, a_va = split_valid(tr)
    des = Design(a_tr, prm)
    best = min(alphas, key=lambda al: float(((Ridge(alpha=al).fit(des(a_tr), a_tr["y"]).predict(des(a_va))
                                               - a_va["y"]) ** 2).mean()))
    des = Design(tr, prm)
    return des, Ridge(alpha=best).fit(des(tr), tr["y"]), best


def team_matrix(d, teams):
    idx = {t: i for i, t in enumerate(teams)}
    rows, cols, vals = [], [], []
    for r, (p, o) in enumerate(zip(d["pick_team"], d["opp_team"])):
        if p in idx:
            rows.append(r); cols.append(idx[p]); vals.append(1.0)
        if o in idx:
            rows.append(r); cols.append(idx[o]); vals.append(-1.0)
    return sparse.csr_matrix((vals, (rows, cols)), shape=(len(d), len(teams)))


def team_fit(tr, resid, alphas=(10, 30, 100, 300, 1e3, 3e3, 1e4)):
    """Team effects on what the situational ridge leaves over: +u when we pick the team, -u when we fade it."""
    teams = sorted(set(tr["pick_team"]) | set(tr["opp_team"]))
    a_tr, a_va = split_valid(tr.assign(_r=resid))
    Xt, Xv = team_matrix(a_tr, teams), team_matrix(a_va, teams)
    best = min(alphas, key=lambda al: float(((Ridge(alpha=al, fit_intercept=False).fit(Xt, a_tr["_r"]).predict(Xv)
                                               - a_va["_r"]) ** 2).mean()))
    return teams, Ridge(alpha=best, fit_intercept=False).fit(team_matrix(tr, teams), resid), best


GBM = dict(objective="binary", learning_rate=0.02, num_leaves=7, min_data_in_leaf=300, feature_fraction=0.8,
           bagging_fraction=0.8, bagging_freq=1, lambda_l2=10.0, verbose=-1, seed=7)


def gbm_frame(d, prm, team=False):
    cap = d["league"].map(lambda l: prm[l]["cap"])
    X = d[SIT].astype(float).assign(gap=np.minimum(d["gap"], cap),
                                    league=pd.Categorical(d["league"], categories=LEAGUES))
    if team:
        X["pick_team"] = pd.Categorical(d["pick_team"], categories=sorted(set(d["pick_team"]) | set(d["opp_team"])))
    return X


def gbm_fit(tr, prm, team=False):
    tr = tr[~tr["push"]]
    a_tr, a_va = split_valid(tr)
    mono = [0] * len(SIT) + [1, 0] + ([0] if team else [])
    params = {**GBM, "monotone_constraints": mono}
    if team:
        params.update(cat_smooth=50, min_data_per_group=200, max_cat_threshold=16)
    cats = sorted(set(tr["pick_team"]) | set(tr["opp_team"])) if team else None

    def frame(d):
        X = gbm_frame(d, prm, False)
        if team:
            X["pick_team"] = pd.Categorical(d["pick_team"], categories=cats)
        return X
    m = lgb.train(params, lgb.Dataset(frame(a_tr), a_tr["win"]), num_boost_round=2000,
                  valid_sets=[lgb.Dataset(frame(a_va), a_va["win"])],
                  callbacks=[lgb.early_stopping(100, verbose=False)])
    n = max(m.best_iteration, 20)
    return lgb.train(params, lgb.Dataset(frame(tr), tr["win"]), num_boost_round=n), frame, n


def walk_forward(d: pd.DataFrame) -> tuple[pd.DataFrame, list]:
    first = d.groupby("league")["season"].apply(lambda s: sorted(s.unique()))
    out, log = [], []
    for S in sorted(d["season"].unique()):
        test_lg = [lg for lg in LEAGUES if lg in first and len([s for s in first[lg] if s < S]) >= MIN_TRAIN]
        te = d[(d["season"] == S) & d["league"].isin(test_lg)]
        if te.empty:
            continue
        tr = d[d["season"] < S]
        prm = league_params(tr)
        p = pd.DataFrame(index=te.index)
        p["base"] = base(tr, te, prm)
        p["components"] = components(tr, te, prm)
        des, rm, al = ridge_fit(tr, prm)
        sd = te["league"].map(lambda l: prm[l]["sd"])
        mu_te = rm.predict(des(te))
        p["ridge"] = ndtr(mu_te / sd)
        teams, tm, al_t = team_fit(tr, tr["y"] - rm.predict(des(tr)))
        p["ridge_team"] = ndtr((mu_te + tm.predict(team_matrix(te, teams))) / sd)
        gm, frame, n = gbm_fit(tr, prm)
        p["gbm"] = gm.predict(frame(te))
        gt, frame_t, n_t = gbm_fit(tr, prm, team=True)
        p["gbm_team"] = gt.predict(frame_t(te))
        p["cap"] = te["league"].map(lambda l: prm[l]["cap"])
        out.append(te.join(p))
        log.append({"season": int(S), "leagues": test_lg, "n_test": int(len(te)), "n_train": int(len(tr)),
                    "ridge_alpha": al, "team_alpha": al_t, "gbm_rounds": n, "gbm_team_rounds": n_t,
                    "b": {lg: round(v["b"], 3) for lg, v in prm.items()}})
        print(log[-1], flush=True)
    return pd.concat(out), log


# ---------------------------------------------------------------- evaluation

MODELS = ["base", "components", "ridge", "ridge_team", "gbm", "gbm_team"]


def bets(o, m):
    """The picks a model bets: positive expected return at -110, and a gap no bigger than twice the cap."""
    return (o[m] > BREAK_EVEN) & (o["gap"] <= 2 * o["cap"])


def rec(x):
    w, l = int((x["y"] > 0).sum()), int((x["y"] < 0).sum())
    return {"n": w + l, "w": w, "l": l, "win": w / (w + l) if w + l else float("nan"),
            "roi": (w * PAY - l) / (w + l) if w + l else float("nan")}


def logloss(p, y):
    p = np.clip(np.asarray(p, float), 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def selections(o):
    """Boolean columns per model: its own bets; the same number of bets as the baseline in each league-season, taken
    in order of this model's P; and its top tenth of picks in each league-season."""
    sel = {}
    k = o[bets(o, "base")].groupby(["league", "season"]).size()
    for m in MODELS:
        sel[f"bet:{m}"] = bets(o, m).to_numpy()
        sv = pd.Series(False, index=o.index)
        t10 = pd.Series(False, index=o.index)
        for key, x in o.groupby(["league", "season"]):
            r = x[m].rank(ascending=False, method="first")
            sv.loc[x.index] = r <= int(k.get(key, 0))
            t10.loc[x.index] = r <= max(len(x) // 10, 1)
        sel[f"same:{m}"] = sv.to_numpy()
        sel[f"top10:{m}"] = t10.to_numpy()
    return sel


def stats(y, win, push, P, sel, idx):
    """Every number the report needs, on the rows in idx (a bootstrap resample, or all rows)."""
    y, win, push = y[idx], win[idx], push[idx]
    out = {}
    ok = ~push
    for m in MODELS:
        out[f"ll:{m}"] = float(logloss(P[m][idx][ok], win[ok]).mean())
    for name, s in sel.items():
        s = s[idx]
        w, l = int((y[s] > 0).sum()), int((y[s] < 0).sum())
        out[f"{name}:n"] = w + l
        out[f"{name}:win"] = w / (w + l) if w + l else np.nan
        out[f"{name}:roi"] = (w * PAY - l) / (w + l) if w + l else np.nan
    for m in MODELS[1:]:
        out[f"dll:{m}"] = out[f"ll:{m}"] - out["ll:base"]
        out[f"dsame:{m}"] = out[f"same:{m}:roi"] - out["bet:base:roi"]
        out[f"dbet:{m}"] = out[f"bet:{m}:roi"] - out["bet:base:roi"]
        out[f"dtop10:{m}"] = out[f"top10:{m}:win"] - out["top10:base:win"]
    return out


def evaluate(o, B, label, seed=0):
    """Point estimates and cluster-bootstrap 95 percent intervals (clusters: league x game day, or league x week)."""
    o = o.reset_index(drop=True)
    sel = selections(o)
    y, win, push = o["y"].to_numpy(), o["win"].to_numpy(), o["push"].to_numpy()
    P = {m: o[m].to_numpy() for m in MODELS}
    est = stats(y, win, push, P, sel, np.arange(len(o)))
    u, inv = np.unique(o["cluster"].to_numpy(), return_inverse=True)
    groups = np.split(np.argsort(inv, kind="stable"), np.cumsum(np.bincount(inv))[:-1])
    rng = np.random.default_rng(seed)
    draws = []
    for _ in range(B):
        idx = np.concatenate([groups[i] for i in rng.integers(0, len(u), len(u))])
        draws.append(stats(y, win, push, P, sel, idx))
    D = pd.DataFrame(draws)
    ci = {k: [float(np.nanpercentile(D[k], 2.5)), float(np.nanpercentile(D[k], 97.5))] for k in D}
    # share of resamples where the filter beats the baseline
    better = {k: float((D[k] < 0).mean() if k.startswith("dll") else (D[k] > 0).mean())
              for k in D if k.startswith(("dll", "dsame", "dbet", "dtop10"))}
    return {"label": label, "n": int(len(o)), "picks": rec(o), "est": est, "ci": ci, "p_better": better}


def calibration(o, m, bins=(0, 0.5, 0.51, 0.52, 0.5238, 0.53, 0.54, 0.56, 1)):
    x = o[~o["push"]]
    c = pd.cut(x[m], bins)
    return x.groupby(c, observed=True).agg(n=("win", "size"), predicted=(m, "mean"), actual=("win", "mean")).round(4)


def slices(d, split_season, min_n=150):
    """The kind of search a filter does by hand: slice our picks by obvious angles in early seasons, take the
    best-looking slices, and see how they do later."""
    d = d.assign(home=np.select([d["pick_home"] == 1, d["pick_away"] == 1], ["home", "away"], "neutral"),
                 fav=np.where(d["pick_fav"] == 1, "fav", "dog"),
                 stage=np.select([d["post"] == 1, d["early"] == 1], ["post", "early"], "regular"),
                 size=pd.cut(d["abs_line"], [-1, 3.5, 7.5, 100], labels=["0-3.5", "4-7.5", "8+"]).astype(str),
                 agree_all=np.where(d["agree"] == 1, "models agree", "models split"),
                 big=np.where(d["gap"] >= d.groupby("league")["gap"].transform("median"), "big gap", "small gap"))
    keys = ["league", "home", "fav", "stage", "size", "agree_all", "big"]
    sp = d["season"] <= d["league"].map(split_season)
    rows = []
    from itertools import combinations
    for r in (1, 2, 3):
        for ks in combinations(keys, r):
            for name, x in d[sp].groupby(list(ks)):
                name = name if isinstance(name, tuple) else (name,)
                a = rec(x)
                if a["n"] < min_n:
                    continue
                mask = np.ones(len(d), bool)
                for k, v in zip(ks, name):
                    mask &= (d[k] == v).to_numpy()
                b = rec(d[~sp & mask])
                rows.append({"slice": ", ".join(f"{v}" for v in name), "early_n": a["n"], "early_win": a["win"],
                             "late_n": b["n"], "late_win": b["win"]})
    S = pd.DataFrame(rows)
    return S, S.sort_values("early_win", ascending=False)


def team_persistence(o):
    """Team by team: how many points our side beat the line by in games involving the team (signed toward the team),
    season by season, and whether one season predicts the next."""
    x = o
    rows = []
    for side, sign in (("pick_team", 1), ("opp_team", -1)):
        rows.append(pd.DataFrame({"team": x[side], "season": x["season"], "league": x["league"], "r": sign * x["y"]}))
    T = pd.concat(rows).groupby(["league", "team", "season"])["r"].agg(["mean", "size"]).reset_index()
    T = T[T["size"] >= 8]
    nxt = T.assign(season=T["season"] + 1)
    J = T.merge(nxt, on=["league", "team", "season"], suffixes=("", "_prev"))
    return J.groupby("league").apply(lambda j: pd.Series({"pairs": len(j), "corr": j["mean"].corr(j["mean_prev"])}))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", default=str(ROOT / "results" / "bet_filter_games.parquet"))
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--out", default=str(ROOT / "results" / "bet_filter"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    d = pick_table(pd.read_parquet(a.games))
    o, log = walk_forward(d)
    o.drop(columns=["comps"]).to_parquet(out / "oos.parquet", index=False)
    res = {"log": log, "all": evaluate(o, a.boot, "all out-of-sample seasons")}
    for lg in LEAGUES:
        res[lg] = evaluate(o[o["league"] == lg], a.boot, lg)
    hold = o[o["single_book"]]
    res["single_book"] = evaluate(hold, a.boot, "single-book closes (men's and NBA 2026, NFL and college 2025)")
    (out / "results.json").write_text(json.dumps(res, indent=1, default=float))
    for m in MODELS:
        print(m, "\n", calibration(o, m))
    S, best = slices(d, {"mens": 2019, "nba": 2019, "nfl": 2018, "cfb": 2019})
    S.to_csv(out / "slices.csv", index=False)
    print(best.head(15).to_string())
    print(team_persistence(o))


if __name__ == "__main__":
    main()
