"""Do the college conferences' availability reports make better forecasts? Applies the rule set before the results were in.

    python research/conference_reports.py --mens       (then --womens)

Models trained on the seasons before 2026 predict the 2025-26 games twice, from the same features. Only the guess at
who's playing differs. "without" guesses from recently missed games, as the forecasts do today. The other versions put
the last report before the game in its place where a team filed one:

  fixed     the players it lists, at the fixed chances to play in injuries.STATUS
  measured  the same players, at each status's measured rate of playing
  unlisted  measured, and the players it doesn't list who missed the last game or more, at how often such players on a
            reporting team turned out to play

Measured rates for a game never come from its own conference, so no game's result helps to predict it.

The rule (written December 26, 2026, before any of these runs): blend log loss over the games where a team filed a
report. The reports ship for a league if "measured" is lower than "without" there, and stay out if it isn't. "unlisted"
ships too if it's lower than "measured" with the two leagues' games taken together. One season is about 800 games a
league, so intervals will be wide, and the point estimate decides.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SEASON = 2026
STREAKS = 4


def build():
    """The features through the test season, from the current code and without any college reports, and what
    features.build handed to players.team_player_features for the test season."""
    import pandas as pd
    from hoop2vec import features as F
    from hoop2vec import players as PL
    from hoop2vec.config import FIRST_SEASON, PROC

    got, real = [], PL.team_player_features

    def tap(g, pg, pri, *a, **k):
        got[:] = [x[x["season"] == SEASON] for x in (g, pg, pri)]
        return real(g, pg, pri, *a, **{**k, "reports": None})

    seasons = list(range(FIRST_SEASON, SEASON + 1))
    games = pd.read_parquet(PROC / "games.parquet")
    pg = PL.load_player_games(seasons, refresh_current=False)
    ps = PL.load_player_seasons(seasons, refresh_current=False)
    PL.team_player_features = tap
    try:
        feat = F.build(games[games["season"] <= SEASON], pg[pg["season"] <= SEASON], ps[ps["season"] <= SEASON],
                       F.conferences(seasons))[0]
    finally:
        PL.team_player_features = real
    return feat, *got


def player_games(g, pg):
    """Every team game x player who had played for the team by then: whether they played, and how many games in a row
    they'd missed before it."""
    import numpy as np
    import pandas as pd
    g = g[g["played"]]
    t = pd.concat([g[["gid", "date", f"team_{s}"]].rename(columns={f"team_{s}": "team"}) for s in "ab"]).sort_values("date")
    on = pg[pg["min"] > 0]
    out = []
    for team, x in t.groupby("team"):
        p = on[on["team"] == team]
        M = pd.crosstab(p["muid"].astype(str), p["pid"].astype(int)).reindex(x["gid"], fill_value=0).to_numpy() > 0
        pids = np.sort(p["pid"].astype(int).unique())
        full = M.any(1)
        miss, ever = np.zeros(len(pids), int), np.zeros(len(pids), bool)
        for j, (gid, day) in enumerate(zip(x["gid"], pd.to_datetime(x["date"]).dt.strftime("%Y-%m-%d"))):
            out += [(gid, day, team, pids[i], miss[i], M[j, i]) for i in np.nonzero(ever)[0]] if full[j] else []
            if full[j]:
                miss = np.where(M[j], 0, miss + 1)
                ever |= M[j]
    return pd.DataFrame(out, columns=["gid", "date", "team", "pid", "missed", "played"])


def versions(rep, x):
    """The three report versions as team_player_features takes them: season, date, team, pid, avail."""
    import pandas as pd
    from hoop2vec.sources.injuries import _status_key, status_value
    rep = rep.assign(key=rep["status"].map(_status_key))
    conf = rep.groupby("team")["conf"].first()
    filed = rep[["date", "team"]].drop_duplicates()
    rep = rep[rep["pid"].notna()].astype({"pid": int})
    m = x.merge(filed, on=["date", "team"]).merge(rep[["date", "team", "pid", "key"]], on=["date", "team", "pid"], how="left")
    m["conf"], m["k"] = m["team"].map(conf), m["missed"].clip(upper=STREAKS)

    def other(d, by):       # each group's rate over the other conferences
        a = d.groupby(["conf", by])["played"].agg(["sum", "size"]).reset_index()
        t = a.groupby(by)[["sum", "size"]].transform("sum")
        a["avail"] = (t["sum"] - a["sum"]) / (t["size"] - a["size"])
        return a[["conf", by, "avail"]]

    listed, not_listed = m[m["key"].notna()], m[m["key"].isna() & (m["missed"] > 0)]
    print(listed.groupby("key")["played"].agg(["mean", "size"]).round(3))
    print(not_listed.groupby("k")["played"].agg(["mean", "size"]).round(3))
    fixed = rep.assign(avail=[status_value(s) for s in rep["status"]])
    measured = rep.drop(columns="conf").assign(conf=rep["team"].map(conf)).merge(other(listed, "key"), on=["conf", "key"], how="left")
    measured["avail"] = measured["avail"].fillna(pd.Series([status_value(s) for s in measured["status"]], index=measured.index))
    extra = not_listed.merge(other(not_listed, "k"), on=["conf", "k"])
    out = {"fixed": fixed, "measured": measured, "unlisted": pd.concat([measured, extra])}
    return {k: v[["date", "team", "pid", "avail"]].assign(season=SEASON) for k, v in out.items()}, filed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for lg in ("mens", "womens"):
        ap.add_argument(f"--{lg}", dest="league", action="store_const", const=lg, default="mens")
    ap.add_argument("--nets", type=int, default=3)
    args = ap.parse_args()
    os.environ["HOOP2VEC_LEAGUE"] = args.league
    import numpy as np
    import pandas as pd
    from scipy.stats import norm
    from hoop2vec import lines as L
    from hoop2vec import players as PL
    from hoop2vec.config import ARTIFACTS, FIRST_TRAIN_SEASON, PROC
    from hoop2vec.model import backtest as BT
    from hoop2vec.sources import conference_reports as CR

    feat, g, pg, pri = build()
    rep = CR.season_rows(SEASON)
    reports, filed = versions(rep, player_games(g, pg))
    none = pd.DataFrame(columns=["season", "date", "team", "pid", "avail"])
    pre = {k: PL.team_player_features(g, pg, pri, reports=r)[0].set_index(["gid", "team"])["avail_delta_pre"]
           for k, r in {"without": none, **reports}.items()}

    f = BT.add_derived(feat[feat["season"] >= FIRST_TRAIN_SEASON])
    f = f[f["played"] & f["margin"].notna()]
    games = pd.read_parquet(PROC / "games.parquet")
    la = L.for_games(f, games, L.collect())
    tr = BT.training_view(f[f["season"] < SEASON]).merge(
        la[["season", "gid", "line_a"]].drop_duplicates(["season", "gid"]), on=["season", "gid"], how="left")
    te = f[f["season"] == SEASON]
    lin, net = BT.LinearGame().fit(tr), BT.Net(n_models=args.nets).fit(tr)
    bl = json.loads((ARTIFACTS / "blend.json").read_text())

    P = te[["season", "date", "gid", "team_a", "team_b", "conf_a", "margin"]].copy()
    P["date"] = pd.to_datetime(P["date"]).dt.strftime("%Y-%m-%d")
    has = set(zip(filed["date"], filed["team"]))
    P["filed"] = [(d, a) in has or (d, b) in has for d, a, b in zip(P["date"], P["team_a"], P["team_b"])]
    for k, x in pre.items():
        t = te.assign(**{f"{s}_avail_delta_pre": x.reindex(pd.MultiIndex.from_frame(te[["gid", f"team_{s}"]])).to_numpy()
                         for s in "ab"})
        if k == "without":
            assert max(np.nanmax(np.abs(t[f"{s}_avail_delta_pre"] - te[f"{s}_avail_delta_pre"])) for s in "ab") < 1e-6
        P[f"d_{k}"] = t["a_avail_delta_pre"].to_numpy() - t["b_avail_delta_pre"].to_numpy()
        t = BT.pregame_view(t)
        for name, m in (("linear", lin), ("net", net)):
            mu, sg, p = m.predict(t)
            P[f"mu_{name}"], P[f"sg_{name}"], P[f"p_{name}:{k}"] = np.asarray(mu, float), np.asarray(sg, float), np.asarray(p, float)
        BT.blend(P, "net", "linear", bl["w_net"], "x")
        P[f"mu:{k}"], P[f"p_blend:{k}"] = P["mu_x"], norm.cdf(P["mu_x"] / (P["sg_x"] * bl.get("win_scale", 1.0)))
    P = P.merge(la[["gid", "season", "line_a"]].drop_duplicates(["season", "gid"]), on=["season", "gid"], how="left")
    out = ROOT / "research" / "results" / args.league
    out.mkdir(parents=True, exist_ok=True)
    P.to_parquet(out / "conference_reports.parquet", index=False)
    score(P)


def score(P):
    import numpy as np
    from hoop2vec.model import backtest as BT
    q = P[P["filed"]]
    y = q["margin"].to_numpy() > 0
    print(f"{len(P):,} games, {len(q):,} with a report")
    for m in ("blend", "linear", "net"):
        base = q[f"p_{m}:without"].to_numpy()
        print(f"  {m:7s} without   {BT.log_loss(y, base):.4f}")
        for k in ("fixed", "measured", "unlisted"):
            p = q[f"p_{m}:{k}"].to_numpy()
            d, lo, hi = BT.paired_ci(q["margin"], p, base)
            print(f"  {m:7s} {k:9s} {BT.log_loss(y, p):.4f}  {d:+.4f} [{lo:+.4f}, {hi:+.4f}]")
    for k in ("without", "fixed", "measured", "unlisted"):
        e = np.abs(q["margin"] - q[f"mu:{k}"])
        z = q[q["line_a"].notna()]
        print(f"  {k:9s} average miss {e.mean():.3f} points; from the closing line {np.abs(z['line_a'] - z[f'mu:{k}']).mean():.3f} "
              f"({len(z)} games)")


if __name__ == "__main__":
    main()
