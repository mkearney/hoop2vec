"""Which situational features carry the ridge filter's gain? Refit the ridge walk-forward with one feature group at a
time (on top of the per-league intercept and gap slope), and with all groups but one. (research/bet_filter.md)

    python research/bet_filter/ablation.py [--boot 500]
"""
from __future__ import annotations

import argparse
import json

import pandas as pd
from scipy.special import ndtr

import run as R

GROUPS = {
    "spread size, favorite or underdog": ["pick_fav", "abs_line"],
    "home, away, or neutral": ["pick_home", "pick_away"],
    "time of season, postseason": ["post", "early", "gp_min"],
    "our models disagree": ["comp_sd", "agree", "sd_fc"],
    "teams' recent misses vs our forecast": ["miss5_pick", "miss5_opp", "miss_season_pick", "miss_season_opp"],
    "teams' recent results vs the line": ["ats5_pick", "ats5_opp"],
    "rest": ["rest_diff", "b2b_pick", "b2b_opp"],
}


def ridge_wf(d, feats):
    R.SIT = feats
    first = d.groupby("league")["season"].apply(lambda s: sorted(s.unique()))
    out = []
    for S in sorted(d["season"].unique()):
        lgs = [lg for lg in R.LEAGUES if len([s for s in first[lg] if s < S]) >= R.MIN_TRAIN]
        te = d[(d["season"] == S) & d["league"].isin(lgs)]
        if te.empty:
            continue
        tr = d[d["season"] < S]
        prm = R.league_params(tr)
        des, rm, _ = R.ridge_fit(tr, prm)
        sd = te["league"].map(lambda l: prm[l]["sd"])
        out.append(pd.DataFrame({"base": R.base(tr, te, prm), "ridge": ndtr(rm.predict(des(te)) / sd),
                                 "cap": te["league"].map(lambda l: prm[l]["cap"])}, index=te.index))
    return pd.concat(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", default=str(R.ROOT / "results" / "bet_filter_games.parquet"))
    ap.add_argument("--boot", type=int, default=500)
    a = ap.parse_args()
    d = R.pick_table(pd.read_parquet(a.games))
    allf = [f for g in GROUPS.values() for f in g]
    variants = {"intercepts only": []}
    variants.update({f"only: {k}": v for k, v in GROUPS.items()})
    variants.update({f"all but: {k}": [f for f in allf if f not in v] for k, v in GROUPS.items()})
    variants["all"] = allf
    R.MODELS = ["base", "ridge"]
    rows = []
    for name, feats in variants.items():
        if not feats:
            feats = []
        p = ridge_wf(d, feats)
        o = d.loc[p.index].join(p)
        for label, x in (("all", o), ("without men's", o[o["league"] != "mens"])):
            r = R.evaluate(x, a.boot, label)
            e, c = r["est"], r["ci"]
            rows.append({"variant": name, "sample": label, "n": r["n"],
                         "dLL": e["dll:ridge"], "dLL_lo": c["dll:ridge"][0], "dLL_hi": c["dll:ridge"][1],
                         "same_win": e["same:ridge:win"], "base_win": e["bet:base:win"],
                         "dROI": e["dsame:ridge"], "dROI_lo": c["dsame:ridge"][0], "dROI_hi": c["dsame:ridge"][1],
                         "dtop10": e["dtop10:ridge"], "dtop10_lo": c["dtop10:ridge"][0], "dtop10_hi": c["dtop10:ridge"][1]})
            print(json.dumps({k: (round(v, 5) if isinstance(v, float) else v) for k, v in rows[-1].items()}), flush=True)
    pd.DataFrame(rows).to_csv(R.ROOT / "results" / "bet_filter" / "ablation.csv", index=False)


if __name__ == "__main__":
    main()
