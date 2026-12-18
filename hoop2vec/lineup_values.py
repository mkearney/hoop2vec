"""Men's college player values from lineups, for returning players' preseason priors.

T-Rank's box plus/minus weights each box-score stat by a fixed formula. Here the weights come from the lineups
themselves, the way SBPM and our NBA values are built: lineup RAPM over a three-season window (each player's effect
on points per possession while on the floor, opponent-adjusted), then a ridge regression of RAPM on each player's
per-possession box score, height, and play-by-play shot inputs (attempts at the rim, from mid-range, and from three,
unassisted makes, and dunks). The shot inputs are our addition: they separate players who create their own shots
from those who finish others' work, and they raise the share of RAPM the box model explains from 31 to 34 percent on
offense and from 18 to 22 percent on defense.

In research/cooper/lineup_values.py, these values predicted the next season's lineup results better than T-Rank's
in all nine seasons from 2017-18 to 2025-26. Each season's values come from a box model fit on that season and the
two before it, and are put on T-Rank's scale (minute-weighted mean and spread, offense and defense separately) so
the prior's other weights still apply. Play-by-play starts in 2014-15; earlier seasons keep T-Rank's values.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import memo
from . import rapm as RP
from .config import ARTIFACTS, HIST, PROC, current_season

WINDOW = 3
H = 1.5          # home edge per side in the RAPM rows (pts/100), as rapm.fit_rapm
ALPHA = 50.0     # ridge penalty of the box model
MIN_RAPM_POSS = 500
SHOT = ["rim_a", "mid_a", "three_a", "unast_m", "dunk_m"]
FEATS = [f"r_{c}" for c in RP.BOX] + ["ht", "r_ast_ht"] + [f"r_{c}" for c in SHOT]


def _stints(season: int, id2team: dict, conf: pd.DataFrame) -> pd.DataFrame:
    d = PROC / "pbp" / str(season)
    L = pd.read_parquet(d / "lineups.parquet")
    g = pd.read_parquet(d / "games.parquet", columns=["game_id", "home_id", "away_id", "neutral"])
    for c in ("game_id", "home_id", "away_id"):
        g[c] = g[c].astype(str)
    L["game_id"], L["team_id"] = L["game_id"].astype(str), L["team_id"].astype(str)
    L = L.merge(g, on="game_id")
    opp = np.where(L["team_id"] == L["home_id"], L["away_id"], L["home_id"])
    L["home"] = np.where(L["neutral"].fillna(False).astype(bool), 0.0, np.where(L["team_id"] == L["home_id"], 1.0, -1.0))
    c = conf[conf["season"] == season].drop_duplicates("team").set_index("team")
    mu = c["t_adjoe"].mean()
    on = pd.Series(opp).map(id2team)
    L["mu"] = mu
    L["opp_o"] = (on.map(c["t_adjoe"]) - mu).to_numpy()  # opponents' season ratings (a completed season's)
    L["opp_d"] = (on.map(c["t_adjde"]) - mu).to_numpy()
    L = L.dropna(subset=["opp_o", "opp_d"])
    return L[(L["off_poss"] + L["def_poss"]) > 0]


def _player_totals(season: int) -> pd.DataFrame:
    p = pd.read_parquet(PROC / "pbp" / str(season) / "player_games.parquet")
    p = p.rename(columns={"oreb": "orb", "dreb": "drb"})
    p["athlete_id"], p["team_id"] = p["athlete_id"].astype(str), p["team_id"].astype(str)
    p["on_poss"] = (p["p_on_off_poss"].fillna(0) + p["p_on_def_poss"].fillna(0)) / 2

    def f(c):
        return p[c].fillna(0) if c in p else 0.0
    p["rim_a"] = f("p_rim_a")
    p["mid_a"] = f("p_smid_a") + f("p_lmid_a")
    p["three_a"] = f("p_c3_a") + f("p_ab3_a")
    p["unast_m"] = f("p_rim_unast") + f("p_smid_unast") + f("p_lmid_unast") + f("p_c3_unast") + f("p_ab3_unast")
    p["dunk_m"] = f("p_dunk_m")
    return p.groupby("athlete_id").agg(**{c: (c, "sum") for c in RP.BOX + SHOT}, poss=("on_poss", "sum"),
                                       team_id=("team_id", "last"), name=("name", "last"))


def _rates(t: pd.DataFrame, heights: dict) -> pd.DataFrame:
    a = t.copy()
    for c in RP.BOX + SHOT:
        a[f"r_{c}"] = 100 * a[c] / a["poss"].clip(lower=1)
    a["inches"] = a.index.map(heights)
    return a


def _design(a: pd.DataFrame, ht_mu: float) -> pd.DataFrame:
    X = a[[f"r_{c}" for c in RP.BOX + SHOT]].copy()
    X["ht"] = (a["inches"] - ht_mu).fillna(0)
    X["r_ast_ht"] = a["r_ast"] * X["ht"]
    return X[FEATS]


def _fit_box(R: pd.DataFrame, A: pd.DataFrame) -> dict:
    from sklearn.linear_model import Ridge
    D = A.join(R[["o", "d"]], how="inner")
    D = D[D["poss"] >= MIN_RAPM_POSS]
    ht_mu = float(np.average(D["inches"].fillna(D["inches"].median()), weights=D["poss"]))
    X = _design(D, ht_mu)
    mu, sd = X.mean(), X.std().replace(0, 1)
    out = {"ht_mu": ht_mu, "mu": mu, "sd": sd}
    for k in ("o", "d"):
        out[k] = Ridge(alpha=ALPHA).fit((X - mu) / sd, D[k], sample_weight=D["poss"])
    return out


def _calibrate(v: pd.Series, ref: pd.Series, w: pd.Series) -> pd.Series:
    """v on ref's scale: same weighted mean and spread over the players that have both."""
    ok = v.notna() & ref.notna() & (w > 0)
    if ok.sum() < 200:
        return v * np.nan
    ww = w[ok]
    mv, mr = np.average(v[ok], weights=ww), np.average(ref[ok], weights=ww)
    sv = np.sqrt(np.average((v[ok] - mv) ** 2, weights=ww))
    sr = np.sqrt(np.average((ref[ok] - mr) ** 2, weights=ww))
    return mr + (v - mv) * sr / max(sv, 1e-9)


def _heights(ps: pd.DataFrame, a2p: dict) -> dict:
    """ESPN athlete id -> height in inches (the player's median listed height across seasons)."""
    if "ht" not in ps:
        return {}

    def inch(h):
        try:
            f, i = str(h).split("-")
            return int(f) * 12 + int(i)
        except ValueError:
            return np.nan
    hp = ps.assign(inch=ps["ht"].map(inch)).dropna(subset=["inch"]).groupby("pid")["inch"].median()
    return {a: hp.get(p, np.nan) for a, p in a2p.items()}


def _names(tot: dict, id2team: dict) -> pd.DataFrame:
    n = pd.concat([t.reset_index()[["athlete_id", "team_id", "name"]].assign(season=s) for s, t in tot.items()])
    n["team"] = n["team_id"].map(id2team)
    return n.dropna(subset=["team"])


def _season_box(span: list, ps: pd.DataFrame, conf: pd.DataFrame, id2team: dict) -> dict:
    """The box model fit to lineup RAPM over the completed seasons in ``span``."""
    from .careers import match_espn
    tot = {s: _player_totals(s) for s in span}
    hmap = _heights(ps, match_espn(_names(tot, id2team), ps))
    R = RP.fit_rapm(pd.concat([_stints(s, id2team, conf) for s in span], ignore_index=True), h=H)
    Aw = pd.concat(tot.values()).groupby(level=0)[RP.BOX + SHOT + ["poss"]].sum()
    return _fit_box(R, _rates(Aw, hmap))


def current_values(season: int, ps: pd.DataFrame, conf: pd.DataFrame) -> pd.DataFrame:
    """(pid, l_obpm, l_dbpm, l_poss) for a season in progress: this season's box score and shot inputs, weighted by
    the box model fit on the WINDOW completed seasons before it, with T-Rank's spread for this season and centered
    on the minute-weighted average player. These are the site's men's player values (players.display_values);
    forecasts keep box plus/minus."""
    from .careers import match_espn
    empty = pd.DataFrame(columns=["pid", "l_obpm", "l_dbpm", "l_poss"])
    span = [s for s in range(season - WINDOW, season) if (PROC / "pbp" / str(s) / "lineups.parquet").exists()]
    if not span or not (PROC / "pbp" / str(season) / "player_games.parquet").exists():
        return empty
    cw = pd.read_csv(ARTIFACTS / "crosswalk.csv", dtype={"espn_id": str})
    id2team = dict(zip(cw["espn_id"], cw["team"]))
    old, oc = ps[ps["season"].isin(span)], conf[conf["season"].isin(span)]
    box = memo.cached("lineup-box", (span, old, oc, WINDOW, ALPHA, FEATS, H, MIN_RAPM_POSS),
                      lambda: _season_box(span, old, oc, id2team))
    tot = _player_totals(season)
    names = _names({season: tot}, id2team)
    a2p = match_espn(names, ps[ps["season"] == season])
    A = _rates(tot, _heights(ps, a2p))
    X = (_design(A, box["ht_mu"]) - box["mu"]) / box["sd"]
    v = pd.DataFrame({"o": box["o"].predict(X), "d": box["d"].predict(X), "poss": A["poss"]}, index=A.index)
    v["pid"] = v.index.map(a2p)
    v = v.dropna(subset=["pid"]).sort_values("poss").drop_duplicates("pid", keep="last").set_index("pid")
    p = ps[ps["season"] == season].assign(
        mins=lambda d: pd.to_numeric(d["mpg"], errors="coerce") * pd.to_numeric(d["gp"], errors="coerce"))
    p = p.assign(pid=pd.to_numeric(p["pid"], errors="coerce")).dropna(subset=["pid"])
    p = p.sort_values("mins").drop_duplicates("pid", keep="last").set_index("pid")
    w = p["mins"].reindex(v.index).fillna(0)
    l_o = _calibrate(v["o"], pd.to_numeric(p["obpm"], errors="coerce").reindex(v.index), w)
    l_d = _calibrate(v["d"], pd.to_numeric(p["dbpm"], errors="coerce").reindex(v.index), w)
    if l_o.isna().all():
        return empty
    ok = l_o.notna() & l_d.notna() & (w > 0)
    l_o = l_o - np.average(l_o[ok], weights=w[ok])  # 0 = the average D-I player, weighted by minutes
    l_d = l_d - np.average(l_d[ok], weights=w[ok])
    return pd.DataFrame({"pid": v.index.astype(int), "l_obpm": l_o.to_numpy(), "l_dbpm": l_d.to_numpy(),
                         "l_poss": v["poss"].to_numpy()})


def season_values(ps: pd.DataFrame, conf: pd.DataFrame, seasons) -> pd.DataFrame:
    """(season, pid, l_obpm, l_dbpm, l_bpm, l_poss) for completed seasons with play-by-play lineups."""
    from .careers import match_espn
    have = [s for s in seasons if (PROC / "pbp" / str(s) / "lineups.parquet").exists()]
    if not have:
        return pd.DataFrame(columns=["season", "pid", "l_obpm", "l_dbpm", "l_bpm", "l_poss"])
    return memo.cached("lineup-values", (sorted(have), ps, conf, WINDOW, ALPHA, FEATS),
                       lambda: _season_values(ps, conf, have, match_espn))


def _season_values(ps, conf, have, match_espn) -> pd.DataFrame:
    cw = pd.read_csv(ARTIFACTS / "crosswalk.csv", dtype={"espn_id": str})
    id2team = dict(zip(cw["espn_id"], cw["team"]))
    tot = {s: _player_totals(s) for s in have}
    names = pd.concat([t.reset_index()[["athlete_id", "team_id", "name"]].assign(season=s) for s, t in tot.items()])
    names["team"] = names["team_id"].map(id2team)
    a2p = match_espn(names.dropna(subset=["team"]), ps)
    psn = ps.assign(mins=pd.to_numeric(ps["mpg"], errors="coerce") * pd.to_numeric(ps["gp"], errors="coerce"))
    hmap = _heights(psn, a2p)
    st = {s: _stints(s, id2team, conf) for s in have}
    out = []
    for S in have:
        span = [s for s in range(S - WINDOW + 1, S + 1) if s in st]
        R = RP.fit_rapm(pd.concat([st[s] for s in span], ignore_index=True), h=H)
        Aw = pd.concat([tot[s] for s in span]).groupby(level=0)[RP.BOX + SHOT + ["poss"]].sum()
        box = _fit_box(R, _rates(Aw, hmap))
        A = _rates(tot[S], hmap)
        X = (_design(A, box["ht_mu"]) - box["mu"]) / box["sd"]
        v = pd.DataFrame({"o": box["o"].predict(X), "d": box["d"].predict(X), "poss": A["poss"]}, index=A.index)
        v["pid"] = v.index.map(a2p)
        v = v.dropna(subset=["pid"]).sort_values("poss").drop_duplicates("pid", keep="last")
        p = psn[psn["season"] == S].sort_values("mins").drop_duplicates("pid", keep="last").set_index("pid")
        v = v.set_index("pid")
        ref_o = pd.to_numeric(p["obpm"], errors="coerce").reindex(v.index)
        ref_d = pd.to_numeric(p["dbpm"], errors="coerce").reindex(v.index)
        w = p["mins"].reindex(v.index).fillna(0)
        l_o, l_d = _calibrate(v["o"], ref_o, w), _calibrate(v["d"], ref_d, w)
        out.append(pd.DataFrame({"season": S, "pid": v.index.astype(int), "l_obpm": l_o.to_numpy(),
                                 "l_dbpm": l_d.to_numpy(), "l_poss": v["poss"].to_numpy()}))
        print(f"  lineup values {S}: {len(v):,} players, window {span[0]}-{span[-1]}", flush=True)
    d = pd.concat(out, ignore_index=True).dropna(subset=["l_obpm", "l_dbpm"])
    d["l_bpm"] = d["l_obpm"] + d["l_dbpm"]
    return d


HIST_FILE = HIST / "lineup_values.parquet"


def save_history():
    """Completed seasons' lineup-fitted values -> history/mens/lineup_values.parquet, for the site's career lines
    (careers.py), so the daily job never refits a dozen seasons of lineups. ``python -m hoop2vec lineup-values``."""
    from . import features as F
    from . import players as PL
    seasons = list(range(2015, current_season()))
    d = season_values(PL.load_player_seasons(seasons, refresh_current=False), F.conferences(seasons), seasons)
    d = d.assign(season=d["season"].astype("int16"), pid=d["pid"].astype("int32"))
    for c in ("l_obpm", "l_dbpm", "l_bpm", "l_poss"):
        d[c] = d[c].astype("float32")
    HIST_FILE.parent.mkdir(parents=True, exist_ok=True)
    d.to_parquet(HIST_FILE, index=False)
    print(f"lineup values: {len(d):,} player-seasons, {d['season'].min()}-{d['season'].max()} -> {HIST_FILE}")
