"""Does win probability added (hoop2vec/wpa.py) say who helps a team win, or just who plays for a good one?

    python research/wpa/test.py --nba [--jobs 4]      # or --mens, --womens, --wnba

Needs each season's floor table (``python -m hoop2vec floor 2012-2026 --nba``; design/s3_data.md for the raw files).
It scores five numbers on every completed season, and on this season so far:

    raw      the team's change in win chance with the player on the floor, split five ways
    onoff    raw, minus the same for the minutes he sat
    plays    credit for the plays that name him, and nothing else
    noadj    the site's number without the schedule adjustment
    wpa      the site's number

Each is a rate per leverage-weighted second, steadied with the same average minutes. The tests:

    half     fit on a random half of a season's games, predict every stint's margin in the other half
    next     fit on a season, predict every stint's margin in the next one
    team     how much of the spread between players is just spread between teams
    stay     correlation of a player's number with his next season's, for players who stayed on one team
    move     the same for players who changed teams

``half`` and ``next`` are the percent of the variation in stint margins that the ten players' numbers explain. It's
small for any method, because a stint lasts about a minute and mostly comes down to whose shots drop.

Writes artifacts/<league>/wpa_backtest.json, which the model card reads.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
for lg in ("mens", "womens", "nba", "wnba"):
    if f"--{lg}" in sys.argv:
        os.environ["HOOP2VEC_LEAGUE"] = lg
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from hoop2vec import wpa as W  # noqa: E402
from hoop2vec.config import ARTIFACTS, FIRST_PBP_SEASON, LEAGUE, current_season  # noqa: E402
from hoop2vec.ingest import season_dir  # noqa: E402

METHODS = ("raw", "onoff", "plays", "noadj", "wpa")
REGULAR = 600    # minutes in both seasons to count in the year-to-year correlations


def load(season: int):
    """Scored player-games and stints, with each stint's margin (dm) and seconds (dt)."""
    F, G = W._games(season)
    X = W.score_plays(F, G, *W._model())
    P = W.on_floor(X).merge(W.named(X).groupby(["game_id", "pid"], as_index=False)["credit"].sum(), how="left",
                            on=["game_id", "pid"]).fillna({"credit": 0.0})
    d = (X["hs"] - X["as_"]).to_numpy(float)
    same = np.r_[False, X["game_id"].to_numpy()[1:] == X["game_id"].to_numpy()[:-1]]
    X["dm"] = np.where(same, d - np.r_[0, d[:-1]], 0)
    # win chance change with the player on the floor, from his side
    raw = pd.concat([pd.DataFrame({"game_id": X["game_id"], "pid": X[c], "on": X["dw"] * (1 if c[0] == "h" else -1)})
                     for c in W.SLOTS])
    P = P.merge(raw[raw["pid"] > 0].groupby(["game_id", "pid"], as_index=False)["on"].sum(), on=["game_id", "pid"])
    S = W.stints(X)
    full = X[(X[W.SLOTS] > 0).all(axis=1)]
    S = S.merge(full.groupby(["game_id"] + W.SLOTS, as_index=False, sort=False)[["dm", "dt"]].sum(),
                on=["game_id"] + W.SLOTS)
    return P, S, G


def rates(P: pd.DataFrame, S: pd.DataFrame, G: pd.DataFrame) -> pd.DataFrame:
    """Every method's rate per leverage-weighted second, by player."""
    a = P.groupby("pid")[["sec", "lsec", "credit", "on"]].sum()
    a = a[a["lsec"] > 0]
    pad = W.PAD * 60 * a["lsec"].sum() / a["sec"].sum()
    team = P.groupby(["game_id", "side"])[["on", "lsec"]].sum() / 5
    t = P.join(team, on=["game_id", "side"], rsuffix="_team").groupby("pid")[["on_team", "lsec_team"]].sum()
    out = pd.DataFrame({"raw": a["on"] / 5 / (a["lsec"] + pad)})
    out["onoff"] = a["on"] / (a["lsec"] + pad) - (t["on_team"] - a["on"]) / (t["lsec_team"] - a["lsec"] + pad)
    out["plays"] = (a["credit"] - a["credit"].sum() / a["lsec"].sum() * a["lsec"]) / (a["lsec"] + pad)
    for k, sch in (("noadj", 0.0), ("wpa", W.SCHEDULE)):
        out[k] = W.values(P, S, G, schedule=sch)[0]["rate"].reindex(out.index)
    return out - np.average(out, axis=0, weights=a["sec"].reindex(out.index))


def explained(r: pd.DataFrame, S: pd.DataFrame, G: pd.DataFrame) -> dict:
    """Percent of the variation in stint margins (per second, weighted by time) each method's lineup sums explain,
    after home court."""
    S = S[S["dt"] > 0]
    w = S["dt"].to_numpy(float)
    y = S["dm"].to_numpy(float) / w
    home = 1.0 - S["game_id"].map(G.set_index("game_id")["neutral"]).astype(float).to_numpy()
    X = np.c_[np.ones(len(S)), home] * np.sqrt(w)[:, None]
    res = lambda v: v * np.sqrt(w) - X @ np.linalg.lstsq(X, v * np.sqrt(w), rcond=None)[0]  # noqa: E731
    ids, yy, out = S[W.SLOTS].to_numpy(), res(y), {}
    for m in r:
        v = r[m].reindex(ids.ravel()).fillna(0.0).to_numpy().reshape(ids.shape)
        z = res(v[:, :5].sum(axis=1) - v[:, 5:].sum(axis=1))
        out[m] = 100 * float((z @ yy) ** 2 / ((z @ z) * (yy @ yy)))
    return out


def main_team(P: pd.DataFrame, G: pd.DataFrame) -> pd.DataFrame:
    """Minutes, the team a player spent most of them with, and how many teams he had."""
    g = G.set_index("game_id")
    t = P["game_id"].map(g["home_id"]).where(P["side"] > 0, P["game_id"].map(g["away_id"])).astype(str)
    m = P.assign(team=t).groupby(["pid", "team"])["sec"].sum().reset_index().sort_values("sec")
    out = m.groupby("pid").agg(sec=("sec", "sum"), team=("team", "last"), n=("team", "size"))
    return out.assign(min=out["sec"] / 60)


def team_share(r: pd.DataFrame, T: pd.DataFrame) -> dict:
    w, t = T["sec"].reindex(r.index), T["team"].reindex(r.index)
    tw = w.groupby(t).sum()
    return {m: float((tw * ((r[m] * w).groupby(t).sum() / tw) ** 2).sum() / (w * r[m] ** 2).sum()) for m in r}


def season(s: int) -> dict:
    P, S, G = load(s)
    ids = np.sort(P["game_id"].unique())
    a = set(np.random.default_rng(s).permutation(ids)[: len(ids) // 2])
    pa, sa = P["game_id"].isin(a), S["game_id"].isin(a)
    h1 = explained(rates(P[pa], S[sa], G), S[~sa], G)
    h2 = explained(rates(P[~pa], S[~sa], G), S[sa], G)
    r, T = rates(P, S, G), main_team(P, G)
    out = {"season": s, "games": len(ids), "half": {m: (h1[m] + h2[m]) / 2 for m in r}, "team": team_share(r, T)}
    nxt = season_dir(s + 1) / "floor.parquet"
    if s < current_season() and nxt.exists():
        P2, S2, G2 = load(s + 1)
        out["next"] = explained(r, S2, G2)
        if s + 1 < current_season():       # both seasons complete
            out["pairs"] = (r.join(T, how="inner").join(rates(P2, S2, G2).join(main_team(P2, G2)), rsuffix="_2",
                                                        how="inner")
                            .query("min >= @REGULAR and min_2 >= @REGULAR and n == 1 and n_2 == 1"))
    print(f"{s}: {len(ids):,} games  half " + " ".join(f"{m} {v:.3f}" for m, v in out["half"].items()), flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    for lg in ("mens", "womens", "nba", "wnba"):
        ap.add_argument(f"--{lg}", action="store_true")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--first", type=int, default=FIRST_PBP_SEASON)
    args = ap.parse_args()
    seasons = [s for s in range(args.first, current_season() + 1) if (season_dir(s) / "floor.parquet").exists()]
    with ProcessPoolExecutor(args.jobs) as ex:
        R = list(ex.map(season, seasons))
    avg = lambda k: {m: round(float(np.mean([x[k][m] for x in R if k in x])), 4) for m in METHODS}  # noqa: E731
    out = {"seasons": [seasons[0], seasons[-1]], "games": sum(x["games"] for x in R), "half": avg("half"),
           "next": avg("next"), "team": avg("team")}
    pairs = [x["pairs"] for x in R if "pairs" in x]
    if pairs:
        D = pd.concat(pairs)
        for k, d in (("stay", D[D["team"] == D["team_2"]]), ("move", D[D["team"] != D["team_2"]])):
            out[k] = {"n": len(d), **{m: round(float(d[m].corr(d[f"{m}_2"])), 3) for m in METHODS}}
    (ARTIFACTS / "wpa_backtest.json").write_text(json.dumps(out, indent=1) + "\n")
    from hoop2vec.model_cards import stamp
    stamp("wpa_backtest")
    print(LEAGUE, out["seasons"], f"{out['games']:,} games")
    print(pd.DataFrame({k: out[k] for k in ("half", "next", "team", "stay", "move") if k in out}).to_string())


if __name__ == "__main__":
    main()
