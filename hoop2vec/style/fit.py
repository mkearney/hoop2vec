"""Fit a league's team-identity model from its play-by-play seasons: ``python -m hoop2vec style [--womens]``.

1. Opponent-adjusted, shrunk team-season style tables for every PBP season (two passes: the second uses last
   season, scaled by the estimated year-to-year persistence, as each team's prior).
2. Quality-residualized factor analysis on the completed seasons (StyleModel).
3. Names come from names.py, by the stat that weighs the most on each scale. A scale with no name there is printed.
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from ..config import current_season
from ..ingest import season_dir
from .cards import scales
from .model import StyleModel
from .names import SCALES, key
from .season import (
    STYLE_DIR,
    build_season,
    estimate_persistence,
    load_season,
    priors_from,
)


def _jsonable(o):
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (np.floating, np.integer)):
        return o.item()
    return o


def seasons_available(first: int = 2008):
    return [s for s in range(first, current_season() + 1) if (season_dir(s) / "lineups.parquet").exists()]


def build_tables(seasons=None):
    seasons = seasons or seasons_available()
    cur = current_season()
    STYLE_DIR.mkdir(parents=True, exist_ok=True)
    loaded, p1, metas = {}, {}, {}
    for s in seasons:
        t = time.time()
        loaded[s] = load_season(s)
        p1[s], metas[s], _ = build_season(s, loaded=loaded[s])
        print(f"  style pass 1 {s}: {len(p1[s])} teams ({time.time() - t:.0f}s)", flush=True)
    done = [s for s in seasons if s != cur]
    rho = estimate_persistence({s: p1[s] for s in done})
    (STYLE_DIR / "persistence.json").write_text(json.dumps(rho, indent=1))
    final, fmeta = {}, {}
    for s in seasons:
        pri = None
        if s - 1 in final:
            teams = sorted(set(loaded[s][1]["team_id"]))
            pri = priors_from(final[s - 1], teams, rho, fmeta[s - 1])
        final[s], fmeta[s], _ = build_season(s, priors=pri, loaded=loaded[s])
        print(f"  style pass 2 {s}: coverage={fmeta[s]['_coverage']}", flush=True)
    last = max(done)  # the last completed season is the prior for the live season's daily refresh
    final[last].to_parquet(STYLE_DIR / f"team_season_{last}.parquet", index=False)
    (STYLE_DIR / f"meta_{last}.json").write_text(json.dumps(_jsonable(fmeta[last])))
    return final, fmeta


def fit(tabs, metas):
    cur = current_season()
    train = [s for s in tabs if s != cur and metas[s]["_coverage"]["pbp_share"] > 0.7]
    hist = pd.concat([tabs[s] for s in train], ignore_index=True)
    hist = hist[hist["games"] >= 15].reset_index(drop=True)
    model = StyleModel().fit(hist)
    model.save(STYLE_DIR / "style_model.json")
    from ..model_cards import stamp
    stamp("style")
    hist.to_parquet(STYLE_DIR / "train_table.parquet", index=False)
    print(f"  style model: {len(hist)} team-seasons {train}; factors", {b: s["k"] for b, s in model.spec["blocks"].items()})
    return model


def run():
    tabs, metas = build_tables()
    model = fit(tabs, metas)
    for b, s in model.spec["blocks"].items():
        for w, x in zip(np.array(s["loadings"]).T, scales(model)[b]):
            hi, lo = key(s["cols"], w)
            known = hi in SCALES[b] or f"{hi} {lo}" in SCALES[b]
            print(f"  {b}: {x['name']}, {x['low']} to {x['high']}" + ("" if known else f" (no name for {hi} in names.py)"))
    publish_history(tabs, metas, model)
    return model


def publish_history(tabs, metas, model):
    """Identity cards for every completed PBP season (the site's season picker); the live season is published daily."""
    from .identity import publish_season
    for s in sorted(tabs):
        if s < current_season() and metas[s]["_coverage"]["pbp_share"] > 0.7:
            publish_season(s, tabs[s], metas[s], model)
            print(f"  identity cards {s}")


def refresh_past():
    """Make the completed seasons' cards again, with the model as it is, when box scores behind them have been fixed since
    (sources/nba_pbp.py). ``seasons.json`` keeps which fixes the published cards have."""
    from ..memo import key
    from ..sources.nba_pbp import FILL
    from .identity import load_model, season_list
    fixes = key(FILL.read_bytes()) if FILL.exists() else None
    if fixes == season_list().get("fixes"):
        return
    tabs, metas = build_tables([s for s in seasons_available() if s < current_season()])
    publish_history(tabs, metas, load_model())
    season_list(fixes=fixes)
