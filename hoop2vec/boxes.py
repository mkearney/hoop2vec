"""Fixes box scores that can't be right, before anything reads them.

A team's line and its players' lines check each other. The baskets and free throws have to make the final score, and
the players' lines have to add up to the team's. A few games a season fail, for two reasons:

- A number was typed over another one, like 1011 shots for 10 corrected to 11. It keeps its last two digits.
- The team's line is blank, or it doesn't match its score. It's added up from its players' lines.

Older women's college games often list only some of the players. Those lines fall short of the final score, so they're
never used to change the team's.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

SAME = ["fgm", "fga", "tpm", "tpa", "ftm", "fta", "ast", "stl", "blk", "pf"]   # a team's count is its players' total
OWN = {"oreb": 12, "dreb": 12, "tov": 8}    # a team gets a few of these that no player does, but not more than this
STATS = [*SAME, *OWN]
SLACK = 3           # scorers disagree by a few, so only a bigger gap counts as a mistake


def mend(games: pd.DataFrame, teams: pd.DataFrame, players: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, int]:
    """The team and player lines of a season's games with the impossible ones fixed, and how many were."""
    P, T = players.copy(), teams.copy()
    n = 0
    for c in ["min", *STATS]:
        typo = pd.to_numeric(P[c], errors="coerce") >= 100
        if typo.any():
            P.loc[typo, c] = P.loc[typo, c] % 100
            n += int(typo.sum())
    ids = ["game_id", "team_id"]
    final = pd.concat([games[["game_id", f"{x}_id", f"{x}_score"]].set_axis([*ids, "final"], axis=1).astype(
        {c: str for c in ids}) for x in ("home", "away")]).drop_duplicates(ids).set_index(ids)["final"]
    at = pd.MultiIndex.from_frame(T[ids].astype(str))
    score = pd.to_numeric(final.reindex(at), errors="coerce").to_numpy(float)
    S = P[["pts", *STATS]].astype(float).groupby([P[c].astype(str) for c in ids]).sum().reindex(at)
    made = lambda x: (2 * x["fgm"] + x["tpm"] + x["ftm"]).to_numpy(float)  # noqa: E731
    whole = (score > 0) & (S["pts"].to_numpy() == score) & (made(S) == score)
    t = T[STATS].astype(float).set_axis(at)
    gap = t - S
    wrong = (made(t) != score) | (gap[SAME].abs() > SLACK).any(axis=1).to_numpy() | t.isna().any(axis=1).to_numpy()
    for c, most in OWN.items():
        wrong |= ~gap[c].between(-SLACK, most).to_numpy()
    fix = whole & wrong
    if fix.any():
        T.loc[fix, STATS] = S.loc[fix, STATS].to_numpy()
        T.loc[fix, "reb"] = T.loc[fix, "oreb"] + T.loc[fix, "dreb"]
    return T, P, n + int(fix.sum())


def repair(season: int):
    """Fix a season's tables on disk. Does nothing when they're already right."""
    from .config import LEAGUE
    from .ingest import season_dir
    d = season_dir(season)
    if not (d / "player_games.parquet").exists():
        return
    ids = ["game_id", "team_id"]
    G = pd.read_parquet(d / "games.parquet", columns=["game_id", "home_id", "home_score", "away_id", "away_score"])
    T = pd.read_parquet(d / "team_games.parquet", columns=[*ids, "reb", *STATS])
    P = pd.read_parquet(d / "player_games.parquet", columns=[*ids, "min", "pts", *STATS])
    t, p, n = mend(G, T, P)
    for name, old, new in (("team_games", T, t), ("player_games", P, p)):
        if not old.equals(new):
            x = pd.read_parquet(d / f"{name}.parquet")
            x[new.columns] = new
            x.to_parquet(d / f"{name}.parquet", index=False)
    if n:
        print(f"[{LEAGUE} {season}] {n} box score lines fixed", flush=True)
