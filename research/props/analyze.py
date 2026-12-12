"""Prop-bet feasibility study (research/props.md): pair over/under items from pull.py and summarize lines vs finals.

    python research/props/analyze.py props.csv
"""
import sys, numpy as np, pandas as pd
d = pd.read_csv(sys.argv[1], dtype={"event": str, "athlete": str, "provider": str})
def amer(p):
    p = pd.to_numeric(p, errors="coerce")
    return np.where(p < 0, -p / (-p + 100), 100 / (p + 100))
d = d.sort_values(["event", "type", "athlete", "idx"])
key = ["league", "season", "provider", "event", "type", "athlete", "line", "open_line"]
d["k"] = d.groupby(key, dropna=False).cumcount()
n = d.groupby(key, dropna=False)["idx"].transform("size")
d = d[n == 2]
A, B = d[d.k == 0].set_index(key), d[d.k == 1].set_index(key)
P = A[["side_label", "price", "open_price", "final", "played", "updated", "start"]].join(B[["side_label", "price", "open_price"]], rsuffix="_b").reset_index()
print("pairs", len(P))
lab = P[P.side_label != ""].dropna(subset=["side_label"])
print("labelled first item sides:", lab.side_label.value_counts().to_dict(), "second:", lab.side_label_b.value_counts().to_dict())
pa, pb = amer(P.price), amer(P.price_b)
P["pA"] = pa / (pa + pb); P["vig"] = pa + pb - 1
P["oa"], P["ob"] = amer(P.open_price), amer(P.open_price_b)
P["pA_open"] = P.oa / (P.oa + P.ob)
P = P[P.final.notna()]
P["over"] = np.sign(P.final - P.line)
P["over_open"] = np.sign(P.final - P.open_line)
# order check: if the first item is the over, its no-vig chance should track over outcomes
x = P[P.over != 0]
for (lg, s), g in x.groupby(["league", "season"]):
    hi, lo = g[g.pA > 0.55], g[g.pA < 0.45]
    print(f"order check {lg} {s}: over rate when pA>0.55 {(hi.over>0).mean():.3f} (n {len(hi)}), when pA<0.45 {(lo.over>0).mean():.3f} (n {len(lo)})")
def pay(price):
    p = pd.to_numeric(price, errors="coerce")
    return np.where(p < 0, 100 / -p, p / 100)
P["pay_over"], P["pay_under"] = pay(P.price), pay(P.price_b)
P["pay_over_o"], P["pay_under_o"] = pay(P.open_price), pay(P.open_price_b)
rows = []
for (lg, s, t), g in P.groupby(["league", "season", "type"]):
    gg = g[g.over != 0]
    go = g[g.over_open != 0]
    moved = (g.line != g.open_line)
    tow = ((g.line - g.open_line) * (g.final - g.open_line) > 0)
    big = (abs(g.line - g.open_line) >= (4 if lg == "nba" else 15))
    roi_u = np.where(gg.over < 0, gg.pay_under, -1).mean()
    roi_o = np.where(gg.over > 0, gg.pay_over, -1).mean()
    roi_u_o = np.where(go.over_open < 0, go.pay_under_o, -1).mean()
    rows.append({"lg": lg, "season": s, "type": t, "n": len(g), "mae_last": (g.final - g.line).abs().mean(),
                 "mae_open": (g.final - g.open_line).abs().mean(), "sd_last": (g.final - g.line).std(),
                 "under_last": (gg.over < 0).mean(), "under_open": (go.over_open < 0).mean(),
                 "roi_under_last": roi_u, "roi_over_last": roi_o, "roi_under_open": roi_u_o,
                 "moved": moved.mean(), "moved_toward": tow[moved].mean() if moved.any() else np.nan, "big_move": big.mean(),
                 "vig": g.vig.mean(), "pA_mean": g.pA.mean()})
R = pd.DataFrame(rows)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(R.round(3).to_string(index=False))
# by league-season pooled
print()
for (lg, s), g in P.groupby(["league", "season"]):
    gg = g[g.over != 0]
    print(lg, s, "pairs", len(g), "under rate last", round((gg.over < 0).mean(), 3),
          "roi under", round(np.where(gg.over < 0, gg.pay_under, -1).mean(), 3),
          "roi over", round(np.where(gg.over > 0, gg.pay_over, -1).mean(), 3),
          "mean vig", round(g.vig.mean(), 3), "median under price", pd.to_numeric(g.price_b, errors="coerce").median(),
          "median over price", pd.to_numeric(g.price, errors="coerce").median())
P.to_csv(sys.argv[1].replace(".csv", "_pairs.csv"), index=False)
