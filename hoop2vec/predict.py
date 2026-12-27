"""Live team state, arbitrary matchup predictions, power ratings, upcoming games."""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import geo
from .config import LEAGUE, POSS_RANGE, current_season, season_start, today
from .features import TEAM_FEATS
from .games import called_off, conf_tourney
from .model import linear as LIN
from .model import train as TR
from .ratings import kalman as KAL

STATE_FEATS = [c for c in TEAM_FEATS if c not in ("rest", "dist", "k_hx")]

# Today's injury list fades for games further out: availability x exp(-days ahead / AVAIL_FADE_DAYS). Players who are
# out today mostly come back. In men's college, an absence the pre-game estimate expects for the next game carries 61
# percent as much into a game a week later, 41 percent two weeks later, and 17 percent a month later (team games since
# 2008-09; a 17-day time constant fits all of it, research/avail_fade.py). Before this, a player out today counted as
# out for every game left on the schedule, March included. Other leagues are untested and keep today's list throughout.
AVAIL_FADE_DAYS = {"mens": 17.0}.get(LEAGUE)


def team_state(snaps: pd.DataFrame, extras: dict, conf: pd.DataFrame, meta: pd.DataFrame,
               season: int | None = None) -> pd.DataFrame:
    season = season or current_season()
    s = snaps[snaps["season"] == season]
    last = s[s["snap"] == s["snap"].max()].set_index("team")
    pf = extras["player_feats"]
    live = pf[(pf["season"] == season) & (pf["gid"] == "__live__")].set_index("team")
    st = last.join(live.drop(columns=["season", "gid"]), how="left")
    st["elo"] = pd.Series(extras["elo_final"]).reindex(st.index)
    eng = extras.get("kalman")
    if eng is not None:  # dynamic ratings as of today (variance grown since each team's last game)
        ks = KAL.state_for_unplayed(eng, st.index, today())
        for c in ("k_o", "k_d", "k_t", "k_sd", "k_h"):
            if c in ks:
                st[c] = ks[c].reindex(st.index)
        st["k_mu"], st["k_mut"] = float(eng.state["mu"]), float(eng.state["mu_t"])
    form = extras["team_form"]
    st["form"] = form.loc[season].reindex(st.index).fillna(0.0) if season in form.index.get_level_values(0) else 0.0
    st = st[st["games"] > 0].copy()  # D-I teams that have played this season
    # impute missing player-layer features (rare data gaps) from efficiency so the net stays in-distribution
    miss = st["roster"].isna()
    if miss.any():
        st.loc[miss, "roster"] = st.loc[miss, "adjem"]
        st.loc[miss, "roster_o"] = st.loc[miss, "eff_o"] - st["mu"].mean()
        st.loc[miss, "roster_d"] = st["mu"].mean() - st.loc[miss, "eff_d"]
        if "lineup" in TEAM_FEATS:
            st.loc[miss, ["lineup", "lineup_o", "lineup_d"]] = st.loc[miss, ["roster", "roster_o", "roster_d"]].to_numpy()
        st.loc[miss, "avail_delta"] = 0.0
        for c in ("height", "experience", "star", "bench", "continuity"):
            st.loc[miss, c] = st[c].median() if st[c].notna().any() else np.nan
    c = conf[conf["season"] == season].drop_duplicates("team").set_index("team")["conf"]
    st["conf"] = c.reindex(st.index)
    m = meta.drop_duplicates("team").set_index("team")
    for col in ("espn_id", "location", "name", "abbr", "color", "alt_color", "logo", "lat", "lon", "city", "state"):
        if col in m.columns:
            st[col] = m[col].reindex(st.index)
    st["season"] = season
    return st


def pair_frame(state: pd.DataFrame, pairs: pd.DataFrame) -> pd.DataFrame:
    """pairs: team_a, team_b, loc (+ optional v_lat, v_lon, is_ncaa, is_conftourney, is_post, day, rest_a, rest_b,
    date). With a game date, today's availability fades for games further out (AVAIL_FADE_DAYS)."""
    p = pairs.copy().reset_index(drop=True)
    season = int(state["season"].iloc[0])
    p["season"] = season
    fade = avail_fade(p["date"]) if "date" in p else 1.0
    for side, col in (("a", "team_a"), ("b", "team_b")):
        sub = state.reindex(p[col])
        for f in STATE_FEATS + (["k_h"] if "k_h" in state else []):
            p[f"{side}_{f}"] = sub[f].to_numpy()
        if f"{side}_avail_delta" in p:
            p[f"{side}_avail_delta"] = p[f"{side}_avail_delta"].to_numpy(float) * fade
        if "k_hx" in TEAM_FEATS:  # the team's own home edge, when it's the home team
            sl = p["loc"].to_numpy(float) * (1 if side == "a" else -1)
            p[f"{side}_k_hx"] = np.where(sl > 0, np.nan_to_num(sub["k_h"].to_numpy(float)), 0.0)
        p[f"{side}_rest"] = p.get(f"rest_{side}", pd.Series(4.0, index=p.index)).fillna(4.0).to_numpy()
        if "v_lat" in p:
            d = geo.haversine_km(sub["lat"].to_numpy(), sub["lon"].to_numpy(), p["v_lat"].to_numpy(),
                                 p["v_lon"].to_numpy())
            d = np.where(np.isnan(d), 800.0, d)
        else:
            d = np.full(len(p), 800.0)
        p[f"{side}_dist"] = np.log1p(d)
        p[f"conf_{side}"] = sub["conf"].to_numpy()
    for c, dflt in (("is_ncaa", False), ("is_conftourney", 0.0), ("is_post", 0.0)):
        if c not in p:
            p[c] = dflt
    if "day" not in p:
        p["day"] = (pd.Timestamp(today()) - pd.Timestamp(season_start(season))).days
    p["same_conf"] = (p["conf_a"] == p["conf_b"]).astype(float)
    p["played"] = False
    if "k_mut" in state:
        p["k_mut"] = float(state["k_mut"].iloc[0])
        p["poss_exp"] = (p["k_mut"] + p["a_k_t"] + p["b_k_t"]).clip(*POSS_RANGE)
        from .model.backtest import k_margin
        p["k_margin"] = k_margin(p)
    return p


def avail_fade(dates) -> np.ndarray | float:
    """How much of today's availability still applies on each game date (1 today and earlier)."""
    if not AVAIL_FADE_DAYS:
        return 1.0
    days = (pd.to_datetime(pd.Series(dates)) - pd.Timestamp(today())).dt.days.clip(lower=0).to_numpy(float)
    return np.exp(-days / AVAIL_FADE_DAYS)


# Margin correction for lopsided games (women's college; pipeline.MARGIN_CAL_LEAGUES). Big favorites beat the blend by
# about 1.5 points in non-conference games and fell 1.1 short in conference games, 30-point spreads and up
# (research/wcbb.md). margin' = b_mu x margin + b_nc x q x nonconf + b_c x q x conf + b_loc x loc, q = margin x |margin| / 30,
# fit on the backtest. q is about 0.3 at 3 points and 30 at 30 points, so close games barely move.
CAL_TERMS = ("mu", "q_nonconf", "q_conf", "loc")


def margin_terms(mu, df: pd.DataFrame) -> np.ndarray:
    mu = np.asarray(mu, float)
    nc = 1.0 - (df["same_conf"].fillna(0).to_numpy(float) if "same_conf" in df else np.zeros(len(mu)))
    q = mu * np.abs(mu) / 30.0
    loc = df["loc"].fillna(0).to_numpy(float) if "loc" in df else np.zeros(len(mu))
    return np.column_stack([mu, q * nc, q * (1 - nc), loc])


def fit_margin_cal(mu, df: pd.DataFrame, y) -> dict:
    b = np.linalg.lstsq(margin_terms(mu, df), np.asarray(y, float), rcond=None)[0]
    return {k: round(float(v), 4) for k, v in zip(CAL_TERMS, b)}


def margin_adjust(mu, df: pd.DataFrame, cal: dict | None):
    if not cal:
        return np.asarray(mu, float)
    return margin_terms(mu, df) @ np.array([cal.get(k, 1.0 if k == "mu" else 0.0) for k in CAL_TERMS])


def blend_predict(bundle: dict, df: pd.DataFrame, row_means: pd.DataFrame | None = None):
    """Final game model: margin blend of the matchup network and the linear game model (weight from backtest).
    ``row_means``: league means to centre each row with (train.season_means_asof for past games; None = the season's).

    Returns (mu, sigma, p, parts) where parts holds the network and linear margins separately."""
    parts = {}
    w = bundle.get("w_net", 1.0)
    mus, sgs = [], []
    if bundle.get("nets") is not None and w > 0:
        models, norm, smeans = bundle["nets"]
        mu, sg, _ = TR.predict_df(models, norm, smeans, df, row_means=row_means)
        parts["net"] = mu
        mus.append((w, mu)); sgs.append((w, sg))
    if bundle.get("linear") is not None and w < 1:
        mu, sg, _ = bundle["linear"].predict(LIN.frame(df))
        parts["linear"] = mu
        mus.append((1 - w, mu)); sgs.append((1 - w, sg))
    mu = sum(a * m for a, m in mus)
    var = sum(a * s ** 2 for a, s in sgs)
    if len(mus) == 2:
        var = var + w * (1 - w) * (mus[0][1] - mus[1][1]) ** 2
    from scipy.stats import norm as N
    sg = np.sqrt(var)
    mu = margin_adjust(mu, df, bundle.get("margin_cal"))
    # sigma is the spread of the final margin; the win probability uses it times the backtest's scale (pipeline.py)
    return mu, sg, N.cdf(mu / (sg * bundle.get("win_scale", 1.0))), parts


def projected_total(df: pd.DataFrame, lg: float) -> pd.Series:
    """Combined score: each side's points per 100 possessions is its adjusted offense plus the other's adjusted defense
    minus the league average ``lg``, times the two teams' average tempo (the Matchups page's formula, in js/model.js).
    It used to be one side's offense and the other's defense, doubled, which ignored the other half of the matchup."""
    tempo = ((df["a_adjt"] + df["b_adjt"]) / 2).fillna(68)
    per100 = (df["a_eff_o"] + df["b_eff_d"] - lg).fillna(lg) + (df["b_eff_o"] + df["a_eff_d"] - lg).fillna(lg)
    return per100 * tempo / 100


def predict_pairs(bundle, state, pairs):
    df = pair_frame(state, pairs).copy()
    mu, sg, pr, parts = blend_predict(bundle, df)
    df["margin"] = mu
    df["sigma"] = sg
    df["p_a"] = pr
    for k, v in parts.items():
        df[f"margin_{k}"] = v
    total = projected_total(df, float(state["mu"].mean()) if "mu" in state else 105.0)
    df["pts_a"] = total / 2 + mu / 2
    df["pts_b"] = total / 2 - mu / 2
    return df


REF_GROUP = 100  # power = margin per 100 possessions vs the top-N teams (tournament-calibre opposition)


def power_ratings(bundle, state: pd.DataFrame) -> pd.DataFrame:
    """Round-robin through the final (blended) game model on a neutral floor.

    power_net = average predicted margin **per 100 possessions** against the top ``REF_GROUP`` teams;
    power = power_net re-centered on the D-I average (0 = average team), so SOS and Power read naturally.
    Per-possession keeps it tempo-neutral (fast teams' point margins are not inflated); the
    strong reference group measures what matters in March instead of how badly a team
    beats the weakest D-I teams.
    """
    teams = state.index.tolist()
    n = len(teams)
    ia, ib = np.triu_indices(n, 1)
    pairs = pd.DataFrame({"team_a": np.array(teams)[ia], "team_b": np.array(teams)[ib], "loc": 0})
    df = predict_pairs(bundle, state, pairs)
    tempo = state["adjt"].fillna(state["adjt"].mean()).to_numpy()
    poss = (tempo[ia] + tempo[ib]) / 2
    M = np.zeros((n, n))
    M100 = np.zeros((n, n))
    P = np.full((n, n), 0.5)
    M[ia, ib] = df["margin"].to_numpy()
    M[ib, ia] = -M[ia, ib]
    M100[ia, ib] = 100 * df["margin"].to_numpy() / poss
    M100[ib, ia] = -M100[ia, ib]
    P[ia, ib] = df["p_a"].to_numpy()
    P[ib, ia] = 1 - P[ia, ib]
    vs_all = M100.sum(1) / (n - 1)
    ref = np.argsort(-vs_all)[: min(REF_GROUP, n - 1)]
    mask = np.zeros((n, n), bool)
    mask[:, ref] = True
    np.fill_diagonal(mask, False)
    out = pd.DataFrame(index=teams)
    out["power_net"] = (M100 * mask).sum(1) / mask.sum(1)
    out["power_all"] = vs_all
    # Power = the final game model's own view (what the forecasts and the bracket use)
    # Re-centered so 0 = an average D-I team: the margin vs a top-100 opponent minus the D-I average of that
    # same quantity. Gaps between teams (and every forecast) are unchanged; ranks are identical.
    out["power"] = out["power_net"] - out["power_net"].mean()
    out["win_vs_avg"] = P.sum(1) / (n - 1)
    from .config import PRO_LEAGUE
    top = np.argsort(-out["power"].to_numpy())[: 8 if PRO_LEAGUE else 25]  # "top 25" in college, "top 8" in the pros
    out["win_vs_top25"] = P[:, top].mean(1)
    out = out.sort_values("power", ascending=False)
    out["rank"] = np.arange(1, n + 1)
    return out, (teams, M, P)


def schedule_rest(games: pd.DataFrame) -> pd.DataFrame:
    """Days since each side's previous game in ``games`` (played or scheduled), counted as features.build counts them,
    added as columns rest_a and rest_b. A team's first game here, or a second game on the same day (a postponed game
    moved to today), gets NaN, which pair_frame reads as an ordinary 4 days."""
    long = pd.concat([games[["date", "team_a"]].set_axis(["date", "team"], axis=1).assign(side="a", row=range(len(games))),
                      games[["date", "team_b"]].set_axis(["date", "team"], axis=1).assign(side="b", row=range(len(games)))])
    long = long.sort_values(["team", "date"], kind="stable")
    d = long.groupby("team")["date"].diff().dt.days
    long["rest"] = d.where(d >= 1).clip(upper=10)
    r = long.pivot(index="row", columns="side", values="rest").reindex(range(len(games)))
    return games.assign(rest_a=r["a"].to_numpy(), rest_b=r["b"].to_numpy())


def upcoming(bundle, state, games: pd.DataFrame, days: int = 7) -> pd.DataFrame:
    t0 = pd.Timestamp(today())
    games = schedule_rest(games[~called_off(games, today())])  # the whole schedule, before the window below
    # unplayed games from yesterday stay in: a late tip-off is still going after midnight Eastern
    g = games[(~games["played"]) & (games["date"] >= t0 - pd.Timedelta(days=1)) & (games["date"] <= t0 + pd.Timedelta(days=days))
              & (games["type"] != "nond1")]
    g = g[g["team_a"].isin(state.index) & g["team_b"].isin(state.index)]
    if g.empty:
        return pd.DataFrame()
    pairs = g[["team_a", "team_b", "loc", "v_lat", "v_lon", "date", "type", "gid", "city", "state", "rest_a", "rest_b"]].copy()
    pairs["is_conftourney"] = conf_tourney(pairs["type"])
    # the same game-type flags features.build gives the training games: is_ncaa marks NCAA tournament games in college
    # and playoff games (round 1 on) in the pros, and is_post covers them too
    ncaa = (g["is_ncaa"].fillna(False).astype(bool).to_numpy() if "is_ncaa" in g else np.zeros(len(g), bool))
    pairs["is_ncaa"] = ncaa
    pairs["is_post"] = ((pairs["type"] == "post").to_numpy() | ncaa).astype(float)
    pairs["day"] = (pairs["date"] - pd.Timestamp(season_start(int(state['season'].iloc[0])))).dt.days
    df = predict_pairs(bundle, state, pairs)
    df["date"] = pairs["date"].to_numpy()
    df["gid"] = pairs["gid"].to_numpy()
    df["city"] = pairs["city"].to_numpy()
    return df
