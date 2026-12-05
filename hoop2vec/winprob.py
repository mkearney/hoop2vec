"""In-game win probability for the NBA, and the browser copy of it.

At every moment of a game, the chance that the home team wins. The inputs are the score difference, the seconds
left, who has the ball, home court, and the pregame forecast (the game model's predicted margin; for past games, the
season-ahead backtest's blend). A gradient boosted classifier learns from every game since 2012 how much each of
these matters at each point in a game. The score difference, the pregame forecast, and having the ball can only push
the home team's chances up (monotonic constraints).

Two inputs combine the others the way a simple model of a basketball game would. ``z`` is the margin the home team
can expect at the end (the current lead plus the forecast's share of the time left), divided by the square root of
the time left: a 5-point lead with a minute to go is worth more than one at halftime. ``poss_z`` is the possession's
worth on the same scale. The trees learn how far to trust them.

The trees' log-odds come out too extreme on seasons they haven't seen: a calibration slope of about 0.92, worst at
tip-off and in the last minute. So the backtest also fits one temperature, the number that multiplies the log-odds
to give the best log loss on its season-ahead predictions (about 0.91), and the browser copy is scaled by it. Each
graded season is scored with a temperature fitted on earlier graded seasons only. A temperature by phase of the game,
damping each move toward the value a minute earlier, stiffer trees, fewer rounds, recent seasons weighted more, and
games weighted equally did no better (research/wp_calibration.md).

The game states come from the play-by-play (sources/pbp.py ``game_states``): one row per moment something happened,
with the score and who has the ball after it. The live game page runs this model in the browser on the same states.
``export`` writes it as plain decision trees (artifacts/nba/live_model.json), and ``forest_predict`` is the same walk
the browser does, so a test can check the copy against the fitted model.
"""
from __future__ import annotations

import json
import pickle

import numpy as np
import pandas as pd

from .config import ARTIFACTS, today

WP_PATH = ARTIFACTS / "wp_model.pkl"
LIVE_PATH = ARTIFACTS / "live_model.json"        # the browser copy: plain trees
WP_BACKTEST = ARTIFACTS / "wp_backtest.json"
FIRST = 2012                                      # first season with a season-ahead pregame forecast
FIRST_TEST = 2016                                 # graded seasons start here
GAME = 2880                                       # seconds in regulation (four 12-minute quarters)
QLEN, OTLEN = 720, 300
POSS_PTS = 1.0                                    # a possession's worth in points, for poss_z
TEMP_BOUNDS = (0.5, 1.5)

FEATURES = ["diff", "pre", "left", "z", "poss", "poss_z", "ot", "home"]
MONO = [1, 1, 0, 1, 1, 1, 0, 1]
PARAMS = dict(max_iter=200, learning_rate=0.05, max_leaf_nodes=16, min_samples_leaf=2000, l2_regularization=1.0,
              early_stopping=False, random_state=0)


# ------------------------------------------------------------------ features
def seconds_left(q, clock):
    """Seconds left in regulation (overtime: seconds left in the overtime period)."""
    q = np.asarray(q, float)
    c = np.asarray(clock, float)
    return np.where(q >= 5, np.minimum(c, OTLEN), (4 - np.clip(q, 1, 4)) * QLEN + c)


def features(diff, pre, q, clock, poss, home) -> pd.DataFrame:
    """The model's inputs, from the home team's view. ``poss`` is 1 when the home team has the ball, -1 the visitors,
    0 nobody. ``home`` is 1, or 0.5 on a neutral floor. The browser builds the same row (wpOf in app.js)."""
    diff, pre, poss = (np.asarray(x, float) for x in (diff, pre, poss))
    left = seconds_left(q, clock)
    ot = (np.asarray(q, float) >= 5).astype(float)
    scale = np.sqrt(np.maximum(left, 1.0) / GAME)
    z = (diff + pre * left / GAME) / scale
    return pd.DataFrame({"diff": diff, "pre": pre, "left": left, "z": z, "poss": poss,
                         "poss_z": poss * POSS_PTS / scale, "ot": ot,
                         "home": np.broadcast_to(np.asarray(home, float), diff.shape).copy()})


def load_states(seasons) -> pd.DataFrame:
    """Every stored game state for these seasons with the game's final score and teams. Games whose play-by-play
    stops short of the final score are left out."""
    from .ingest import season_dir
    out = []
    for s in seasons:
        d = season_dir(s)
        if not (d / "states.parquet").exists():
            continue
        st = pd.read_parquet(d / "states.parquet")
        g = pd.read_parquet(d / "games.parquet", columns=["game_id", "home_score", "away_score", "neutral"])
        st["game_id"] = st["game_id"].astype(str)
        g["game_id"] = g["game_id"].astype(str)
        st = st.merge(g.drop_duplicates("game_id"), on="game_id")
        last = st.groupby("game_id")[["hs", "as_"]].last()
        fin = g.drop_duplicates("game_id").set_index("game_id")
        ok = last.index[(last["hs"] == fin.loc[last.index, "home_score"]) & (last["as_"] == fin.loc[last.index, "away_score"])]
        out.append(st[st["game_id"].isin(ok)].assign(season=s))
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def pregame_margins() -> pd.Series:
    """The season-ahead backtest's pregame margin for the home team, by ESPN event id. (In the NBA data team_a is
    always the visitor, and gid is "E" plus the event id.)"""
    bt = pd.read_parquet(ARTIFACTS / "backtest_games.parquet", columns=["gid", "mu_blend"]).drop_duplicates("gid")
    return pd.Series(-bt["mu_blend"].to_numpy(float), index=bt["gid"].astype(str).str.lstrip("E"))


def frame(states: pd.DataFrame, pre_home: pd.Series | None) -> pd.DataFrame:
    """One row per game state: the features, the season and game, and whether the home team won."""
    pre = states["game_id"].map(pre_home).fillna(0).to_numpy(float) if pre_home is not None else np.zeros(len(states))
    home = np.where(states["neutral"].astype(bool).to_numpy(), 0.5, 1.0)
    F = features(states["hs"] - states["as_"], pre, states["q"], states["clock"], states["poss"], home)
    won = (states["home_score"] > states["away_score"]).astype(float).to_numpy()
    return F.assign(season=states["season"].to_numpy(), game_id=states["game_id"].to_numpy(),
                    q=states["q"].to_numpy(), won=won)


# ------------------------------------------------------------------ model
def fit(F: pd.DataFrame, feats: list[str] = FEATURES):
    from sklearn.ensemble import HistGradientBoostingClassifier
    mono = [MONO[FEATURES.index(f)] for f in feats]
    model = HistGradientBoostingClassifier(**PARAMS, monotonic_cst=mono)
    model.fit(F[feats].to_numpy(float), F["won"].to_numpy(int))
    return model


def _ll(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def calibration(y, p, bins: int = 10) -> list[dict]:
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (p >= lo) & (p < hi if hi < 1 else p <= hi)
        if m.sum():
            out.append({"lo": round(float(lo), 2), "hi": round(float(hi), 2), "n": int(m.sum()),
                        "pred": float(p[m].mean()), "obs": float(y[m].mean())})
    return out


def temperature(z, y) -> float:
    """The number that multiplies log-odds ``z`` to give the best log loss on results ``y``."""
    from scipy.optimize import minimize_scalar
    z, y = np.asarray(z, float), np.asarray(y, float)
    return float(minimize_scalar(lambda t: _ll(y, 1 / (1 + np.exp(-t * z))).mean(), bounds=TEMP_BOUNDS,
                                 method="bounded").x)


def tempered(G: pd.DataFrame) -> np.ndarray:
    """Each graded season's log-odds (column ``z``) times the temperature fitted on earlier graded seasons (the
    first is left as is), as win probabilities."""
    out = 1 / (1 + np.exp(-G["z"].to_numpy(float)))
    for s in sorted(G["season"].unique())[1:]:
        tr, te = (G["season"] < s).to_numpy(), (G["season"] == s).to_numpy()
        t = temperature(G.loc[tr, "z"], G.loc[tr, "y"])
        out[te] = 1 / (1 + np.exp(-t * G.loc[te, "z"].to_numpy(float)))
    return out


def backtest(F: pd.DataFrame, sigma: float = 12.0) -> dict:
    """Season-ahead, moment by moment: each season from 2016 is predicted by a model trained only on earlier seasons,
    its log-odds scaled by a temperature fitted on earlier graded seasons. Compared with the same model unscaled
    ("raw"), without the pregame forecast, and with the pregame forecast alone (held fixed all game, as a normal curve
    with a 12-point spread). ``temp`` is the temperature fitted on every graded season: the live model's."""
    from scipy.stats import norm
    no_pre = [f for f in FEATURES if f not in ("pre", "z")] + ["z0"]
    F = F.assign(z0=(F["diff"] / np.sqrt(np.maximum(F["left"], 1.0) / GAME)))   # z without the forecast
    rows = []
    for s in sorted(F["season"].unique()):
        if s < FIRST_TEST:
            continue
        tr, te = F[F["season"] < s], F[F["season"] == s]
        full = fit(tr)
        bare = _fit_bare(tr, no_pre)
        rows.append(pd.DataFrame({"season": s, "q": te["q"].to_numpy(), "game_id": te["game_id"].to_numpy(),
                                  "y": te["won"].to_numpy(),
                                  "z": full.decision_function(te[FEATURES].to_numpy(float)),
                                  "bare": bare.predict_proba(te[no_pre].to_numpy(float))[:, 1],
                                  "pre": norm.cdf(te["pre"].to_numpy(float) / sigma)}))
        print(f"  [wp backtest {s}] {len(te)} states", flush=True)
    G = pd.concat(rows, ignore_index=True)
    G["raw"] = 1 / (1 + np.exp(-G["z"].to_numpy(float)))
    G["full"] = tempered(G)
    y = G["y"].to_numpy(float)

    def score(k):
        return {"log_loss": float(_ll(y, G[k]).mean()), "brier": float(((G[k] - y) ** 2).mean())}
    by_q = {}
    for q, lab in ((1, "Q1"), (2, "Q2"), (3, "Q3"), (4, "Q4"), (5, "OT")):
        m = ((G["q"] >= 5) if q == 5 else (G["q"] == q)).to_numpy()
        if m.any():
            by_q[lab] = {k: float(_ll(y[m], G.loc[m, k]).mean()) for k in ("full", "bare", "pre")} | {"n": int(m.sum())}
    cal = calibration(y, G["full"].to_numpy())
    ece = sum(c["n"] * abs(c["pred"] - c["obs"]) for c in cal) / len(G)
    return {"seasons": [int(G["season"].min()), int(G["season"].max())], "states": int(len(G)),
            "games": int(G["game_id"].nunique()), "full": score("full"), "raw": score("raw"), "bare": score("bare"),
            "pre": score("pre"), "temp": temperature(G["z"], y), "by_quarter": by_q, "calibration": cal,
            "ece": float(ece), "run": str(today())}


def _fit_bare(F, feats):
    from sklearn.ensemble import HistGradientBoostingClassifier
    mono = [{"diff": 1, "left": 0, "poss": 1, "poss_z": 1, "ot": 0, "home": 1, "z0": 1}[f] for f in feats]
    m = HistGradientBoostingClassifier(**PARAMS, monotonic_cst=mono)
    m.fit(F[feats].to_numpy(float), F["won"].to_numpy(int))
    return m


# ------------------------------------------------------------------ browser export
def trees(model, temp: float = 1.0) -> dict:
    """A fitted HistGradientBoosting model as plain trees. Each tree is four lists over its nodes: feature (-1 for a
    leaf), threshold (or the leaf's value), left child, right child. A row goes left when its value is <= the
    threshold. The output is base + the sum of the leaves it lands in (log-odds). The base and every leaf are
    multiplied by ``temp``, which multiplies the log-odds by it."""
    out = []
    for it in model._predictors:
        f, t, lt, rt = [], [], [], []
        for n in it[0].nodes:
            if n["is_leaf"]:
                f.append(-1); t.append(round(temp * float(n["value"]), 6)); lt.append(0); rt.append(0)  # noqa: E702
            else:
                f.append(int(n["feature_idx"])); t.append(float(n["num_threshold"]))  # noqa: E702
                lt.append(int(n["left"])); rt.append(int(n["right"]))  # noqa: E702
        out.append([f, t, lt, rt])
    return {"base": temp * float(np.ravel(model._baseline_prediction)[0]), "trees": out}


def predict(wp, X, temp: float = 1.0) -> np.ndarray:
    """The live model's win probability: the fitted model's log-odds times the temperature."""
    return 1 / (1 + np.exp(-temp * wp.decision_function(np.asarray(X, float))))


def forest_predict(spec: dict, X: np.ndarray) -> np.ndarray:
    """The browser's tree walk (app.js), in Python: base plus the leaf each row reaches in every tree."""
    X = np.asarray(X, float)
    out = np.full(len(X), spec["base"])
    for f, t, lt, rt in spec["trees"]:
        for r in range(len(X)):
            k = 0
            while f[k] >= 0:
                k = lt[k] if X[r, f[k]] <= t[k] else rt[k]
            out[r] += t[k]
    return out


def export(wp, bt: dict | None = None) -> dict:
    temp = float((bt or {}).get("temp", 1.0))
    spec = {"version": 1, "trained": str(today()), "game": GAME, "poss_pts": POSS_PTS, "temp": temp,
            "wp": {"features": FEATURES, **trees(wp, temp)}}
    if bt:
        spec["backtest"] = {k: bt[k] for k in ("seasons", "states", "games", "full", "ece")}
    LIVE_PATH.write_text(json.dumps(spec, separators=(",", ":")))
    return spec


def load():
    return pickle.loads(WP_PATH.read_bytes()) if WP_PATH.exists() else None


def train(run_backtest: bool = False) -> dict | None:
    """Fit the win probability model on every season since 2012 that has game states and a season-ahead pregame
    forecast (with the backtest first when asked or missing), then write the browser copy. Returns the backtest
    summary, or None when the inputs aren't there yet (no backtest run, or no stored game states)."""
    from .config import current_season
    if not (ARTIFACTS / "backtest_games.parquet").exists():
        print("  win probability: no season-ahead backtest yet (python -m hoop2vec backtest --nba)", flush=True)
        return None
    pre = pregame_margins()
    S = load_states(range(FIRST, current_season()))
    if S.empty:
        print("  win probability: no game states yet (python -m hoop2vec states 2012-2026 --nba)", flush=True)
        return None
    S = S[S["game_id"].isin(pre.index)]
    F = frame(S, pre)
    print(f"  win probability: {len(F):,} states in {F['game_id'].nunique():,} games, "
          f"seasons {F['season'].min()}-{F['season'].max()}", flush=True)
    if run_backtest or not WP_BACKTEST.exists() or "temp" not in json.loads(WP_BACKTEST.read_text()):
        bt = backtest(F)
        WP_BACKTEST.write_text(json.dumps(bt, indent=1))
        from .model_cards import stamp
        stamp("wp_backtest")
    else:
        bt = json.loads(WP_BACKTEST.read_text())
    wp = fit(F)
    WP_PATH.write_bytes(pickle.dumps(wp))
    export(wp, bt)
    from .model_cards import stamp
    stamp("wp")
    return bt


def ready() -> bool:
    return LIVE_PATH.exists() and WP_PATH.exists()
