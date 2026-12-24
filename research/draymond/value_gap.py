"""Why does Draymond Green rate low? Compare pro player values from the box model with lineup RAPM, and test whether
a lineup-informed value (RAPM shrunk toward the box model instead of toward zero) predicts lineups better.

    HOOP2VEC_LEAGUE=nba python research/draymond/value_gap.py OUT_DIR

Needs the NBA data cache (data/nba/processed, Actions cache). Writes OUT_DIR/report.md and CSVs.

Three player values per window of seasons, offense and defense separately, in points per 100 possessions:
1. box: the published box model (artifacts/<league>/box_rapm.json) applied to the player's box rates.
2. rapm: lineup RAPM, ridge toward zero (rapm.fit_rapm, lambda 3000 possessions).
3. hybrid: lineup RAPM with the ridge pulling toward the player's box value instead of zero. A player the box
   score likes but whose lineups do badly ends up lower, and the reverse.

Out of sample: each season s is predicted from values built on seasons s-3..s-1, with the box weights fit only on
windows ending before s. The score is the possession-weighted squared error of every lineup stint's opponent-adjusted
offense and defense in season s, given the five players on the floor.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import sparse

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hoop2vec import espn_data as E  # noqa: E402
from hoop2vec import rapm as RP  # noqa: E402
from hoop2vec.config import PROC, current_season  # noqa: E402
from hoop2vec.players import opening_rosters  # noqa: E402
from hoop2vec.ratings import kalman as KAL  # noqa: E402

DRAYMOND = "6589"
H = 1.5
LAMS = (3000.0, 6000.0, 12000.0, 25000.0)


def stints(season, kpre, id2team, games):
    from hoop2vec.ingest import season_dir
    f = season_dir(season) / "lineups.parquet"
    if not f.exists():
        return pd.DataFrame()
    L = pd.read_parquet(f)
    L["game_id"], L["team_id"] = L["game_id"].astype(str), L["team_id"].astype(str)
    L["team"] = L["team_id"].map(id2team)
    g = games[games["season"] == season].merge(kpre, on=["season", "gid"], how="left")
    g = g[g["played"] & (g["type"] != "nond1")]
    rows = []
    for me, op in (("a", "b"), ("b", "a")):
        rows.append(pd.DataFrame({"game_id": g["event_id"].astype(str), "team": g[f"team_{me}"],
                                  "opp_d": g[f"{op}_k_d"], "opp_o": g[f"{op}_k_o"], "mu": g["k_mu"],
                                  "mo": g["k_mo"], "md": g["k_md"],
                                  "home": np.where(g["loc"] == 0, 0.0, np.where(me == "b", 1.0, -1.0))}))
    L = L.merge(pd.concat(rows), on=["game_id", "team"], how="inner")
    L = L[(L["off_poss"] + L["def_poss"]) > 0].copy()
    L["season"] = season
    # league-average team vs this opponent = 0 (the same centering as the game values)
    L["y_o"] = 100 * L["pts_for"].fillna(0) / L["off_poss"].clip(lower=1) - L["mu"] - L["mo"] - L["opp_d"] - H * L["home"]
    L["y_d"] = L["mu"] + L["md"] + L["opp_o"] - 100 * L["pts_against"].fillna(0) / L["def_poss"].clip(lower=1) + H * L["home"]
    return L


def design_matrix(L, players):
    """Stint x player indicator matrix (vectorized: one get_indexer call over every slot)."""
    slots = L["lineup"].str.split("|", expand=True)
    r = np.repeat(np.arange(len(L)), slots.shape[1])
    c = players.get_indexer(slots.to_numpy().ravel())
    ok = c >= 0
    return sparse.csr_matrix((np.ones(ok.sum()), (r[ok], c[ok])), shape=(len(L), len(players)))


def ridge(L, players, lam, prior=None, X=None):
    """Possession-weighted ridge on the five players; prior: DataFrame (o, d) the ridge pulls toward (default 0)."""
    X = design_matrix(L, players) if X is None else X
    out = {}
    for k, wcol in (("o", "off_poss"), ("d", "def_poss")):
        w = L[wcol].to_numpy(float)
        y = L[f"y_{k}"].to_numpy(float)
        ok = (w > 0) & np.isfinite(y)
        Xw = X[ok].multiply(w[ok][:, None]).tocsr()
        A = (X[ok].T @ Xw).toarray() + lam * np.eye(len(players))
        b0 = np.zeros(len(players)) if prior is None else prior[k].reindex(players).fillna(0).to_numpy()
        rhs = np.asarray(Xw.T @ y[ok]).ravel() + lam * b0
        out[k] = np.linalg.solve(A, rhs)
    poss = np.asarray(X.T @ (L["off_poss"] + L["def_poss"]).to_numpy(float)).ravel() / 2
    return pd.DataFrame({"o": out["o"], "d": out["d"], "poss": poss}, index=players)


def box_values(A, coef):
    v = RP.predict_box(A, coef)
    return v


def score(L, vals, fill, X=None):
    """Possession-weighted MSE of stint offense and defense given each player's (o, d); unknown players get fill.

    Three versions: raw; season-centered (y and prediction each minus their weighted mean, so a level shift in a
    season's lineup data doesn't count); and within team-game (each team-game's weighted mean removed from both,
    which is all that moves credit between teammates, since game values force each team's total to its result)."""
    X = design_matrix(L, vals.index) if X is None else X
    n_known = np.asarray(X.sum(axis=1)).ravel()
    tg = pd.factorize(L["game_id"].astype(str) + "|" + L["team"].astype(str))[0]
    out = {}
    for k, wcol in (("o", "off_poss"), ("d", "def_poss")):
        w = L[wcol].to_numpy(float)
        y = L[f"y_{k}"].to_numpy(float)
        p = X @ vals[k].to_numpy() + (5 - n_known) * fill[k]
        ok = (w > 0) & np.isfinite(y)
        w, y, p, g = w[ok], y[ok], p[ok], tg[ok]
        out[k] = float(np.average((y - p) ** 2, weights=w))
        yc, pc = y - np.average(y, weights=w), p - np.average(p, weights=w)
        out[f"{k}_c"] = float(np.average((yc - pc) ** 2, weights=w))
        sw = np.bincount(g, weights=w)
        ym = np.bincount(g, weights=w * y) / np.maximum(sw, 1e-9)
        pm = np.bincount(g, weights=w * p) / np.maximum(sw, 1e-9)
        out[f"{k}_tg"] = float(np.average(((y - ym[g]) - (p - pm[g])) ** 2, weights=w))
    out["sum"] = out["o"] + out["d"]
    out["sum_c"] = out["o_c"] + out["d_c"]
    out["sum_tg"] = out["o_tg"] + out["d_tg"]
    return out


def main(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    games = pd.read_parquet(PROC / "games.parquet")
    d = E.team_directory()
    id2team = dict(zip(d["espn_id"].astype(str), d["team"]))
    seasons = sorted(s for s in games["season"].unique() if s < current_season())
    allseasons = sorted(games["season"].unique())
    pb = E._player_box(allseasons, d)
    pb["pid"] = pd.to_numeric(pb["athlete_id"], errors="coerce")
    cont = KAL.continuity(pb, opening_rosters(pb, games))
    kpre, _ = KAL.pregame(games[games["type"] != "nond1"], cont)
    on = (pb["p_on_off_poss"].fillna(0) + pb["p_on_def_poss"].fillna(0)) / 2
    gp = games.set_index(["season", "gid"])["poss"]
    est = pb["min"] / 48.0 * pd.Series(list(zip(pb["season"], pb["muid"]))).map(gp).to_numpy()
    pb["on_poss"] = np.where(on > 0, on, est)
    ath = E.athletes(pb["athlete_id"].unique())
    pb["inches"] = pb["athlete_id"].map(ath["height"])
    st = {s: stints(s, kpre, id2team, games) for s in allseasons}
    st = {s: x for s, x in st.items() if len(x)}
    print("stint seasons:", sorted(st), flush=True)
    coef_pub = json.loads(RP.COEF_PATH.read_text())

    def window_parts(span, coef, lam):
        L = pd.concat([st[s] for s in span], ignore_index=True)
        A = RP._box_rates(pb[pb["season"].isin(span)])
        players = pd.Index(sorted({p for x in L["lineup"] for p in x.split("|")}))
        X = design_matrix(L, players)
        raw = ridge(L, players, lam, X=X)
        bx = box_values(A, coef).reindex(players)
        bx = bx.fillna(bx.mean())
        hyb = ridge(L, players, lam, prior=bx, X=X)
        return L, A, raw, bx, hyb

    # ---- 1. Draymond by season (single season and three-season windows), published box weights
    rows, top_rows = [], []
    for span_len in (1, 3):
        for end in sorted(st):
            span = [s for s in range(end - span_len + 1, end + 1) if s in st]
            if len(span) < span_len:
                continue
            L, A, raw, bx, hyb = window_parts(span, coef_pub, 3000.0)
            reg = raw.index[raw["poss"] >= 1500 * span_len]
            def pct(v, k):
                s = v.loc[reg, k] if k != "net" else v.loc[reg, "o"] + v.loc[reg, "d"]
                me = v.loc[DRAYMOND, k] if k != "net" else v.loc[DRAYMOND, "o"] + v.loc[DRAYMOND, "d"]
                return round(100 * float((s < me).mean()), 0)
            if DRAYMOND in raw.index:
                r = {"span": span_len, "end": end, "poss": round(raw.loc[DRAYMOND, "poss"])}
                for name, v in (("box", bx), ("rapm", raw), ("hybrid", hyb)):
                    r[f"{name}_o"] = round(v.loc[DRAYMOND, "o"], 2)
                    r[f"{name}_d"] = round(v.loc[DRAYMOND, "d"], 2)
                    r[f"{name}_net"] = round(v.loc[DRAYMOND, "o"] + v.loc[DRAYMOND, "d"], 2)
                    r[f"{name}_pct"] = pct(v, "net")
                rows.append(r)
                print(r, flush=True)
            if span_len == 3:
                g = pd.DataFrame({"name": A["name"].reindex(reg), "poss": raw.loc[reg, "poss"].round(),
                                  "box": (bx.loc[reg, "o"] + bx.loc[reg, "d"]).round(2),
                                  "box_d": bx.loc[reg, "d"].round(2),
                                  "rapm": (raw.loc[reg, "o"] + raw.loc[reg, "d"]).round(2),
                                  "rapm_d": raw.loc[reg, "d"].round(2),
                                  "hybrid": (hyb.loc[reg, "o"] + hyb.loc[reg, "d"]).round(2)})
                g["gap"] = (g["hybrid"] - g["box"]).round(2)
                g["end"] = end
                top_rows.append(g.reset_index(names="pid"))
    dg = pd.DataFrame(rows)
    dg.to_csv(out_dir / "draymond.csv", index=False)
    T = pd.concat(top_rows)
    T.to_csv(out_dir / "players_windows.csv", index=False)

    # ---- 2. Out of sample: values from s-3..s-1 predict season s lineups
    windows = {}
    for end in sorted(st):
        span = [s for s in range(end - 2, end + 1) if s in st]
        if len(span) < 3:
            continue
        L = pd.concat([st[s] for s in span], ignore_index=True)
        players = pd.Index(sorted({p for x in L["lineup"] for p in x.split("|")}))
        X = design_matrix(L, players)
        windows[end] = (L, RP._box_rates(pb[pb["season"].isin(span)]), players, X, ridge(L, players, RP.LAMBDA, X=X))
    oos = []
    for s in sorted(st):
        prev = [e for e in windows if e < s - 1]       # box weights from windows that end before s-1's window
        if s - 1 not in windows or not prev:
            continue
        coef = RP.fit_box([(windows[e][4], windows[e][1]) for e in prev])
        L, A, players, X, _ = windows[s - 1]
        bx = box_values(A, coef).reindex(players)
        bx = bx.fillna(bx.mean())
        low = A["poss"].reindex(players).fillna(0) < 1000
        cand = {"box": bx}
        for lam in LAMS:
            cand[f"rapm_{int(lam)}"] = ridge(L, players, lam, X=X)[["o", "d"]]
            cand[f"hybrid_{int(lam)}"] = ridge(L, players, lam, prior=bx, X=X)[["o", "d"]]
        Xs = design_matrix(st[s], players)
        res = {"season": s}
        for name, v in cand.items():
            fill = {k: float(v.loc[low, k].mean()) for k in ("o", "d")}
            sc = score(st[s], v, fill, X=Xs)
            for v_ in ("", "_c", "_tg"):
                res[f"{name}{v_}"] = sc[f"sum{v_}"]
                res[f"{name}{v_}_o"], res[f"{name}{v_}_d"] = sc[f"o{v_}"], sc[f"d{v_}"]
        oos.append(res)
        print({k: (round(v, 2) if isinstance(v, float) else v) for k, v in res.items() if k.endswith("_tg") or k == "season"}, flush=True)
    O = pd.DataFrame(oos)
    O.to_csv(out_dir / "oos.csv", index=False)

    # ---- report
    lines = ["# Draymond Green: box value vs lineup value", ""]
    lines.append("## Draymond by window (published box weights, lambda 3000)")
    lines.append(dg.to_markdown(index=False))
    lines.append("")
    names = [c for c in O.columns if c != "season" and not c.endswith(("_o", "_d", "_c", "_tg"))]
    for v_, title in (("", "raw"), ("_c", "season-centered"), ("_tg", "within team-game")):
        lines.append(f"## Out of sample, next-season stint MSE ({title}; lower is better), change vs box")
        summ = []
        for n in names:
            diff = O[f"{n}{v_}"] - O[f"box{v_}"]
            summ.append({"values": n, "mean_mse": round(O[f"{n}{v_}"].mean(), 2), "vs_box": round(diff.mean(), 3),
                         "se": round(diff.std(ddof=1) / np.sqrt(len(diff)), 3), "seasons_better": int((diff < 0).sum()),
                         "o_vs_box": round((O[f"{n}{v_}_o"] - O[f"box{v_}_o"]).mean(), 3),
                         "d_vs_box": round((O[f"{n}{v_}_d"] - O[f"box{v_}_d"]).mean(), 3)})
        lines.append(pd.DataFrame(summ).to_markdown(index=False))
        lines.append("")
    per = O[["season"] + [f"{n}_tg" for n in names]].copy()
    for n in names:
        per[f"{n}_tg"] = (per[f"{n}_tg"] - O["box_tg"]).round(2)
    lines.append("## Within team-game, change vs box by season")
    lines.append(per.drop(columns=["box_tg"]).to_markdown(index=False))
    lines.append("")
    last = T[T["end"] == T["end"].max()].sort_values("gap")
    lines.append(f"## Latest window (ending {int(T['end'].max())}): biggest gaps, hybrid minus box")
    lines.append(pd.concat([last.tail(15)[::-1], last.head(10)]).to_markdown(index=False))
    (out_dir / "report.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "out"))
