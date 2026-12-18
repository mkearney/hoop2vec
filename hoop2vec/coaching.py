"""Head coaches in the preseason prior (men's college).

A coach's rating is how far that coach's teams finished above or below what was expected of them before the season,
at any school, weighted toward recent seasons and shrunk toward zero when there are few. Two versions:

* Against our own preseason prior (features.make_prior), offense and defense separately, for seasons since 2008-09.
  This is the sharper one: the prior already knows the roster and the program's last three seasons, so the rating
  only keeps what those miss.
* Against a program-only expectation from Sports-Reference's SRS (a team's season rating in points per game), for
  every season a coach has coached since 1950. It's cruder, but it covers whole careers, so a coach hired in 2015
  after 15 years elsewhere arrives with a record.

Every rating for season S uses only seasons before S. The prior then gets a new-coach flag, the incoming coach's
ratings, a term that lets a new coach weaken last season's carryover, and the coach's years of experience
(features.fit_priors fits how much each is worth, on earlier seasons only).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

HALF_LIFE = 4.0      # seasons: a coach's season this long ago counts half as much
SHRINK = 2.0         # seasons of zero added to every coach's average (our-prior residuals)
SHRINK_SRS = 3.0     # same for SRS residuals, which are noisier
MIN_GAMES = 10       # a coach-season counts toward experience and ratings with at least this many games
SRS_FIT_BEFORE = 2008  # the SRS expectation is fit on seasons before hoop2vec's first, so it never sees a test season

COLS = ["coach_new", "coach_o", "coach_d", "coach_srs", "coach_exp"]
USE = "new,ours,srs,exp"  # which inputs the prior gets (research/experiment.py --set coaching.USE=new,ours for ablations)


def team_seasons(co: pd.DataFrame) -> pd.DataFrame:
    """One row per (season, team): the coach who started the season, the one who coached the most games, the one
    who finished it, and whether the starting coach differs from last season's finishing coach."""
    co = co.sort_values(["team", "season", "order"]).reset_index(drop=True)
    g = co.groupby(["season", "team"])
    ts = pd.DataFrame({
        "start": g["coach_id"].first(),
        "last": g["coach_id"].last(),
        "main": co.loc[co.groupby(["season", "team"])["games"].idxmax().to_numpy()].set_index(["season", "team"])["coach_id"],
        "srs": g["srs"].first(),
    }).reset_index()
    prev = ts[["season", "team", "last"]].assign(season=lambda d: d["season"] + 1).rename(columns={"last": "prev_last"})
    ts = ts.merge(prev, on=["season", "team"], how="left")
    ts["new"] = np.where(ts["prev_last"].isna(), np.nan, (ts["start"] != ts["prev_last"]).astype(float))
    return ts


def experience(co: pd.DataFrame, pairs: pd.DataFrame) -> np.ndarray:
    """Seasons each coach in ``pairs`` (coach_id, season) had been a D-I head coach (MIN_GAMES or more games)
    before that season."""
    c = co[co["games"] >= MIN_GAMES][["coach_id", "season"]].drop_duplicates()
    by = {k: np.sort(v.to_numpy()) for k, v in c.groupby("coach_id")["season"]}
    return np.array([np.searchsorted(by[k], s) if k in by else 0 for k, s in zip(pairs["coach_id"], pairs["season"])],
                    dtype=float)


def srs_residuals(ts: pd.DataFrame) -> pd.DataFrame:
    """SRS minus a program-only expectation (last two seasons' SRS), per (season, team), with the main coach."""
    t = ts[["season", "team", "main", "srs"]].copy()
    for k in (1, 2):
        p = ts[["season", "team", "srs"]].assign(season=lambda d: d["season"] + k).rename(columns={"srs": f"srs{k}"})
        t = t.merge(p, on=["season", "team"], how="left")
    t["srs2"] = t["srs2"].fillna(t["srs1"])
    fit = t[(t["season"] < SRS_FIT_BEFORE) & (t["season"] >= 1950)].dropna(subset=["srs", "srs1", "srs2"])
    X = np.c_[fit["srs1"], fit["srs2"], np.ones(len(fit))]
    b = np.linalg.lstsq(X, fit["srs"].to_numpy(), rcond=None)[0]
    t["res"] = t["srs"] - (b[0] * t["srs1"] + b[1] * t["srs2"] + b[2])
    return t.dropna(subset=["res"])[["season", "team", "main", "res"]]


def prior_residuals(final: dict, priors: dict) -> pd.DataFrame:
    """Final rating minus preseason prior, per (season, team), offense and defense (points per 100 possessions)."""
    rows = []
    for s, pr in priors.items():
        f = final.get(s)
        if f is None or pr is None:
            continue
        f = f.drop_duplicates("team").set_index("team")
        p = pr.drop_duplicates("team").set_index("team")
        for side in ("o", "d"):
            c = f"eff_{side}"
            fin = (f[c] - f[c].mean()).reindex(p.index)
            p[f"res_{side}"] = (fin - p[c]).to_numpy()
        rows.append(p[["res_o", "res_d"]].assign(season=s).reset_index())
    return pd.concat(rows, ignore_index=True).dropna()


def _rate(res: pd.DataFrame, cols, seasons, shrink) -> pd.DataFrame:
    """Shrunk, recency-weighted mean of each coach's residuals from seasons before each of ``seasons``:
    (season, coach_id, <cols>)."""
    out = []
    for s in seasons:
        r = res[res["season"] < s]
        if r.empty:
            continue
        w = 0.5 ** ((s - 1 - r["season"]) / HALF_LIFE)
        num = r[cols].mul(w, axis=0).groupby(r["main"]).sum()
        den = w.groupby(r["main"]).sum() + shrink
        out.append(num.div(den, axis=0).assign(season=s).rename_axis("coach_id").reset_index())
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["season", "coach_id"] + list(cols))


def features(co: pd.DataFrame, final: dict, base_priors: dict, seasons) -> pd.DataFrame:
    """Coach inputs for the preseason prior, per (season, team): COLS. Unknown coaches and teams get 0s."""
    ts = team_seasons(co)
    seasons = list(seasons)
    pr = prior_residuals(final, base_priors).merge(ts[["season", "team", "main"]], on=["season", "team"], how="inner")
    r_ours = _rate(pr, ["res_o", "res_d"], seasons, SHRINK).rename(columns={"res_o": "coach_o", "res_d": "coach_d"})
    sr = srs_residuals(ts)
    r_srs = _rate(sr, ["res"], seasons, SHRINK_SRS).rename(columns={"res": "coach_srs"})
    out = ts[ts["season"].isin(seasons)][["season", "team", "start", "new"]].rename(columns={"start": "coach_id"})
    out = out.merge(r_ours, on=["season", "coach_id"], how="left").merge(r_srs, on=["season", "coach_id"], how="left")
    out["coach_exp"] = np.log1p(experience(co, out))
    out = out.rename(columns={"new": "coach_new"})
    out[COLS] = out[COLS].fillna(0.0)
    use = set(USE.split(","))
    for k, cols in (("new", ["coach_new"]), ("ours", ["coach_o", "coach_d"]), ("srs", ["coach_srs"]),
                    ("exp", ["coach_exp"])):
        if k not in use:
            out[cols] = 0.0
    return out[["season", "team", "coach_id"] + COLS]
