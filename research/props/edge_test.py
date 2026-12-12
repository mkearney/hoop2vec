"""Prop-bet study (research/props.md): the edge test. Joins the season-ahead projections (model.py) to the main prop
lines (parse_props.py) and the box scores, then asks the same question as hoop2vec/edge.py:

    final - line  =  b * (projection - line)

b is fit through the origin per stat, with standard errors clustered by game (a game's props move together). The
replay walks forward a season at a time: b, sd, and the gap cap come from earlier seasons only, and a pick is a bet
when its expected return at our side's posted price is positive.

Books: 2022-23 DraftKings (40) is graded against its openers only (its "current" number is an in-game line), MGM (47)
against its last pregame line; 2023-24 ESPN BET (58), with MGM where ESPN BET has no board; 2024-25 ESPN BET;
2025-26 ESPN BET, then DraftKings (100); 2026-27 DraftKings. DraftKings' sides aren't labelled, so its bets are priced
at the worse of the pair's two prices.

    python research/props/edge_test.py <proj.parquet> <lines.parquet>
"""
import math
import sys

import numpy as np
import pandas as pd

STATS = ["pts", "reb", "ast", "tpm", "pra"]


def pay(a):
    a = np.asarray(a, float)
    return np.where(a < 0, 100 / -a, a / 100)


def phi(x):
    return 0.5 * (1 + np.vectorize(math.erf)(np.asarray(x, float) / math.sqrt(2)))


def slope(gap, resid, cluster):
    gap, resid = np.asarray(gap, float), np.asarray(resid, float)
    sxx = (gap ** 2).sum()
    b = (gap * resid).sum() / sxx
    s = pd.Series(gap * (resid - b * gap)).groupby(np.asarray(cluster)).sum()
    return b, float(np.sqrt((s ** 2).sum()) / sxx)


def table(proj: pd.DataFrame, lines: pd.DataFrame, use_open=False) -> pd.DataFrame:
    rows = []
    for st in STATS:
        p = proj[["game_id", "athlete_id", "season", st, f"proj_{st}"]].rename(columns={st: "final", f"proj_{st}": "proj"})
        l = lines[lines["stat"] == st].rename(columns={"event": "game_id", "athlete": "athlete_id"})
        rows.append(l.merge(p.drop(columns="season"), on=["game_id", "athlete_id"]))
    t = pd.concat(rows, ignore_index=True)
    t = t[t["proj"].notna() & t["final"].notna() & t["line"].notna()]
    # which book counts in each season (one per game)
    pref = {2023: ["47", "40"], 2024: ["58", "47"], 2025: ["58"], 2026: ["58", "100"], 2027: ["100"]}
    t["rank"] = [pref.get(s, []).index(b) if b in pref.get(s, []) else 9 for s, b in zip(t["season"], t["book"])]
    t = t[t["rank"] < 9].sort_values("rank").drop_duplicates(["game_id", "athlete_id", "stat"])
    if use_open:
        t["line"] = t["open_line"]
        t["over_price"], t["under_price"] = t["over_open_price"], t["under_open_price"]
    t = t[t["line"].notna()]
    t["gap"], t["resid"] = t["proj"] - t["line"], t["final"] - t["line"]
    return t


def describe(t: pd.DataFrame, label: str):
    print(f"\n== {label}")
    print(f"{'season':>6} {'stat':>4} {'n':>6} {'mae line':>8} {'mae proj':>8} {'b':>6} {'se':>5}  {'moved':>5} {'toward':>6}")
    for (s, st), g in t.groupby(["season", "stat"]):
        b, se = slope(g["gap"], g["resid"], g["game_id"])
        mv = g["line"] != g["open_line"]
        tow = ((g["line"] - g["open_line"]) * (g["final"] - g["open_line"]) > 0)[mv].mean()
        print(f"{s:>6} {st:>4} {len(g):>6} {g['resid'].abs().mean():>8.3f} {(g['final'] - g['proj']).abs().mean():>8.3f} "
              f"{b:>6.3f} {se:>5.3f}  {mv.mean():>5.2f} {tow:>6.2f}")


def replay(t: pd.DataFrame, first=2024):
    out = []
    for st in STATS:
        d = t[t["stat"] == st]
        for S in sorted(d["season"].unique()):
            if S < first:
                continue
            tr, te = d[d["season"] < S], d[d["season"] == S].copy()
            b, _ = slope(tr["gap"], tr["resid"], tr["game_id"])
            sd, cap = tr["resid"].std(), tr["gap"].abs().quantile(0.99)
            g = te["gap"].to_numpy()
            p = phi(max(b, 0) * np.minimum(np.abs(g), cap) / sd)
            side = np.sign(g)
            lab = te["labelled"].to_numpy()
            over_p, under_p = te["over_price"].to_numpy(float), te["under_price"].to_numpy(float)
            worse = np.minimum(over_p, under_p)
            price = np.where(lab, np.where(side > 0, over_p, under_p), worse)
            ev = p * pay(price) - (1 - p)
            win = side * te["resid"].to_numpy() > 0
            loss = side * te["resid"].to_numpy() < 0
            te = te.assign(b=b, side=side, price=price, ev=ev, bet=(ev > 0) & (side != 0), win=win, loss=loss,
                           ret=np.where(win, pay(price), np.where(loss, -1.0, 0.0)))
            out.append(te)
    return pd.concat(out, ignore_index=True)


def summarize(r: pd.DataFrame):
    print(f"\n{'season':>6} {'stat':>4} {'b used':>6} {'picks':>6} {'pick win':>8} {'bets':>6} {'bet win':>7} {'roi/bet':>7}")
    for (s, st), g in r.groupby(["season", "stat"]):
        B = g[g["bet"]]
        wl = B["win"].sum() + B["loss"].sum()
        pw = g["win"].sum() / max(1, g["win"].sum() + g["loss"].sum())
        print(f"{s:>6} {st:>4} {g['b'].iloc[0]:>6.3f} {len(g):>6} {pw:>8.3f} {len(B):>6} "
              f"{(B['win'].sum() / wl if wl else float('nan')):>7.3f} {B['ret'].mean() if len(B) else float('nan'):>7.3f}")
    B = r[r["bet"]]
    games = B.groupby("game_id")["ret"].sum()
    se = games.std() * math.sqrt(len(games)) / max(1, len(B))
    print(f"\nall bets: {len(B)}  win {B['win'].sum() / max(1, B['win'].sum() + B['loss'].sum()):.3f}  "
          f"roi/bet {B['ret'].mean():.4f}  95% CI [{B['ret'].mean() - 1.96 * se:.4f}, {B['ret'].mean() + 1.96 * se:.4f}]")


if __name__ == "__main__":
    proj, lines = pd.read_parquet(sys.argv[1]), pd.read_parquet(sys.argv[2])
    proj["game_id"], proj["athlete_id"] = proj["game_id"].astype(str), proj["athlete_id"].astype(str)
    t = table(proj, lines)
    describe(t, "last pregame line (close)")
    describe(table(proj, lines, use_open=True), "opening line")
    r = replay(t)
    summarize(r)
    r.to_parquet("/tmp/props_work/replay.parquet", index=False)
