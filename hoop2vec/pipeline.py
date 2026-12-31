"""End-to-end pipeline: data -> point-in-time features -> (train / backtest) -> identities -> site JSON."""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import pickle
import re
import time

import numpy as np
import pandas as pd

from . import bracket as BR
from . import publicpicks as PP
from . import features as F
from . import games as D
from . import model_cards as MC
from . import phase as PH
from . import players as PL
from . import predict as PR
from . import upsets as UP
from .config import (ARTIFACTS, FIRST_SEASON, FIRST_TRAIN_SEASON, LEAGUE, POSS_RANGE, PROC, SITE_DATA, current_season,
                     season_start, today)
from .model import backtest as BT
from .model import linear as LIN
from .model import train as TR
from .sources import espn
from .sources import injuries as INJ

NET_PATH = ARTIFACTS / "model.pt"
LINEAR_PATH = ARTIFACTS / "linear.json"
BLEND_PATH = ARTIFACTS / "blend.json"


def log(msg):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")


def _clean(v):
    if v is pd.NA or v is pd.NaT or v is None:
        return None
    if isinstance(v, (np.floating, float)):
        return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, (pd.Timestamp, dt.date)):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, np.bool_):
        return bool(v)
    return v


def records(df: pd.DataFrame) -> list[dict]:
    return [{k: _clean(v) for k, v in r.items()} for r in df.to_dict(orient="records")]


def forecast_parts(soon: pd.DataFrame, w_net: float) -> dict:
    """parts.json: what each half of the blend (the matchup network and the linear model) forecasts for the coming
    week's games, from team_a's side and keyed by ESPN event. The site never loads it. market.py saves it with every
    line snapshot, so the live record can test which model's gap from the line carries the edge
    (research/bet_filter.md: in the backtest it's the network's)."""
    cols = [c for c in ("margin_net", "margin_linear") if c in soon]
    games = {}
    for r in (soon.dropna(subset=["eid"]).to_dict(orient="records") if "eid" in soon else []):
        games[str(r["eid"])] = {"a_espn": _clean(r.get("a_espn")), "loc": _clean(r.get("loc")),
                                **{c.removeprefix("margin_"): None if _clean(r[c]) is None else round(float(r[c]), 2)
                                   for c in cols}}
    return {"updated": utcnow(), "w_net": _clean(w_net), "side": "team_a", "games": games}


def write_json(name, obj):
    p = SITE_DATA / name
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w") as f:
        json.dump(obj, f, separators=(",", ":"), default=_clean, allow_nan=False)


def utcnow() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ------------------------------------------------------------------------ stages
def stage_data(refresh=True, refit=False):
    from . import espn_fallback, history
    from . import lines as L
    from .config import ESPN_DATA, LEAGUE
    if ESPN_DATA:
        from . import boxes, espn_data
        cur = current_season()
        from .ingest import ingest_season, season_dir
        from .sources import nba_pbp
        for s in range(FIRST_SEASON, cur):  # a fresh data cache (e.g. CI) needs the completed seasons once
            if not (season_dir(s) / "player_games.parquet").exists():
                log(f"play-by-play + box scores {s} (ESPN, one-time)")
                ingest_season(s)
            if LEAGUE == "nba":         # box scores ESPN has blank or wrong
                nba_pbp.fill(s)
            boxes.repair(s)
        if refresh:
            log("play-by-play + box scores (current season, ESPN)")
            ingest_season(cur)
        boxes.repair(cur)
        log("games, players and conferences (ESPN)")
        out = espn_data.build(refresh=refresh, refit_box=refit)
        lines = L.collect()
        if len(lines):
            L.save(lines)
        return out
    seasons = list(range(FIRST_SEASON, current_season() + 1))
    cur = current_season()
    log("fetching games (Torvik + ESPN)")
    games, meta = D.build(seasons, refresh_current=refresh)
    log("player data (history + Torvik snapshot + ESPN box scores)")
    cw = pd.read_csv(ARTIFACTS / "crosswalk.csv", dtype={"espn_id": str})
    espn_fallback.current_player_games(cur, games, cw)
    pg = PL.load_player_games(seasons, refresh_current=refresh)
    ps = PL.load_player_seasons(seasons, refresh_current=refresh)
    conf = F.conferences(seasons)
    if not espn_fallback.active(cur) and (PROC / f"tv_games_{cur}.parquet").exists():
        # games + player-season table only; the player-game snapshot stays frozen (no json fetches)
        history.save_snapshot(cur, pd.read_parquet(PROC / f"tv_games_{cur}.parquet"), None, ps[ps["season"] == cur])
        log("updated Torvik snapshot (games, player seasons) in history/")
    if refresh:
        from .ingest import ingest_season
        log("play-by-play (current season)")
        try:
            ingest_season(cur)
        except Exception as e:  # identities are optional for the rest of the pipeline
            log(f"  play-by-play ingest failed: {e}")
    lines = L.collect()
    if len(lines):
        L.save(lines)
    return games, meta, pg, ps, conf


def stage_features(games, meta, pg, ps, conf):
    season = current_season()
    cur = pg[pg["season"] == season][["team", "pid", "player"]].drop_duplicates("pid", keep="last")
    rosters = None
    from .config import PRO_LEAGUE
    from .live import in_season
    if PRO_LEAGUE and in_season():  # trades: players count for their new team from the day of the deal
        from .espn_data import rosters as espn_rosters
        rosters = espn_rosters(meta)
        log(f"  rosters: {len(rosters)} players on {rosters['team'].nunique()} teams")
        moved = cur.merge(rosters[["pid", "team"]], on="pid", suffixes=("", "_now"))
        moved = moved[moved["team"] != moved["team_now"]]
        for r in moved.itertuples():
            log(f"  moved: {r.player} ({r.team} -> {r.team_now})")
        # the injury feed lists a traded player under his new team
        cur = cur.merge(rosters[["pid", "team"]].drop_duplicates("pid", keep=False).rename(columns={"team": "now"}),
                        on="pid", how="left")
        cur = cur.assign(team=cur["now"].fillna(cur["team"])).drop(columns="now")
    log("injury report")
    avail, inj_report = INJ.availability(meta, cur, INJ.status_rates(pg), pg)
    log(f"  {len(inj_report)} injury rows, {len(avail)} matched to players")
    log("building point-in-time features")
    feat, snaps, live, extras = F.build(games, pg, ps, conf, availability=avail, rosters=rosters)
    feat.to_parquet(PROC / "features.parquet")
    snaps.to_parquet(PROC / "snapshots.parquet")
    with open(PROC / "live_extras.pkl", "wb") as f:
        pickle.dump((live, extras, inj_report), f)
    return feat, snaps, live, extras, inj_report


def training_rows(feat):
    f = BT.add_derived(feat)
    f = f[(f["season"] >= FIRST_TRAIN_SEASON) & (f["season"] < current_season()) & f["played"] & f["margin"].notna()]
    return BT.training_view(f)


def stage_train(feat, n_models=TR.N_MODELS):
    """Fit both game models on completed seasons only, so this season's tracking is out-of-sample."""
    f = training_rows(feat)
    if TR.LINE_WEIGHT > 0:  # past closing lines as a second training target for the network (never an input)
        from . import lines as L
        la = L.for_games(feat, pd.read_parquet(PROC / "games.parquet"), L.collect())
        f = f.merge(la[["season", "gid", "line_a"]].drop_duplicates(["season", "gid"]), on=["season", "gid"], how="left")
    smeans = TR.season_means(BT.add_derived(feat[feat["season"] >= FIRST_TRAIN_SEASON]))
    log(f"training {n_models} matchup networks on {len(f):,} games")
    models, norm = TR.train_models(f, smeans, n_models=n_models)
    TR.save(models, norm, smeans, NET_PATH)
    log("fitting the linear game model")
    lin = BT.LinearGame().fit(f).m
    LINEAR_PATH.write_text(json.dumps(lin.to_json()))
    with open(ARTIFACTS / "linear.pkl", "wb") as fh:
        pickle.dump(lin, fh)
    MC.stamp("game_models")  # the Method page's "last trained" date
    return models, norm, smeans, lin


MODEL_LABELS = {
    "seed": ("Seed difference", "Seed"), "elo": ("Elo", "Elo"), "efficiency": ("Adjusted efficiency (AdjEM)", "AdjEM"),
    "kalman": ("Dynamic (Kalman) rating", "Kalman"), "linear": ("Linear game model", "Linear"),
    "net_mmai": ("Matchup network, core features", "Net (core)"), "net": ("Matchup network (all features)", "Net"),
    "blend": ("hoop2vec blend", "Blend"),
}


def stage_backtest(feat, seasons=None, n_models=3):
    """Season-ahead backtest of every candidate; picks the blend weight; writes artifacts, which the Method page reads."""
    from . import lines as L
    log("season-ahead backtest")
    # first test season needs a few training seasons before it (women's: train 2020-21 -> test 2022 onward)
    seasons = seasons or list(range(FIRST_TRAIN_SEASON + 2 if FIRST_TRAIN_SEASON >= 2015 else 2012, current_season()))
    games = pd.read_parquet(PROC / "games.parquet")
    la = L.for_games(feat, games, L.collect())
    mm = [c for c in F.TEAM_FEATS if not c.startswith("k_")]
    models = {"elo": lambda: BT.OLSNormal("elo"), "efficiency": lambda: BT.OLSNormal("efficiency"),
              "kalman": lambda: BT.OLSNormal("kalman"), "linear": lambda: BT.LinearGame(),
              "net_mmai": lambda: BT.Net(n_models=n_models, feats=mm), "net": lambda: BT.Net(n_models=n_models)}
    P = BT.run(feat, models, seasons, lines=la)
    w_best, lls, scale, cal = choose_blend(P)
    BLEND_PATH.write_text(json.dumps({"w_net": w_best, "win_scale": scale, **({"margin_cal": cal} if cal else {}),
                                      "grid": {str(k): v for k, v in lls.items()}}, indent=1))
    names = list(models) + ["blend"]
    res = BT.summarize(P, names, ref="linear")
    BT.save(res, P, "backtest")
    save_tables(P, names)
    MC.stamp("game_backtest")
    from . import edge              # what our forecasts say beyond the betting line (edge.py); never a model input
    e = edge.run()
    if "spread" in e:
        log(f"  edge model: spread b {e['spread']['b']:.2f}" + (f" (from {e['spread']['borrowed']})" if e["spread"].get("borrowed") else ""))
    from .config import PRO_LEAGUE
    if PRO_LEAGUE:  # every past playoff series, predicted before game 1 by the season-ahead models
        from . import playoffs as PO
        sb = PO.backtest_series(P, games, names)  # P already holds the honest blend column
        PO.BT_PATH.write_text(json.dumps(sb, indent=1))
        MC.stamp("playoffs_backtest")
        log(f"  series backtest: {sb.get('n', 0)} series")
    log(f"  blend weight on the network: {w_best}")
    return res


BLEND_GRID = np.round(np.arange(0, 1.01, 0.1), 2)


def _best_w(P):
    y = (P["margin"] > 0).to_numpy()
    lls = {}
    for w in BLEND_GRID:
        BT.blend(P, "net", "linear", float(w), "tmp")
        lls[float(w)] = BT.log_loss(y, P["p_tmp"])
    return float(min(lls, key=lls.get)), lls


# Win-probability scale: P(win) = Phi(margin / (scale x sigma)), with sigma still the spread of the final margin.
# Women's college games are lopsided, and blowouts widen the margin's spread without making favorites lose more
# often: 85 percent favorites won about 88 percent of the time. A scale of about 0.9, fit on earlier seasons, cut
# the blend's log loss by 0.0008 on the 2023 to 2026 backtest (research/wcbb.md, 2026-12-13). Men's college's best
# scale is about 1.0 (research/accuracy_plan.md), so the other leagues keep 1.
WIN_SCALE_LEAGUES = ("womens",)
# Leagues whose blended margin gets the lopsided-game correction (predict.margin_adjust), fit the same way.
MARGIN_CAL_LEAGUES = ("womens",)


def _best_scale(mu, sg, y) -> float:
    from scipy.optimize import minimize_scalar
    from scipy.stats import norm as N
    z = np.asarray(mu, float) / np.asarray(sg, float)
    return float(minimize_scalar(lambda s: BT.log_loss(y, N.cdf(z / s)), bounds=(0.7, 1.3), method="bounded").x)


def choose_blend(P):
    """Network weight for the live model (all backtest seasons) and an honest 'blend' column in which every
    season uses only the weight chosen on *earlier* test seasons (0.5 until two seasons are available). In the
    WIN_SCALE_LEAGUES the win-probability scale is chosen the same way (1 until one earlier season is available), and
    in the MARGIN_CAL_LEAGUES so is the margin correction (none until one earlier season is available). Returns the
    weight, its log-loss grid, the scale, and the margin correction (None where it isn't used)."""
    from .config import LEAGUE
    from scipy.stats import norm as N
    scaled, calibrated = LEAGUE in WIN_SCALE_LEAGUES, LEAGUE in MARGIN_CAL_LEAGUES
    raw = np.zeros(len(P)); mu = np.zeros(len(P)); sg = np.zeros(len(P)); p = np.zeros(len(P))
    y = P["margin"].to_numpy(float)
    for S in sorted(P["season"].unique()):
        prev = P[P["season"] < S]
        w = _best_w(prev.copy())[0] if prev["season"].nunique() >= 2 else 0.5
        m = (P["season"] == S).to_numpy()
        sub = P.loc[m].copy()
        BT.blend(sub, "net", "linear", w, "x")
        raw[m], sg[m] = sub["mu_x"], sub["sg_x"]
        before = (P["season"] < S).to_numpy()
        cal = PR.fit_margin_cal(raw[before], P.loc[before], y[before]) if calibrated and before.any() else None
        mu[m] = PR.margin_adjust(raw[m], P.loc[m], cal)
        s = _best_scale(mu[before], sg[before], y[before] > 0) if scaled and before.any() else 1.0
        p[m] = N.cdf(mu[m] / (s * sg[m]))
    P["mu_blend"], P["sg_blend"], P["p_blend"] = mu, sg, p
    w_all, lls = _best_w(P.copy())
    Q = P.copy()
    BT.blend(Q, "net", "linear", w_all, "x")
    cal = PR.fit_margin_cal(Q["mu_x"], Q, y) if calibrated else None
    mu_all = PR.margin_adjust(Q["mu_x"], Q, cal)
    scale = round(_best_scale(mu_all, Q["sg_x"], y > 0), 3) if scaled else 1.0
    return w_all, lls, scale, cal


def save_tables(P, names):
    """What the Method page's full backtest tables need besides the results in backtest.json: the seasons, the model
    names, and the NCAA tournament by season. model_cards.backtest_page puts the two together."""
    ncaa = P[P["is_ncaa"].fillna(False).astype(bool)]
    per = []
    for s, d in ncaa.groupby("season"):
        row = {"season": int(s), "n": int(len(d))}
        for k in names:
            row[k] = BT.log_loss(d["margin"] > 0, d[f"p_{k}"])
        per.append(row)
    (ARTIFACTS / MC.TABLES).write_text(json.dumps({
        "seasons": [int(P["season"].min()), int(P["season"].max())], "final": "blend",
        "models": [{"key": k, "label": MODEL_LABELS.get(k, (k, k))[0], "short": MODEL_LABELS.get(k, (k, k))[1]} for k in names],
        "per_season": per}, indent=1, allow_nan=False) + "\n")


# ------------------------------------------------------------------------ model bundle
def load_bundle(feat=None):
    models, norm, smeans = TR.load(NET_PATH)
    if feat is not None:  # current-season league means from today's data
        sm = TR.season_means(BT.add_derived(feat[feat["season"] >= current_season()]))
        smeans = pd.concat([smeans[~smeans.index.isin(sm.index)], sm]).sort_index()
    with open(ARTIFACTS / "linear.pkl", "rb") as fh:
        lin = pickle.load(fh)
    bl = json.loads(BLEND_PATH.read_text()) if BLEND_PATH.exists() else {}
    return {"nets": (models, norm, smeans), "linear": lin, "w_net": bl.get("w_net", 0.5),
            "win_scale": bl.get("win_scale", 1.0), "margin_cal": bl.get("margin_cal")}


# ------------------------------------------------------------------------ publish
def stage_publish(games, meta, pg, conf, feat, snaps, live, extras, inj_report, is_live=False):
    season = current_season()
    from . import site
    site.write()
    bundle = load_bundle(feat)
    models, norm, smeans = bundle["nets"]
    state = PR.team_state(snaps, extras, conf, meta, season)
    log(f"power ratings for {len(state)} teams (network weight {bundle['w_net']})")
    power, (teams, M, P) = PR.power_ratings(bundle, state)
    st = state.join(power)
    st["slug"] = [slug(t) for t in st.index]
    st["k_em"] = st["k_o"] - st["k_d"]

    for c, asc in (("adjem", False), ("eff_o", False), ("eff_d", True), ("adjt", False), ("elo", False),
                   ("roster", False), ("k_em", False)):
        st[f"{c}_rank"] = st[c].rank(ascending=asc, method="min")

    gcur = games[(games["season"] == season) & (games["type"] != "nond1")]
    played = gcur[gcur["played"]]
    from .config import PRO_LEAGUE
    rec_games = played[played["type"].isin(["conf", "nonconf"])] if PRO_LEAGUE else played  # pros: regular-season record
    rec = {}
    for r in rec_games.itertuples():
        for t, won in ((r.team_a, r.pts_a > r.pts_b), (r.team_b, r.pts_b > r.pts_a)):
            w, l_ = rec.get(t, (0, 0))
            rec[t] = (w + won, l_ + (not won))
    st["wins"] = [rec.get(t, (0, 0))[0] for t in st.index]
    st["losses"] = [rec.get(t, (0, 0))[1] for t in st.index]
    opp_power = st["power"].to_dict()
    sos = {}
    for t in st.index:
        opps = list(played.loc[played["team_a"] == t, "team_b"]) + list(played.loc[played["team_b"] == t, "team_a"])
        vals = [opp_power[o] for o in opps if o in opp_power]
        sos[t] = float(np.mean(vals)) if vals else np.nan
    st["sos"] = pd.Series(sos)
    st["sos_rank"] = st["sos"].rank(ascending=False, method="min")
    hist = update_power_history(st["rank"], st["power"])
    # rank_prev = rank on the previous day in the history (the day before today), for the daily ▲▼ arrows
    prev_i = len(hist["dates"]) - 2
    st["rank_prev"] = [(hist["ranks"].get(t) or [None] * len(hist["dates"]))[prev_i] if prev_i >= 0 else None
                       for t in st.index]
    # live injury impact in points per game (at team tempo)
    st["injury_pts"] = st["avail_delta"].fillna(0) * st["adjt"] / 100

    # the style labels for the ratings table: for each side, the scales the team leans on
    if not is_live:
        stage_past_identities()
    ident = stage_identity(season)
    if ident is not None:
        on = {c["id"]: {b[0]: c["blocks"][b].get("leans") for b in ("offense", "defense", "roster")} for c in ident}
        st["leans"] = [on.get(str(e)) for e in st["espn_id"]]

    cols = ["slug", "rank", "rank_prev", "power", "power_net", "win_vs_avg", "win_vs_top25", "conf", "wins", "losses",
            "eff_o", "eff_d", "adjem", "adjt", "k_em", "k_sd", "elo", "roster", "avail_delta", "injury_pts", "sos", "games",
            "form", "eff_o_rank", "eff_d_rank", "adjem_rank", "adjt_rank", "elo_rank", "roster_rank", "sos_rank", "k_em_rank",
            "espn_id", "location", "abbr", "color", "alt_color", "logo", "height", "experience", "continuity", "star", "bench",
            "leans"] + [f"{x}_{y}" for x in F.STYLE for y in ("o", "d")]
    cols = [c for c in cols if c in st.columns]
    out = st[cols].copy()
    out.insert(0, "team", out.index)
    write_json("ratings.json", {"season": season, "updated": utcnow(), "league_eff": _clean(float(st["mu"].mean())),
                                "teams": records(out.sort_values("rank"))})
    from .config import LEAGUE
    if LEAGUE == "mens" and not is_live:  # other sites' ratings for the compare view (they update once a day)
        log("other sites' ratings")
        try:
            from . import compare
            log(f"  {compare.publish(st, write_json, utcnow())} sites")
        except Exception as e:  # optional for the rest of the site
            log(f"  compare skipped: {e!r}")

    # ---- in-browser model (network weights + linear coefficients + team vectors)
    TR.export_web(models, norm, SITE_DATA / "model.json",
                  extra={"linear": {k: v for k, v in bundle["linear"].to_json().items()}, "w_net": bundle["w_net"],
                         "win_scale": bundle.get("win_scale", 1.0), "margin_cal": bundle.get("margin_cal"), "mu_t": float(state["k_mut"].iloc[0]), "poss_range": list(POSS_RANGE)})
    from .config import PRO_LEAGUE
    pro_extra = {}
    if PRO_LEAGUE:  # Matchups: playoff context day and the series format
        from . import playoffs as PO
        lp = games[(games["season"] == season - 1) & (games["type"] == "post")]
        cfg = PO.load_config()
        pro_extra = {"post_day": int((lp["date"].min() - pd.Timestamp(season_start(season - 1))).days) if len(lp) else 180,
                     "playoff_format": {"rounds": cfg["rounds"], "patterns": cfg.get("patterns", {})}}
    vec_df = PR.pair_frame(state, pd.DataFrame({"team_a": state.index, "team_b": state.index, "loc": 0}))
    b2b = TR.has_b2b(models)
    z = norm(TR.team_matrix(vec_df, "a", smeans, b2b=b2b))
    raw = {t: {"k_o": _clean(st.at[t, "k_o"]), "k_d": _clean(st.at[t, "k_d"]), "k_t": _clean(st.at[t, "k_t"]),
               "adjem": _clean(st.at[t, "adjem"]), "avail": _clean(st.at[t, "avail_delta"]),
               **({"lineup": _clean(st.at[t, "lineup"]), "games": _clean(st.at[t, "games"])} if PL.LINEUP else {})}
           for t in state.index}
    write_json("vectors.json", {"features": TR.input_names(b2b), "teams": {t: [round(float(v), 4) for v in z[i]] for i, t in enumerate(state.index)},
                                "raw": raw, "loc": {t: [_clean(st.at[t, "lat"]), _clean(st.at[t, "lon"])] for t in st.index},
                                "conf": {t: st.at[t, "conf"] for t in st.index},
                                "day": int((pd.Timestamp(today()) - pd.Timestamp(season_start(season))).days),
                                "venues": [] if PRO_LEAGUE else venue_list(), **pro_extra})

    # ---- games: upcoming predictions + this season's results with pre-game forecasts
    log("game predictions")
    up = PR.upcoming(bundle, state, gcur, days=200)  # whole remaining schedule (team pages); site lists the next week
    if len(up):
        ptsg = st["power"].reindex(up["team_a"]).to_numpy() - st["power"].reindex(up["team_b"]).to_numpy()
        neutral = PR.predict_pairs(bundle, state, up[["team_a", "team_b"]].assign(loc=0))
        up["edge"] = neutral["margin"].to_numpy() - ptsg * up["poss_exp"].to_numpy() / 100
    starts = start_times(season, gcur)  # tip-off times: the site shows them in each visitor's time zone
    from .config import LIVE_GAMES
    events = live_events(gcur, st["rank"], hist) if LIVE_GAMES else None   # game page links (/<league>/game/<ESPN event id>/)
    recent, acc = season_tracking(feat, season, bundle, starts, events)
    # eid (ESPN event) and a_espn (team_a's ESPN id) on every game let hoop2vec/market.py pair each line with our forecast
    gcols = ["date", "start", "team_a", "team_b", "loc", "city", "p_a", "margin", "pts_a", "pts_b", "edge", "eid",
             "a_espn"] + (["id"] if events else [])
    soon = up[up["date"] <= pd.Timestamp(today()) + pd.Timedelta(days=7)] if len(up) else up
    if len(soon):
        ga = gcur.dropna(subset=["a_id"]) if "a_id" in gcur else gcur.iloc[:0]
        a_espn = dict(zip(ga["gid"], ga["a_id"].astype(str).str.removesuffix(".0")))
        soon = soon.assign(start=soon["gid"].map(starts), eid=soon["gid"].map(event_ids(gcur)), a_espn=soon["gid"].map(a_espn))
        if events:
            soon = soon.assign(id=soon["gid"].map(events))
    upcoming = records(soon[gcols].sort_values("date")) if len(soon) else []
    no_page = lambda rows: [{k: v for k, v in r.items() if k != "id" or v is not None} for r in rows]  # noqa: E731
    write_json("games.json", {"upcoming": no_page(upcoming), "recent": no_page(recent[-500:]), "season_accuracy": acc})
    write_json("parts.json", forecast_parts(soon if len(soon) else pd.DataFrame(), bundle["w_net"]))

    shown = PL.newcomer_values(live, season, extras["player_priors"])  # college: a fairer start for newcomers
    if PL.DISPLAY_LINEUP:  # men's: the site shows lineup-fitted player values; forecasts keep box plus/minus
        try:
            shown = PL.display_values(shown, season, PL.load_player_seasons(range(season - 3, season + 1),
                                                                          refresh_current=False), conf)
        except Exception as e:  # fall back to the forecast values
            log(f"  lineup player values skipped: {e!r}")
    log("team pages")
    write_team_pages(st, snaps, season, shown, pg, inj_report, gcur, feat, bundle, up, events, hist)

    from . import wpa as WPA
    won = None
    try:
        won = WPA.season_values(season)
    except Exception as e:  # optional: the players tab does without the column
        log(f"  win probability added skipped: {e!r}")
    log("players")
    pdf = write_players(st, shown, pg, inj_report, season, gcur, won)
    log("player pages (careers, shot zones, shot locations)")
    try:
        from . import careers
        log(f"  {careers.publish(pdf, season, won)} players")
    except Exception as e:  # player pages are optional for the rest of the site
        log(f"  player pages skipped: {e!r}")

    if PRO_LEAGUE:
        log("playoffs (season simulation, play-in, series)")
        from . import playoffs as PO
        po = PO.publish(bundle, st, games, conf, feat, season)
        po["backtest"] = json.loads(PO.BT_PATH.read_text()) if PO.BT_PATH.exists() else None
        po["updated"] = utcnow()
        write_json("playoffs.json", po)
        log(f"  {po['phase']}: favorite {po['teams'][0]['team']} ({po['teams'][0]['p_title']:.0%})")
    else:
        log("bracket")
        write_json("bracket.json", make_bracket(bundle, st, power, games, meta, season))
        if not is_live:  # season-level player tables: one game doesn't move them (the overnight job refreshes them)
            stage_prospects()

    from . import espn_fallback
    source = "espn" if espn_fallback.active(season) else "torvik"
    write_json("meta.json", {
        "updated": utcnow(), "season": season, "source": source, "torvik_through": espn_fallback.snapshot_date(season),
        "n_teams": int(len(st)), "n_games_train": int(feat["played"].sum()), "w_net": bundle["w_net"],
        "seasons": [int(feat["season"].min()), int(feat["season"].max())],
        "injuries": records(inj_report.drop(columns=["pid", "asof"], errors="ignore")) if len(inj_report) else [],
        "season_accuracy": acc,
    })
    log("publish done")


def stage_prospects(refresh=False, backtest=False):
    """NBA prospect models (draft order + NBA success) -> prospects.json. Optional: rerun their backtest."""
    from . import prospects as PRO
    try:
        log("NBA prospects")
        T, _, nba, link = PRO.build_table(refresh_current=refresh)
        if backtest or not PRO.BT_PATH.exists():
            log("  prospect backtest (forward-chained by draft year)")
            PRO.run_backtest(T)
        out = PRO.publish(T, write_json, nba=nba, link=link)
        if out:
            MC.stamp("prospects")  # publish refits the draft, success, and comps models
        log(f"  {len(out['players']) if out else 0} prospects on the board")
    except Exception as e:  # never block the rest of the site
        log(f"  prospects skipped: {e!r}")


def start_times(season: int, games: pd.DataFrame) -> dict:
    """gid -> scheduled start (UTC ISO, e.g. "2026-11-27T00:30Z") from this season's ESPN scoreboards. Games with no
    ESPN match, or a start time ESPN lists as TBD, are left out (the site then shows the date alone)."""
    try:
        e = pd.read_parquet(PROC / f"espn_games_{season}.parquet")
    except Exception:
        return {}
    if "start" not in e.columns or "event_id" not in games.columns:
        return {}
    ok = e["start"].notna()
    if "time_valid" in e.columns:
        ok &= e["time_valid"].astype(str) != "False"
    by_event = dict(zip(e.loc[ok, "event_id"].astype(str), e.loc[ok, "start"].astype(str)))
    g = games[games["event_id"].notna()]
    return {gid: by_event[str(ev)] for gid, ev in zip(g["gid"], g["event_id"]) if str(ev) in by_event}


def event_ids(games: pd.DataFrame) -> dict:
    """gid -> ESPN event id, for the links to live game pages."""
    if "event_id" not in games.columns:
        return {}
    g = games[games["event_id"].notna()]
    return {gid: str(ev).removesuffix(".0") for gid, ev in zip(g["gid"], g["event_id"])}


LIVE_TOP = 25   # college: a game with a team ranked this high by Power gets a live page


def live_events(games: pd.DataFrame, rank: pd.Series, hist: dict | None = None) -> dict:
    """gid -> ESPN event id for the games that get a live page. In the pros, every game. In college, a game where
    either team is in the top 25 by Power, a conference tournament game, or an NCAA tournament game. A played game
    uses each team's rank going into it (the last day of the power history before the game), a game to come today's
    rank."""
    ev = event_ids(games)
    from .config import PRO_LEAGUE
    if PRO_LEAGUE or not ev:
        return ev
    dates, ranks = (hist or {}).get("dates", []), (hist or {}).get("ranks", {})

    def rank_on(team, day: str):
        k = max((i for i, d in enumerate(dates) if d < day), default=None)
        r = (ranks.get(team) or [])[k] if k is not None and k < len(ranks.get(team) or []) else None
        return r if r is not None else rank.get(team)

    out = {}
    for r in games[games["gid"].isin(ev)].itertuples():
        day = r.date.strftime("%Y-%m-%d")
        tourney = r.type == "conftourney" or bool(getattr(r, "is_ncaa", False))
        top = any((x := (rank_on(t, day) if r.played else rank.get(t))) is not None and x <= LIVE_TOP
                  for t in (r.team_a, r.team_b))
        if tourney or top:
            out[r.gid] = ev[r.gid]
    return out


def season_tracking(feat, season, bundle, starts: dict | None = None, events: dict | None = None):
    """This season's played games with the forecast the model would have made the day before."""
    from . import lines as L
    f = BT.add_derived(feat[(feat["season"] == season) & feat["played"]])
    if f.empty:
        return [], None
    f = BT.pregame_view(f)
    # centre each game with the league means known on its date, as training and the backtest do (the season's
    # means so far would put later games into earlier forecasts)
    mu, sg, p, _ = PR.blend_predict(bundle, f, row_means=TR.season_means_asof(f))
    f["pred_margin"], f["p_a"] = mu, p
    f = f.sort_values("date")
    f["start"] = f["gid"].map(starts or {}) if "gid" in f.columns else None
    cols = ["date", "start", "team_a", "team_b", "loc", "pts_a", "pts_b", "p_a", "pred_margin"]
    if events and "gid" in f.columns:
        f["id"] = f["gid"].map(events)
        cols.append("id")
    recent = records(f[cols])
    y = f["margin"].to_numpy() > 0
    acc = {"n": int(len(f)), "accuracy": float(np.mean((f["p_a"] > 0.5) == y)), "log_loss": BT.log_loss(y, f["p_a"]),
           "mae": float(np.mean(np.abs(f["margin"] - f["pred_margin"])))}
    try:
        la = L.for_games(f, pd.read_parquet(PROC / "games.parquet"), L.collect([season]))
        m = f.merge(la, on=["season", "gid"])
        if len(m) >= 50:
            from scipy.stats import norm as N
            s = float(np.sqrt(np.mean((m["margin"] - m["line_a"]) ** 2)))
            acc.update({"market_n": int(len(m)), "market_log_loss": BT.log_loss(m["margin"] > 0, N.cdf(m["line_a"] / s)),
                        "model_log_loss_on_market_games": BT.log_loss(m["margin"] > 0, m["p_a"])})
    except Exception as e:  # lines are a benchmark only
        log(f"  market comparison skipped: {e}")
    return recent, acc


def update_power_history(rank: pd.Series, power: pd.Series | None = None) -> dict:
    """One column per US Eastern day of each team's Power rank and, since Dec 2026, its Power value (the team page
    charts it). A file from before values were kept gets an empty "power" table, filled in from today on."""
    f = SITE_DATA / "power_history.json"
    h = json.loads(f.read_text()) if f.exists() else {"dates": [], "ranks": {}}
    h.setdefault("power", {})
    day = today().isoformat()  # one column per US Eastern day
    if h["dates"] and h["dates"][-1] == day:  # re-run on the same day: replace today's column
        h["dates"].pop()
        for tab in ("ranks", "power"):
            h[tab] = {k: v[:len(h["dates"])] for k, v in h[tab].items()}
    h["dates"].append(day)
    n = len(h["dates"])
    for t in set(h["ranks"]) | set(rank.index):
        v = (h["ranks"].get(t, []) + [None] * n)[:n - 1]
        v.append(int(rank[t]) if t in rank.index else None)
        h["ranks"][t] = v
    if power is not None:
        for t in set(h["power"]) | set(power.index):
            v = (h["power"].get(t, []) + [None] * n)[:n - 1]
            x = power.get(t)
            v.append(round(float(x), 2) if x is not None and np.isfinite(x) else None)
            h["power"][t] = v
    if n > 150:
        h["dates"] = h["dates"][-150:]
        for tab in ("ranks", "power"):
            h[tab] = {k: v[-150:] for k, v in h[tab].items()}
    write_json("power_history.json", h)
    return h


def power_points(hist: dict, team: str) -> dict:
    """date -> (power, rank) for one team from the power history, keyed the way the AdjEM snapshots are: the day
    after the run, since a day's last run comes after its games and a snapshot is the ratings going into its date."""
    vals = (hist or {}).get("power", {}).get(team) or []
    ranks = (hist or {}).get("ranks", {}).get(team) or []
    out = {}
    for i, d in enumerate((hist or {}).get("dates", [])):
        v = vals[i] if i < len(vals) else None
        if v is None:
            continue
        r = ranks[i] if i < len(ranks) else None
        out[(pd.Timestamp(d) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")] = (v, r)
    return out


def stage_past_identities():
    """Completed seasons' identities, when the box scores behind them have been fixed (NBA)."""
    try:
        from .style.fit import refresh_past
        refresh_past()
    except Exception as e:
        log(f"  past identities skipped: {e!r}")


def stage_identity(season):
    """Live style identities (play-by-play) for the current season; None if the PBP data is missing."""
    try:
        from .style import identity as ID
        model = ID.load_model()
        df, rec, meta = ID.live_tables(season)
        df.to_parquet(PROC / f"style_{season}.parquet")
        ID.publish_dictionary(model)
        _, _, cards = ID.publish_season(season, df, meta, model, rec)
        log(f"  identities for {len(cards)} teams")
        return cards
    except Exception as e:
        log(f"  identities skipped: {e!r}")
        f = SITE_DATA / f"season_{season}.json"
        return json.loads(f.read_text())["teams"] if f.exists() else None


def venue_list():
    v = []
    cfg = BR.load_config()
    fr = cfg.get("first_round_sites", BR.DEFAULT_SITES["first_round_sites"])
    op = cfg.get("opening_sites", BR.DEFAULT_SITES["opening_sites"])
    groups = (("Opening round", [] if op == "campus" else op),
              ("First/second round", [] if fr == "campus" else fr),
              ("Regional", [r["site"] for r in cfg.get("regions", BR.DEFAULT_SITES["regions"])]),
              ("Final Four", [cfg.get("final_four_site", BR.DEFAULT_SITES["final_four_site"])]))
    for name, lst in groups:
        for s in lst:
            site = BR._site(s)
            v.append({"group": name, "city": site["city"], "lat": _clean(site["lat"]), "lon": _clean(site["lon"])})
    return v


BOX_COUNTS = ("g", "gs", "min", "pts", "reb", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf", "fgm", "fga", "tpm", "tpa",
              "ftm", "fta")
BOX_RATES = ("usg", "ts", "efg", "ast_pct", "to_pct", "orb_pct", "drb_pct", "blk_pct", "stl_pct")


def _season_box(box: pd.DataFrame, live: dict) -> pd.DataFrame:
    """Pros: each player's _espn_box row under his team in ``live`` (today's roster). A player who played for more
    than one team gets one row: counts add up, rates are minute-weighted across his teams. ESPN athlete ids are
    the pids."""
    team_now = {int(p): t for t, lp in live.items() for p in lp["pid"]}
    aid = pd.to_numeric(box["athlete_id"], errors="coerce")
    box = box.assign(team=[team_now.get(int(a), t) if pd.notna(a) else t for a, t in zip(aid, box["team"])])
    multi = aid.map(aid.value_counts()) > 1
    if not multi.any():
        return box
    rows = []
    for _, x in box[multi].groupby(aid[multi]):
        r = x.sort_values("min").iloc[-1].copy()
        w = x["min"].clip(lower=1e-9)
        for c in BOX_RATES:
            if c in x:
                ok = x[c].notna()
                r[c] = float(np.average(x.loc[ok, c], weights=w[ok])) if ok.any() else np.nan
        for c in BOX_COUNTS:
            if c in x:
                r[c] = x[c].sum()
        rows.append(r)
    return pd.concat([box[~multi], pd.DataFrame(rows)], ignore_index=True)


def _espn_box(season, st, phase=PH.REG) -> pd.DataFrame:
    """This season's ESPN box-score totals per player (play-by-play ingest), keyed by (team, normalized name). Pros:
    from the regular season's games or the postseason's (phase.py); college counts every game."""
    from .ingest import season_dir
    from .sources.injuries import norm_name
    f = season_dir(season) / "player_games.parquet"
    if not f.exists():
        return pd.DataFrame()
    b = pd.read_parquet(f)
    b = b[(b["min"] > 0) & ~b["dnp"].fillna(False).astype(bool) & (PH.tag(b["game_id"], season) == phase)].copy()
    id2team = {str(e): t for t, e in st["espn_id"].items() if isinstance(e, str)}
    b["team"] = b["team_id"].astype(str).map(id2team)
    b = b[b["team"].notna()]
    b["reb"] = b["oreb"] + b["dreb"]
    agg = b.groupby(["team", "athlete_id"]).agg(
        name=("name", "last"), pos=("pos", "last"), g=("game_id", "nunique"), gs=("starter", "sum"), min=("min", "sum"),
        **{c: (c, "sum") for c in ("pts", "reb", "oreb", "dreb", "ast", "stl", "blk", "tov", "pf", "fgm", "fga",
                                   "tpm", "tpa", "ftm", "fta")}).reset_index()
    agg["nk"] = agg["name"].map(norm_name)
    # advanced rates from the box scores (the ESPN-only leagues have no Torvik tables): team and opponent totals
    tg = b.groupby(["game_id", "team"])[["min", "fgm", "fga", "tpa", "fta", "tov", "oreb", "dreb"]].sum().reset_index()
    op = tg.merge(tg, on="game_id", suffixes=("", "_o"))
    op = op[op["team"] != op["team_o"]]
    op["poss_o"] = op["fga_o"] - op["oreb_o"] + op["tov_o"] + 0.44 * op["fta_o"]
    T = op.groupby("team").agg(Tmin=("min", "sum"), Tfgm=("fgm", "sum"), Tfga=("fga", "sum"), Tfta=("fta", "sum"),
                               Ttov=("tov", "sum"), Torb=("oreb", "sum"), Tdrb=("dreb", "sum"), Oorb=("oreb_o", "sum"),
                               Odrb=("dreb_o", "sum"), Ofga=("fga_o", "sum"), Otpa=("tpa_o", "sum"), Oposs=("poss_o", "sum"))
    a = agg.join(T, on="team")
    f = a["min"] / (a["Tmin"] / 5).clip(lower=1)           # share of the team's minutes
    used = a["fga"] + 0.44 * a["fta"] + a["tov"]
    pos = lambda x: x.where(x > 0)  # noqa: E731
    agg["usg"] = 100 * used / pos(f * (a["Tfga"] + 0.44 * a["Tfta"] + a["Ttov"]))
    agg["ts"] = 100 * a["pts"] / pos(2 * (a["fga"] + 0.44 * a["fta"]))
    agg["efg"] = 100 * (a["fgm"] + 0.5 * a["tpm"]) / pos(a["fga"])
    agg["ast_pct"] = 100 * a["ast"] / pos(f * a["Tfgm"] - a["fgm"])
    agg["to_pct"] = 100 * a["tov"] / pos(used)
    agg["orb_pct"] = 100 * a["oreb"] / pos(f * (a["Torb"] + a["Odrb"]))
    agg["drb_pct"] = 100 * a["dreb"] / pos(f * (a["Tdrb"] + a["Oorb"]))
    agg["blk_pct"] = 100 * a["blk"] / pos(f * (a["Ofga"] - a["Otpa"]))
    agg["stl_pct"] = 100 * a["stl"] / pos(f * a["Oposs"])
    return agg


def write_players(st, live, pg, inj_report, season, games, won=None):
    """players.json: every D-I player this season. Model value/impact/availability + ESPN per-game box stats +
    Torvik's advanced rates. Value is the point-in-time, prior-shrunk box plus/minus (pts per 100 vs an average D-I
    player); impact = minutes share x (value - replacement), i.e. what the player adds to the team's rating per 100. The share is
    the player's minutes over every minute of every team game, missed games included (1 = never sat); min_pct is it in percent.
    ``won``: win probability added this season (wpa.season_values), as wpa (wins) and wpa_g (points of win chance per game).

    In the pros these are regular-season numbers, and a player who's been in the playoffs has the same stats for them
    under "post" (phase.py). ``games``: this season's."""
    from .config import PRO_LEAGUE
    from .sources.injuries import norm_name
    names = pg[pg["season"] == season].drop_duplicates("pid", keep="last").set_index("pid")
    ps = PL.load_player_seasons([season], refresh_current=False)
    ps = ps.assign(pid=pd.to_numeric(ps["pid"], errors="coerce")).dropna(subset=["pid"])
    ps = ps.drop_duplicates("pid", keep="last").set_index("pid")
    box = {k: _espn_box(season, st, k) for k in ((PH.REG, PH.POST) if PRO_LEAGUE else (PH.REG,))}
    split = {}
    if PRO_LEAGUE:  # a player traded mid-season shows his season across teams, under his team today
        live = PL.one_team(live, pg[pg["season"] == season])
        box = {k: _season_box(b, live) if len(b) else b for k, b in box.items()}
        split = PL.by_phase(live, pg[pg["season"] == season], games, PH.of_games(season).rename(lambda g: f"E{g}"))
    find = {k: _box_finder(b) for k, b in box.items()}
    inj = injury_labels(inj_report)
    num = lambda v: None if v is None or (isinstance(v, float) and not np.isfinite(v)) else v  # noqa: E731
    added = {} if won is None else {str(int(r.Index)): r for r in won[0].itertuples()}

    def line(p, b, t, k) -> dict:
        """One phase's stats: ``p`` the values, ``b`` the box-score totals, ``t`` the Torvik season (men's)."""
        tv = (lambda c: num(pd.to_numeric(t.get(c), errors="coerce")) if t is not None else None)
        r = {"g": int(p.games), "mpg": p.minutes / max(p.games, 1), "min_pct": 100 * p.share, "value": p.value,
             "o": p.o_value, "d": p.d_value, "impact": p.share * (p.value - PL.V_REPL), "usg": tv("usg"),
             "ortg": tv("ortg"), "ts": tv("ts"), "efg": tv("efg"), "ast_pct": tv("ast_pct"), "to_pct": tv("to_pct"),
             "orb_pct": tv("orb_pct"), "drb_pct": tv("drb_pct"), "blk_pct": tv("blk_pct"), "stl_pct": tv("stl_pct")}
        if b is not None and b.g > 0:
            g = b.g
            r.update({"gs": int(b.gs), "ppg": b.pts / g, "rpg": b.reb / g, "apg": b.ast / g, "spg": b.stl / g,
                      "bpg": b.blk / g, "tpg": b.tov / g, "tpm": b.tpm / g,
                      "fg_pct": 100 * b.fgm / b.fga if b.fga else None, "tp_pct": 100 * b.tpm / b.tpa if b.tpa else None,
                      "ft_pct": 100 * b.ftm / b.fta if b.fta else None,
                      "ts_box": 100 * b.pts / (2 * (b.fga + 0.44 * b.fta)) if (b.fga + b.fta) else None})
            w = added.get(str(b.athlete_id))
            if w is not None:
                r.update({"wpa": w.reg_wpa, "wpa_g": w.reg_rate} if k == PH.REG else {"wpa": w.post_wpa})
            for c in BOX_RATES:
                if r.get(c) is None:  # ESPN-only leagues: rates from the box scores
                    r[c] = num(float(getattr(b, c))) if pd.notna(getattr(b, c)) else None
        return r

    rows = []
    for team, lp in live.items():
        if team not in st.index:
            continue
        for p in lp.itertuples():
            if p.games <= 0 or p.minutes <= 0:
                continue
            pid = int(p.pid)
            nm = names["player"].get(pid, str(pid))
            nk = norm_name(nm)
            b = {k: f(team, nk) for k, f in find.items()}
            t = ps.loc[pid] if pid in ps.index else None
            r = {"pid": pid, "name": nm, "team": team, "conf": st.at[team, "conf"], "cls": _clean(names["cls"].get(pid)),
                 "ht": _clean(names["inches"].get(pid)), "pos": next((x.pos for x in b.values() if x is not None), None),
                 "role": (str(t.get("role")) if t is not None and isinstance(t.get("role"), str) else None),
                 "rec": num(pd.to_numeric(t.get("rec_rank"), errors="coerce")) if t is not None else None,
                 "avail": p.avail, "status": inj.get((team, pid))}
            reg = split[PH.REG].loc[(team, pid)] if split else p
            r.update(line(reg, b[PH.REG], t, PH.REG) if reg.games > 0 else {"g": 0})
            if split and (team, pid) in split[PH.POST].index:
                post = line(split[PH.POST].loc[(team, pid)], b[PH.POST], t, PH.POST)
                r["post"] = {k: round(v, 2) if isinstance(v, float) else v for k, v in
                             ((k, _clean(v)) for k, v in post.items()) if v is not None}
            rows.append(r)
    df = pd.DataFrame(rows)
    for c in ("value", "impact"):
        df[f"{c}_rank"] = df[c].where((df["g"] >= 3) & (df["mpg"] >= 10)).rank(ascending=False, method="min")
    df = df.sort_values("impact", ascending=False)
    fl = [c for c in df.columns if df[c].dtype.kind == "f" and not c.endswith("_rank")]
    df[fl] = df[fl].round(2)
    write_json("players.json", {"season": season, "updated": utcnow(), "replacement": PL.V_REPL,
                                "players": [{k: _clean(v) for k, v in rec.items() if _clean(v) is not None}
                                            for rec in df.to_dict(orient="records")]})
    log(f"  {len(df)} players")
    return df


def _box_finder(box: pd.DataFrame):
    """A lookup of a player's _espn_box row by team and normalized name, or by a last name only he has on the team."""
    if not len(box):
        return lambda team, nk: None
    full = {(r.team, r.nk): r for r in box.itertuples()}
    last = box.assign(ln=box["nk"].str.split().str[-1])
    cnt = last.groupby(["team", "ln"])["nk"].transform("size")
    by_last = {(t, ln): r for t, ln, c, r in zip(last["team"], last["ln"], cnt, last.itertuples()) if c == 1}
    return lambda team, nk: full.get((team, nk)) or (by_last.get((team, nk.split()[-1])) if nk else None)


def injury_labels(inj_report) -> dict:
    """{(team, pid): "Out (Foot)"} from the injury report. Keyed by player id, never by name: the feeds spell
    names their own way ("Melvin Council Jr" vs the roster's "Melvin Council Jr."). Later rows win, as in
    availability(), so a manual override's label beats the feed's."""
    out = {}
    if inj_report is None or not len(inj_report):
        return out
    for r in inj_report.dropna(subset=["pid"]).itertuples():
        inj = getattr(r, "injury", "")
        out[(r.team, int(r.pid))] = f"{r.status} ({inj})" if isinstance(inj, str) and inj else str(r.status)
    return out


def injury_notes(inj_report) -> dict:
    """{(team, pid): {"note": the feed's news line, "ret": estimated return date}} for the team pages, which show the
    news under the short label. Same keys and precedence as injury_labels(); empty fields are left out."""
    out = {}
    if inj_report is None or not len(inj_report):
        return out
    for r in inj_report.dropna(subset=["pid"]).itertuples():
        x = {k: v for k in ("note", "ret") if isinstance(v := getattr(r, k, None), str) and v.strip()}
        out[(r.team, int(r.pid))] = x
    return out


def write_team_pages(st, snaps, season, live, pg, inj_report, gcur, feat, bundle, up, events=None, power_hist=None):
    s = snaps[snaps["season"] == season].copy()
    s["rk"] = s.groupby("snap")["adjem"].rank(ascending=False, method="min")
    hist = {t: g for t, g in s.groupby("team")}
    names = pg[pg["season"] == season].drop_duplicates("pid", keep="last").set_index("pid")
    inj = injury_labels(inj_report)
    notes = injury_notes(inj_report)
    pred = {}
    f = BT.add_derived(feat[(feat["season"] == season) & feat["played"]])
    if len(f):
        f = BT.pregame_view(f)
        mu, _, p, _ = PR.blend_predict(bundle, f)
        pred.update({g: (pp, m) for g, pp, m in zip(f["gid"], p, mu)})
    if len(up):
        pred.update({g: (pp, m) for g, pp, m in zip(up["gid"], up["p_a"], up["margin"])})
    try:
        from .careers import team_shot_cells
        shot_cells = team_shot_cells(season)
    except Exception as e:  # the matchup heat maps are optional
        log(f"  team shot maps skipped: {e!r}")
        shot_cells = {}
    for t, row in st.iterrows():
        h = hist.get(t)
        history = []
        if h is not None:
            h = h.sort_values("snap")
            history = [{"date": d.strftime("%Y-%m-%d"), "adjem": _clean(a), "o": _clean(o), "d": _clean(dd), "rank": _clean(r)}
                       for d, a, o, dd, r in zip(h["snap"], h["adjem"], h["eff_o"], h["eff_d"], h["rk"])]
        # Power on the same dates (saved daily since Dec 2026), so the chart can show the number the page leads with
        pw = power_points(power_hist, t)
        if pw and history:
            first = history[0]["date"]  # this season only
            by = {x["date"]: x for x in history}
            for d, (v, r) in pw.items():
                if d >= first:
                    by.setdefault(d, {"date": d}).update({"power": _clean(v), "power_rank": _clean(r)})
            history = sorted(by.values(), key=lambda x: x["date"])
        roster = []
        lp = live.get(t)
        if lp is not None:
            for p in lp.sort_values("share", ascending=False).itertuples():
                if p.minutes <= 0 and p.avail <= 0:
                    continue
                nm = names["player"].get(p.pid, str(p.pid))
                status = inj.get((t, int(p.pid)))
                roster.append({"player": nm, "pid": int(p.pid), "cls": _clean(names["cls"].get(p.pid)), "inches": _clean(names["inches"].get(p.pid)),
                               "value": _clean(p.value), "o": _clean(p.o_value), "d": _clean(p.d_value),
                               "mpg": _clean(p.minutes / max(p.games, 1)), "games": int(p.games), "share": _clean(p.share),
                               "avail": _clean(p.avail), "status": status,
                               **({f"inj_{k}": v for k, v in notes.get((t, int(p.pid)), {}).items()} if status else {})})
        sched = []
        tg = gcur[(gcur["team_a"] == t) | (gcur["team_b"] == t)].sort_values("date")
        for r in tg.itertuples():
            is_a = r.team_a == t
            p, m = pred.get(r.gid, (None, None))
            if p is not None and not is_a:
                p, m = 1 - p, -m
            sched.append({"date": r.date.strftime("%Y-%m-%d"), "opp": r.team_b if is_a else r.team_a,
                          "loc": int(r.loc if is_a else -r.loc), "played": bool(r.played),
                          "pts": _clean(r.pts_a if is_a else r.pts_b), "opp_pts": _clean(r.pts_b if is_a else r.pts_a),
                          "p": _clean(p), "margin": _clean(m), "type": r.type,
                          **({"id": events[r.gid]} if r.played and r.gid in (events or {}) else {})})
        body = {"team": t, "history": history, "roster": roster, "schedule": sched}
        cells = shot_cells.get(str(row.get("espn_id")))
        if cells:
            body["shots"] = cells
        write_json(f"teams/{row['slug']}.json", body)


def make_bracket(bundle, st, power, games, meta, season):
    cfg = BR.load_config(season)
    name2team = dict(zip(meta["espn_id"].astype(str), meta["team"]))
    actual = tourney = None
    try:
        tourney = espn.tournament_games(season)
        actual = BR.actual_bracket(tourney, name2team, cfg)
    except Exception as e:
        print("espn tournament lookup failed:", e)
    fld = None
    if cfg.get("bracket"):  # manual bracket in YAML wins
        br = {"regions": cfg["bracket"]["regions"], "final_four": cfg["final_four_pairs"], "projected": False}
        for r in br["regions"]:
            r["site"] = BR._site(r.get("site"))
        pods = BR.assign_pods(br, st, cfg)
    elif actual:
        br = actual
        pods = actual.get("pod_sites") or BR.assign_pods(br, st, cfg)
    else:
        fld = BR.project_field(st, power, games, cfg)
        br = BR.projected_bracket(fld, cfg)
        pods = BR.assign_pods(br, st, cfg)
    tree = BR.build_tree(br, pods, cfg)
    results = {} if br.get("projected") else BR.enter_results(tree, BR.rounds_won(tourney, name2team))
    BR.solve(tree, bundle, st, season)
    adv = BR.advancement(tree)
    BR.picks(tree, "likely")
    likely, ep_likely = BR.tree_json(tree), BR.expected_points(tree)
    BR.picks(tree, "pool")
    pool, ep_pool = BR.tree_json(tree), BR.expected_points(tree)
    entry = BR.entry(tree)
    if not br.get("projected") and BR.tipped_off(tourney):   # locked with everyone else's: what we'd picked before the games
        last = SITE_DATA / "bracket.json"
        last = json.loads(last.read_text()) if last.exists() else {}
        entry = last.get("entry") if last.get("season") == season and not last.get("projected") else None
    adv = adv.join(st[["slug", "power", "conf", "logo", "rank"]], how="left")
    adv.insert(0, "team", adv.index)
    out = {"projected": bool(br.get("projected")), "season": season,
           "regions": [r["name"] for r in br["regions"]], "final_four": br["final_four"],
           "advancement": records(adv), "likely": likely, "pool": pool,
           "expected_points": {"likely": round(ep_likely, 2), "pool": round(ep_pool, 2)},
           # upset mode (built in the browser): every priced matchup, plus past upset rates by seed line
           "pairs": BR.pair_probs(tree),
           "public": PP.for_bracket(tree, st, season, bool(br.get("projected"))),   # how people pick, for pool odds
           "entry": entry,   # our bracket in the bracket challenge (the pool picks), which stands once games start
           "results": results,   # {slot: winner} for the games that have been played
           "final_total": None if br.get("projected") else BR.final_total(tourney),   # both teams' points in the title game
           "upsets": UP.load(),
           "field_size": int(sum(len(v) for r in br["regions"] for v in r["slots"].values())),
           "note": ("Projected field: auto-bids go to each conference's tournament champion (or highest-rated team "
                    "until decided); at-large bids and seeds follow Power. 76-team format with a 12-game "
                    "Opening Round.") if br.get("projected") else "Official bracket."}
    if fld is not None:
        out["field"] = records(fld.reset_index().rename(columns={"index": "team"})[["team", "conf", "bid", "overall", "opening", "power"]])
    return out


# ------------------------------------------------------------------------ entry
def load_cached():
    games = pd.read_parquet(PROC / "games.parquet")
    meta = pd.read_csv(ARTIFACTS / "team_meta.csv", dtype={"espn_id": str})
    seasons = list(range(FIRST_SEASON, current_season() + 1))
    pg = PL.load_player_games(seasons, refresh_current=False)
    conf = F.conferences(seasons)
    feat = pd.read_parquet(PROC / "features.parquet")
    snaps = pd.read_parquet(PROC / "snapshots.parquet")
    with open(PROC / "live_extras.pkl", "rb") as f:
        live, extras, inj = pickle.load(f)
    return games, meta, pg, conf, feat, snaps, live, extras, inj


def stage_winprob(mode: str):
    """In-game win probability for the live game pages (winprob.py), refit with the game models. It trains on
    past seasons' game states, fetched once for any season that lacks them, and on the season-ahead backtest's
    pregame forecasts, so it waits for a backtest run."""
    from . import winprob
    from .config import LIVE_GAMES
    if not LIVE_GAMES or mode not in ("train", "backtest", "all"):
        return
    from .ingest import ingest_season
    log("in-game win probability")
    for s in range(winprob.FIRST, current_season()):
        ingest_season(s, states=True)
    winprob.train(run_backtest=mode in ("backtest", "all"))


def run(mode="daily"):
    """mode: daily | train | backtest | all | publish | offline | live. ``live`` is the daily refresh as games finish
    during the day (live.py): ESPN only (the men's Torvik download stays with the overnight job), completed seasons
    from the cache (memo.py), no training, and the slow pieces a game doesn't move (prospects) are left as they are."""
    t0 = time.time()
    if mode == "publish":  # re-publish from cached features (fast iteration)
        stage_publish(*load_cached())
        log(f"finished in {time.time() - t0:.0f}s")
        return
    is_live = mode == "live"
    if is_live:
        import os
        os.environ["HOOP2VEC_FORCE_ESPN"] = "1"  # men's: the current season from ESPN on top of the Torvik snapshot
    games, meta, pg, ps, conf = stage_data(refresh=mode != "offline", refit=mode == "all")
    if LEAGUE in ("mens", "womens") and mode != "offline" and not is_live:
        from .sources import conference_reports
        try:
            log(f"  conference availability reports: {conference_reports.update()} rows from this season's games")
        except Exception as e:  # yesterday's copy still stands
            log(f"  conference availability reports: {e}")
    feat, snaps, live, extras, inj = stage_features(games, meta, pg, ps, conf)
    if mode in ("train", "all") or not NET_PATH.exists() or not (ARTIFACTS / "linear.pkl").exists():
        if is_live:
            raise SystemExit("live mode needs the trained models (artifacts/); run the daily job first")
        stage_train(feat)
    if mode in ("backtest", "all"):
        stage_backtest(feat)
        from .config import PRO_LEAGUE
        if not PRO_LEAGUE:
            from . import prospects as PRO
            PRO.run_backtest(PRO.build_table()[0])
    stage_winprob(mode)
    if not (feat["season"].eq(current_season()) & feat["played"]).any():
        log("no games played yet this season - keeping last published site")
        return
    stage_publish(games, meta, pg, conf, feat, snaps, live, extras, inj, is_live=is_live)
    log(f"finished in {time.time() - t0:.0f}s")
