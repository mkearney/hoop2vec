"""Men's college player values from lineups: does a box model fit to lineup RAPM beat T-Rank's box plus/minus?

The test is the one that matters for forecasts: how well each set of player values, known before a season, predicts
lineup results in that season. For every season S from 2018 to 2026:

1. Lineup RAPM on the three seasons before S (ESPN play-by-play lineups, opponent-adjusted with season-end T-Rank).
2. A box model fit to that RAPM (as rapm.py does for the pros), in two versions: the pro inputs (scoring, shooting
   volume, rebounds, assists, turnovers, steals, blocks, fouls, height), and those plus play-by-play shot inputs
   (attempts at the rim, from mid-range, from three, unassisted makes, dunks).
3. Each player's value for season S-1 from each source, shrunk toward replacement by possessions.
4. Every lineup stint in season S is predicted from the five players' S-1 values (newcomers get one fitted constant),
   with one fitted scale per source, and scored by possession-weighted error.

    python research/cooper/lineup_values.py OUT_DIR
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hoop2vec import rapm as RP  # noqa: E402
from hoop2vec.careers import match_espn  # noqa: E402
from hoop2vec.config import ARTIFACTS, PROC  # noqa: E402

SEASONS = list(range(2015, 2027))
H = 1.5
SHOT = ["rim_a", "mid_a", "three_a", "unast_m", "dunk_m"]


def load(season, id2team, conf):
    d = PROC / "pbp" / str(season)
    L = pd.read_parquet(d / "lineups.parquet")
    g = pd.read_parquet(d / "games.parquet", columns=["game_id", "home_id", "away_id", "neutral"])
    for c in ("game_id", "home_id", "away_id"):
        g[c] = g[c].astype(str)
    L["game_id"], L["team_id"] = L["game_id"].astype(str), L["team_id"].astype(str)
    L = L.merge(g, on="game_id")
    L["opp_id"] = np.where(L["team_id"] == L["home_id"], L["away_id"], L["home_id"])
    L["home"] = np.where(L["neutral"].fillna(False).astype(bool), 0.0, np.where(L["team_id"] == L["home_id"], 1.0, -1.0))
    L["team"], L["opp"] = L["team_id"].map(id2team), L["opp_id"].map(id2team)
    c = conf[conf["season"] == season].drop_duplicates("team").set_index("team")
    mu = c["t_adjoe"].mean()
    L["mu"] = mu
    L["opp_o"] = L["opp"].map(c["t_adjoe"]) - mu
    L["opp_d"] = L["opp"].map(c["t_adjde"]) - mu
    L = L.dropna(subset=["team", "opp_o", "opp_d"])
    L = L[(L["off_poss"] + L["def_poss"]) > 0].copy()
    L["season"] = season
    pg = pd.read_parquet(d / "player_games.parquet")
    pg["game_id"], pg["team_id"], pg["athlete_id"] = (pg[c].astype(str) for c in ("game_id", "team_id", "athlete_id"))
    return L, pg


def rates(pg: pd.DataFrame, heights: dict) -> pd.DataFrame:
    p = pg.rename(columns={"oreb": "orb", "dreb": "drb"}).copy()
    p["on_poss"] = (p["p_on_off_poss"].fillna(0) + p["p_on_def_poss"].fillna(0)) / 2
    f = lambda c: p[c].fillna(0) if c in p else 0.0  # noqa: E731
    p["rim_a"] = f("p_rim_a")
    p["mid_a"] = f("p_smid_a") + f("p_lmid_a")
    p["three_a"] = f("p_c3_a") + f("p_ab3_a")
    p["unast_m"] = f("p_rim_unast") + f("p_smid_unast") + f("p_lmid_unast") + f("p_c3_unast") + f("p_ab3_unast")
    p["dunk_m"] = f("p_dunk_m")
    a = p.groupby("athlete_id").agg(**{c: (c, "sum") for c in RP.BOX + SHOT}, poss=("on_poss", "sum"),
                                    min=("min", "sum"), team=("team_id", "last"))
    for c in RP.BOX + SHOT:
        a[f"r_{c}"] = 100 * a[c] / a["poss"].clip(lower=1)
    a["inches"] = a.index.map(heights)
    return a


def design(a, ht_mu, shot):
    X = a[[f"r_{c}" for c in RP.BOX]].copy()
    X["ht"] = (a["inches"] - ht_mu).fillna(0)
    X["r_ast_ht"] = a["r_ast"] * X["ht"]
    if shot:
        for c in SHOT:
            X[f"r_{c}"] = a[f"r_{c}"]
    return X


def fit_box(R, A, shot, alpha=50.0):
    from sklearn.linear_model import Ridge
    D = A.join(R[["o", "d"]], how="inner")
    D = D[D["poss"] >= 500]
    ht_mu = float(np.average(D["inches"].fillna(D["inches"].median()), weights=D["poss"]))
    X = design(D, ht_mu, shot)
    mu, sd = X.mean(), X.std().replace(0, 1)
    out = {"ht_mu": ht_mu, "mu": mu, "sd": sd}
    for k in ("o", "d"):
        m = Ridge(alpha=alpha).fit((X - mu) / sd, D[k], sample_weight=D["poss"])
        p = m.predict((X - mu) / sd)
        w = D["poss"]
        out[k] = m
        out[f"r2_{k}"] = float(1 - np.average((D[k] - p) ** 2, weights=w) / np.average((D[k] - np.average(D[k], weights=w)) ** 2, weights=w))
    return out


def predict_box(A, b, shot):
    X = (design(A, b["ht_mu"], shot) - b["mu"]) / b["sd"]
    return pd.DataFrame({k: b[k].predict(X) for k in ("o", "d")}, index=A.index)


def team_adjust(v: pd.DataFrame, A: pd.DataFrame, team_net: dict) -> pd.DataFrame:
    """Shift each team's players equally so the possession-weighted roster sum matches the team's season net rating
    (offense and defense split evenly): the whole equals the sum of its parts."""
    v = v.copy()
    w = A["poss"]
    for t, idx in A.groupby("team").groups.items():
        tot = w[idx].sum()
        if tot <= 0 or t not in team_net:
            continue
        cur_o = 5 * (v.loc[idx, "o"] * w[idx]).sum() / tot
        cur_d = 5 * (v.loc[idx, "d"] * w[idx]).sum() / tot
        o_t, d_t = team_net[t]
        v.loc[idx, "o"] += (o_t - cur_o) / 5
        v.loc[idx, "d"] += (d_t - cur_d) / 5
    return v


def shrink(v: pd.Series, poss: pd.Series, k=300.0, repl=-2.0):
    p = poss.reindex(v.index).fillna(0)
    return (v * p + repl * k) / (p + k)


def score(L: pd.DataFrame, vals: dict) -> dict:
    """Possession-weighted error of each source's lineup predictions (offense and defense rows together), with one
    fitted scale and one newcomer constant per source, fit on the same season (2 numbers, a mild advantage shared by
    every source)."""
    lin = L["lineup"].str.split("|")
    out = {}
    yo = 100 * L["pts_for"].fillna(0) / L["off_poss"].clip(lower=1) - L["mu"] - L["opp_d"] - H * L["home"]
    yd = L["mu"] + L["opp_o"] - 100 * L["pts_against"].fillna(0) / L["def_poss"].clip(lower=1) + H * L["home"]
    y = np.r_[yo, yd]
    w = np.r_[L["off_poss"], L["def_poss"]].astype(float)
    ok = w > 0
    base = np.average(y[ok], weights=w[ok])
    out["n_poss"] = float(w.sum() / 2)
    out["const_only"] = float(np.average((y[ok] - base) ** 2, weights=w[ok]))
    for name, v in vals.items():
        n_new = np.array([sum(p not in v["o"] for p in x) for x in lin], float)
        s_o = np.array([sum(v["o"].get(p, 0.0) for p in x) for x in lin])
        s_d = np.array([sum(v["d"].get(p, 0.0) for p in x) for x in lin])
        X = np.c_[np.r_[s_o, s_d], np.r_[n_new, n_new], np.ones(2 * len(L))]
        b = np.linalg.lstsq(X[ok] * np.sqrt(w[ok])[:, None], y[ok] * np.sqrt(w[ok]), rcond=None)[0]
        out[name] = float(np.average((y[ok] - X[ok] @ b) ** 2, weights=w[ok]))
        out[name + "_scale"] = float(b[0])
    return out


def main(out_dir):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cw = pd.read_csv(ARTIFACTS / "crosswalk.csv", dtype={"espn_id": str})
    id2team = dict(zip(cw["espn_id"], cw["team"]))
    conf = pd.read_parquet(ROOT / "history" / "mens" / "conf.parquet")
    ps = pd.concat([pd.read_parquet(ROOT / "history" / "mens" / f"ps_{s}.parquet") for s in SEASONS])
    pgt = pd.concat([pd.read_parquet(ROOT / "history" / "mens" / f"pg_{s}.parquet", columns=["season", "pid", "inches"])
                     for s in SEASONS])
    inch_by_pid = pgt[pgt["inches"] > 0].groupby("pid")["inches"].median()
    data = {s: load(s, id2team, conf) for s in SEASONS}
    # ESPN athlete -> Torvik pid
    names = pd.concat([pg[["athlete_id", "team_id", "name"]].drop_duplicates().assign(season=s)
                       for s, (L, pg) in data.items()])
    names["team"] = names["team_id"].map(id2team)
    a2p = match_espn(names.dropna(subset=["team"]), ps)
    heights = {a: inch_by_pid.get(p, np.nan) for a, p in a2p.items()}
    print(f"matched {len(a2p):,} of {names['athlete_id'].nunique():,} athletes", flush=True)
    A = {s: rates(pg, heights) for s, (L, pg) in data.items()}
    # Torvik season values keyed by athlete
    tv = {}
    for s in SEASONS:
        p = ps[ps["season"] == s].assign(mins=lambda d: pd.to_numeric(d["mpg"], errors="coerce") * pd.to_numeric(d["gp"], errors="coerce"))
        p = p.sort_values("mins").drop_duplicates("pid", keep="last").set_index("pid")
        o = {a: float(p.at[pid, "obpm"]) for a, pid in a2p.items() if pid in p.index}
        d = {a: float(p.at[pid, "dbpm"]) for a, pid in a2p.items() if pid in p.index}
        tv[s] = (o, d)
    # team season net (T-Rank), per 100, offense and defense
    rows = []
    for S in range(2018, 2027):
        span = [S - 3, S - 2, S - 1]
        R = RP.fit_rapm(pd.concat([data[s][0] for s in span], ignore_index=True), h=H)
        Aw = pd.concat([A[s] for s in span]).groupby(level=0).sum(numeric_only=True)
        for c in RP.BOX + SHOT:
            Aw[f"r_{c}"] = 100 * Aw[c] / Aw["poss"].clip(lower=1)
        Aw["inches"] = Aw.index.map(heights)
        boxes = {sh: fit_box(R, Aw, sh) for sh in (False, True)}
        prev = A[S - 1]
        c = conf[conf["season"] == S - 1].drop_duplicates("team").set_index("team")
        mu = c["t_adjoe"].mean()
        id_net = {t: (c.at[n, "t_adjoe"] - mu, mu - c.at[n, "t_adjde"]) for t, n in id2team.items() if n in c.index}
        prev = prev.assign(team=prev["team"].astype(str))
        vals = {}
        for sh, b in boxes.items():
            v = predict_box(prev, b, sh)
            tag = "box_shot" if sh else "box"
            vals[tag] = {k: shrink(v[k], prev["poss"]).to_dict() for k in ("o", "d")}
            va = team_adjust(v, prev, id_net)
            vals[tag + "_team"] = {k: shrink(va[k], prev["poss"]).to_dict() for k in ("o", "d")}
        # last window's RAPM itself (ends S-1)
        vals["rapm"] = {k: R[k].to_dict() for k in ("o", "d")}
        o, d = tv[S - 1]
        pp = prev["poss"]
        vals["torvik"] = {"o": shrink(pd.Series(o), pp).to_dict(), "d": shrink(pd.Series(d), pp).to_dict()}
        r = score(data[S][0], vals)
        r.update({"season": S, "r2_box_o": boxes[False]["r2_o"], "r2_box_d": boxes[False]["r2_d"],
                  "r2_shot_o": boxes[True]["r2_o"], "r2_shot_d": boxes[True]["r2_d"]})
        rows.append(r)
        print(json.dumps({k: (round(v, 3) if isinstance(v, float) else v) for k, v in r.items()}), flush=True)
    res = pd.DataFrame(rows)
    res.to_csv(out / "lineup_values.csv", index=False)
    print(res.mean(numeric_only=True).round(3).to_string())


if __name__ == "__main__":
    main(sys.argv[1])
