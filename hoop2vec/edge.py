"""The edge model: what our forecast says about a game beyond its betting line.

The game models never see a line. This is a separate layer on top of them. For games with a sportsbook's closing
spread, it fits the residual, result minus line, on the gap between our forecast and the line:

    margin - line  =  b * (our margin - line)

b is one number per league, fit through the origin on the season-ahead backtest
(artifacts/<league>/backtest_games.parquet), so every forecast in it was made by models that hadn't seen that season
and used only what was knowable before tip-off. b = 1 would mean our forecast is right and the line adds nothing;
b = 0 would mean the line already holds everything our forecast knows. sd is the spread of the residual, so
P(our side beats the line) = Phi(b * |gap| / sd). cap is the 99th percentile of |gap|: past it, a bigger gap is
more likely missing news than a bigger edge.

fit_market() also replays the rule season by season (b from earlier seasons only) and counts wins and losses at
-110, for every pick and for the picks whose expected return is positive. artifacts/<league>/edge.json holds the
result, and hoop2vec/bets.py reads it to keep the simulated-bet record.

Only a single sportsbook's own close counts, which the pickcenter carries from 2026 on. The books' median close for
2014-2023 (lines.CLOSE_SEASONS) is left out by default: on those seasons the men's model beat the close by 0.008 log
loss over 41,000 games while losing to the 2026 closes, and they're the seasons every setting was tuned on, so they
made b look bigger than it is (0.34 men's, December 2026). Pass close_seasons to table() to compare. A league with fewer than MIN_OWN games like that (women's college, the WNBA) borrows b from its
sibling league and keeps its own sd and cap. There's no totals model here yet: the site's game totals come from a
simple pace formula that has no backtest.

    python -m hoop2vec.edge [--mens|--womens|--nba|--wnba]      refit from the stored backtest games
"""
from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd

PRICE = -110.0
MIN_TRAIN_SEASONS = 3
MIN_OWN = 2000          # sportsbook-line games a league needs before its own b is used
SIBLING = {"womens": "mens", "wnba": "nba"}


def _phi(x):
    return 0.5 * (1.0 + np.vectorize(math.erf)(np.asarray(x, float) / math.sqrt(2.0)))


def slope(gap: np.ndarray, resid: np.ndarray) -> tuple[float, float]:
    """Least squares through the origin, and its standard error (robust to unequal variance)."""
    sxx = float((gap ** 2).sum())
    if sxx <= 0:
        return 0.0, float("nan")
    b = float((gap * resid).sum() / sxx)
    se = float(np.sqrt(((gap * (resid - b * gap)) ** 2).sum()) / sxx)
    return b, se


def record(side: np.ndarray, resid: np.ndarray, price: float = PRICE) -> dict:
    """Wins, losses, and return per unit risked for picks on ``side`` (+1 or -1) graded on ``resid``."""
    w = int(((side * resid) > 0).sum())
    l = int(((side * resid) < 0).sum())
    pay = 100.0 / -price if price < 0 else price / 100.0
    return {"n": w + l, "w": w, "l": l, "win": round(w / (w + l), 4) if w + l else None,
            "roi": round((w * pay - l) / (w + l), 4) if w + l else None}


def fit_market(gap, resid, season, price: float = PRICE, min_n: int = 200) -> dict | None:
    """b, sd, and cap for one market, plus the season-by-season replay."""
    d = pd.DataFrame({"gap": np.asarray(gap, float), "resid": np.asarray(resid, float), "season": np.asarray(season)}).dropna()
    if len(d) < min_n:
        return None
    b, se = slope(d["gap"].to_numpy(), d["resid"].to_numpy())
    sd = float(d["resid"].std())
    cap = float(np.ceil(d["gap"].abs().quantile(0.99)))
    seasons = sorted(d["season"].unique())
    pay = 100.0 / -price
    picks = []
    for S in seasons[MIN_TRAIN_SEASONS:]:
        tr, te = d[d["season"] < S], d[d["season"] == S]
        b_s, _ = slope(tr["gap"].to_numpy(), tr["resid"].to_numpy())
        sd_s = float(tr["resid"].std())
        g = te["gap"].to_numpy()
        p = _phi(max(b_s, 0.0) * np.minimum(np.abs(g), cap) / sd_s)
        ev = p * pay - (1 - p)
        x = te.assign(side=np.sign(g), bet=(ev > 0) & (np.abs(g) <= 2 * cap))
        picks.append(x[x["side"] != 0])
    out = {"b": round(max(b, 0.0), 4), "b_se": round(se, 4), "sd": round(sd, 2), "cap": cap, "n": int(len(d)),
           "seasons": [int(seasons[0]), int(seasons[-1])]}
    if picks:
        P = pd.concat(picks)
        B = P[P["bet"]]
        out["replay"] = {"seasons": [int(P["season"].min()), int(P["season"].max())],
                         "bets": record(B["side"].to_numpy(), B["resid"].to_numpy(), price),
                         "picks": record(P["side"].to_numpy(), P["resid"].to_numpy(), price)}
    return out


def table(P: pd.DataFrame, close_seasons=()) -> pd.DataFrame:
    """The backtest's games with a sportsbook spread: our gap from it and the result's. ``close_seasons``: seasons
    whose stored line is the books' median close (lines.CLOSE_SEASONS) to include as well; none by default."""
    if "line_a" not in P:
        return P.iloc[:0].assign(gap=[], resid=[])
    book = P["book"].fillna(False).astype(bool) if "book" in P else False
    t = P[P["line_a"].notna() & (P["season"].isin(list(close_seasons)) | book)].copy()
    t["gap"], t["resid"] = t["mu_blend"] - t["line_a"], t["margin"] - t["line_a"]
    return t


def fit(P: pd.DataFrame, league: str, when: str, sibling: dict | None = None) -> dict:
    t = table(P)
    out = {"league": league, "fit": when, "price": PRICE,
           "what": "residual = b * (our forecast - the line), fit on the season-ahead backtest against sportsbook lines"}
    m = fit_market(t["gap"], t["resid"], t["season"]) if len(t) else None
    sib = (sibling or {}).get("spread")
    if (m is None or m["n"] < MIN_OWN) and sib:
        own = m or {}
        m = {**own, "b": sib["b"], "b_se": sib.get("b_se"), "borrowed": sibling["league"], "own_b": own.get("b"),
             "sd": own.get("sd", sib["sd"]), "cap": own.get("cap", sib["cap"]), "n": own.get("n", 0)}
    if m:
        out["spread"] = m
    return out


def run() -> dict:
    """Refit from the stored backtest games and write artifacts/<league>/edge.json."""
    from .config import ARTIFACTS, LEAGUE, today
    P = pd.read_parquet(ARTIFACTS / "backtest_games.parquet")
    sib = ARTIFACTS.parent / SIBLING.get(LEAGUE, "") / "edge.json"
    out = fit(P, LEAGUE, str(today()), json.loads(sib.read_text()) if LEAGUE in SIBLING and sib.exists() else None)
    (ARTIFACTS / "edge.json").write_text(json.dumps(out, indent=1) + "\n")
    from .model_cards import stamp
    stamp("edge")  # the Edge model card's "Last trained" date
    return out


if __name__ == "__main__":
    import os
    import sys
    for a in sys.argv[1:]:
        if a in ("--mens", "--womens", "--nba", "--wnba"):
            os.environ["HOOP2VEC_LEAGUE"] = a[2:]
    print(json.dumps(run(), indent=1))
