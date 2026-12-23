"""Which of two sets of player values says more about the next season's lineups?

    python research/wpa/values.py BEFORE AFTER --nba [--jobs 4]      # or --wnba

BEFORE and AFTER are folders with a league's pg_<season>.parquet files (data/<league>/processed, from a run of the old
code and the new). Each season's values, averaged over a player's minutes and steadied with 500 average minutes, predict
every lineup stint's margin in the next season. The score is the percent of the variation in those margins they explain,
the same as ``next`` in test.py. It also prints the slope: 1 means a lineup one point better on paper is one point better
on the floor.

Needs each season's floor table (``python -m hoop2vec floor 2008-2026 --nba``; design/s3_data.md for the raw files).
"""
from __future__ import annotations

import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
for lg in ("nba", "wnba"):
    if f"--{lg}" in sys.argv:
        os.environ["HOOP2VEC_LEAGUE"] = lg
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from hoop2vec import wpa as W  # noqa: E402
from hoop2vec.config import FIRST_SEASON, GAME_MINUTES, LEAGUE, current_season  # noqa: E402

PAD = 500.0         # average minutes added to each player's season
PACE = {"nba": 96.0, "wnba": 79.0}.get(LEAGUE, 70.0)      # possessions in a game, to read stints per 100


def rates(folder: Path, season: int) -> pd.Series:
    """Each player's value for a season, per 100 possessions, steadied and centered on the average minute."""
    g = pd.read_parquet(folder / f"pg_{season}.parquet", columns=["pid", "min", "bpm"]).dropna()
    m = g.groupby(g["pid"].astype("int64"))["min"].sum()
    v = (g["bpm"] * g["min"]).groupby(g["pid"].astype("int64")).sum() / m
    return (v - np.average(v, weights=m)) * m / (m + PAD)


def stints(season: int) -> tuple[pd.DataFrame, np.ndarray]:
    """Every stretch with the same ten players: the ten ids, seconds, and the home team's margin (``y``, per game's
    worth of possessions / 100), plus a flag for home court."""
    F, G = W._games(season)
    d, gid = (F["hs"] - F["as_"]).to_numpy(float), F["game_id"].to_numpy()
    q, clock = F["q"].to_numpy(), F["clock"].to_numpy(float)
    same = np.r_[False, gid[1:] == gid[:-1]]
    F = F.assign(dm=np.where(same, d - np.r_[0, d[:-1]], 0),
                 dt=np.where(same & np.r_[False, q[1:] == q[:-1]], np.r_[0, clock[:-1]] - clock, 0).clip(0))
    S = F[(F[W.SLOTS] > 0).all(axis=1)].groupby(["game_id"] + W.SLOTS, as_index=False, sort=False)[["dm", "dt"]].sum()
    S = S[S["dt"] > 0]
    return S, 1.0 - S["game_id"].map(G.set_index("game_id")["neutral"]).astype(float).to_numpy()


def season(args) -> tuple[int, list]:
    s, folders = args
    S, home = stints(s + 1)
    w = S["dt"].to_numpy(float)
    y = S["dm"].to_numpy(float) / w * GAME_MINUTES * 60 * 100 / PACE       # margin per 100 possessions
    X = np.c_[np.ones(len(S)), home] * np.sqrt(w)[:, None]
    res = lambda v: v * np.sqrt(w) - X @ np.linalg.lstsq(X, v * np.sqrt(w), rcond=None)[0]  # noqa: E731
    ids, yy, out = S[W.SLOTS].to_numpy(), res(y), []
    for f in folders:
        v = rates(f, s).reindex(ids.ravel()).fillna(0.0).to_numpy().reshape(ids.shape)
        z = res(v[:, :5].sum(axis=1) - v[:, 5:].sum(axis=1))
        out.append((100 * float((z @ yy) ** 2 / ((z @ z) * (yy @ yy))), float(z @ yy / (z @ z))))
    return s, out


def main():
    folders = [Path(a) for a in sys.argv[1:] if not a.startswith("--") and not a.isdigit()]
    jobs = int(sys.argv[sys.argv.index("--jobs") + 1]) if "--jobs" in sys.argv else 4
    from hoop2vec.ingest import season_dir
    ready = [s for s in range(FIRST_SEASON, current_season() + 1) if (season_dir(s) / "floor.parquet").exists()]
    with ProcessPoolExecutor(jobs) as ex:
        R = dict(ex.map(season, [(s, folders) for s in ready if s + 1 in ready]))
    A = np.array([R[s] for s in sorted(R)])              # season x folder x (percent explained, slope)
    for i, f in enumerate(folders):
        d = A[:, i, 0] - A[:, 0, 0]
        print(f"{str(f)[-40:]:42s} explains {A[:, i, 0].mean():.3f} percent (slope {A[:, i, 1].mean():.2f})"
              + (f", {100 * d.mean() / A[:, 0, 0].mean():+.0f} percent more, better in {(d > 0).sum()} of {len(d)}" if i else ""))
    print("seasons", min(R), "to", max(R), "predicting the next one")


if __name__ == "__main__":
    main()
