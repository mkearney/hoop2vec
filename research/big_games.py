"""Do some players rise (or shrink) in big games, and would knowing it sharpen the game forecasts?

    python research/big_games.py players            # men's college: player-level tests
    python research/big_games.py teams              # men's college: team-level tests on backtest residuals
    python research/big_games.py additive           # men's college: season-ahead features vs backtest residuals
    python research/big_games.py nba                # NBA: player-level, clutch, and team-level tests

Findings are written up in research/big_games.md. The men's tests read the committed history/ bundle plus
data/mens/processed/games.parquet (any normal run builds it, e.g. `python -m hoop2vec offline`). The team-level and
additive tests also need season-ahead predictions: `python research/experiment.py baseline` writes them to
research/results/mens/baseline.parquet. The NBA tests need the ESPN play-by-play ingest for 2008-2026 and the
per-player clutch tables that research/big_games_ingest.py keeps on the same pass.

The theory, as tested here. A player's performance in a game is their usual level, plus what every player gets in
that kind of game (a situation main effect), plus a player-specific bump. "Some players try harder in big games"
means the player-specific bump has real variance (beyond sampling noise) and persists: a player who rises in one
season's big games rises in the next season's. If it persists it can be estimated and priced. If it's only there as
a population effect, it's either a constant the model can learn or a trait (class, role, minutes) it can use.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "research" / "results" / "big_games"
RNG = np.random.default_rng(20261205)
SEASONS = list(range(2008, 2027))
MIN_GAME = 5.0          # player-games with fewer minutes are dropped (per-game plus/minus is wild in 1-4 minutes)
MIN_SEASON = 200.0      # player-seasons with fewer minutes are left out of the heterogeneity tests
CLIP = 50.0             # per-game plus/minus is clipped to +-50 (points per 100 possessions)


# ------------------------------------------------------------------------------------------------ helpers
def miles(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = p2 - p1, np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 3958.8 * 2 * np.arcsin(np.sqrt(a))


def demean(df: pd.DataFrame, cols: list[str], g: np.ndarray, w: np.ndarray) -> np.ndarray:
    """Weighted within-group demeaning (the fixed-effects transform) of ``cols``; ``g`` = integer group codes."""
    X = df[cols].to_numpy(float)
    W = np.bincount(g, weights=w)
    out = np.empty_like(X)
    for j in range(X.shape[1]):
        m = np.bincount(g, weights=w * X[:, j]) / np.maximum(W, 1e-12)
        out[:, j] = X[:, j] - m[g]
    return out


def fe_wls(df: pd.DataFrame, y: str, xs: list[str], group: str, weight: str, cluster: str):
    """Weighted least squares with fixed effects for ``group`` and standard errors clustered on ``cluster``.
    Returns (coef table, residuals including the fixed effect removed, i.e. y - group mean - Xb)."""
    g = pd.factorize(df[group])[0]
    w = df[weight].to_numpy(float)
    Z = demean(df, [y] + xs, g, w)
    yt, Xt = Z[:, 0], Z[:, 1:]
    XtW = Xt.T * w
    A = XtW @ Xt
    b = np.linalg.solve(A, XtW @ yt)
    u = yt - Xt @ b
    c = pd.factorize(df[cluster])[0]
    S = np.zeros((c.max() + 1, len(xs)))
    np.add.at(S, c, (Xt * (w * u)[:, None]))
    Ai = np.linalg.inv(A)
    V = Ai @ (S.T @ S) @ Ai
    se = np.sqrt(np.diag(V))
    tab = pd.DataFrame({"coef": b, "se": se, "lo": b - 1.96 * se, "hi": b + 1.96 * se}, index=xs)
    return tab, u


def group_delta(e, w, g, sit, comp, n_groups):
    """Per group: weighted mean of e over ``sit`` rows minus weighted mean over ``comp`` rows."""
    ws = np.bincount(g[sit], weights=w[sit], minlength=n_groups)
    wc = np.bincount(g[comp], weights=w[comp], minlength=n_groups)
    ms = np.bincount(g[sit], weights=(w * e)[sit], minlength=n_groups) / np.maximum(ws, 1e-12)
    mc = np.bincount(g[comp], weights=(w * e)[comp], minlength=n_groups) / np.maximum(wc, 1e-12)
    return ms - mc, ws, wc


def heterogeneity(df: pd.DataFrame, sit: np.ndarray, comp: np.ndarray, e: np.ndarray, unit: str = "ps",
                  n_split: int = 20, min_sit: float = 20.0, min_comp: float = 60.0) -> tuple[dict, pd.DataFrame]:
    """How much do players really differ in how they play in a situation, beyond sampling noise?

    Each unit (a player-season) gets a delta: its weighted mean residual in situation games minus its mean in
    comparison games. Split-half test: split a unit's situation games into two halves at random, and its comparison
    games too, and compute a delta from each half. Noise in the two halves is independent, so the covariance of the
    two deltas across units estimates the variance of true deltas within a season (tau squared), with no model of
    the noise needed. Averaged over ``n_split`` random splits. Then the cross-season test (persistence): does a
    player's full-season delta correlate with the same player's delta the next season?"""
    use = sit | comp
    d0 = df.loc[use, [unit, "pid", "season"]].copy()
    g, keys = pd.factorize(d0[unit])
    w = df.loc[use, "min"].to_numpy(float)
    ee = e[use]
    s = sit[use]
    c = comp[use]
    n = len(keys)
    d, ws, wc = group_delta(ee, w, g, s, c, n)
    ok = (ws >= min_sit) & (wc >= min_comp)
    n_s = np.bincount(g, weights=s.astype(float), minlength=n)
    ok2 = ok & (n_s >= 2)
    prods = np.zeros(n)
    cnt = np.zeros(n)
    for _ in range(n_split):
        r = RNG.random(len(g))
        # alternate halves within (unit, situation/comparison) after a random shuffle, so halves are balanced
        o = np.lexsort((r, s, g))
        key = g[o] * 2 + s[o]
        first = np.r_[True, key[1:] != key[:-1]]
        idx = np.arange(len(g))
        start = np.maximum.accumulate(np.where(first, idx, 0))
        half = np.zeros(len(g), int)
        half[o] = (idx - start) % 2
        d1, a1, b1 = group_delta(ee, w, g, s & (half == 0), c & (half == 0), n)
        d2, a2, b2 = group_delta(ee, w, g, s & (half == 1), c & (half == 1), n)
        m = ok2 & (a1 > 0) & (a2 > 0) & (b1 > 0) & (b2 > 0)
        prods[m] += (d1[m] - d1[m].mean()) * (d2[m] - d2[m].mean())
        cnt[m] += 1
    m = cnt > 0
    per = prods[m] / cnt[m]
    tau2 = float(per.mean())
    se = float(per.std() / np.sqrt(m.sum()))
    sd_obs = float(np.std(d[ok]))
    out = pd.DataFrame({unit: keys, "d": d, "w_sit": ws, "w_comp": wc})[ok]
    info = d0.drop_duplicates(unit).set_index(unit)
    out = out.join(info, on=unit)

    def root(v):
        return float(np.sign(v) * abs(v) ** 0.5)
    res = {"units": int(ok.sum()), "split_units": int(m.sum()), "sd_obs": sd_obs, "tau": root(tau2),
           "tau_lo": root(tau2 - 1.96 * se), "tau_hi": root(tau2 + 1.96 * se)}
    res.update(persistence(out))
    return res, out


def persistence(d: pd.DataFrame, n_boot: int = 300) -> dict:
    """Correlation of a player's delta in one season with the same player's delta in their next season with
    data (players with two or more seasons). Bootstrap over players for the interval."""
    if "season" not in d or d["pid"].isna().all():
        return {}
    x = d.sort_values(["pid", "season"])
    nxt = x.groupby("pid")[["d", "season"]].shift(-1)
    pr = pd.DataFrame({"pid": x["pid"], "a": x["d"], "b": nxt["d"]}).dropna()
    if len(pr) < 30:
        return {"pairs": int(len(pr))}
    r = float(np.corrcoef(pr["a"], pr["b"])[0, 1])
    cov = float(np.cov(pr["a"], pr["b"])[0, 1])
    pids = pr["pid"].unique()
    by = {p: i for i, p in enumerate(pids)}
    gi = pr["pid"].map(by).to_numpy()
    a, b = pr["a"].to_numpy(), pr["b"].to_numpy()
    rs = []
    for _ in range(n_boot):
        pick = RNG.integers(0, len(pids), len(pids))
        cnt = np.bincount(pick, minlength=len(pids))
        wt = cnt[gi].astype(float)
        if wt.sum() < 10:
            continue
        ma, mb = np.average(a, weights=wt), np.average(b, weights=wt)
        sa = np.sqrt(np.average((a - ma) ** 2, weights=wt))
        sb = np.sqrt(np.average((b - mb) ** 2, weights=wt))
        rs.append(np.average((a - ma) * (b - mb), weights=wt) / (sa * sb))
    lo, hi = np.percentile(rs, [2.5, 97.5])
    return {"pairs": int(len(pr)), "players": int(len(pids)), "r_next": r, "r_lo": float(lo), "r_hi": float(hi),
            "cov_next": cov, "sd_persistent": float(np.sign(cov) * abs(cov) ** 0.5)}


# ------------------------------------------------------------------------------------------------ men's data
def mens_team_games() -> pd.DataFrame:
    """One row per team per D-I game, 2008-2026, with every situation flag."""
    os.environ.setdefault("HOOP2VEC_LEAGUE", "mens")
    from hoop2vec import history
    from hoop2vec.config import ARTIFACTS, PROC
    g = pd.read_parquet(PROC / "games.parquet")
    g = g[g["season"].isin(SEASONS) & g["played"] & (g["type"] != "nond1")].copy()
    eg = pd.concat([pd.read_parquet(history.path("espn_games", s)) for s in SEASONS if history.has("espn_games", s)])
    eg = eg[["event_id", "home_id", "away_id", "home_rank", "away_rank"]].astype({"event_id": str}).drop_duplicates("event_id")
    g = g.merge(eg, on="event_id", how="left")
    a_home = g["a_id"].astype(str) == g["home_id"].astype(str)
    g["rank_a"] = np.where(a_home, g["home_rank"], g["away_rank"])
    g["rank_b"] = np.where(a_home, g["away_rank"], g["home_rank"])
    g.loc[g["home_id"].isna(), ["rank_a", "rank_b"]] = np.nan
    conf = pd.read_parquet(history.path("conf"))
    conf["net"] = conf["t_adjoe"] - conf["t_adjde"]
    conf["net"] -= conf.groupby("season")["net"].transform("mean")
    net = dict(zip(zip(conf["season"], conf["team"]), conf["net"]))
    cname = dict(zip(zip(conf["season"], conf["team"]), conf["conf"]))
    rows = []
    for me, op, sgn in (("a", "b", 1), ("b", "a", -1)):
        p = g["torvik_p_a"] if me == "a" else 1 - g["torvik_p_a"]
        rows.append(pd.DataFrame({
            "season": g["season"].to_numpy(), "gid": g["gid"].to_numpy(), "date": g["date"].to_numpy(),
            "type": g["type"].to_numpy(), "team": g[f"team_{me}"].to_numpy(), "opp": g[f"team_{op}"].to_numpy(),
            "loc": (sgn * g["loc"]).to_numpy(), "margin": (g[f"pts_{me}"] - g[f"pts_{op}"]).to_numpy(),
            "p_torvik": p.to_numpy(), "opp_rank": g[f"rank_{op}"].to_numpy(), "is_ncaa": g["is_ncaa"].to_numpy(),
            "ncaa_round": g["ncaa_round"].to_numpy(), "seed": g[f"seed_{me}"].to_numpy(),
            "opp_seed": g[f"seed_{op}"].to_numpy(), "notes": g["notes"].to_numpy()}))
    t = pd.concat(rows, ignore_index=True)
    t["won"] = t["margin"] > 0
    t["opp_net"] = [net.get(k, np.nan) for k in zip(t["season"], t["opp"])]
    t["own_net"] = [net.get(k, np.nan) for k in zip(t["season"], t["team"])]
    t["opp_net"] = t["opp_net"].fillna(t.groupby("season")["opp_net"].transform("min"))
    t["conf_name"] = [cname.get(k) for k in zip(t["season"], t["team"])]
    t = t.sort_values(["season", "team", "date"]).reset_index(drop=True)
    start = pd.to_datetime((t["season"] - 1).astype(str) + "-11-01")
    t["month"] = (pd.to_datetime(t["date"]) - start).dt.days / 30.0
    # situations
    t["conf"] = t["type"].eq("conf")
    t["conftourney"] = t["type"].eq("conftourney")
    t["ncaa"] = t["is_ncaa"].astype(bool)
    t["post_other"] = t["type"].eq("post") & ~t["ncaa"]
    t["postseason"] = t["conftourney"] | t["ncaa"] | t["post_other"]
    t["regular"] = t["type"].isin(["conf", "nonconf"])
    # the last 10 regular-season games: the time-matched comparison for postseason games
    rk = t[t["regular"]].groupby(["season", "team"]).cumcount(ascending=False)
    t["late_reg"] = False
    t.loc[rk.index[rk < 10], "late_reg"] = True
    # rematches within a season, and revenge (lost the most recent earlier meeting)
    t = t.sort_values(["season", "team", "opp", "date"])
    t["meeting"] = t.groupby(["season", "team", "opp"]).cumcount()
    t["rematch"] = t["meeting"] > 0
    prev_won = t.groupby(["season", "team", "opp"])["won"].shift(1)
    t["revenge"] = t["rematch"] & prev_won.eq(False)
    t["prev_margin"] = t.groupby(["season", "team", "opp"])["margin"].shift(1)
    # rivalry: a non-conference pair that met in 10+ of the 19 seasons, or conference opponents within 60 miles
    pair = np.where(t["team"] < t["opp"], t["team"] + "|" + t["opp"], t["opp"] + "|" + t["team"])
    t["pair"] = pair
    nc = t[t["type"].eq("nonconf")].groupby("pair")["season"].nunique()
    riv_nc = set(nc[nc >= 10].index)
    meta = pd.read_csv(ARTIFACTS / "team_meta.csv")
    ll = dict(zip(meta["team"], zip(meta["lat"], meta["lon"])))
    la = np.array([ll.get(x, (np.nan, np.nan)) for x in t["team"]])
    lb = np.array([ll.get(x, (np.nan, np.nan)) for x in t["opp"]])
    t["pair_miles"] = miles(la[:, 0], la[:, 1], lb[:, 0], lb[:, 1])
    same_conf = t["conf_name"].notna() & (t["conf_name"] == [cname.get(k) for k in zip(t["season"], t["opp"])])
    t["rivalry_nc"] = t["pair"].isin(riv_nc) & t["type"].eq("nonconf")
    t["rivalry_conf"] = t["conf"] & same_conf & (t["pair_miles"] <= 60)
    t["rivalry"] = t["rivalry_nc"] | t["rivalry_conf"]
    t["ranked_opp"] = t["opp_rank"].notna()
    t["close_known"] = t["p_torvik"].notna()
    t["close"] = t["close_known"] & ((t["p_torvik"] - 0.5).abs() <= 0.10)
    t["lopsided"] = t["close_known"] & ((t["p_torvik"] - 0.5).abs() > 0.10) & ((t["p_torvik"] - 0.5).abs() <= 0.30)
    t["home"] = t["loc"] > 0
    t["away"] = t["loc"] < 0
    return t.sort_values(["season", "team", "date"]).reset_index(drop=True)


def mens_player_games(t: pd.DataFrame) -> pd.DataFrame:
    from hoop2vec import history
    pg = pd.concat([history.load_pg(s) for s in SEASONS], ignore_index=True)
    pg = pg[(pg["min"] >= MIN_GAME) & pg["pid"].notna()]
    pg = pg.rename(columns={"muid": "gid"})
    x = pg.merge(t, on=["season", "gid", "team"], how="inner")
    x["y"] = x["bpm"].clip(-CLIP, CLIP)
    x["ps"] = x["season"].astype(str) + "_" + x["pid"].astype(int).astype(str)
    x["ts"] = x["season"].astype(str) + "_" + x["team"]
    tot = x.groupby("ps")["min"].transform("sum")
    x["ps_min"] = tot
    # role on the team this season: rank by total minutes (1 = most)
    pm = x.groupby(["ts", "pid"])["min"].sum().rename("pmin").reset_index()
    pm["role"] = pm.groupby("ts")["pmin"].rank(ascending=False, method="first")
    x = x.merge(pm[["ts", "pid", "role"]], on=["ts", "pid"], how="left")
    x["cls"] = x["cls"].astype(str)
    return x


MAIN = ["home", "away", "opp_net", "month", "month2", "conf", "conftourney", "ncaa", "post_other", "rivalry_nc",
        "rivalry_conf", "rematch", "revenge", "ranked_opp", "close", "close_known"]


def players(save=True):
    t = mens_team_games()
    x = mens_player_games(t)
    x["month2"] = x["month"] ** 2
    for c in MAIN:
        x[c] = x[c].astype(float)
    print(f"player-games: {len(x):,}  player-seasons: {x['ps'].nunique():,}  players: {x['pid'].nunique():,}")
    print("team-games by situation:", {c: int(t[c].sum()) for c in
          ["conf", "conftourney", "ncaa", "post_other", "rivalry_nc", "rivalry_conf", "rematch", "revenge",
           "ranked_opp", "close"]})
    res = {}
    # 1. situation main effects within player-season (points per 100 possessions, minute-weighted)
    tab, e = fe_wls(x, "y", MAIN, "ps", "min", "ts")
    print("\nmain effects (player-season fixed effects, SE clustered by team-season):")
    print(tab.round(3).to_string())
    res["main"] = tab.round(4).to_dict(orient="index")
    # offense and defense split for the postseason flags
    for side in ("obpm", "dbpm"):
        x["y_" + side] = x[side].clip(-CLIP, CLIP)
        tb, _ = fe_wls(x, "y_" + side, MAIN, "ps", "min", "ts")
        res["main_" + side] = tb.round(4).to_dict(orient="index")
        print(side, tb.loc[["conftourney", "ncaa", "post_other", "rivalry_nc", "rivalry_conf", "revenge"], "coef"].round(2).to_dict())

    # 2. heterogeneity and persistence of player-specific deltas
    big = x["ps_min"] >= MIN_SEASON
    tests = {
        "postseason vs last 10 regular": (x["postseason"], x["late_reg"] & ~x["postseason"].astype(bool)),
        "NCAA vs last 10 regular": (x["ncaa"].astype(bool), x["late_reg"]),
        "conf tourney vs last 10 regular": (x["conftourney"].astype(bool), x["late_reg"]),
        "conference vs non-conference": (x["conf"].astype(bool), x["type"].eq("nonconf")),
        "rivalry vs same-type games": (x["rivalry_nc"].astype(bool) | x["rivalry_conf"].astype(bool),
                                       (x["type"].isin(["conf", "nonconf"])) & ~(x["rivalry_nc"].astype(bool) | x["rivalry_conf"].astype(bool))),
        "rematch vs first conf meeting": (x["rematch"].astype(bool) & x["conf"].astype(bool),
                                          ~x["rematch"].astype(bool) & x["conf"].astype(bool)),
        "revenge vs rematch after a win": (x["revenge"].astype(bool), x["rematch"].astype(bool) & ~x["revenge"].astype(bool)),
        "ranked opponent vs unranked": (x["ranked_opp"].astype(bool), ~x["ranked_opp"].astype(bool) & x["regular"]),
        "expected close vs 60-80 percent favorites": (x["close"].astype(bool), x["lopsided"]),
    }
    res["het"] = {}
    print(f"\nplayer-specific deltas (player-seasons with {MIN_SEASON:.0f}+ minutes; tau = SD of true deltas beyond noise)")
    for name, (s, c) in tests.items():
        s = (s & big).to_numpy()
        c = (c & big).to_numpy()
        small = name.startswith(("NCAA", "conf tourney", "postseason", "revenge"))
        r, d = heterogeneity(x, s, c, e, min_sit=20.0 if small else 40.0, min_comp=60.0)
        res["het"][name] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
        print(f"  {name:42s} n={r['units']:5d} sd={r['sd_obs']:.2f} within-season tau={r['tau']:+.2f} "
              f"[{r['tau_lo']:+.2f}, {r['tau_hi']:+.2f}] (n={r['split_units']})  next-season r={r.get('r_next', np.nan):+.3f} "
              f"[{r.get('r_lo', np.nan):+.3f}, {r.get('r_hi', np.nan):+.3f}] pairs={r.get('pairs', 0)}")
        if save:
            OUT.mkdir(parents=True, exist_ok=True)
            d.to_parquet(OUT / f"mens_delta_{name.split(' ')[0].lower()}.parquet", index=False)

    # 2b. within a season: does a player's conference-tournament delta predict the same player's NCAA delta?
    # Each is measured against a different half of the last 10 regular-season games, so they share no noise.
    lr = x["late_reg"] & ~x["postseason"].astype(bool) & big
    half = (x.groupby("ps").cumcount() % 2).to_numpy()
    g, keys = pd.factorize(x["ps"])
    ww = x["min"].to_numpy(float)
    da, wa, ca = group_delta(e, ww, g, (x["conftourney"].astype(bool) & big).to_numpy(), (lr & (half == 0)).to_numpy(), len(keys))
    db, wb, cb = group_delta(e, ww, g, (x["ncaa"].astype(bool) & big).to_numpy(), (lr & (half == 1)).to_numpy(), len(keys))
    m = (wa >= 20) & (wb >= 20) & (ca >= 30) & (cb >= 30)
    rr = float(np.corrcoef(da[m], db[m])[0, 1])
    bs = []
    idx = np.nonzero(m)[0]
    for _ in range(500):
        k = RNG.choice(idx, len(idx))
        bs.append(np.corrcoef(da[k], db[k])[0, 1])
    lo, hi = np.percentile(bs, [2.5, 97.5])
    print(f"\nconference tournament delta -> NCAA delta, same player-season: r={rr:+.3f} [{lo:+.3f}, {hi:+.3f}] n={m.sum()}")
    res["ct_to_ncaa"] = {"r": rr, "lo": float(lo), "hi": float(hi), "n": int(m.sum())}

    # 3. traits: who rises? class, role, height x postseason (and NCAA) within player-season
    x["fr"] = x["cls"].eq("Fr").astype(float)
    x["so"] = x["cls"].eq("So").astype(float)
    x["jr"] = x["cls"].eq("Jr").astype(float)
    x["star"] = (x["role"] <= 2).astype(float)
    x["starter"] = ((x["role"] > 2) & (x["role"] <= 5)).astype(float)
    x["tall"] = (x["inches"] - 78) / 3
    inter = []
    for sname in ("postseason", "ncaa"):
        for tr in ("fr", "so", "jr", "star", "starter", "tall"):
            col = f"{sname}_x_{tr}"
            x[col] = x[sname].astype(float) * x[tr].fillna(0)
            inter.append(col)
    ctrl = []
    for tr in ("star", "starter"):  # do top players fare worse against good opponents in general?
        for v in ("opp_net", "ranked_opp"):
            x[f"{v}_x_{tr}"] = x[v] * x[tr]
            ctrl.append(f"{v}_x_{tr}")
    tab2, _ = fe_wls(x[x["inches"].notna()], "y", MAIN + ctrl + inter, "ps", "min", "ts")
    print(tab2.loc[ctrl].round(3).to_string())
    print("\nwho rises: postseason and NCAA interactions (base: senior bench player of average height)")
    print(tab2.loc[inter].round(3).to_string())
    res["traits"] = tab2.loc[inter].round(4).to_dict(orient="index")

    # 4. minutes: how much more do top players play in postseason games than in the last 10 regular-season games?
    mm = []
    for sname in ("ncaa", "conftourney", "post_other"):
        s = x[sname].astype(bool)
        c = x["late_reg"] & ~x["postseason"].astype(bool)
        a = x[s].groupby("role")["min"].mean()
        b = x[c & x["ts"].isin(set(x.loc[s, "ts"]))].groupby("role")["min"].mean()
        diff = (a - b).loc[1:10].round(2)
        mm.append(diff.rename(sname))
    mm = pd.concat(mm, axis=1)
    print("\nminutes per game vs the same teams' last 10 regular-season games, by team minutes rank (1 = most)")
    print(mm.to_string())
    res["minutes"] = mm.to_dict()
    if save:
        OUT.mkdir(parents=True, exist_ok=True)
        with open(OUT / "mens_players.json", "w") as f:
            json.dump(res, f, indent=1, default=float)
    return res


# ------------------------------------------------------------------------------------------------ team level
def load_preds(name: str = "baseline", league: str = "mens") -> pd.DataFrame:
    """Season-ahead predictions from research/experiment.py (team_a's view), joined to both sides' situation flags."""
    P = pd.read_parquet(ROOT / "research" / "results" / league / f"{name}.parquet")
    return P


def mens_games_view(P: pd.DataFrame, t: pd.DataFrame) -> pd.DataFrame:
    """Predictions with team_a / team_b flags from the team-game table."""
    os.environ.setdefault("HOOP2VEC_LEAGUE", "mens")
    from hoop2vec.config import PROC
    g = pd.read_parquet(PROC / "games.parquet")[["season", "gid", "team_a", "team_b", "loc", "type"]]
    P = P.merge(g, on=["season", "gid"], how="inner")
    flags = ["revenge", "rematch", "ranked_opp", "rivalry", "rivalry_nc", "rivalry_conf", "conftourney", "ncaa",
             "post_other", "postseason", "conf", "close", "seed", "opp_seed", "prev_margin", "meeting"]
    for side in ("a", "b"):
        f = t[["season", "gid", "team"] + flags].rename(columns={c: f"{side}_{c}" for c in flags})
        P = P.merge(f.rename(columns={"team": f"team_{side}"}), on=["season", "gid", f"team_{side}"], how="left")
    P["res"] = P["margin"] - P["mu_blend"]
    return P


def ols_slope(y, x):
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    b = (x @ y) / (x @ x)
    u = y - b * x
    se = np.sqrt((u @ u) / (len(y) - 1) / (x @ x))
    return b, se


def side_mean(r: np.ndarray) -> tuple[float, float, int]:
    return float(np.mean(r)), float(np.std(r) / np.sqrt(len(r))), int(len(r))


def teams(save=True):
    from scipy.stats import norm
    t = mens_team_games()
    P = mens_games_view(load_preds(), t)
    P = P[P["season"] >= 2012]
    out = {"games": int(len(P))}
    print(f"season-ahead predictions: {len(P):,} games, {P['season'].min()}-{P['season'].max()}")
    # 1. are forecasts too timid or too bold in a situation? margin = b * predicted margin (b = 1 is right)
    sit = {"all": np.ones(len(P), bool), "non-conference": P["type"].eq("nonconf"), "conference": P["type"].eq("conf"),
           "conf tourney": P["type"].eq("conftourney"), "NCAA": P["a_ncaa"].fillna(False).astype(bool),
           "other postseason (NIT etc.)": P["a_post_other"].fillna(False).astype(bool),
           "rivalry": P["a_rivalry"].fillna(False).astype(bool), "rematch": P["a_rematch"].fillna(False).astype(bool),
           "expected close (forecast within 3)": P["mu_blend"].abs() <= 3}
    print("\nslope of actual margin on predicted margin, residual SD, and log loss by situation")
    out["slope"] = {}
    for k, m in sit.items():
        m = np.asarray(m, bool)
        d = P[m]
        b, se = ols_slope(d["margin"], d["mu_blend"])
        ll = float(-np.mean(np.where(d["margin"] > 0, np.log(d["p_blend"]), np.log(1 - d["p_blend"]))))
        out["slope"][k] = {"n": int(m.sum()), "slope": round(b, 4), "se": round(se, 4),
                           "res_sd": round(float(d["res"].std()), 3), "log_loss": round(ll, 4)}
        print(f"  {k:28s} n={m.sum():6d} slope={b:.3f} ({se:.3f}) res_sd={d['res'].std():5.2f} log_loss={ll:.4f}")

    # 2. one-sided situations: the flagged team's residual (actual minus predicted margin, points)
    print("\nresidual from the flagged team's side (points; + = beat the forecast)")
    out["side"] = {}

    def report(name, mask, sign):
        r = (P.loc[mask, "res"] * sign[mask]).to_numpy()
        m_, se_, n_ = side_mean(r)
        out["side"][name] = {"mean": round(m_, 3), "se": round(se_, 3), "n": n_}
        print(f"  {name:58s} {m_:+.2f} ({se_:.2f}) n={n_}")
    ar, br = P["a_revenge"].fillna(False).astype(bool), P["b_revenge"].fillna(False).astype(bool)
    report("revenge: team that lost the last meeting", ar ^ br, np.where(ar, 1.0, -1.0))
    for lo_, hi_ in ((0, 10), (10, 20), (20, 999)):
        pm = np.where(ar, -P["a_prev_margin"], -P["b_prev_margin"])
        m = (ar ^ br) & (pm > lo_) & (pm <= hi_)
        report(f"  revenge, lost the last meeting by {lo_ + 1}-{hi_ if hi_ < 999 else '+'}", m, np.where(ar, 1.0, -1.0))
    for ty in ("conf", "conftourney"):
        report(f"  revenge, {ty} games", (ar ^ br) & P["type"].eq(ty), np.where(ar, 1.0, -1.0))
    aR, bR = P["a_ranked_opp"].fillna(False).astype(bool), P["b_ranked_opp"].fillna(False).astype(bool)
    # a_ranked_opp means team_b is ranked
    one = aR ^ bR
    report("unranked team vs a ranked opponent", one, np.where(aR, 1.0, -1.0))
    fav = np.sign(P["mu_blend"])
    for k in ("rivalry", "conference", "conf tourney", "NCAA", "other postseason (NIT etc.)", "non-conference"):
        m = np.asarray(sit[k], bool)
        report(f"underdog, {k}", m & (fav != 0), -fav)
    home = P["loc"].astype(float)
    for k in ("rivalry", "conference", "non-conference", "conf tourney"):
        m = np.asarray(sit[k], bool) & (home != 0)
        report(f"home team, {k}", m, home)
    seeds = P["a_seed"].notna() & P["b_seed"].notna() & (P["a_seed"] != P["b_seed"])
    report("NCAA: better seed", seeds & P["a_ncaa"].fillna(False).astype(bool),
           np.where(P["a_seed"] < P["b_seed"], 1.0, -1.0))

    # 3. "March programs": does a program's NCAA residual repeat? (team-season mean, correlated with its mean over
    # the previous three seasons it made the field)
    long = pd.concat([pd.DataFrame({"season": P["season"], "team": P["team_a"], "res": P["res"], "ncaa": sit["NCAA"],
                                    "post": P["a_postseason"].fillna(False)}),
                      pd.DataFrame({"season": P["season"], "team": P["team_b"], "res": -P["res"], "ncaa": sit["NCAA"],
                                    "post": P["b_postseason"].fillna(False)})])
    out["programs"] = {}
    for k in ("ncaa", "post"):
        ts = long[long[k].astype(bool)].groupby(["team", "season"])["res"].agg(["mean", "size"]).reset_index()
        ts = ts.sort_values(["team", "season"])
        prev = ts.groupby("team")["mean"].transform(lambda s: s.shift(1).rolling(3, min_periods=1).mean())
        pr = ts.assign(prev=prev).dropna()
        r = float(np.corrcoef(pr["mean"], pr["prev"])[0, 1])
        bs = []
        for _ in range(1000):
            i = RNG.integers(0, len(pr), len(pr))
            bs.append(np.corrcoef(pr["mean"].to_numpy()[i], pr["prev"].to_numpy()[i])[0, 1])
        lo, hi = np.percentile(bs, [2.5, 97.5])
        out["programs"][k] = {"r": round(r, 4), "lo": round(float(lo), 4), "hi": round(float(hi), 4), "n": int(len(pr))}
        print(f"\nprogram {k} residual vs its previous 3 tournaments: r={r:+.3f} [{lo:+.3f}, {hi:+.3f}] n={len(pr)}")
    if save:
        OUT.mkdir(parents=True, exist_ok=True)
        with open(OUT / "mens_teams.json", "w") as f:
            json.dump(out, f, indent=1, default=float)
    return out


# ------------------------------------------------------------------------------------------------ additivity
def mens_features() -> pd.DataFrame:
    """Pre-game team player features (experience, star, height, bench, roster) from the model's own feature build,
    cached in research/results/big_games/."""
    f = OUT / "mens_feat.parquet"
    if f.exists():
        return pd.read_parquet(f)
    os.environ.setdefault("HOOP2VEC_LEAGUE", "mens")
    from hoop2vec import features as F
    from hoop2vec import players as PL
    from hoop2vec.config import PROC, current_season
    cur = current_season()
    seasons = list(range(2008, cur))
    games = pd.read_parquet(PROC / "games.parquet")
    games = games[games["season"] < cur]
    pg = PL.load_player_games(seasons, refresh_current=False)
    ps = PL.load_player_seasons(seasons, refresh_current=False)
    conf = F.conferences(seasons)
    feat = F.build(games, pg[pg["season"] < cur], ps[ps["season"] < cur], conf,
                   prior_games=getattr(F, "PRIOR_GAMES", 5.0))[0]
    cols = ["season", "gid", "poss_exp"] + [f"{s}_{c}" for s in ("a", "b") for c in
                                           ("experience", "star", "height", "bench", "roster", "continuity")]
    cols = [c for c in cols if c in feat]
    out = feat[cols].copy()
    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(f, index=False)
    return out


def player_delta_feature(t: pd.DataFrame) -> pd.DataFrame:
    """Season-ahead team feature from players' past postseason deltas: for season s, each player's prior-season
    deltas (research/results/big_games/mens_delta_postseason.parquet, from ``players``) are averaged, weighted by
    postseason minutes, and shrunk by a slope fit on earlier seasons only. The team value is the sum over its
    players of shrunk delta x minute share (shares add to 5) in the last 10 regular-season games, so it's on the
    same per-100-possession scale as the roster rating. Returns (season, team, f_raw, f_shrunk)."""
    from hoop2vec import history
    d = pd.read_parquet(OUT / "mens_delta_postseason.parquet")
    d = d.sort_values(["pid", "season"])
    d["wd"] = d["d"] * d["w_sit"]
    cum_w = d.groupby("pid")["w_sit"].cumsum() - d["w_sit"]
    cum_wd = d.groupby("pid")["wd"].cumsum() - d["wd"]
    d["prior"] = np.where(cum_w > 0, cum_wd / cum_w.replace(0, np.nan), np.nan)
    # shrink slope for season s from seasons < s: regress this season's delta on the prior mean
    slope = {}
    for s_ in SEASONS:
        m = (d["season"] < s_) & d["prior"].notna()
        slope[s_] = float(np.polyfit(d.loc[m, "prior"], d.loc[m, "d"], 1)[0]) if m.sum() > 300 else 0.0
    prior = d[["pid", "season", "prior"]].copy()
    # every player-season that might appear (not only those with a postseason delta this season)
    pg = pd.concat([history.load_pg(s_) for s_ in SEASONS], ignore_index=True)
    pg = pg[pg["min"] > 0].rename(columns={"muid": "gid"})
    late = t.loc[t["late_reg"], ["season", "gid", "team"]]
    pl = pg.merge(late, on=["season", "gid", "team"])
    sh = pl.groupby(["season", "team", "pid"])["min"].sum().reset_index()
    sh["share"] = 5 * sh["min"] / sh.groupby(["season", "team"])["min"].transform("sum")
    # a player's prior is the one computed at their latest season < s with a delta, carried forward
    allp = d.groupby("pid").apply(lambda z: z[["season", "d", "w_sit"]].to_numpy(), include_groups=False).to_dict()
    vals = []
    for se, pid in zip(sh["season"], sh["pid"]):
        z = allp.get(pid)
        if z is None:
            vals.append(np.nan)
            continue
        m = z[:, 0] < se
        vals.append(float(np.average(z[m, 1], weights=z[m, 2])) if m.any() and z[m, 2].sum() > 0 else np.nan)
    sh["prior"] = vals
    sh["shrunk"] = sh["prior"] * sh["season"].map(slope)
    sh["f_raw"] = sh["share"] * sh["prior"].fillna(0)
    sh["f_shrunk"] = sh["share"] * sh["shrunk"].fillna(0)
    out = sh.groupby(["season", "team"])[["f_raw", "f_shrunk"]].sum().reset_index()
    print("season-ahead shrink slope on a player's past postseason delta:",
          {k: round(v, 3) for k, v in slope.items() if k >= 2012})
    return out, prior


def season_ahead(P: pd.DataFrame, f: np.ndarray, first: int = 2014) -> tuple[np.ndarray, dict]:
    """Fit residual = beta * f on earlier seasons (games with f != 0), apply to each season; returns new mu and the
    all-season fit."""
    mu = P["mu_blend"].to_numpy(float).copy()
    res = P["res"].to_numpy(float)
    se = P["season"].to_numpy()
    on = f != 0
    for s_ in sorted(set(se)):
        if s_ < first:
            continue
        m = (se < s_) & on & np.isfinite(f)
        if m.sum() < 50:
            continue
        b = (f[m] @ res[m]) / (f[m] @ f[m])
        k = (se == s_) & on & np.isfinite(f)
        mu[k] += b * f[k]
    m = on & np.isfinite(f)
    b, sb = ols_slope(res[m], f[m])
    return mu, {"beta": round(float(b), 4), "se": round(float(sb), 4), "n": int(m.sum())}


def additive(save=True):
    from scipy.stats import norm
    from hoop2vec.model import backtest as BT
    t = mens_team_games()
    P = mens_games_view(load_preds(), t)
    feat = mens_features()
    P = P.merge(feat, on=["season", "gid"], how="left")
    pdf, _ = player_delta_feature(t)
    for side in ("a", "b"):
        P = P.merge(pdf.rename(columns={"team": f"team_{side}", "f_raw": f"{side}_fraw", "f_shrunk": f"{side}_fshr"}),
                    on=["season", f"team_{side}"], how="left")
    P = P[P["season"] >= 2012].reset_index(drop=True)
    poss = (P["poss_exp"].fillna(68.0).to_numpy(float) if "poss_exp" in P else np.full(len(P), 68.0)) / 100
    post = P["a_postseason"].fillna(False).astype(bool).to_numpy()
    ncaa = P["a_ncaa"].fillna(False).astype(bool).to_numpy()
    nit = P["a_post_other"].fillna(False).astype(bool).to_numpy()
    riv = P["a_rivalry"].fillna(False).astype(bool).to_numpy()
    ar, br = P["a_revenge"].fillna(False).astype(bool), P["b_revenge"].fillna(False).astype(bool)
    aR, bR = P["a_ranked_opp"].fillna(False).astype(bool), P["b_ranked_opp"].fillna(False).astype(bool)

    def diff(c):
        return (P[f"a_{c}"] - P[f"b_{c}"]).fillna(0).to_numpy(float)
    # program NCAA history: mean residual in the previous three tournaments the team played in
    long = pd.concat([pd.DataFrame({"season": P["season"], "team": P["team_a"], "res": P["res"]})[ncaa],
                      pd.DataFrame({"season": P["season"], "team": P["team_b"], "res": -P["res"]})[ncaa]])
    ts = long.groupby(["team", "season"])["res"].mean().reset_index().sort_values(["team", "season"])
    ts["hist"] = ts.groupby("team")["res"].transform(lambda s: s.shift(1).rolling(3, min_periods=1).mean())
    hist = dict(zip(zip(ts["team"], ts["season"]), ts["hist"]))
    ha = np.array([hist.get(k, np.nan) for k in zip(P["team_a"], P["season"])], float)
    hb = np.array([hist.get(k, np.nan) for k in zip(P["team_b"], P["season"])], float)
    mu = P["mu_blend"].to_numpy(float)
    # played the day before (fatigue), from the team-game dates
    tt = t.sort_values(["season", "team", "date"])
    rest = tt.groupby(["season", "team"])["date"].diff().dt.days
    b2b = dict(zip(zip(tt["season"], tt["gid"], tt["team"]), rest.le(1)))
    a_b2b = np.array([b2b.get(k, False) for k in zip(P["season"], P["gid"], P["team_a"])], float)
    b_b2b = np.array([b2b.get(k, False) for k in zip(P["season"], P["gid"], P["team_b"])], float)
    cands = {
        "played the day before (fatigue), all games": a_b2b - b_b2b,
        "played the day before, conference tournaments": (a_b2b - b_b2b) * P["type"].eq("conftourney").to_numpy(),
        "players' past postseason deltas (shrunk) x postseason": diff("fshr") * poss * post,
        "players' past postseason deltas (raw) x postseason": diff("fraw") * poss * post,
        "experience x postseason": diff("experience") * post,
        "experience x NCAA": diff("experience") * ncaa,
        "star value x postseason": diff("star") * poss * post,
        "height x postseason": diff("height") * post,
        "bench share x postseason": diff("bench") * post,
        "revenge (lost the last meeting)": (ar.astype(float) - br.astype(float)).to_numpy(),
        "ranked opponent (unranked side)": (aR.astype(float) - bR.astype(float)).to_numpy(),
        "program's past NCAA residuals x NCAA": np.nan_to_num(ha - hb) * ncaa,
        "home edge in conference games": P["loc"].astype(float).to_numpy() * P["type"].eq("conf").to_numpy(),
        "home edge in non-conference games": P["loc"].astype(float).to_numpy() * P["type"].eq("nonconf").to_numpy(),
        "favorite's edge in conference tournaments": mu * P["type"].eq("conftourney").to_numpy(),
        "favorite's edge in rivalry games": mu * riv,
        "favorite's edge in NCAA games": mu * ncaa,
        "favorite's edge in NIT and other postseason": mu * nit,
    }
    y = P["margin"].to_numpy(float)
    sg = P["sg_blend"].to_numpy(float)
    p0 = P["p_blend"].to_numpy(float)
    se = P["season"].to_numpy()
    test = se >= 2014
    out = {}
    print(f"\nseason-ahead test of each feature on the blend's residuals ({test.sum():,} games, 2014-{se.max()})")
    print(f"{'feature':58s} {'beta':>7s} {'se':>6s} {'games':>6s}   log loss change on those games [95% CI] | all games")
    for k, f in cands.items():
        mu1, fit = season_ahead(P, np.asarray(f, float))
        p1 = norm.cdf(mu1 / sg)
        on = test & (np.asarray(f) != 0)
        d, lo, hi = BT.paired_ci(y[on], p1[on], p0[on])
        dall = BT.log_loss(y[test] > 0, p1[test]) - BT.log_loss(y[test] > 0, p0[test])
        out[k] = {**fit, "games": int(on.sum()), "ll_change": round(d, 5), "lo": round(lo, 5), "hi": round(hi, 5),
                  "ll_change_all": round(dall, 6)}
        print(f"{k:58s} {fit['beta']:+7.3f} {fit['se']:6.3f} {on.sum():6d}   {d:+.5f} [{lo:+.5f}, {hi:+.5f}] | {dall:+.6f}")
    if save:
        with open(OUT / "mens_additive.json", "w") as fh:
            json.dump(out, fh, indent=1, default=float)
    return out


# ------------------------------------------------------------------------------------------------ NBA
# ESPN team id -> division, unchanged since the 2004-05 realignment (ids follow franchises through renames)
NBA_DIV = {"2": "ATL", "17": "ATL", "18": "ATL", "20": "ATL", "28": "ATL",        # Atlantic
           "4": "CEN", "5": "CEN", "8": "CEN", "11": "CEN", "15": "CEN",         # Central
           "1": "SE", "14": "SE", "19": "SE", "27": "SE", "30": "SE",           # Southeast
           "7": "NW", "16": "NW", "22": "NW", "25": "NW", "26": "NW",           # Northwest
           "9": "PAC", "12": "PAC", "13": "PAC", "21": "PAC", "23": "PAC",      # Pacific
           "3": "SW", "6": "SW", "10": "SW", "24": "SW", "29": "SW"}            # Southwest
NBA_SEASONS = list(range(2008, 2027))


def nba_team_games() -> pd.DataFrame:
    """One row per team per NBA game (regular season, play-in, playoffs) with situation flags."""
    from hoop2vec.config import PROC
    g = pd.read_parquet(PROC / "games.parquet")
    g = g[g["season"].isin(NBA_SEASONS) & g["played"] & (g["type"] != "nond1")].copy()
    rows = []
    for me, op, sgn in (("a", "b", 1), ("b", "a", -1)):
        rows.append(pd.DataFrame({
            "season": g["season"].to_numpy(), "gid": g["gid"].to_numpy(), "date": g["date"].to_numpy(),
            "type": g["type"].to_numpy(), "team": g[f"team_{me}"].to_numpy(), "opp": g[f"team_{op}"].to_numpy(),
            "tid": g[f"{me}_id"].astype(str).to_numpy(), "oid": g[f"{op}_id"].astype(str).to_numpy(),
            "loc": (sgn * g["loc"]).to_numpy(), "margin": (g[f"pts_{me}"] - g[f"pts_{op}"]).to_numpy(),
            "round": g["ncaa_round"].to_numpy(), "series": g.get("series", pd.Series(index=g.index)).to_numpy()}))
    t = pd.concat(rows, ignore_index=True)
    t["won"] = t["margin"] > 0
    t["playoffs"] = t["type"].eq("post")
    t["playin"] = t["type"].eq("conftourney")
    t["regular"] = t["type"].isin(["conf", "nonconf"])
    t["division"] = t["regular"] & (t["tid"].map(NBA_DIV) == t["oid"].map(NBA_DIV))
    t["conf_nondiv"] = t["type"].eq("conf") & ~t["division"]
    t = t.sort_values(["season", "team", "date"]).reset_index(drop=True)
    rk = t[t["regular"]].groupby(["season", "team"]).cumcount(ascending=False)
    t["late_reg"] = False
    t.loc[rk.index[rk < 15], "late_reg"] = True
    start = pd.to_datetime((t["season"] - 1).astype(str) + "-10-15")
    t["month"] = (pd.to_datetime(t["date"]) - start).dt.days / 30.0
    t = t.sort_values(["season", "team", "opp", "date"])
    t["meeting"] = t.groupby(["season", "team", "opp", "playoffs"]).cumcount()
    prev_won = t.groupby(["season", "team", "opp"])["won"].shift(1)
    t["rematch"] = t["regular"] & (t["meeting"] > 0)
    t["revenge"] = t["rematch"] & prev_won.eq(False)
    # playoffs: series state before the game
    po = t["playoffs"]
    w = t["won"].astype(float).where(po)
    grp = [t["season"], t["team"], t["opp"]]
    t["wins_before"] = (w.groupby(grp).cumsum() - w).where(po, 0.0)
    t["losses_before"] = ((1 - w).groupby(grp).cumsum() - (1 - w)).where(po, 0.0)
    t["elimination"] = po & (t["losses_before"] == 3)          # this team is out with a loss
    t["closeout"] = po & (t["wins_before"] == 3)               # this team advances with a win
    t["after_loss"] = po & prev_won.eq(False) & (t["meeting"] > 0)   # lost the previous game of the series
    t["home"] = t["loc"] > 0
    t["away"] = t["loc"] < 0
    return t.sort_values(["season", "team", "date"]).reset_index(drop=True)


def nba_player_games(t: pd.DataFrame) -> pd.DataFrame:
    from hoop2vec.config import PROC
    pg = pd.concat([pd.read_parquet(PROC / f"pg_{s}.parquet") for s in NBA_SEASONS if (PROC / f"pg_{s}.parquet").exists()],
                   ignore_index=True)
    pg = pg[(pg["min"] >= MIN_GAME) & pg["pid"].notna()].rename(columns={"muid": "gid"})
    x = pg.merge(t, on=["season", "gid", "team"], how="inner")
    x["y"] = x["bpm"].clip(-CLIP, CLIP)
    x["ps"] = x["season"].astype(str) + "_" + x["pid"].astype(int).astype(str)
    x["ts"] = x["season"].astype(str) + "_" + x["team"]
    x["ps_min"] = x.groupby("ps")["min"].transform("sum")
    pm = x[x["regular"]].groupby(["ts", "pid"])["min"].sum().rename("pmin").reset_index()
    pm["role"] = pm.groupby("ts")["pmin"].rank(ascending=False, method="first")
    x = x.merge(pm[["ts", "pid", "role"]], on=["ts", "pid"], how="left")
    return x


NBA_MAIN = ["home", "away", "month", "month2", "division", "conf_nondiv", "playoffs", "rematch", "revenge",
            "elimination", "closeout", "after_loss"]


def nba_players(x: pd.DataFrame, res: dict):
    x["month2"] = x["month"] ** 2
    for c in NBA_MAIN:
        x[c] = x[c].astype(float)
    print(f"NBA player-games: {len(x):,}  player-seasons: {x['ps'].nunique():,}  players: {x['pid'].nunique():,}")
    tab, e = fe_wls(x, "y", NBA_MAIN, "ps", "min", "ts")
    print("\nmain effects (player-season fixed effects, SE clustered by team-season):")
    print(tab.round(3).to_string())
    res["main"] = tab.round(4).to_dict(orient="index")
    big = x["ps_min"] >= 500
    po = x["playoffs"].astype(bool)
    tests = {
        "playoffs vs last 15 regular": (po, x["late_reg"]),
        "elimination vs other playoff games": (x["elimination"].astype(bool), po & ~x["elimination"].astype(bool)),
        "division vs other-conference games": (x["division"].astype(bool), x["type"].eq("nonconf")),
        "revenge vs rematch after a win": (x["revenge"].astype(bool), x["rematch"].astype(bool) & ~x["revenge"].astype(bool)),
    }
    res["het"] = {}
    print("\nplayer-specific deltas (player-seasons with 500+ minutes)")
    for name, (s_, c_) in tests.items():
        r, d = heterogeneity(x, (s_ & big).to_numpy(), (c_ & big).to_numpy(), e, min_sit=60.0, min_comp=150.0)
        res["het"][name] = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()}
        print(f"  {name:40s} n={r['units']:5d} sd={r['sd_obs']:.2f} within-season tau={r['tau']:+.2f} "
              f"[{r['tau_lo']:+.2f}, {r['tau_hi']:+.2f}] (n={r['split_units']})  next-season r={r.get('r_next', np.nan):+.3f} "
              f"[{r.get('r_lo', np.nan):+.3f}, {r.get('r_hi', np.nan):+.3f}] pairs={r.get('pairs', 0)}")
        OUT.mkdir(parents=True, exist_ok=True)
        d.to_parquet(OUT / f"nba_delta_{name.split(' ')[0].lower()}.parquet", index=False)
    # who rises in the playoffs: role (top 2 / 3-5 / bench), age (career year), against last 15 regular-season games
    x["star"] = (x["role"] <= 2).astype(float)
    x["starter"] = ((x["role"] > 2) & (x["role"] <= 5)).astype(float)
    yrs = pd.to_numeric(x["cls"].astype(str).str.extract(r"(\d+)", expand=False), errors="coerce")
    x["career_yr"] = np.where(x["cls"].astype(str).eq("R"), 1.0, yrs)
    x["vet"] = (x["career_yr"] >= 8).astype(float)
    x["young"] = (x["career_yr"] <= 2).astype(float)
    inter = []
    for tr in ("star", "starter", "vet", "young"):
        x[f"playoffs_x_{tr}"] = x["playoffs"] * x[tr]
        inter.append(f"playoffs_x_{tr}")
    tab2, _ = fe_wls(x, "y", NBA_MAIN + inter, "ps", "min", "ts")
    print("\nwho rises in the playoffs (base: bench player in career years 3-7)")
    print(tab2.loc[inter].round(3).to_string())
    res["traits"] = tab2.loc[inter].round(4).to_dict(orient="index")
    a = x[po].groupby("role")["min"].mean()
    b = x[x["late_reg"] & x["ts"].isin(set(x.loc[po, "ts"]))].groupby("role")["min"].mean()
    mm = (a - b).loc[1:10].round(2)
    print("\nplayoff minutes per game vs the same teams' last 15 regular-season games, by role")
    print(mm.to_string())
    res["minutes"] = mm.to_dict()
    return e


def nba_clutch(res: dict):
    """Clutch time (last 5 minutes of the 4th quarter or overtime, score within 5): points per shot and free-throw
    percentage against the same player's own rates the rest of the time."""
    from hoop2vec.config import PROC
    c = pd.concat([pd.read_parquet(f) for f in sorted((PROC / "clutch").glob("*.parquet"))], ignore_index=True)
    c = c[c["season_type"].isin([2, 3, 5])]
    for k in ("pts", "fga", "fgm", "fta", "ftm", "tov", "3pa"):
        c[f"n_{k}"] = c[f"a_{k}"] - c[f"c_{k}"]
    c["c_tsa"] = c["c_fga"] + 0.44 * c["c_fta"]
    c["n_tsa"] = c["n_fga"] + 0.44 * c["n_fta"]
    gl = {}
    for pre, lab in (("c_", "clutch"), ("n_", "other")):
        gl[lab] = {"pts_per_tsa": float(c[pre + "pts"].sum() / c[pre + "tsa"].sum()),
                   "ft_pct": float(c[pre + "ftm"].sum() / c[pre + "fta"].sum()),
                   "fg_pct": float(c[pre + "fgm"].sum() / c[pre + "fga"].sum()),
                   "three_rate": float(c[pre + "3pa"].sum() / c[pre + "fga"].sum())}
    print("\nleague-wide, clutch vs the rest:", json.dumps(gl, indent=None))
    res["clutch_league"] = gl
    c["pid"] = pd.to_numeric(c["athlete_id"], errors="coerce")
    out = {}
    # per player-season deltas, and the same split in halves by game for the within-season split test
    c["half"] = (pd.util.hash_array(c["game_id"].astype(str).to_numpy()) % 2).astype(int)
    for stat, num_, den_ in (("points per shot", "pts", "tsa"), ("free-throw pct", "ftm", "fta")):
        agg = c.groupby(["season", "pid"])[[f"c_{num_}", f"c_{den_}", f"n_{num_}", f"n_{den_}"]].sum()
        lg_c = c[f"c_{num_}"].sum() / c[f"c_{den_}"].sum()
        lg_n = c[f"n_{num_}"].sum() / c[f"n_{den_}"].sum()
        mind = 15 if den_ == "tsa" else 10
        a = agg[(agg[f"c_{den_}"] >= mind) & (agg[f"n_{den_}"] >= 100)].copy()
        a["d"] = (a[f"c_{num_}"] / a[f"c_{den_}"] - lg_c) - (a[f"n_{num_}"] / a[f"n_{den_}"] - lg_n)
        a = a.reset_index()
        # split-half within season (games split by a hash of the game id)
        hh = c.groupby(["season", "pid", "half"])[[f"c_{num_}", f"c_{den_}", f"n_{num_}", f"n_{den_}"]].sum().unstack("half")
        dh = {}
        for h in (0, 1):
            dh[h] = (hh[(f"c_{num_}", h)] / hh[(f"c_{den_}", h)] - lg_c) - (hh[(f"n_{num_}", h)] / hh[(f"n_{den_}", h)] - lg_n)
        ok = (hh[(f"c_{den_}", 0)] >= mind / 2) & (hh[(f"c_{den_}", 1)] >= mind / 2) & (hh[(f"n_{den_}", 0)] >= 50) & (hh[(f"n_{den_}", 1)] >= 50)
        cov = float(np.cov(dh[0][ok], dh[1][ok])[0, 1])
        # sampling-noise benchmark for the clutch rate (binomial-like), for scale
        r = persistence(a[["pid", "season", "d"]])
        out[stat] = {"player_seasons": int(len(a)), "sd": float(a["d"].std()), "split_cov": cov,
                     "tau": float(np.sign(cov) * abs(cov) ** 0.5), "split_n": int(ok.sum()), **r}
        print(f"  clutch {stat:16s} n={len(a):5d} sd={a['d'].std():.3f} within-season tau={out[stat]['tau']:+.3f} "
              f"(n={ok.sum()})  next-season r={r.get('r_next', np.nan):+.3f} [{r.get('r_lo', np.nan):+.3f}, "
              f"{r.get('r_hi', np.nan):+.3f}] pairs={r.get('pairs', 0)}")
    # the same, net of shot mix: clutch time has more free throws (fouling) and threes, so good free-throw shooters
    # gain on points per shot there by arithmetic. Expected clutch points = the player's own non-clutch points per
    # field-goal attempt and free-throw percentage applied to their clutch attempts.
    agg = c.groupby(["season", "pid"])[["c_pts", "c_ftm", "c_fga", "c_fta", "c_tsa", "n_pts", "n_ftm", "n_fga", "n_fta",
                                        "n_tsa"]].sum()
    a = agg[(agg["c_tsa"] >= 15) & (agg["n_tsa"] >= 100) & (agg["n_fta"] >= 20)].copy()
    a["exp"] = a["c_fga"] * (a["n_pts"] - a["n_ftm"]) / a["n_fga"] + a["c_fta"] * a["n_ftm"] / a["n_fta"]
    a["d"] = (a["c_pts"] - a["exp"]) / a["c_tsa"]
    a["d"] -= np.average(a["d"], weights=a["c_tsa"])
    a = a.reset_index()
    r = persistence(a[["pid", "season", "d"]])
    out["points per shot, net of shot mix"] = {"player_seasons": int(len(a)), "sd": float(a["d"].std()), **r}
    print(f"  clutch points per shot net of shot mix: n={len(a)} sd={a['d'].std():.3f} next-season "
          f"r={r.get('r_next', np.nan):+.3f} [{r.get('r_lo', np.nan):+.3f}, {r.get('r_hi', np.nan):+.3f}] pairs={r.get('pairs', 0)}")
    # and net of role: how much more of the team's shots the player takes late, their usual share, how many more
    # threes, and their usual efficiency on field goals (bigs' late shots stay close to the rim)
    tm = c.groupby(["game_id", "team_id"])[["c_tsa", "n_tsa"]].transform("sum")
    ts_ = c.assign(ct=tm["c_tsa"], nt=tm["n_tsa"]).groupby(["season", "pid"])[["ct", "nt", "c_3pa", "n_3pa"]].sum()
    a = a.join(ts_, on=["season", "pid"])
    X = np.c_[np.ones(len(a)), a["c_tsa"] / a["ct"] - a["n_tsa"] / a["nt"], a["n_tsa"] / a["nt"],
              a["c_3pa"] / a["c_fga"].clip(lower=1) - a["n_3pa"] / a["n_fga"], (a["n_pts"] - a["n_ftm"]) / a["n_fga"]]
    a["d"] = a["d"] - X @ np.linalg.lstsq(X, a["d"].to_numpy(float), rcond=None)[0]
    r = persistence(a[["pid", "season", "d"]])
    out["points per shot, net of shot mix and role"] = {"player_seasons": int(len(a)), "sd": float(a["d"].std()), **r}
    print(f"  ... and net of role: next-season r={r.get('r_next', np.nan):+.3f} [{r.get('r_lo', np.nan):+.3f}, "
          f"{r.get('r_hi', np.nan):+.3f}]")
    # clutch free-throw rate (free throws per field-goal attempt) vs usual: who gets fouled late
    a2 = agg[(agg["c_fga"] >= 10) & (agg["n_fga"] >= 100)].copy()
    a2["d"] = a2["c_fta"] / a2["c_fga"] - a2["n_fta"] / a2["n_fga"]
    a2 = a2.reset_index()
    r = persistence(a2[["pid", "season", "d"]])
    out["clutch free-throw rate"] = {"player_seasons": int(len(a2)), **r}
    print(f"  clutch free-throw rate minus usual: n={len(a2)} next-season r={r.get('r_next', np.nan):+.3f} "
          f"[{r.get('r_lo', np.nan):+.3f}, {r.get('r_hi', np.nan):+.3f}]")
    # playoff free throws vs regular season, per player-season
    c["po"] = c["season_type"].eq(3)
    agg = c.groupby(["season", "pid", "po"])[["a_ftm", "a_fta"]].sum().unstack("po")
    ok = (agg[("a_fta", True)] >= 15) & (agg[("a_fta", False)] >= 100)
    d = (agg[("a_ftm", True)] / agg[("a_fta", True)]) - (agg[("a_ftm", False)] / agg[("a_fta", False)])
    d = d[ok].rename("d").reset_index()
    lg = float((c.loc[c["po"], "a_ftm"].sum() / c.loc[c["po"], "a_fta"].sum())
               - (c.loc[~c["po"], "a_ftm"].sum() / c.loc[~c["po"], "a_fta"].sum()))
    r = persistence(d[["pid", "season", "d"]])
    out["playoff free-throw pct"] = {"player_seasons": int(len(d)), "league_delta": lg, **r}
    print(f"  playoff FT pct vs regular season: league {lg:+.4f}; n={len(d)} next-season r={r.get('r_next', np.nan):+.3f} "
          f"[{r.get('r_lo', np.nan):+.3f}, {r.get('r_hi', np.nan):+.3f}] pairs={r.get('pairs', 0)}")
    # clutch usage: does a player's share of the team's clutch shots exceed their share otherwise? (role, not effort)
    tm = c.groupby(["season", "game_id", "team_id"])[["c_tsa", "n_tsa"]].transform("sum")
    c["c_share"] = c["c_tsa"] / tm["c_tsa"].replace(0, np.nan)
    c["n_share"] = c["n_tsa"] / tm["n_tsa"].replace(0, np.nan)
    u = c.groupby(["season", "pid"]).apply(lambda z: pd.Series({
        "c": np.nansum(z["c_tsa"]) / max(np.nansum(z["c_tsa"] / z["c_share"].replace(0, np.nan)), 1e-9),
        "n": np.nansum(z["n_tsa"]) / max(np.nansum(z["n_tsa"] / z["n_share"].replace(0, np.nan)), 1e-9),
        "w": np.nansum(z["c_tsa"])}), include_groups=False).reset_index()
    u = u[u["w"] >= 15]
    u["d"] = u["c"] - u["n"]
    r = persistence(u[["pid", "season", "d"]])
    out["clutch shot share"] = {"player_seasons": int(len(u)), **r}
    print(f"  clutch share of team shots minus usual share: n={len(u)} next-season r={r.get('r_next', np.nan):+.3f} "
          f"[{r.get('r_lo', np.nan):+.3f}, {r.get('r_hi', np.nan):+.3f}]")
    res["clutch"] = out


def nba_teams(t: pd.DataFrame, res: dict):
    """Season-ahead NBA predictions: slopes by situation and one-sided residuals."""
    P = load_preds("baseline", "nba")
    from hoop2vec.config import PROC
    g = pd.read_parquet(PROC / "games.parquet")[["season", "gid", "team_a", "team_b", "loc", "type"]]
    P = P.merge(g, on=["season", "gid"], how="inner")
    flags = ["revenge", "rematch", "division", "playoffs", "playin", "elimination", "closeout", "after_loss", "round"]
    for side in ("a", "b"):
        f = t[["season", "gid", "team"] + flags].rename(columns={c: f"{side}_{c}" for c in flags})
        P = P.merge(f.rename(columns={"team": f"team_{side}"}), on=["season", "gid", f"team_{side}"], how="left")
    P["res"] = P["margin"] - P["mu_blend"]
    out = {"games": int(len(P))}
    print(f"\nNBA season-ahead predictions: {len(P):,} games")
    sit = {"all": np.ones(len(P), bool), "regular season": P["type"].isin(["conf", "nonconf"]).to_numpy(),
           "division": P["a_division"].fillna(False).astype(bool).to_numpy(),
           "playoffs": P["a_playoffs"].fillna(False).astype(bool).to_numpy(),
           "elimination games": (P["a_elimination"].fillna(False) | P["b_elimination"].fillna(False)).astype(bool).to_numpy()}
    out["slope"] = {}
    for k, m in sit.items():
        d = P[m]
        b, se = ols_slope(d["margin"], d["mu_blend"])
        ll = float(-np.mean(np.where(d["margin"] > 0, np.log(d["p_blend"]), np.log(1 - d["p_blend"]))))
        out["slope"][k] = {"n": int(m.sum()), "slope": round(b, 4), "se": round(se, 4),
                           "res_sd": round(float(d["res"].std()), 3), "log_loss": round(ll, 4)}
        print(f"  {k:20s} n={m.sum():6d} slope={b:.3f} ({se:.3f}) res_sd={d['res'].std():5.2f} log_loss={ll:.4f}")
    out["side"] = {}

    def report(name, mask, sign):
        mask = np.asarray(mask, bool)
        r = (P.loc[mask, "res"] * np.asarray(sign)[mask]).to_numpy()
        m_, se_, n_ = side_mean(r)
        out["side"][name] = {"mean": round(m_, 3), "se": round(se_, 3), "n": n_}
        print(f"  {name:52s} {m_:+.2f} ({se_:.2f}) n={n_}")
    print("residual from the flagged team's side (points)")
    for fl, lab in (("revenge", "revenge (lost the last meeting)"), ("elimination", "facing elimination"),
                    ("after_loss", "playoffs, lost the previous game of the series")):
        a_, b_ = P[f"a_{fl}"].fillna(False).astype(bool), P[f"b_{fl}"].fillna(False).astype(bool)
        report(lab, (a_ ^ b_).to_numpy(), np.where(a_, 1.0, -1.0))
    fav = np.sign(P["mu_blend"]).to_numpy()
    for k in ("division", "playoffs", "regular season"):
        report(f"underdog, {k}", sit[k] & (fav != 0), -fav)
    home = P["loc"].astype(float).to_numpy()
    report("home team, playoffs", sit["playoffs"] & (home != 0), home)
    report("home team, regular season", sit["regular season"] & (home != 0), home)
    res["teams"] = out
    return P


def nba_additive(P: pd.DataFrame, x: pd.DataFrame, res: dict):
    """Season-ahead features for NBA games, tested on the blend's residuals like the men's ``additive``."""
    from scipy.stats import norm
    from hoop2vec.model import backtest as BT
    P = P[P["season"] >= 2012].reset_index(drop=True)
    po = P["a_playoffs"].fillna(False).astype(bool).to_numpy()
    # player values going into the playoffs: minute-weighted regular-season value; role by regular-season minutes
    reg = x[x["regular"].astype(bool)]
    pv = reg.groupby(["season", "team", "pid"]).apply(lambda z: pd.Series({"v": np.average(z["y"], weights=z["min"]),
                                                                           "m": z["min"].sum()}), include_groups=False)
    pv = pv.reset_index()
    pv["role"] = pv.groupby(["season", "team"])["m"].rank(ascending=False, method="first")
    # playoff minutes shift by role, fit on earlier seasons only
    pom = x[x["playoffs"].astype(bool)].groupby(["season", "role"])["min"].mean()
    lrm = x[x["late_reg"].astype(bool) & x["ts"].isin(set(x.loc[x["playoffs"].astype(bool), "ts"]))].groupby(["season", "role"])["min"].mean()
    shift = (pom - lrm).rename("dmin").reset_index()
    feats = []
    for s_ in sorted(pv["season"].unique()):
        sh = shift[(shift["season"] < s_) & (shift["role"] <= 10)].groupby("role")["dmin"].mean()
        z = pv[pv["season"] == s_].copy()
        z["dmin"] = z["role"].map(sh).fillna(0.0)
        feats.append(z.assign(f=z["dmin"] / 48.0 * z["v"]).groupby(["season", "team"])["f"].sum())
    conc = pd.concat(feats).rename("conc").reset_index()
    # players' past playoff deltas, weighted by this season's regular-season minute share
    d = pd.read_parquet(OUT / "nba_delta_playoffs.parquet")
    d["pid"] = d["pid"].astype(float)
    hist = {}
    for pid_, z in d.groupby("pid"):
        hist[pid_] = z[["season", "d", "w_sit"]].to_numpy(float)
    pv["share"] = 5 * pv["m"] / pv.groupby(["season", "team"])["m"].transform("sum")
    pri = []
    for se, pid_ in zip(pv["season"], pv["pid"].astype(float)):
        h = hist.get(pid_)
        if h is None:
            pri.append(0.0)
            continue
        m = h[:, 0] < se
        pri.append(float(np.average(h[m, 1], weights=h[m, 2])) if m.any() else 0.0)
    pv["prior"] = pri
    pdl = pv.assign(f=pv["share"] * pv["prior"]).groupby(["season", "team"])["f"].sum().rename("pdelta").reset_index()
    for side in ("a", "b"):
        P = P.merge(conc.rename(columns={"team": f"team_{side}", "conc": f"{side}_conc"}), on=["season", f"team_{side}"], how="left")
        P = P.merge(pdl.rename(columns={"team": f"team_{side}", "pdelta": f"{side}_pdelta"}), on=["season", f"team_{side}"], how="left")

    def two(fl):
        return (P[f"a_{fl}"].fillna(False).astype(float) - P[f"b_{fl}"].fillna(False).astype(float)).to_numpy()
    mu = P["mu_blend"].to_numpy(float)
    cands = {
        "players' past playoff deltas x playoffs": (P["a_pdelta"] - P["b_pdelta"]).fillna(0).to_numpy() * po,
        "playoff minutes shift to top players x value": (P["a_conc"] - P["b_conc"]).fillna(0).to_numpy() * po,
        "revenge (lost the last regular-season meeting)": two("revenge"),
        "playoffs: lost the previous game of the series": two("after_loss"),
        "playoffs: facing elimination": two("elimination"),
        "favorite's edge in the playoffs": mu * po,
        "home edge in the playoffs": P["loc"].astype(float).to_numpy() * po,
        "favorite's edge in division games": mu * P["a_division"].fillna(False).astype(bool).to_numpy(),
    }
    y = P["margin"].to_numpy(float)
    sg = P["sg_blend"].to_numpy(float)
    p0 = P["p_blend"].to_numpy(float)
    test = P["season"].to_numpy() >= 2014
    out = {}
    print(f"\nNBA season-ahead test of each feature on the blend's residuals ({test.sum():,} games, 2014-{P['season'].max()})")
    for k, f in cands.items():
        mu1, fit = season_ahead(P, np.asarray(f, float))
        p1 = norm.cdf(mu1 / sg)
        on = test & (np.asarray(f) != 0)
        dd, lo, hi = BT.paired_ci(y[on], p1[on], p0[on])
        dall = BT.log_loss(y[test] > 0, p1[test]) - BT.log_loss(y[test] > 0, p0[test])
        out[k] = {**fit, "games": int(on.sum()), "ll_change": round(dd, 5), "lo": round(lo, 5), "hi": round(hi, 5),
                  "ll_change_all": round(dall, 6)}
        print(f"  {k:50s} {fit['beta']:+7.3f} ({fit['se']:.3f}) games={on.sum():6d}  {dd:+.5f} [{lo:+.5f}, {hi:+.5f}] | {dall:+.6f}")
    res["additive"] = out


def nba(save=True):
    os.environ["HOOP2VEC_LEAGUE"] = "nba"
    res = {}
    t = nba_team_games()
    x = nba_player_games(t)
    nba_players(x, res)
    nba_clutch(res)
    if (ROOT / "research" / "results" / "nba" / "baseline.parquet").exists():
        P = nba_teams(t, res)
        nba_additive(P, x, res)
    if save:
        OUT.mkdir(parents=True, exist_ok=True)
        with open(OUT / "nba.json", "w") as f:
            json.dump(res, f, indent=1, default=float)
    return res


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "players"
    if what == "nba":
        os.environ["HOOP2VEC_LEAGUE"] = "nba"
    {"players": players, "teams": teams, "additive": additive, "nba": nba}[what]()
