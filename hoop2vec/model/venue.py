"""Partial home court for neutral-site games played near one team's home.

A neutral-site game used to get home-court credit only through each team's distance to the arena (the linear model's
travel term and the network's dist input). A team playing a "neutral" game in its own city, like Villanova at the
76ers' arena in Philadelphia, now also gets part of a home game: the game's site input (loc) moves from 0 toward +1
for that team. Both game models read loc through site_loc(), so training, the backtest, and live forecasts agree.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import LEAGUE

# league -> (share of a home game, radius in km from the team's home city). Off everywhere: on the men's season-ahead
# backtest (2012-2026, 784 neutral games within 50 km of one team's home) the distance inputs already price these
# games, and every share from 0.25 to 1 made them worse (research/near_home.md). Women's has too few games to tell.
NEAR_HOME: dict[str, tuple[float, float]] = {}
PHI, KM = NEAR_HOME.get(LEAGUE, (0.0, 0.0))


def near(df: pd.DataFrame, km: float | None = None) -> np.ndarray:
    """+1 when only team A's home is within ``km`` of a neutral site, -1 when only team B's is, else 0.
    a_dist / b_dist are log1p(km) from each team's home city to the venue (features.py, predict.pair_frame)."""
    km = KM if km is None else km
    if "a_dist" not in df or "b_dist" not in df:
        return np.zeros(len(df))
    ka = np.expm1(df["a_dist"].to_numpy(float))
    kb = np.expm1(df["b_dist"].to_numpy(float))
    n = (ka < km).astype(float) - (kb < km).astype(float)  # a missing distance counts as far
    return np.where(df["loc"].to_numpy(float) == 0, n, 0.0)


def site_loc(df: pd.DataFrame, phi: float | None = None, km: float | None = None) -> np.ndarray:
    """The site input both game models see: +1 home, -1 away, and on neutral floors 0 or +/-PHI near a team's home."""
    phi = PHI if phi is None else phi
    loc = df["loc"].to_numpy(float)
    if not phi:
        return loc
    return np.where(loc == 0, phi * near(df, km), loc)
