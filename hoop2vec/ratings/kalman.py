"""Dynamic team ratings: a Glicko/Kalman-style filter on offensive & defensive efficiency and tempo.

State per team (points per 100 possessions vs. league average, neutral court):
    o  offense (higher = better),  d  defense allowed (lower = better),  t  tempo (possessions/40 above avg)
each with a variance. For each game, A's offensive efficiency y = 100*ptsA/poss is observed:
    y = mu + o_A + d_B + h*loc_A + e,   Var(e) = R * 70/poss
Updates use a diagonal (per-team independent) Kalman step; residuals are Huber-capped so blowouts
don't swamp the signal. Between games team variances grow by q per day; between seasons ratings
regress toward a prior whose weight depends on returning minutes (roster continuity). With ``prior_w`` > 0 that
prior is the roster-based preseason rating (features.make_prior) instead of the league average, and with
``luck3_d`` > 0 the defensive update discounts that share of the opponent's 3-point shooting luck (made threes
above or below the league rate on its attempts), which is mostly noise from the defense's side.

Every game gets the PRE-game state recorded, so the output is leak-free by construction.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

import numpy as np
import pandas as pd

from ..config import GAME_MINUTES, POSS_RANGE


@dataclass
class RatingParams:
    R: float = 150.0            # obs noise variance (pts/100)^2 for a 70-poss game
    q: float = 0.08             # daily random-walk variance
    cap: float = 30.0           # Huber cap on residual (pts/100)
    h: float = 1.6              # home edge per side (pts/100): home offense +h, away offense -h
    rho0: float = 0.45          # season carryover with zero returning minutes
    rho1: float = 0.40          # extra carryover per unit returning minutes share
    rho_t: float = 0.25         # extra carryover per unit transfer-in share
    carry_var: float = 18.0     # extra variance at season start
    init_var: float = 60.0      # variance for a brand-new team
    new_mean: float = -6.0      # starting o (and -d) for brand-new D-I teams
    tR: float = 9.0             # tempo obs noise
    tq: float = 0.01
    t_rho: float = 0.6
    prior_w: float = 0.0        # season start: shrink toward prior_w x the roster-based prior instead of toward 0
    luck3_d: float = 0.0        # share of the opponent's 3-point luck the defensive update ignores
    shot_d: float = 0.0         # share of the opponent's shot-location luck it ignores (games with located shots)
    # Each team's own home edge (pts/100 per side, on top of h): a state learned from home results against road
    # results. hv is its spread across teams (0 = off). Between seasons it keeps h_rho of its gap from the team's
    # prior, which is h_att per unit of last season's home crowd (z-score of log attendance) plus h_alt per 1000 m
    # of altitude above the league's average arena. h_gain lets the league-wide edge drift (crowds, eras).
    hv: float = 0.0
    h_rho: float = 0.8
    h_att: float = 0.0
    h_alt: float = 0.0
    h_gain: float = 0.0
    coach_var: float = 0.0      # extra season-start variance for a team with a new head coach (cont["coach_new"])


class RatingEngine:
    def __init__(self, params: RatingParams | None = None):
        self.p = params or RatingParams()

    def run(self, games: pd.DataFrame, cont: pd.DataFrame | None = None, record: bool = True,
            init: pd.DataFrame | None = None, init_mu: tuple | None = None, prior: pd.DataFrame | None = None,
            home: dict | None = None):
        """init: saved end-of-season state (team_id, o, d, t, Po, Pd, Pt, season) to continue from.
        cont: returning and transfer minutes (continuity). prior: roster-based preseason ratings (season, team_id, o,
        d), used when params.prior_w > 0. Either can hold several rows for a team, each counting from its ``since``
        day. When one starts to count midseason, the rating moves by as much of the season start as is left in it.
        home: {(season, team_id): (attendance z, altitude above average in km)} for the home-edge prior (hv > 0)."""
        p = self.p
        g = games.sort_values(["date", "game_id"]).reset_index(drop=True)
        ids = np.r_[g["home_id"].to_numpy(), g["away_id"].to_numpy()]
        if init is not None:
            ids = np.r_[init["team_id"].to_numpy(), ids]
        teams = pd.Index(pd.unique(ids))
        T = len(teams)
        o = np.zeros(T); d = np.zeros(T); t = np.zeros(T)
        Po = np.full(T, p.init_var); Pd = np.full(T, p.init_var); Pt = np.full(T, 25.0)
        hk = np.zeros(T); Ph = np.full(T, p.hv); hm = np.zeros(T)  # team home edge, its variance, its prior mean
        use_h = p.hv > 0
        home = home or {}
        h = p.h
        last = np.full(T, -1, dtype=np.int64)  # last day index each team was updated
        seen_season = np.full(T, -1)
        if init is not None:
            k = teams.get_indexer(init["team_id"])
            o[k], d[k], t[k] = init["o"], init["d"], init["t"]
            Po[k], Pd[k], Pt[k] = init["Po"], init["Pd"], init["Pt"]
            seen_season[k] = init["season"]
        hi = teams.get_indexer(g["home_id"]); ai = teams.get_indexer(g["away_id"])
        loc = np.where(g["neutral"].to_numpy(), 0.0, 1.0)
        poss = g["poss"].to_numpy(float, copy=True)
        mins = g["minutes"].to_numpy(float)
        counted = np.isfinite(poss)     # a game with no box score is rated on its score and the expected possessions
        yh = 100 * g["home_score"].to_numpy(float) / poss
        ya = 100 * g["away_score"].to_numpy(float) / poss
        tempo = poss * GAME_MINUTES / mins
        day = ((g["date"] - g["date"].min()).dt.days).to_numpy()
        season = g["season"].to_numpy()
        newc = {}
        if cont is not None and "coach_new" in cont:
            newc = {(a, b): float(c) for a, b, c in zip(cont["season"], cont["team_id"], cont["coach_new"]) if c > 0}
        mu, mu_t = init_mu if init_mu else (103.0, 68.0)
        starts = season_starts(cont, prior if p.prior_w > 0 else None, g["date"].min())
        later = [[] for _ in range(T)]                  # what we'll learn about each team's season start, soonest first
        o0, d0, so, sd = (np.zeros(T) for _ in range(4))        # last season's rating, and this season's start
        lo, ld = np.zeros(T), np.zeros(T)               # share of the start that's still in the rating

        def start(k, x):
            """(carryover, o, d): last season's rating pulled toward the roster-based prior."""
            rho = min(max(p.rho0 + p.rho1 * x[1] + p.rho_t * x[2], 0.0), 1.0)
            w = (1 - rho) * p.prior_w
            return rho, rho * o0[k] + w * x[3], rho * d0[k] + w * x[4]

        def catch_up(k, today):
            """Apply what we've learned about team k's season start since its last game."""
            while later[k] and later[k][0][0] <= today:
                _, a, b = start(k, later[k].pop(0))
                o[k] += lo[k] * (a - so[k]); d[k] += ld[k] * (b - sd[k])
                so[k], sd[k] = a, b
        luck = p.luck3_d > 0 and {"home_tpm", "home_tpa", "away_tpm", "away_tpa"} <= set(g.columns)
        if luck:  # threes made and tried by each side; the league rate is a running estimate (point-in-time)
            tpm = np.nan_to_num(np.c_[g["home_tpm"].to_numpy(float), g["away_tpm"].to_numpy(float)])
            tpa = np.nan_to_num(np.c_[g["home_tpa"].to_numpy(float), g["away_tpa"].to_numpy(float)])
            first = slice(0, min(len(g), 500))
            p3 = tpm[first].sum() / max(tpa[first].sum(), 1.0)
        sl = None
        if p.shot_d > 0 and {"home_sluck", "away_sluck"} <= set(g.columns):
            sl = np.c_[g["home_sluck"].to_numpy(float), g["away_sluck"].to_numpy(float)]
            lm = 0.0  # running league mean of a side's luck (expected rates come from earlier seasons, so it drifts)
        out = np.zeros((len(g), 16)) if record else None
        cur_season = None
        first_season = (season.min() if len(season) else None) if init is None else -1
        for i in range(len(g)):
            s = season[i]
            if s != cur_season:
                cur_season = s
            for k in (hi[i], ai[i]):
                catch_up(k, day[i])
                if seen_season[k] != s and use_h:  # home edge: keep h_rho of the gap from the team's prior
                    az, el = home.get((s, teams[k]), (0.0, 0.0))
                    m = p.h_att * az + p.h_alt * el
                    if seen_season[k] == -1:
                        hk[k], Ph[k] = m, p.hv
                    else:
                        hk[k] = m + p.h_rho * (hk[k] - hm[k])
                        Ph[k] = p.h_rho ** 2 * Ph[k] + (1 - p.h_rho ** 2) * p.hv
                    hm[k] = m
                if seen_season[k] != s:  # season rollover for this team
                    if seen_season[k] == -1:
                        nm = 0.0 if s == first_season else p.new_mean
                        o[k], d[k] = nm, -nm
                        Po[k] = Pd[k] = p.init_var
                    else:
                        x = starts.get((s, teams[k]), [UNKNOWN])
                        n = sum(r[0] <= day[i] for r in x)      # rows we'd have by this game
                        later[k] = x[n:]
                        o0[k], d0[k] = o[k], d[k]
                        rho, o[k], d[k] = start(k, x[n - 1] if n else UNKNOWN)
                        so[k], sd[k], lo[k], ld[k] = o[k], d[k], 1.0, 1.0
                        cv = p.carry_var + p.coach_var * newc.get((s, teams[k]), 0.0)
                        Po[k] = rho ** 2 * Po[k] + cv
                        Pd[k] = rho ** 2 * Pd[k] + cv
                        t[k] *= p.t_rho; Pt[k] = p.t_rho ** 2 * Pt[k] + 4.0
                    seen_season[k] = s
                    last[k] = day[i]
                dt = max(0, day[i] - last[k])
                Po[k] += p.q * dt; Pd[k] += p.q * dt; Pt[k] += p.tq * dt
                last[k] = day[i]
            A, B = hi[i], ai[i]
            if not counted[i]:
                poss[i] = max(mu_t + t[A] + t[B], 40.0) * mins[i] / GAME_MINUTES
                yh[i], ya[i] = 100 * g["home_score"].iat[i] / poss[i], 100 * g["away_score"].iat[i] / poss[i]
            if record:  # last two: mean o and d of this season's teams (the league-average team's ratings)
                act = seen_season == s
                out[i] = (o[A], d[A], o[B], d[B], Po[A], Pd[A], Po[B], Pd[B], t[A], t[B], mu, mu_t,
                          o[act].mean(), d[act].mean(), hk[A], hk[B])
            Rg = p.R * 70.0 / poss[i]
            he = (h + hk[A]) * loc[i] if use_h else h * loc[i]  # the home team's edge in this game, per side
            hres = 0.0
            # home offense vs away defense
            for (off, de, y, sgn, j) in ((A, B, yh[i], 1.0, 0), (B, A, ya[i], -1.0, 1)):
                pred = mu + o[off] + d[de] + sgn * he
                r = np.clip(y - pred, -p.cap, p.cap)
                hres += sgn * r
                rd = r
                if sl is not None and np.isfinite(sl[i, j]):  # field-goal points vs what the shot locations yield
                    rd = np.clip(y - p.shot_d * 100 * (sl[i, j] - lm) / poss[i] - pred, -p.cap, p.cap)
                elif luck:
                    lk = 100 * 3 * (tpm[i, j] - tpa[i, j] * p3) / poss[i]  # pts/100 from threes vs the league rate
                    rd = np.clip(y - p.luck3_d * lk - pred, -p.cap, p.cap)
                Sh = Ph[A] * loc[i] if use_h else 0.0
                S = Po[off] + Pd[de] + Rg + Sh
                o[off] += Po[off] / S * r
                d[de] += Pd[de] / S * rd
                lo[off] *= 1 - Po[off] / S
                ld[de] *= 1 - Pd[de] / S
                if Sh > 0:
                    hk[A] += sgn * Ph[A] / S * r
                    Ph[A] -= Ph[A] ** 2 / S
                Po[off] -= Po[off] ** 2 / S
                Pd[de] -= Pd[de] ** 2 / S
                mu += 0.002 * (y - sgn * he - mu)
            if p.h_gain > 0 and loc[i] > 0:  # the league's home edge drifts with home teams' results
                h += p.h_gain * hres / 2
            # tempo
            if counted[i]:
                tp = mu_t + t[A] + t[B]
                r = np.clip(tempo[i] - tp, -15, 15)
                S = Pt[A] + Pt[B] + p.tR
                t[A] += Pt[A] / S * r; t[B] += Pt[B] / S * r
                Pt[A] -= Pt[A] ** 2 / S; Pt[B] -= Pt[B] ** 2 / S
                mu_t += 0.002 * (tempo[i] - mu_t)
            if sl is not None and np.isfinite(sl[i]).all():
                lm += 0.002 * (sl[i].mean() - lm)
            if luck and tpa[i].sum() > 0:
                p3 += 0.002 * (tpm[i].sum() / tpa[i].sum() - p3)
        for k in range(T):
            catch_up(k, np.inf)
        self.state = dict(teams=teams, o=o, d=d, t=t, Po=Po, Pd=Pd, Pt=Pt, mu=mu, mu_t=mu_t,
                          season=seen_season, last_day=last, day0=g["date"].min(), hk=hk, h=h)
        if not record:
            return None
        cols = ["k_oA", "k_dA", "k_oB", "k_dB", "k_PoA", "k_PdA", "k_PoB", "k_PdB", "k_tA", "k_tB", "k_mu", "k_mut",
                "k_mo", "k_md", "k_hA", "k_hB"]
        pre = pd.DataFrame(out, columns=cols)
        pre["game_id"] = g["game_id"].to_numpy()
        return pre

    @staticmethod
    def pre_margin(pre: pd.DataFrame, games: pd.DataFrame, h: float):
        """Pre-game expected home margin (points) from the ratings alone."""
        poss = (pre["k_mut"] + pre["k_tA"] + pre["k_tB"]).clip(*POSS_RANGE)
        loc = np.where(games["neutral"].to_numpy(), 0.0, 1.0)
        em = (pre["k_oA"] - pre["k_dA"]) - (pre["k_oB"] - pre["k_dB"]) + 2 * h * loc
        return em * poss / 100, poss

    def save_state(self) -> pd.DataFrame:
        s = self.state
        return pd.DataFrame({"team_id": s["teams"], "o": s["o"], "d": s["d"], "t": s["t"], "Po": s["Po"],
                             "Pd": s["Pd"], "Pt": s["Pt"], "season": s["season"], "mu": s["mu"], "mu_t": s["mu_t"]})

    def team_table(self) -> pd.DataFrame:
        s = self.state
        return pd.DataFrame({"team_id": s["teams"], "k_o": s["o"], "k_d": s["d"], "k_t": s["t"],
                             "k_o_sd": np.sqrt(s["Po"]), "k_d_sd": np.sqrt(s["Pd"]), "k_season": s["season"],
                             "adj_o": s["mu"] + s["o"], "adj_d": s["mu"] + s["d"], "adj_em": s["o"] - s["d"],
                             "tempo": s["mu_t"] + s["t"]})


def params_dict(p: RatingParams) -> dict:
    return asdict(p)


# ---------------------------------------------------------------------------- Torvik-keyed adapters
PARAMS_FILE = "rating_params.json"


def load_params() -> RatingParams:
    """The league's tuned settings (artifacts/<league>/rating_params.json, else the defaults), with any single
    settings overridden by HOOP2VEC_RATING_PARAMS (a JSON object; used by research/experiment.py)."""
    import json
    import os

    from ..config import ARTIFACTS
    f = ARTIFACTS / PARAMS_FILE
    d = json.loads(f.read_text()) if f.exists() else {}
    d.update(json.loads(os.environ.get("HOOP2VEC_RATING_PARAMS") or "{}"))
    return RatingParams(**d)


def to_engine_games(games: pd.DataFrame) -> pd.DataFrame:
    """Torvik games table (team_a/team_b, loc from team_a's side) -> engine layout (home/away, neutral). A game with no
    usable box score has no possession count."""
    from ..games import forfeits
    g = games[(games["type"] != "nond1") & games["played"] & games["pts_a"].notna() & games["pts_b"].notna()
              & ~forfeits(games)].copy()
    g["poss"] = g["poss"].where(g["poss"] > 40)
    a_home = g["loc"].to_numpy() >= 0
    return pd.DataFrame({
        "game_id": (g["season"].astype(str) + ":" + g["gid"].astype(str)).to_numpy(),  # Torvik gids repeat across seasons
        "gid": g["gid"].to_numpy(), "season": g["season"].to_numpy(), "date": g["date"].to_numpy(),
        "home_id": np.where(a_home, g["team_a"], g["team_b"]), "away_id": np.where(a_home, g["team_b"], g["team_a"]),
        "home_score": np.where(a_home, g["pts_a"], g["pts_b"]).astype(float),
        "away_score": np.where(a_home, g["pts_b"], g["pts_a"]).astype(float),
        "neutral": (g["loc"] == 0).to_numpy(), "poss": g["poss"].to_numpy(float),
        "minutes": (g["minutes"].fillna(5 * GAME_MINUTES).clip(lower=5 * GAME_MINUTES) / 5.0).to_numpy(float),
        "a_home": a_home,
    } | ({f"{side}_{c}": np.where(a_home == (side == "home"), g[f"a_{c}"], g[f"b_{c}"]).astype(float)
          for side in ("home", "away") for c in ("tpm", "tpa")} if {"a_tpm", "a_tpa"} <= set(g.columns) else {})
       | ({f"{side}_sluck": np.where(a_home == (side == "home"), g["a_sluck"], g["b_sluck"]).astype(float)
           for side in ("home", "away")} if {"a_sluck", "b_sluck"} <= set(g.columns) else {}))


def continuity(pg: pd.DataFrame, known: pd.DataFrame) -> pd.DataFrame:
    """Share of last season's team minutes that returns (same player id, same team) and the share of incoming
    transfers' previous minutes (their old-team share). ``known``: who was on each team, and from which day we'd have
    known it (players.rosters_known). One row per team and day either share changed (``since``), with the totals so
    far. Minutes only come from the season before."""
    m = pg[pg["min"] > 0].groupby(["season", "team", "pid"])["min"].sum().reset_index()
    m["share"] = m["min"] / m.groupby(["season", "team"])["min"].transform("sum")
    prev = m.assign(season=m["season"] + 1).rename(columns={"team": "old"})[["season", "old", "pid", "share"]]
    c = known.merge(prev, on=["season", "pid"])
    same = c["old"] == c["team"]
    c = c.assign(returning=c["share"].where(same, 0.0), transfer_in=c["share"].where(~same, 0.0))
    c = c.groupby(["season", "team", "since"])[["returning", "transfer_in"]].sum()
    c = c.groupby(level=["season", "team"]).cumsum().reset_index().rename(columns={"team": "team_id"})
    c["transfer_in"] = c["transfer_in"].clip(0, 1)
    return c


START = ["returning", "transfer_in", "o", "d"]
UNKNOWN = (-np.inf, 0.55, 0.05, 0.0, 0.0)       # nothing on a team's roster: average carryover, toward the league average


def season_starts(cont: pd.DataFrame | None, prior: pd.DataFrame | None, day0) -> dict:
    """{(season, team): [(day, *START), ...]}: what we knew about each team's season start, and from which day on
    (counted from ``day0``). ``cont`` and ``prior`` as in RatingEngine.run."""
    frames = [x.reindex(columns=["season", "team_id", "since", *START]) for x in (cont, prior) if x is not None and len(x)]
    if not frames:
        return {}
    t = pd.concat(frames, ignore_index=True)
    t["day"] = (pd.to_datetime(t["since"]) - day0).dt.days.astype(float).fillna(-np.inf)
    t = t.astype({c: float for c in START}).groupby(["season", "team_id", "day"], as_index=False)[START].first()
    t[START] = t.groupby(["season", "team_id"])[START].ffill()
    out = {}
    for season, team, *x in t.fillna(dict(zip(START, UNKNOWN[1:]))).itertuples(index=False, name=None):
        out.setdefault((season, team), []).append(tuple(x))
    return out


def pregame(games: pd.DataFrame, cont: pd.DataFrame, params: RatingParams | None = None,
            prior: pd.DataFrame | None = None, home: dict | None = None):
    """Pre-game Kalman state for every played D-I game, re-keyed to team_a/team_b. ``cont`` and ``prior`` as in
    RatingEngine.run.

    Returns (per-game frame keyed by gid with a_k_o, a_k_d, a_k_t, a_k_sd, b_..., k_mu, k_mut, and k_mo, k_md: the
    mean o and d over the season's teams), engine)."""
    p = params or load_params()
    if p.shot_d > 0:
        from .shot_luck import attach
        games = attach(games)
    G = to_engine_games(games)
    eng = RatingEngine(p)
    if home is None and p.hv > 0:
        from .. import homecourt
        home = homecourt.covariates(games)
    pre = eng.run(G.drop(columns=["a_home", "gid"]), cont, prior=prior, home=home)
    pre = pre.set_index("game_id").reindex(G["game_id"]).reset_index()
    ah = G["a_home"].to_numpy()
    pick = lambda h, a: np.where(ah, pre[h].to_numpy(), pre[a].to_numpy())  # noqa: E731
    out = pd.DataFrame({"season": G["season"].to_numpy(), "gid": G["gid"].to_numpy()})
    out["a_k_o"], out["b_k_o"] = pick("k_oA", "k_oB"), pick("k_oB", "k_oA")
    out["a_k_d"], out["b_k_d"] = pick("k_dA", "k_dB"), pick("k_dB", "k_dA")
    out["a_k_t"], out["b_k_t"] = pick("k_tA", "k_tB"), pick("k_tB", "k_tA")
    out["a_k_sd"] = np.sqrt(pick("k_PoA", "k_PoB") + pick("k_PdA", "k_PdB"))
    out["b_k_sd"] = np.sqrt(pick("k_PoB", "k_PoA") + pick("k_PdB", "k_PdA"))
    out["k_mu"], out["k_mut"] = pre["k_mu"].to_numpy(), pre["k_mut"].to_numpy()
    out["k_mo"], out["k_md"] = pre["k_mo"].to_numpy(), pre["k_md"].to_numpy()
    out["a_k_h"], out["b_k_h"] = pick("k_hA", "k_hB"), pick("k_hB", "k_hA")
    return out, eng


def state_for_unplayed(eng: RatingEngine, teams, asof) -> pd.DataFrame:
    """Latest state (with variance grown to ``asof``) for scheduled games and live predictions."""
    s = eng.state
    idx = {t: i for i, t in enumerate(s["teams"])}
    day = (pd.Timestamp(asof) - pd.Timestamp(s["day0"])).days
    rows = []
    for t in teams:
        i = idx.get(t)
        if i is None:
            rows.append((t, np.nan, np.nan, np.nan, np.nan, 0.0))
            continue
        gap = max(0, day - int(s["last_day"][i]))
        q = eng.p.q * gap
        rows.append((t, s["o"][i], s["d"][i], s["t"][i], float(np.sqrt(s["Po"][i] + s["Pd"][i] + 2 * q)),
                     float(s["hk"][i])))
    return pd.DataFrame(rows, columns=["team", "k_o", "k_d", "k_t", "k_sd", "k_h"]).set_index("team")
