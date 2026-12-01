"""NBA comparisons for college prospects.

Three outputs, all built on a learned translation from college to NBA:

1. Translation model. A multi-output ridge regression maps a college player-season (the prospect FEATURES) to
   the NBA profile he went on to have in his first NBA seasons: usage, true shooting, 3-point and free-throw rate,
   rebound/assist/steal/block/turnover rates and BPM, all minutes-weighted. It's trained on every college player
   who reached the NBA (500+ minutes) since 2009. Each dimension's out-of-sample R^2 is measured forward-chained
   by class. Distances use all dimensions equally (R^2 weights validated slightly worse) plus height.

   Both sides are measured against their own season. Each college feature is the player's value minus that
   season's D-I average (players with 10+ minutes a game), and each NBA rate is the player's value minus that
   season's league average (minutes-weighted). The NBA's 3-point rate went from 0.22 in 2009 to 0.42 in 2026, and
   college 3-point volume rose about 30 percent, so raw numbers made recent players look alike: comps leaned about
   a season and a half toward recent classes. Centering also neutralizes 2008-09, when Torvik has no shot
   locations (their rim, mid-range, and dunk rates read as zero).

2. College comps: past college players at the same stage (same class year, age within 1.5 years) whose
   *projected* NBA profile is closest to the prospect's (plus height), shown with what they
   actually became. "Comp hit rate": the share of the 25 most similar college profiles (everyone, not just NBA
   players) that reached the NBA / became rotation players.

3. "Plays like": established NBA players (STYLE_MP+ minutes, internationals included) whose actual style is
   closest to the prospect's projected one. Style only: BPM (WS/40 for the WNBA) is left out, so the match says
   how he plays, not how good he'll be. A projection is an average, so it sits nearer the middle than any real
   player (its spread is 0.5-0.8 of the real one on each rate). Matched as is, it found the NBA's most ordinary
   players, and those are below average: 96 percent of comps had a negative career BPM and one player was in 14
   percent of all lists. So each side is put on its own scale first: the projection as a z-score among the
   projections of college players who reached the NBA, each pro as a z-score within the pool. A soft position
   term (1 = point guard, 5 = center) keeps guards with guards. Pros who sit near many projections ("hubs", a
   known nearest-neighbor problem in many dimensions) are discounted the way CSLS does it for word translation:
   each pro's distance gets back half his mean distance to his 10 nearest projections.

The metric is validated: for held-out classes, the average actual NBA profile of a player's five comps (chosen
from earlier classes) should predict his real NBA profile. We compare against comps chosen on raw college stats.
"Plays like" is checked the same way: where does a held-out player's own NBA career rank among the pool?
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import WOMENS
from .prospects import FEATURES, OFFSET, WINDOW

# WNBA pages on basketball-reference have no DRB%/BPM: total rebound rate and Win Shares per 40 stand in
NBA_DIMS = ["usg_pct", "ts_pct", "tpar", "ftr", "orb_pct", "drb_pct", "ast_pct", "stl_pct", "blk_pct", "tov_pct", "bpm"]
if WOMENS:
    NBA_DIMS = [{"drb_pct": "trb_pct", "bpm": "ws_per_40"}.get(d, d) for d in NBA_DIMS]
REL = [f"rel_{d}" for d in NBA_DIMS]                                     # the same rates, minus the league average
STYLE_DIMS = [d for d in NBA_DIMS if d not in ("bpm", "ws_per_40")]      # "plays like" leaves level out
DIM_LABELS = {"usg_pct": "Usage", "ts_pct": "True shooting", "tpar": "3PA rate", "ftr": "FT rate", "orb_pct": "Off. reb%",
              "drb_pct": "Def. reb%", "ast_pct": "Assist%", "stl_pct": "Steal%", "blk_pct": "Block%", "tov_pct": "Turnover%",
              "bpm": "BPM", "trb_pct": "Total reb%", "ws_per_40": "WS / 40"}
LINE = ["pts", "trb", "ast", "stl", "blk", "fg3_pct", "fg3a", "mpg"]
MIN_NBA_MP = 250 if WOMENS else 500       # early-career minutes needed for a usable pro profile (WNBA seasons are ~40 games)
POOL_MP = 1000 if WOMENS else 2000        # pro profile pool (the projected profile's percentiles)
STYLE_MP = 2000 if WOMENS else 5000       # "plays like" pool: established pros with a settled, recognizable game
VALIDATE_FIRST = 2021 if WOMENS else 2013
# position on one scale, 1 = point guard to 5 = center: basketball-reference's listing and Torvik's role
POS_NUM = {"PG": 1.0, "SG": 2.0, "SF": 3.0, "PF": 4.0, "C": 5.0, "G": 1.5, "GF": 2.5, "F": 3.5, "FC": 4.5}
ROLE_NUM = {"Pure PG": 1.0, "Scoring PG": 1.25, "Combo G": 1.5, "Wing G": 2.25, "Wing F": 3.0, "Stretch 4": 3.75,
            "PF/C": 4.25, "C": 5.0}
POS_W = 0.25   # "plays like" distance added per squared step of position (validated; a hard guard/wing/big split hurt)
HUB_K, HUB_W = 10, 0.5  # hub discount: half the mean distance from a pro to his 10 nearest projections (validated)
RAW_COLS = ["age", "ht", "r_bpm", "r_obpm", "r_dbpm", "r_usg", "r_ts", "r_ast_pct", "r_to_pct", "r_blk_pct", "r_stl_pct",
            "r_tpa40", "r_drb_pct", "r_orb_pct", "r_ftr", "rec"]
if WOMENS:
    RAW_COLS = [c for c in RAW_COLS if c not in ("age", "rec")]


def _pos_num(pos) -> float:
    """basketball-reference position on the 1-5 scale; a dual listing ("SF-PF", "G-F") is the midpoint."""
    v = [POS_NUM[t] for t in str(pos or "").split("-") if t in POS_NUM]
    return float(np.mean(v)) if v else np.nan


def _wavg(df: pd.DataFrame, cols, w="mp") -> pd.DataFrame:
    ww = df[w].clip(lower=0)
    out = {}
    for c in cols:
        v = df[c]
        m = v.notna() & (ww > 0)
        out[c] = float(np.average(v[m], weights=ww[m])) if m.any() else np.nan
    return pd.Series(out)


def league_avg(nba: pd.DataFrame) -> pd.DataFrame:
    """Each season's league average of every NBA_DIMS rate, minutes-weighted (one row per season)."""
    w = nba["mp"].clip(lower=0)
    out = {}
    for d in NBA_DIMS:
        v = nba[d] if d in nba else pd.Series(np.nan, index=nba.index)
        ok = v.notna() & (w > 0)
        out[d] = (v * w).where(ok).groupby(nba["season"]).sum(min_count=1) / w.where(ok).groupby(nba["season"]).sum(min_count=1)
    return pd.DataFrame(out)


def league_relative(nba: pd.DataFrame) -> pd.DataFrame:
    """Pro seasons with rel_<dim> = rate minus that season's league average, and posn = position on the 1-5 scale."""
    n = nba.copy()
    for c in NBA_DIMS + LINE:
        if c not in n:
            n[c] = np.nan
    lg = league_avg(n)
    for d in NBA_DIMS:
        n[f"rel_{d}"] = n[d] - n["season"].map(lg[d])
    n["posn"] = n["pos"].map(_pos_num)
    return n


def season_means(T: pd.DataFrame) -> pd.DataFrame:
    """Every feature's D-I average by season (players with 10+ minutes a game): the baseline each season is read against."""
    return T[T["mpg"].fillna(0) >= 10].groupby("season")[FEATURES].mean()


def era_center(X: pd.DataFrame, means: pd.DataFrame) -> pd.DataFrame:
    """FEATURES minus their season's D-I average (a season missing from ``means`` uses the average season)."""
    mu = means.reindex(X["season"].to_numpy()).fillna(means.mean())
    return pd.DataFrame(X[FEATURES].to_numpy(float) - mu.to_numpy(float), index=X.index, columns=FEATURES)


def nba_profiles(nba: pd.DataFrame, link: pd.DataFrame, last: pd.Series):
    """(a) first-WINDOW-season NBA profile for every matched college player; (b) whole-span profile of every NBA
    player with POOL_MP+ minutes (the "plays like" pool is the STYLE_MP+ part of it). Rates come raw (NBA_DIMS) and
    league-relative (REL); the comps use REL."""
    n = league_relative(nba)
    cols = NBA_DIMS + REL + LINE + ["posn"]
    # (a) early-career profile of college players
    o = link.merge(last.rename("last").reset_index(), on="pid").merge(n, on="bbref_id")
    o = o[(o["season"] >= o["last"] + OFFSET) & (o["season"] < o["last"] + OFFSET + WINDOW) & (o["mp"] > 0)]
    early = o.groupby("pid").apply(lambda d: pd.concat([_wavg(d, cols),
                                                        pd.Series({"nba_mp": d["mp"].sum(), "nba_ws": d["ws"].sum(),
                                                                   "nba_seasons": d["season"].nunique(),
                                                                   "pos": d.sort_values("mp")["pos"].iloc[-1]})]),
                                   include_groups=False)
    early = early[early["nba_mp"] >= MIN_NBA_MP]
    # (b) every NBA player's profile across all seasons in the data
    g = n[n["mp"] > 0].groupby("bbref_id")
    car = g.apply(lambda d: pd.concat([_wavg(d, cols),
                                       pd.Series({"name": d["name"].iloc[-1], "mp": d["mp"].sum(), "ws": d["ws"].sum(),
                                                  "from": int(d["season"].min()), "to": int(d["season"].max()),
                                                  "pos": d.sort_values("mp")["pos"].iloc[-1]})]), include_groups=False)
    car = car[car["mp"] >= POOL_MP]
    return early, car


class Translator:
    """College features -> standardized NBA profile (multi-output ridge). With ``means`` (season_means), every
    feature is read against its own season first."""

    def __init__(self, alpha: float = 30.0, means: pd.DataFrame | None = None):
        self.alpha, self.means = alpha, means

    def _x(self, X: pd.DataFrame) -> pd.DataFrame:
        return X[FEATURES] if self.means is None else era_center(X, self.means)

    def fit(self, X: pd.DataFrame, Y: pd.DataFrame):
        from sklearn.impute import SimpleImputer
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        self.ymu, self.ysd = Y.mean(), Y.std().replace(0, 1)
        Z = ((Y - self.ymu) / self.ysd).fillna(0.0)
        self.m = make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=self.alpha)).fit(self._x(X), Z)
        return self

    def predict_z(self, X: pd.DataFrame) -> np.ndarray:
        return self.m.predict(self._x(X))

    def to_raw(self, Z: np.ndarray) -> pd.DataFrame:
        return pd.DataFrame(Z * self.ysd.to_numpy() + self.ymu.to_numpy(), columns=NBA_DIMS)


def _r2(y, p):
    y, p = np.asarray(y, float), np.asarray(p, float)
    m = ~np.isnan(y)
    return float(1 - np.sum((y[m] - p[m]) ** 2) / np.sum((y[m] - y[m].mean()) ** 2)) if m.sum() > 5 else np.nan


def _final_rows(T, early):
    """Final college season of every player with an early NBA profile (training rows for translation); targets
    y_<dim> are the league-relative rates."""
    F = T[T["final"] & T["pid"].isin(early.index)].copy()
    return F.join(early[REL].set_axis([f"y_{d}" for d in NBA_DIMS], axis=1), on="pid")


class StyleSpace:
    """"Plays like" matching. The projection is a z-score among the projections of college players who reached
    the NBA (``F``, the translator's training rows), each pro a z-score within the pool, on STYLE_DIMS only.
    Each pro's hub discount is HUB_W times his mean distance to his HUB_K nearest projections of ``F``."""

    def __init__(self, tm: Translator, F: pd.DataFrame, pool: pd.DataFrame):
        self.idx = [NBA_DIMS.index(d) for d in STYLE_DIMS]
        fz = tm.predict_z(F)[:, self.idx]
        self.mu, self.sd = fz.mean(0), fz.std(0)
        P = pool[[f"rel_{d}" for d in STYLE_DIMS]]
        self.pool = pool
        self.cz = ((P - P.mean()) / P.std().replace(0, 1)).fillna(0.0).to_numpy()
        self.posn = pool["posn"].to_numpy(float)
        ref = (fz - self.mu) / self.sd
        D = np.sqrt(((self.cz[:, None, :] - ref[None, :, :]) ** 2).sum(2))
        k = min(HUB_K, D.shape[1])
        self.hub = HUB_W * np.sort(D, axis=1)[:, :k].mean(1)

    def query(self, z: np.ndarray) -> np.ndarray:
        """Projected z (translator scale, every NBA_DIMS column) -> style z, rows like ``z``."""
        return (np.atleast_2d(z)[:, self.idx] - self.mu) / self.sd

    def dist(self, q: np.ndarray, role) -> np.ndarray:
        """Distance from one style query to every pool player: style less the hub discount, plus the position gap
        when the role is known."""
        d = np.sqrt(((self.cz - q) ** 2).sum(1)) - self.hub
        rp = ROLE_NUM.get(role) if isinstance(role, str) else None
        if rp is not None:
            d = d + POS_W * np.nan_to_num((self.posn - rp) ** 2)
        return d


def validate(T, early, car=None, first=VALIDATE_FIRST, weights: np.ndarray | None = None,
             ht_sd: float | None = None) -> dict:
    """Forward-chained by class: translation R^2 per NBA dimension, comps quality (learned vs raw metric), and,
    with ``car``, how "plays like" ranks each held-out player's own NBA career among the style pool.
    ``weights``: per-dimension weights for the learned comp distance (the live R^2 weights); 1 if None."""
    means = season_means(T)
    F = _final_rows(T, early)
    Ycols = [f"y_{d}" for d in NBA_DIMS]
    pool = car[car["mp"] >= STYLE_MP] if car is not None else None
    preds, rows, ranks = [], [], []
    for Y in range(first, int(F["season"].max()) + 1):
        tr, te = F[F["season"] < Y], F[F["season"] == Y]
        if len(te) < 5 or len(tr) < (40 if WOMENS else 100):
            continue
        tm = Translator(means=means).fit(tr, tr[Ycols].set_axis(NBA_DIMS, axis=1))
        pz = tm.predict_z(te)
        preds.append(pd.DataFrame(tm.to_raw(pz).to_numpy(), index=te.index, columns=NBA_DIMS))
        # comps: 5 nearest earlier-class NBA players, learned space vs raw standardized college stats
        zt = tm.predict_z(tr)
        w = np.ones(len(NBA_DIMS)) if weights is None else weights
        for name, A, B in (("learned", zt, pz),
                           ("raw", *_raw_space(era_center(tr, means), era_center(te, means)))):
            for i, b in enumerate(B):
                d2 = (((A - b) * (w if name == "learned" else 1)) ** 2).sum(1)
                if name == "learned" and ht_sd:
                    d2 = d2 + np.nan_to_num(((tr["ht"].to_numpy() - te["ht"].iloc[i]) / ht_sd) ** 2)
                d = np.sqrt(d2)
                nn = np.argsort(d)[:5]
                rows.append({"metric": name, "idx": te.index[i], **{f"c_{k}": tr[f"y_{k}"].iloc[nn].mean() for k in NBA_DIMS}})
        # plays like: rank of the player's own career among the pool (pool players only)
        if pool is not None and "bbref_id" in te:
            sp = StyleSpace(tm, tr, pool)
            q = sp.query(pz)
            for i in np.flatnonzero(te["bbref_id"].isin(pool.index).to_numpy()):
                order = np.argsort(sp.dist(q[i], te["role"].iat[i] if "role" in te else None))
                ranks.append(int(np.flatnonzero(pool.index[order] == te["bbref_id"].iat[i])[0]))
    P = pd.concat(preds)
    r2 = {k: _r2(F.loc[P.index, f"y_{k}"], P[k]) for k in NBA_DIMS}
    C = pd.DataFrame(rows)
    comp_r2 = {}
    for name, g in C.groupby("metric"):
        g = g.set_index("idx")
        comp_r2[name] = {k: _r2(F.loc[g.index, f"y_{k}"], g[f"c_{k}"]) for k in NBA_DIMS}
    out = {"translation_r2": r2, "comp_r2": comp_r2, "n_players": int(len(P)),
           "classes": [int(F.loc[P.index, "season"].min()), int(F.loc[P.index, "season"].max())]}
    if ranks:
        rk = np.array(ranks)
        out["plays_like"] = {"n": int(len(rk)), "pool": int(len(pool)), "median_rank": float(np.median(rk) + 1),
                             "top5": float(np.mean(rk < 5)), "top25": float(np.mean(rk < 25))}
    return out


def _raw_space(tr, te):
    mu, sd = tr[RAW_COLS].mean(), tr[RAW_COLS].std().replace(0, 1)
    return ((tr[RAW_COLS] - mu) / sd).fillna(0).to_numpy(), ((te[RAW_COLS] - mu) / sd).fillna(0).to_numpy()


HT_SD = 4.0  # inches of height difference that cost as much as one SD of projected NBA profile (validated)


def _line(r) -> dict:
    return {k: (None if pd.isna(r.get(k)) else round(float(r.get(k)), 3 if k == "fg3_pct" else 1)) for k in LINE}


def build(T, early, car, prospects: pd.DataFrame, k_college=5, k_style=5, k_rate=25,
          league_now: pd.Series | None = None) -> list[dict]:
    """Comps for each prospect row (same index order). ``league_now``: this season's NBA league averages
    (league_avg), which turn the league-relative projection back into raw rates."""
    means = season_means(T)
    F = _final_rows(T, early)
    Ycols = [f"y_{d}" for d in NBA_DIMS]
    tm = Translator(means=means).fit(F, F[Ycols].set_axis(NBA_DIMS, axis=1))
    w = np.ones(len(NBA_DIMS))  # equal weights validated better than R^2 weights (see module docstring)
    # historical pool: every college player-season of a finished career (classes with an NBA window started)
    H = T[(T["last"] < prospects["season"].max()) & (T["mpg"].fillna(0) >= 10) & (T["age"].notna() | WOMENS)].copy()
    H["nba"] = H["pid"].isin(early.index)
    Hz = tm.predict_z(H)
    Pz = tm.predict_z(prospects)
    proj = tm.to_raw(Pz)  # league-relative
    style = StyleSpace(tm, F, car[car["mp"] >= STYLE_MP])
    Sq = style.query(Pz)
    ht_sd = HT_SD
    out = []
    for i, (idx, p) in enumerate(prospects.iterrows()):
        same = (H["cls_n"] == p["cls_n"]) & (((H["age"] - p["age"]).abs() <= 1.5) | WOMENS)  # no free birth dates for women
        cand = np.flatnonzero(same.to_numpy())
        d = np.sqrt((((Hz[cand] - Pz[i]) * w) ** 2).sum(1) + ((H["ht"].to_numpy()[cand] - p["ht"]) / ht_sd) ** 2
                    if not np.isnan(p["ht"]) else (((Hz[cand] - Pz[i]) * w) ** 2).sum(1))
        d = np.nan_to_num(d, nan=1e9)
        order = cand[np.argsort(d)]
        dsort = np.sort(d)
        # hit rate only over finished careers (complete NBA window), so recent players don't read as misses
        mature = H["mature"].fillna(False).astype(bool).to_numpy()[order]
        near = H.iloc[order[mature][:k_rate]]
        rate = {"n": int(len(near)), "nba": float(near["nba"].mean()) if len(near) else None,
                "success": float(near["success"].fillna(False).astype(bool).mean()) if len(near) else None}
        nba_only = [j for j in order if H["nba"].iat[j]]
        seen, comps = set(), []
        scale = float(np.median(dsort[:k_rate])) if len(dsort) else 1.0
        for j in nba_only:
            h = H.iloc[j]
            if h["pid"] in seen or h["pid"] == p["pid"]:
                continue
            seen.add(h["pid"])
            e = early.loc[h["pid"]]
            dh = 0.0 if np.isnan(p["ht"]) or np.isnan(h["ht"]) else ((h["ht"] - p["ht"]) / ht_sd) ** 2
            dj = float(np.sqrt((((Hz[j] - Pz[i]) * w) ** 2).sum() + dh))
            comps.append({"name": h["player"], "season": int(h["season"]), "team": h["team"], "cls": h["cls"],
                          "pick": None if pd.isna(h["pick"]) else int(h["pick"]), "ws": round(float(e["nba_ws"]), 1),
                          "seasons": int(e["nba_seasons"]), "done": bool(h["mature"]) if pd.notna(h["mature"]) else False,
                          "pos": e["pos"], "line": _line(e),
                          "sim": round(100 * float(np.exp(-0.5 * (dj / max(scale, 1e-6)) ** 2)), 0)})
            if len(comps) >= k_college:
                break
        # plays like: established pros whose actual style is closest to this projected one
        sty = []
        for j in np.argsort(style.dist(Sq[i], p.get("role")))[:k_style]:
            c = style.pool.iloc[j]
            sty.append({"name": c["name"], "pos": c["pos"], "years": f"{int(c['from'])}–{int(c['to'])}", "ws": round(float(c["ws"]), 1),
                        "bpm": None if pd.isna(c.get("bpm")) else round(float(c["bpm"]), 1),
                        "ws_per_40": None if pd.isna(c.get("ws_per_40")) else round(float(c["ws_per_40"]), 3), "line": _line(c)})
        rel = proj.iloc[i]
        pct = {k: (None if pd.isna(v) else round(float((car[f"rel_{k}"] < v).mean()), 3)) for k, v in rel.items()}
        raw = rel + (league_now.reindex(NBA_DIMS).fillna(0.0).to_numpy() if league_now is not None else 0.0)
        out.append({"college": comps, "style": sty, "rate": rate,
                    "proj": {k: (None if pd.isna(v) else round(float(v), 3)) for k, v in raw.items()}, "proj_pct": pct})
    return out
