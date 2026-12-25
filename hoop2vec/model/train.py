"""Training, inference and backtesting for the matchup network."""
from __future__ import annotations

import json
import math
import os

import numpy as np
import pandas as pd
import torch

from ..config import LEAGUE
from ..features import STYLE, TEAM_FEATS
from . import venue
from .net import CTX, MatchupNet, gaussian_nll

torch.set_num_threads(int(os.environ.get("HOOP2VEC_THREADS", "4")))  # experiments run in parallel set 2

CENTER_SEASON = ["eff_o", "eff_d"] + [f"{s}_{side}" for s in STYLE for side in ("o", "d")] + ["adjt"]
# Women's college trains for 20 epochs (research/wcbb.md, 2026-12-13): it has fewer seasons, so fewer steps per epoch,
# and 20 cut the blend's log loss by about 0.0003 on two seeds. 30 was no better and 40 overfit.
EPOCHS = 20 if LEAGUE == "womens" else 14
ROSTER_COLS = [c for c in TEAM_FEATS if c.split("_")[0] in ("roster", "lineup")] + \
    ["avail_delta", "height", "experience", "star", "bench", "continuity"]
ROSTER_IDX = torch.tensor([TEAM_FEATS.index(c) for c in ROSTER_COLS])  # used only if ROSTER_DROPOUT > 0
ROSTER_DROPOUT = 0.0  # tested 0.05-0.15: hurts accuracy; missing roster is imputed instead
N_MODELS = 5
LR, MAX_LR, WEIGHT_DECAY = 2e-3, 3e-3, 1e-4
POST_WEIGHT, EARLY_WEIGHT = 1.5, 0.6  # sample weights: postseason games, games where a team has played < 3
# Closing lines as a second training target (never an input): where a past game has a line (column line_a), the loss
# adds LINE_WEIGHT x ((mu - line) / LINE_SD)^2 / 2, pulling the predicted margin toward the market's estimate, which
# is less noisy than the final score. sigma is still fit on actual margins only. Off: on the men's backtest
# (2026-11-28) weight 1 made the blend worse by 0.0004 on dev seasons and 0.0010 on the holdout, probably because most
# past lines are ESPN's soft consensus lines. Worth another look once a few seasons of sportsbook lines exist.
LINE_WEIGHT, LINE_SD = 0.0, 6.0
# A played-yesterday flag (rest of one day or less) follows each team's rest input. Days of rest alone didn't teach the
# network the back-to-back: on the season-ahead backtest (2026-12-05) it missed those games by 1.6 points in men's
# college and 1.1 in the NBA, against 0.4 and 0.1 with the flag.
B2B_INPUT = True


def input_names(b2b: bool | None = None) -> list[str]:
    """The network's inputs for one team, in order: TEAM_FEATS, with the played-yesterday flag right after rest."""
    b2b = B2B_INPUT if b2b is None else b2b
    return [x for c in TEAM_FEATS for x in ([c, "b2b"] if c == "rest" and b2b else [c])]


def season_means(feat: pd.DataFrame) -> pd.DataFrame:
    """Per-season league means of the centred columns (from both sides of every game)."""
    cols = {}
    for c in CENTER_SEASON:
        both = pd.concat([feat[["season", f"a_{c}"]].rename(columns={f"a_{c}": c}),
                          feat[["season", f"b_{c}"]].rename(columns={f"b_{c}": c})])
        cols[c] = both.groupby("season")[c].mean()
    return pd.DataFrame(cols)


def season_means_asof(df: pd.DataFrame) -> pd.DataFrame:
    """Per-row league means of the centred columns over games on or before each row's date in its season, i.e. what
    was known that day (every row's features are pre-game). Training and backtests centre with these, so a test game
    in November is never centred with a mean that includes February. Live predictions use the season so far."""
    parts = []
    for side in ("a", "b"):
        x = df[["season", "date"] + [f"{side}_{c}" for c in CENTER_SEASON]]
        parts.append(x.set_axis(["season", "date"] + CENTER_SEASON, axis=1))
    long = pd.concat(parts, ignore_index=True)
    g = long.groupby(["season", "date"])[CENTER_SEASON]
    tot, cnt = g.sum().groupby(level=0).cumsum(), g.count().groupby(level=0).cumsum()
    means = tot / cnt.where(cnt > 0)
    return means.reindex(pd.MultiIndex.from_arrays([df["season"], df["date"]])).set_axis(df.index)


def team_matrix(df: pd.DataFrame, side: str, smeans: pd.DataFrame, feats=None,
                row_means: pd.DataFrame | None = None, b2b: bool | None = None) -> np.ndarray:
    b2b = B2B_INPUT if b2b is None else b2b
    out = []
    sm = row_means if row_means is not None else smeans.reindex(df["season"].to_numpy())
    for c in feats or TEAM_FEATS:
        v = df[f"{side}_{c}"].to_numpy(float).copy()
        if c in CENTER_SEASON:
            v = v - sm[c].to_numpy()
        elif c == "elo":
            v = v - 1500.0
        elif c == "games":
            v = np.log1p(np.nan_to_num(v))
        elif c == "rest":
            if b2b:
                out.append(np.clip(v, 0, 10))
                v = (v <= 1).astype(float)
            else:
                v = np.clip(v, 0, 10)
        out.append(v)
    return np.column_stack(out)


def ctx_matrix(df: pd.DataFrame) -> np.ndarray:
    d = df.copy()
    d["neutral"] = (d["loc"] == 0).astype(float)
    d["loc"] = venue.site_loc(df)  # after the neutral flag: a neutral site near one team's home stays neutral
    d["is_ncaa"] = d["is_ncaa"].astype(float)
    d["day"] = d["day"] / 100.0
    return d[CTX].to_numpy(float)


class Normalizer:
    def __init__(self, mean=None, std=None):
        self.mean, self.std = mean, std

    def fit(self, xa, xb):
        x = np.vstack([xa, xb])
        self.mean = np.nanmean(x, 0)
        self.std = np.nanstd(x, 0) + 1e-6
        return self

    def __call__(self, x):
        z = (x - self.mean) / self.std
        return np.nan_to_num(np.clip(z, -5, 5))

    def to_dict(self):
        return {"mean": self.mean.tolist(), "std": self.std.tolist()}


def prepare(df, smeans, norm=None, feats=None, row_means=None, b2b=None):
    xa = team_matrix(df, "a", smeans, feats, row_means, b2b)
    xb = team_matrix(df, "b", smeans, feats, row_means, b2b)
    if norm is None:
        norm = Normalizer().fit(xa, xb)
    return norm(xa), norm(xb), ctx_matrix(df), norm


def train_models(df: pd.DataFrame, smeans, n_models=N_MODELS, epochs=None, seed=0, verbose=False,
                 val: pd.DataFrame | None = None, feats=None):
    epochs = EPOCHS if epochs is None else epochs
    df = df[df["played"] & df["margin"].notna()]
    xa, xb, cx, norm = prepare(df, smeans, feats=feats, row_means=season_means_asof(df))
    y = df["margin"].to_numpy(float)
    w = np.where(df["is_post"] > 0, POST_WEIGHT, 1.0) * np.where((df["a_games"] < 3) | (df["b_games"] < 3), EARLY_WEIGHT, 1.0)
    T = lambda a: torch.tensor(a, dtype=torch.float32)  # noqa: E731
    xa_t, xb_t, cx_t, y_t, w_t = map(T, (xa, xb, cx, y, w))
    line = df["line_a"].to_numpy(float) if (LINE_WEIGHT > 0 and "line_a" in df) else np.full(len(df), np.nan)
    has_t, line_t = T(np.isfinite(line).astype(float)), T(np.nan_to_num(line))
    if val is not None:
        vxa, vxb, vcx, _ = prepare(val, smeans, norm, feats=feats, row_means=season_means_asof(val))
        vy = val["margin"].to_numpy(float)
    models = []
    n = len(y)
    for m in range(n_models):
        torch.manual_seed(seed * 100 + m)
        rng = np.random.default_rng(seed * 100 + m)
        net = MatchupNet(xa.shape[1])
        opt = torch.optim.AdamW(net.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
        sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=MAX_LR, total_steps=epochs * math.ceil(n / 1024))
        for ep in range(epochs):
            net.train()
            perm = rng.permutation(n)
            # random side swap = data augmentation (model is antisymmetric anyway)
            for i in range(0, n, 1024):
                idx = perm[i:i + 1024]
                ba, bb = xa_t[idx].clone(), xb_t[idx].clone()
                # feature-group dropout: teach the net to cope with missing player data
                for bx in (ba, bb) if ROSTER_DROPOUT > 0 else ():
                    drop = torch.rand(len(idx)) < ROSTER_DROPOUT
                    bx[drop.nonzero(as_tuple=True)[0][:, None], ROSTER_IDX] = 0.0
                mu, sg = net(ba, bb, cx_t[idx])
                loss = gaussian_nll(mu, sg, y_t[idx], w_t[idx])
                if LINE_WEIGHT > 0:
                    hl = has_t[idx]
                    loss = loss + LINE_WEIGHT * (hl * ((mu - line_t[idx]) / LINE_SD) ** 2).sum() / (2 * len(idx))
                opt.zero_grad()
                loss.backward()
                opt.step()
                sched.step()
            if verbose and val is not None:
                mu, sg = predict_raw([net], vxa, vxb, vcx)
                p = norm_cdf(mu / sg)
                ll = log_loss(vy > 0, p)
                print(f"  model {m} epoch {ep}: val rmse {np.sqrt(np.mean((vy - mu) ** 2)):.3f} ll {ll:.4f}")
        net.eval()
        models.append(net)
    return models, norm


def predict_raw(models, xa, xb, cx):
    T = lambda a: torch.tensor(a, dtype=torch.float32)  # noqa: E731
    mus, sgs = [], []
    with torch.no_grad():
        for net in models:
            net.eval()
            mu, sg = net(T(xa), T(xb), T(cx))
            mus.append(mu.numpy())
            sgs.append(sg.numpy())
    mu = np.mean(mus, 0)
    # mixture variance: within + between model spread
    var = np.mean(np.square(sgs), 0) + np.var(mus, 0)
    return mu, np.sqrt(var)


def has_b2b(models, feats=None) -> bool:
    """Whether these networks take the played-yesterday flag (ones saved before it was added take one input fewer)."""
    return models[0].enc[0].in_features > len(feats or TEAM_FEATS)


def predict_df(models, norm, smeans, df, feats=None, row_means=None):
    xa, xb, cx, _ = prepare(df, smeans, norm, feats=feats, row_means=row_means, b2b=has_b2b(models, feats))
    mu, sg = predict_raw(models, xa, xb, cx)
    return mu, sg, norm_cdf(mu / sg)


def norm_cdf(z):
    from scipy.stats import norm

    return norm.cdf(z)


def log_loss(y, p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


# ---------------------------------------------------------------- persistence / web
def save(models, norm, smeans, path):
    torch.save({"state": [m.state_dict() for m in models], "d_team": models[0].enc[0].in_features,
                "h": models[0].enc[0].out_features, "e": models[0].enc[3].out_features,
                "features": TEAM_FEATS, "norm": norm.to_dict(), "smeans": smeans.reset_index().to_dict(orient="list")}, path)


def load(path):
    blob = torch.load(path, weights_only=False)
    # networks saved before they carried their inputs' names took the season's roster strength
    had = blob.get("features") or [c.replace("lineup", "roster") for c in TEAM_FEATS]
    if had != TEAM_FEATS:
        raise ValueError(f"{path} was trained on other inputs ({sorted(set(had) ^ set(TEAM_FEATS))}); retrain it")
    models = []
    for st in blob["state"]:
        m = MatchupNet(blob["d_team"], h=blob.get("h", 64), e=blob.get("e", 24))
        m.load_state_dict(st)
        m.eval()
        models.append(m)
    norm = Normalizer(np.array(blob["norm"]["mean"]), np.array(blob["norm"]["std"]))
    smeans = pd.DataFrame(blob["smeans"]).set_index("season")
    return models, norm, smeans


def export_web(models, norm, path, extra=None):
    """Weights as JSON for the in-browser matchup calculator."""
    def r(t):
        return np.round(t.detach().numpy().astype(float), 5).tolist()

    nets = []
    for m in models:
        nets.append({
            "enc0": [r(m.enc[0].weight), r(m.enc[0].bias)], "enc1": [r(m.enc[3].weight), r(m.enc[3].bias)],
            "pair0": [r(m.pair[0].weight), r(m.pair[0].bias)], "pair1": [r(m.pair[3].weight), r(m.pair[3].bias)],
            "skip": r(m.skip.weight)[0], "hca": float(m.hca.detach()),
            "sig0": [r(m.sig[0].weight), r(m.sig[0].bias)], "sig1": [r(m.sig[2].weight), r(m.sig[2].bias)],
        })
    blob = {"features": input_names(has_b2b(models)), "ctx": CTX, "norm": norm.to_dict(), "nets": nets, **(extra or {})}
    with open(path, "w") as f:
        json.dump(blob, f, separators=(",", ":"))
