"""Pro leagues: player impact from lineups (RAPM) and a box-score model fitted to it (the BPM recipe).

Why. A box-score plus/minus fitted at team level (what the women's college site uses) credits a team's rebounds,
blocks and close-range makes to whoever recorded them, so efficient low-usage centers come out on top: the old PER
bias. The NBA and WNBA play-by-play has every five-player lineup, so impact can be measured directly.

1. RAPM. For every lineup stint (per team per game: possessions, points for and against) the opponent-adjusted
   offensive and defensive efficiency (vs the opponent's *pre-game* rating) is regressed on the five players on
   the floor, with a ridge penalty. Fit on rolling three-season windows, weighted by possessions.
2. Box model. Each player's RAPM (offense and defense separately) is regressed on the player's box-score rates per 100
   possessions on the floor (scoring volume and efficiency, threes, free throws, assists, turnovers, rebounds,
   steals, blocks, fouls) plus height, weighted by possessions. That gives weights that reward creation and spacing
   the way lineup data says they matter, the way Basketball-Reference's BPM is built.
3. Play credit (PLAY_CREDIT). A box score doesn't say which baskets were assisted, who fouled a shooter, or which plays
   came after the game was decided. Win probability added does (wpa.py). So each player also gets what those plays were
   worth, in points per 100 possessions (wpa.play_credit).
4. Lineup blend (LINEUP_BLEND). The box model misses most of what a player does on defense and off the ball (it
   explains 14 percent of defensive RAPM). So each player also gets a lineup residual: RAPM refit with the ridge
   pulling toward the player's box value and play credit instead of zero, minus those. The pull is strong
   (BLEND_LAMBDA possessions), so only players whose lineups beat or trail their own numbers over thousands of
   possessions move. Each game uses a fit on stints before its date (refit every BLEND_STEP_DAYS days, the current
   season and the BLEND_SEASONS before it), so no game value learns from later games.
5. Game values (espn_data.player_games) apply the box model to each player's game line, add the play credit and the
   lineup residual, then add a team adjustment so the team's minute-weighted total equals its opponent-adjusted
   result in that game.

Each season's values use box weights fit to lineups from earlier seasons only, so a backtest never learns from later
ones. (Until December 2026 one set of weights, fit to every completed season, went into all of them.)
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
from scipy import sparse

from .config import ARTIFACTS, LEAGUE, current_season

LAMBDA = 3000.0       # ridge penalty, in possessions
WINDOW = 3            # seasons per RAPM fit
BOX = ["pts", "fga", "tpa", "fta", "ast", "tov", "orb", "drb", "stl", "blk", "pf"]
CREDIT = ["c_o", "c_d", "c_poss"]     # play_credit's columns
COEF_PATH = ARTIFACTS / "box_rapm.json"
# Play credit (step 3 above): 1 counts it in full, 0 leaves it out. research/wpa.md: with it, one season's values explain
# 16 percent more of the next season's lineup margins, better in all 19 seasons in the NBA and 17 of 18 in the WNBA, and
# game forecasts improve in both. Women's college has its own version (espn_data.BOX_SHARE).
PLAY_CREDIT = 1.0 if LEAGUE in ("nba", "wnba") else 0.0
# Lineup blend (step 4 above). research/draymond/value_gap.py: values from three seasons predicting the next season's
# lineups, scored within each team-game (the only thing the blend changes, since game values keep each team's total).
# Against the box model alone, the blend with a 25,000-possession pull was better in 14 of 16 seasons (2012-2027),
# 12,000 in 12 of 16; plain RAPM (pulled toward zero) was worse at every penalty.
LINEUP_BLEND = LEAGUE == "nba"   # the WNBA hasn't been tested
BLEND_LAMBDA = 25000.0
BLEND_SEASONS = 2      # completed seasons before the current one in each fit
BLEND_STEP_DAYS = 14


def _stints(season: int, kpre: pd.DataFrame, id2team: dict, games: pd.DataFrame) -> pd.DataFrame:
    from .ingest import season_dir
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
                                  "mo": g["k_mo"] if "k_mo" in g else 0.0, "md": g["k_md"] if "k_md" in g else 0.0,
                                  "date": g["date"],
                                  "home": np.where(g["loc"] == 0, 0.0, np.where(me == "b", 1.0, -1.0))}))
    side = pd.concat(rows)
    L = L.merge(side, on=["game_id", "team"], how="inner")
    L = L[(L["off_poss"] + L["def_poss"]) > 0]
    L["season"] = season
    return L


def fit_rapm(L: pd.DataFrame, lam: float = LAMBDA, h: float = 1.5):
    """Possession-weighted ridge: offense rows y = 100 pts/poss - mu - opp_d - h*home = sum of the five o_p;
    defense rows y = mu + opp_o - 100 pts_allowed/poss + ... = sum of the five d_p (higher = better defense)."""
    players = pd.Index(sorted({p for s in L["lineup"] for p in s.split("|")}))
    n = len(players)
    lin = L["lineup"].str.split("|")
    idx = [players.get_indexer(x) for x in lin]
    r = np.repeat(np.arange(len(L)), [len(x) for x in idx])
    c = np.concatenate(idx)
    X = sparse.csr_matrix((np.ones(len(c)), (r, c)), shape=(len(L), n))
    out = {}
    for kind in ("o", "d"):
        if kind == "o":
            w = L["off_poss"].to_numpy(float)
            y = 100 * L["pts_for"].fillna(0).to_numpy(float) / np.maximum(w, 1) - L["mu"] - L["opp_d"] - h * L["home"]
        else:
            w = L["def_poss"].to_numpy(float)
            y = L["mu"] + L["opp_o"] - 100 * L["pts_against"].fillna(0).to_numpy(float) / np.maximum(w, 1) + h * L["home"]
        y = np.asarray(y, float)
        ok = (w > 0) & np.isfinite(y)
        Xw = X[ok].multiply(w[ok][:, None]).tocsr()
        if n > 3000:  # college: thousands of players, but only teammates share the floor, so the system is sparse
            from scipy.sparse.linalg import spsolve
            A = (X[ok].T @ Xw).tocsc() + lam * sparse.identity(n, format="csc")
            b = spsolve(A, np.asarray(Xw.T @ y[ok]).ravel())
        else:
            A = (X[ok].T @ Xw).toarray() + lam * np.eye(n)
            b = np.linalg.solve(A, Xw.T @ y[ok])
        out[kind] = pd.Series(b, index=players)
    poss = pd.Series(np.asarray(X.T @ (L["off_poss"] + L["def_poss"]).to_numpy(float)).ravel() / 2, index=players)
    return pd.DataFrame({"o": out["o"], "d": out["d"], "poss": poss})


def _box_rates(pb: pd.DataFrame) -> pd.DataFrame:
    """Per-100-possession box rates per player over a span, + height."""
    a = pb.groupby("athlete_id").agg(**{c: (c, "sum") for c in BOX}, poss=("on_poss", "sum"), min=("min", "sum"),
                                     inches=("inches", "last"), name=("name", "last"))
    for c in BOX:
        a[f"r_{c}"] = 100 * a[c] / a["poss"].clip(lower=1)
    return a


FEATS = [f"r_{c}" for c in BOX] + ["ht", "r_ast_ht"]


def design(a: pd.DataFrame, ht_mu: float) -> pd.DataFrame:
    X = a[[f"r_{c}" for c in BOX]].copy()
    X["ht"] = (a["inches"] - ht_mu).fillna(0)
    X["r_ast_ht"] = a["r_ast"] * X["ht"]   # a 6'10" passer is rarer (and worth more) than a 6'2" one
    return X[FEATS]


def fit_box(windows: list[tuple[pd.DataFrame, pd.DataFrame]], alpha: float = 50.0) -> dict:
    """Regress RAPM on box rates (pooled windows, weighted by possessions); separate offense / defense models."""
    from sklearn.linear_model import Ridge
    rows = []
    for R, A in windows:
        j = A.join(R[["o", "d"]], how="inner")
        rows.append(j[j["poss"] >= 500])
    D = pd.concat(rows)
    ht_mu = float(np.average(D["inches"].dropna(), weights=D.loc[D["inches"].notna(), "poss"]))
    X = design(D, ht_mu)
    mu, sd = X.mean(), X.std().replace(0, 1)
    Z = (X - mu) / sd
    out = {"ht_mu": ht_mu, "mean": mu.to_dict(), "sd": sd.to_dict(), "n": int(len(D))}
    for k in ("o", "d"):
        m = Ridge(alpha=alpha).fit(Z, D[k], sample_weight=D["poss"])
        out[k] = {"coef": dict(zip(FEATS, m.coef_.tolist())), "intercept": float(m.intercept_)}
        p = m.predict(Z)
        w = D["poss"]
        out[f"r2_{k}"] = float(1 - np.average((D[k] - p) ** 2, weights=w) / np.average((D[k] - np.average(D[k], weights=w)) ** 2, weights=w))
    return out


def predict_box(rates: pd.DataFrame, coef: dict) -> pd.DataFrame:
    """Box-model offense / defense per 100 possessions for rows with r_* columns and inches."""
    X = design(rates, coef["ht_mu"])
    Z = (X - pd.Series(coef["mean"])) / pd.Series(coef["sd"])
    return pd.DataFrame({k: Z.to_numpy() @ np.array([coef[k]["coef"][f] for f in FEATS]) + coef[k]["intercept"]
                         for k in ("o", "d")}, index=rates.index)


def fit_weights(windows: list[tuple[int, pd.DataFrame, pd.DataFrame]], seasons) -> dict:
    """Box weights from RAPM windows (last season, RAPM, box rates). The main set is fit on every window, for the season
    in progress. ``past`` has one set for each of the completed ``seasons``, fit on the windows that ended before it. The
    first few seasons share the first window's weights: they're training data only, never a backtest season."""
    past = {str(s): fit_box([(R, A) for end, R, A in windows if end < s] or [windows[0][1:]]) for s in seasons}
    return {**fit_box([(R, A) for _, R, A in windows]), "past": past}


def weights(coef: dict, season: int) -> dict:
    """The box weights a season's games use."""
    return coef.get("past", {}).get(str(season), coef)


def box_values(rates: pd.DataFrame, seasons: pd.Series, coef: dict) -> pd.DataFrame:
    """predict_box with each row's own season's weights."""
    parts = [predict_box(x, weights(coef, s)) for s, x in rates.groupby(seasons.to_numpy())]
    return pd.concat(parts).reindex(rates.index)


def play_credit(pb: pd.DataFrame) -> pd.DataFrame:
    """Each player-game's play credit (wpa.play_credit), indexed like ``pb``: points on offense and defense (``c_o``,
    ``c_d``) and the possessions they came from (``c_poss``). All 0 for a game with no play credit."""
    from . import wpa
    c = wpa.play_credit(sorted(pb["season"].unique()) if PLAY_CREDIT else [])
    k = pd.DataFrame({x: pd.to_numeric(pb[x], errors="coerce") for x in ("game_id", "athlete_id")})
    j = k.merge(c.drop_duplicates(["game_id", "athlete_id"]), how="left", on=["game_id", "athlete_id"])
    out = {f"c_{side}": PLAY_CREDIT * j[x].fillna(0.0).to_numpy(float) for side, x in (("o", "off"), ("d", "def"))}
    return pd.DataFrame({**out, "c_poss": np.where(k["game_id"].isin(c["game_id"]), pb["on_poss"], 0.0)}, index=pb.index)


def credit_rates(pb: pd.DataFrame) -> pd.DataFrame:
    """Per player over a span: play credit per 100 possessions above the average player's (o, d), 0 with no credit."""
    t = pb.groupby("athlete_id")[["c_o", "c_d", "c_poss"]].sum()
    avg = t[["c_o", "c_d"]].sum() / max(t["c_poss"].sum(), 1.0)
    p = t["c_poss"].clip(lower=1.0)
    return pd.DataFrame({k: 100 * (t[f"c_{k}"] - avg[f"c_{k}"] * t["c_poss"]) / p for k in ("o", "d")})


def _stint_matrix(L: pd.DataFrame, players: pd.Index):
    """Stint x player indicators (1 for each of the five on the floor)."""
    slots = L["lineup"].str.split("|", expand=True)
    r = np.repeat(np.arange(len(L)), slots.shape[1])
    c = players.get_indexer(slots.to_numpy().ravel())
    ok = c >= 0
    return sparse.csr_matrix((np.ones(ok.sum()), (r[ok], c[ok])), shape=(len(L), len(players)))


def fit_blend(L: pd.DataFrame, prior: pd.DataFrame, lam: float = BLEND_LAMBDA, h: float = 1.5) -> pd.DataFrame:
    """Lineup RAPM with the ridge pulling toward ``prior`` (each player's own o and d; 0 where missing) and an
    unpenalized intercept per side, so a level shift in a window's lineup data doesn't land on the players.
    Stint targets are measured against the league-average team vs this opponent (the game values' zero)."""
    players = pd.Index(sorted({p for s in L["lineup"] for p in s.split("|")}))
    X = _stint_matrix(L, players)
    n = len(players)
    mo = L["mo"].to_numpy(float) if "mo" in L else 0.0
    md = L["md"].to_numpy(float) if "md" in L else 0.0
    out = {}
    for kind in ("o", "d"):
        if kind == "o":
            w = L["off_poss"].to_numpy(float)
            y = 100 * L["pts_for"].fillna(0).to_numpy(float) / np.maximum(w, 1) - L["mu"] - mo - L["opp_d"] - h * L["home"]
        else:
            w = L["def_poss"].to_numpy(float)
            y = L["mu"] + md + L["opp_o"] - 100 * L["pts_against"].fillna(0).to_numpy(float) / np.maximum(w, 1) + h * L["home"]
        y = np.asarray(y, float)
        ok = (w > 0) & np.isfinite(y)
        Xa = sparse.hstack([X[ok], sparse.csr_matrix(np.ones((ok.sum(), 1)))]).tocsr()
        Xw = Xa.multiply(w[ok][:, None]).tocsr()
        pen = np.r_[np.full(n, lam), 0.0]
        b0 = np.r_[prior[kind].reindex(players).fillna(0).to_numpy(float), 0.0]
        A = (Xa.T @ Xw).toarray() + np.diag(pen)
        b = np.linalg.solve(A, np.asarray(Xw.T @ y[ok]).ravel() + pen * b0)
        out[kind] = pd.Series(b[:n], index=players)
    return pd.DataFrame(out)


def lineup_residuals(pb: pd.DataFrame, games, kpre, d, coef: dict) -> pd.DataFrame:
    """Per player-game lineup residual (r_o, r_d, pts/100): blended RAPM minus the box value and play credit it starts
    from, using stints before the game's date in its season and the BLEND_SEASONS before it. Indexed like ``pb``; 0
    where a player has no lineups yet. ``coef``: what fit_weights returns. ``pb`` needs season, date, athlete_id, inches,
    on_poss, the BOX columns, and the CREDIT columns."""
    from . import memo
    id2team = dict(zip(d["espn_id"].astype(str), d["team"]))
    seasons = sorted(pb["season"].unique())
    st = {s: _stints(s, kpre, id2team, games) for s in seasons}
    st = {s: x.assign(date=pd.to_datetime(x["date"])) for s, x in st.items() if len(x)}
    pdate = pd.to_datetime(pb["date"])
    res = np.zeros((len(pb), 2))
    cur = current_season()

    def season_fits(s):
        """[(checkpoint date, residual frame)] for season s."""
        days = st[s]["date"].sort_values()
        pts = pd.date_range(days.iloc[0].normalize(), days.iloc[-1].normalize() + pd.Timedelta(days=1),
                            freq=f"{BLEND_STEP_DAYS}D")
        span = [x for x in range(s - BLEND_SEASONS, s + 1) if x in st]
        Lall = pd.concat([st[x] for x in span], ignore_index=True)
        pball = pb[pb["season"].isin(span)]
        pbd = pdate[pball.index]
        fits = []
        for c in pts:
            L = Lall[Lall["date"] < c]
            if not len(L):
                continue
            before = pball[pbd < c]
            A = _box_rates(before)
            A["inches"] = A["inches"].astype(float)
            own = predict_box(A, weights(coef, s)) + credit_rates(before)
            hyb = fit_blend(L, own)
            fits.append((c, (hyb - own.reindex(hyb.index)).dropna()))
        return fits

    for s in st:
        if s < cur:
            span = [x for x in range(s - BLEND_SEASONS, s + 1) if x in st]
            fits = memo.cached(f"lineup-blend-{s}", ([st[x] for x in span], pb.loc[pb["season"].isin(span),
                               ["season", "date", "athlete_id", "inches", "on_poss"] + BOX + CREDIT], weights(coef, s),
                               BLEND_LAMBDA, BLEND_SEASONS, BLEND_STEP_DAYS), lambda s=s: season_fits(s))
        else:
            fits = season_fits(s)
        m_season = (pb["season"] == s).to_numpy()
        for i, (c, r) in enumerate(fits):
            nxt = fits[i + 1][0] if i + 1 < len(fits) else pd.Timestamp.max
            m = m_season & (pdate >= c).to_numpy() & (pdate < nxt).to_numpy()
            if m.any():
                ids = pb.loc[m, "athlete_id"].astype(str)
                res[m, 0] = ids.map(r["o"]).fillna(0).to_numpy()
                res[m, 1] = ids.map(r["d"]).fillna(0).to_numpy()
    return pd.DataFrame(res, index=pb.index, columns=["r_o", "r_d"])


def build(games, kpre, pb, d):
    """Fit RAPM windows on completed seasons and the box weights on top; write artifacts/<league>/box_rapm.json."""
    id2team = dict(zip(d["espn_id"].astype(str), d["team"]))
    seasons = sorted(s for s in games["season"].unique() if s < current_season())
    st = {s: _stints(s, kpre, id2team, games) for s in seasons}
    windows = []
    for end in seasons[WINDOW - 1:]:
        span = [s for s in range(end - WINDOW + 1, end + 1) if s in st and len(st[s])]
        if len(span) < WINDOW:
            continue
        R = fit_rapm(pd.concat([st[s] for s in span], ignore_index=True))
        A = _box_rates(pb[pb["season"].isin(span)])
        windows.append((end, R, A))
    COEF_PATH.write_text(json.dumps(fit_weights(windows, seasons), indent=1))
    from .model_cards import stamp
    stamp("rapm")
