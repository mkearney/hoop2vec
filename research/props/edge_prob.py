"""Prop-bet study (research/props.md): the edge test in probability terms.

Props are priced, not just lined. A threes line of 1.5 with the under at -190 means the book expects about 1.2 threes,
so "final minus line" isn't centred on the market's view, and a slope fit to it (edge_test.py) mostly measures the
juice. Here each side compares chances instead:

    market   no-vig chance of the over, from the two posted prices
    model    chance the stat beats the line under a negative binomial around our projection (dispersion fit per stat
             on earlier seasons' out-of-sample projections)
    edge     logit P(over) = logit(market) + b * (logit(model) - logit(market)), b fit by maximum likelihood per stat

b = 0 means the market already holds everything our projection knows; b = 1 means our chance should replace it. The
replay walks forward a season at a time (b, dispersion, and the gap cap from earlier seasons only) and bets the side
with positive expected return at its posted price. Only labelled lines can be priced: 2022-23 MGM (47), 2023-24
ESPN BET (58, MGM where it has no board), 2024-25 ESPN BET, 2025-26 ESPN BET then DraftKings (100), and 2026-27
DraftKings. DraftKings' sides come from dk_sides.py (pass its merged table as the lines file).

    python research/props/edge_prob.py <proj.parquet> <lines.parquet>
"""
import math
import sys

import numpy as np
import pandas as pd
from scipy.stats import nbinom

STATS = ["pts", "reb", "ast", "tpm", "pra"]
PREF = {2023: ["47"], 2024: ["58", "47"], 2025: ["58"], 2026: ["58", "100"], 2027: ["100"]}


def implied(a):
    a = np.asarray(a, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(a < 0, -a / (-a + 100), 100 / (a + 100))


def pay(a):
    a = np.asarray(a, float)
    return np.where(a < 0, 100 / -a, a / 100)


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def sig(x):
    return 1 / (1 + np.exp(-x))


def dispersion(mu, y):
    """alpha in var = mu + alpha * mu^2, by moments."""
    mu, y = np.asarray(mu, float), np.asarray(y, float)
    return max(1e-3, float((((y - mu) ** 2) - mu).sum() / (mu ** 2).sum()))


def p_over(mu, line, alpha):
    """P(stat > line) given no push, under a negative binomial with mean mu."""
    mu = np.maximum(np.asarray(mu, float), 0.05)
    n = 1 / alpha
    pr = n / (n + mu)
    k = np.floor(line)
    over = nbinom.sf(k, n, pr)
    push = np.where(line == k, nbinom.pmf(k, n, pr), 0.0)
    under = 1 - over - push
    return over / np.maximum(over + under, 1e-9)


def fit_b(x, off, y, cluster):
    """Logistic slope on x with offset, no intercept; Newton steps; game-clustered sandwich SE."""
    b = 0.0
    for _ in range(30):
        p = sig(off + b * x)
        g, h = (x * (y - p)).sum(), (x * x * p * (1 - p)).sum()
        step = g / h
        b += step
        if abs(step) < 1e-8:
            break
    p = sig(off + b * x)
    s = pd.Series(x * (y - p)).groupby(np.asarray(cluster)).sum()
    return b, float(np.sqrt((s ** 2).sum()) / h)


def ll(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return float(-(y * np.log(p) + (1 - y) * np.log(1 - p)).mean())


def build(proj, lines):
    rows = []
    for st in STATS:
        p = proj[["game_id", "athlete_id", st, f"proj_{st}"]].rename(columns={st: "final", f"proj_{st}": "proj"})
        l = lines[(lines["stat"] == st) & lines["labelled"]].rename(columns={"event": "game_id", "athlete": "athlete_id"})
        rows.append(l.merge(p, on=["game_id", "athlete_id"]))
    t = pd.concat(rows, ignore_index=True)
    t = t[t["proj"].notna() & t["final"].notna() & t["line"].notna()]
    t["rank"] = [PREF.get(s, []).index(b) if b in PREF.get(s, []) else 9 for s, b in zip(t["season"], t["book"])]
    t = t[t["rank"] < 9].sort_values("rank").drop_duplicates(["game_id", "athlete_id", "stat"])
    io, iu = implied(t["over_price"]), implied(t["under_price"])
    t["p_mkt"] = io / (io + iu)
    t["hold"] = io + iu - 1
    t = t[np.isfinite(t["p_mkt"]) & (t["hold"] > 0) & (t["hold"] < 0.25)]
    t["y"] = (t["final"] > t["line"]).astype(float)
    t = t[t["final"] != t["line"]]          # pushes are refunds
    return t


def main(proj, lines):
    proj["game_id"], proj["athlete_id"] = proj["game_id"].astype(str), proj["athlete_id"].astype(str)
    t = build(proj, lines)
    oos = proj[proj["season"] >= 2022]
    out = []
    print(f"{'season':>6} {'stat':>4} {'n':>6} {'ll mkt':>7} {'ll model':>8} {'ll edge':>7} {'b':>6} {'se':>5} "
          f"{'b own':>6} {'bets':>5} {'win':>5} {'roi':>7}")
    for st in STATS:
        d = t[t["stat"] == st].copy()
        for S in sorted(d["season"].unique()):
            a = dispersion(oos.loc[oos["season"] < S, f"proj_{st}"].fillna(0), oos.loc[oos["season"] < S, st]) \
                if S > 2022 else 0.1
            te = d[d["season"] == S].copy()
            te["p_mod"] = p_over(te["proj"], te["line"], a)
            te["x"] = logit(te["p_mod"]) - logit(te["p_mkt"])
            d.loc[te.index, ["p_mod", "x"]] = te[["p_mod", "x"]]
            b_own, se_own = fit_b(te["x"].to_numpy(), logit(te["p_mkt"]).to_numpy(), te["y"].to_numpy(), te["game_id"])
            tr = d[(d["season"] < S) & d["x"].notna()]
            if len(tr) < 1000:
                print(f"{S:>6} {st:>4} {len(te):>6}   (fit season only) b own {b_own:.3f} ± {se_own:.3f}")
                continue
            b, se = fit_b(tr["x"].to_numpy(), logit(tr["p_mkt"]).to_numpy(), tr["y"].to_numpy(), tr["game_id"])
            cap = tr["x"].abs().quantile(0.99)
            p = sig(logit(te["p_mkt"]) + max(b, 0) * te["x"].clip(-cap, cap))
            ev_o = p * pay(te["over_price"]) - (1 - p)
            ev_u = (1 - p) * pay(te["under_price"]) - p
            side = np.where((ev_o > 0) & (ev_o >= ev_u), 1, np.where(ev_u > 0, -1, 0))
            price = np.where(side > 0, te["over_price"], te["under_price"])
            won = np.where(side > 0, te["y"] == 1, te["y"] == 0)
            ret = np.where(side == 0, np.nan, np.where(won, pay(price), -1.0))
            te = te.assign(b=b, p=p, side=side, ret=ret, won=won)
            out.append(te)
            B = te[te["side"] != 0]
            print(f"{S:>6} {st:>4} {len(te):>6} {ll(te['p_mkt'], te['y']):>7.4f} {ll(te['p_mod'], te['y']):>8.4f} "
                  f"{ll(p, te['y']):>7.4f} {b:>6.3f} {se:>5.3f} {b_own:>6.3f} {len(B):>5} "
                  f"{B['won'].mean() if len(B) else float('nan'):>5.3f} {B['ret'].mean() if len(B) else float('nan'):>7.4f}")
    r = pd.concat(out, ignore_index=True)
    B = r[r["side"] != 0]
    for lab, g in [("all", B)] + [(str(s), x) for s, x in B.groupby("season")]:
        gg = g.groupby("game_id")["ret"].sum()
        se = gg.std() * math.sqrt(len(gg)) / len(g)
        print(f"bets {lab}: {len(g)}  win {g['won'].mean():.3f}  roi/bet {g['ret'].mean():+.4f}  "
              f"95% CI [{g['ret'].mean() - 1.96 * se:+.4f}, {g['ret'].mean() + 1.96 * se:+.4f}]  "
              f"avg price {np.median(np.where(g['side'] > 0, g['over_price'], g['under_price'])):.0f}")
    r.to_parquet("/tmp/props_work/replay_prob.parquet", index=False)
    return r


if __name__ == "__main__":
    main(pd.read_parquet(sys.argv[1]), pd.read_parquet(sys.argv[2]))
