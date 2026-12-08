"""Historical NCAA tournament upset rates, for the bracket's upset mode.

An upset is a win by a team seeded at least two lines worse (so 8 over 9 doesn't count, and neither does any
game between teams on the same line, which covers every Opening Round game). From every tournament since 2008
we fit one strength value per seed line, so P(the worse seed wins) = sigmoid(v[worse] - v[better]). A smoothing
penalty on the curve's bends (chosen by leave-one-season-out log loss) keeps the rarely seen matchups sensible,
and the curve is monotone: a 7 seed is never rated above a 6.

The fit pools all rounds. A round term didn't help out of sample, so a 2-vs-7 game is priced the same in the
round of 32 and the Elite Eight. Opening Round winners need no extra term either: from 2011 to 2026 they won their
next game about as often as other teams on their seed line. That's what lets the rates carry over to the 76-team
field, whose 64-team bracket after the Opening Round has the same seed pairings as before.

    python -m hoop2vec upsets [--womens]    rebuild artifacts/<league>/upset_rates.json
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from . import history
from .config import ARTIFACTS, current_season

UPSET_GAP = 2            # seed lines between the teams for a win by the worse seed to count as an upset
FIRST = 2008
LAMBDAS = (0.3, 1.0, 3.0, 10.0, 30.0)
PATH = ARTIFACTS / "upset_rates.json"


def tournament_games(seasons=None) -> pd.DataFrame:
    """One row per completed NCAA tournament game: season, round (0 = Opening Round), winner and loser seeds,
    and whether the winner came out of the Opening Round."""
    from .games import ncaa_round
    from .sources import espn
    seasons = seasons or [s for s in range(FIRST, current_season()) if s != 2020]
    rows = []
    for s in seasons:
        if history.has("espn_games", s):
            e = pd.read_parquet(history.path("espn_games", s))
        else:
            e = espn.tournament_games(s)
        if e.empty:
            continue
        e = e[e["notes"].map(lambda n: ncaa_round(n, s) is not None)]
        for r in e.itertuples():
            hs, as_ = pd.to_numeric(r.home_rank, errors="coerce"), pd.to_numeric(r.away_rank, errors="coerce")
            if pd.isna(hs) or pd.isna(as_) or str(r.completed) != "True":
                continue
            hw = str(r.home_winner) == "True"
            rows.append({"season": s, "round": ncaa_round(r.notes, s),
                         "w_seed": int(hs if hw else as_), "l_seed": int(as_ if hw else hs),
                         "winner": str(r.home_id if hw else r.away_id), "loser": str(r.away_id if hw else r.home_id)})
    g = pd.DataFrame(rows)
    opened = {(s, t) for s, t in zip(g.loc[g["round"] == 0, "season"], g.loc[g["round"] == 0, "winner"])}
    g["from_opening"] = [(s, w) in opened or (s, lo) in opened for s, w, lo in zip(g["season"], g["winner"], g["loser"])]
    return g


def _strength(hi, lo, up, lam):
    """Seed strength curve: v[0] = 0 (1 seed), then 15 nonnegative steps. Returns v (length 16)."""
    def curve(th):
        return np.concatenate([[0.0], np.cumsum(np.logaddexp(0, th))])

    def loss(th):
        v = curve(th)
        z = v[lo - 1] - v[hi - 1]            # log-odds that the better seed wins
        nll = np.logaddexp(0, -z) * (1 - up) + np.logaddexp(0, z) * up
        return nll.sum() + lam * (np.diff(v, 2) ** 2).sum()
    th0 = np.full(15, np.log(np.expm1(0.2)))
    return curve(minimize(loss, th0, method="L-BFGS-B").x)


def p_upset(v, hi, lo):
    return 1 / (1 + np.exp(v[np.asarray(lo) - 1] - v[np.asarray(hi) - 1]))


def fit(g: pd.DataFrame) -> dict:
    m = g[g["round"] >= 1].copy()
    m["hi"], m["lo"] = m[["w_seed", "l_seed"]].min(axis=1), m[["w_seed", "l_seed"]].max(axis=1)
    m = m[m["lo"] > m["hi"]]
    m["up"] = (m["w_seed"] > m["l_seed"]).astype(float)
    hi, lo, up, season = m["hi"].to_numpy(), m["lo"].to_numpy(), m["up"].to_numpy(), m["season"].to_numpy()
    cv, oos = {}, {}
    for lam in LAMBDAS:
        p = np.zeros(len(up))
        for s in np.unique(season):
            tr = season != s
            p[~tr] = p_upset(_strength(hi[tr], lo[tr], up[tr], lam), hi[~tr], lo[~tr])
        p = np.clip(p, 1e-6, 1 - 1e-6)
        cv[lam] = float(-(up * np.log(p) + (1 - up) * np.log(1 - p)).mean())
        oos[lam] = p
    lam = min(cv, key=cv.get)
    v = _strength(hi, lo, up, lam)
    # leave-one-season-out test at the chosen penalty, scored as P(better seed wins) like the game backtests
    p_fav = 1 - oos[lam]
    test = {"n": int(len(up)), "log_loss": round(cv[lam], 4), "brier": round(float(((p_fav - (1 - up)) ** 2).mean()), 4),
            "accuracy": round(float(((p_fav >= 0.5) == (up == 0)).mean()), 4),
            "upsets": int(up.sum()), "predicted": round(float(oos[lam].sum()), 1)}

    seasons = sorted(m["season"].unique())
    n = len(seasons)
    e = m[m["lo"] - m["hi"] >= UPSET_GAP]
    per = e.groupby(["season", "round"])["up"].sum().unstack(fill_value=0).reindex(index=seasons, fill_value=0)
    rounds = {}
    for r in range(1, 7):
        col = per[r] if r in per.columns else pd.Series(0, index=seasons)
        rounds[str(r)] = {"mean": round(float(col.mean()), 2), "min": int(col.min()), "max": int(col.max()),
                          "games": round(float((e["round"] == r).sum()) / n, 2)}
    r1 = m[m["round"] == 1]
    first = {f"{h}-{17 - h}": {"rate": round(float(r1.loc[r1["hi"] == h, "up"].mean()), 3),
                               "n": int((r1["hi"] == h).sum()),
                               "fit": round(float(p_upset(v, h, 17 - h)), 3)} for h in range(1, 9)}
    # Opening Round winners in their next game: actual wins against what their seed line's curve expects
    ow = r1[r1["from_opening"] & (r1["lo"] - r1["hi"] >= UPSET_GAP)]
    return {"seasons": [int(s) for s in seasons], "tournaments": n, "games": int(len(m)), "upset_gap": UPSET_GAP,
            "lambda": lam, "test": test, "strength": [round(float(x), 4) for x in v], "rounds": rounds, "first_round": first,
            "opening_winners": {"won": int(ow["up"].sum()), "games": int(len(ow)),
                                "expected": round(float(p_upset(v, ow["hi"].to_numpy(), ow["lo"].to_numpy()).sum()), 1)}}


def build() -> dict:
    from .model_cards import stamp
    out = fit(tournament_games())
    PATH.write_text(json.dumps(out, indent=1) + "\n")
    stamp("upsets")
    return out


def load() -> dict | None:
    return json.loads(PATH.read_text()) if PATH.exists() else None
