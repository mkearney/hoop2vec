"""Closing betting lines (benchmark only, never a model input) from ESPN's pickcenter.

The pickcenter's "consensus" line isn't always the close. In 2014-2017 it matches ESPN's "Opening" entry in 82-97
percent of games, while the sportsbooks listed beside it sit about 1.3 points away. In 2018-2023 it names the wrong
favorite in about 2 percent of men's college games (a 7.5-point favorite stored as a 7.5-point underdog). For
2014-2023, lines_close.parquet holds the median closing spread across the sportsbooks in ESPN's odds list
(research/fetch_odds.py downloads it; build_close() writes the file), and collect() puts it in place of the
pickcenter line. A game gets no line in those seasons when its odds list has no sportsbook (only rating sites, which
disagree on sign), or when the books and a rating site name opposite favorites by 2 or more points (about 250
men's college games, mostly November 2017, where the books' teams look swapped and neither side tracks results). From 2026 on the pickcenter line is a sportsbook's close.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from .config import HIST, PROC, RAW

LINES = HIST / "lines.parquet"
CLOSE = HIST / "lines_close.parquet"
CLOSE_SEASONS = range(2014, 2024)  # seasons where the pickcenter consensus is the opener or sometimes flipped
NOT_BOOKS = ("live", "consensus", "numberfire", "teamrankings", "accuscore", "opening")  # entries that aren't a book's close


def collect(seasons=None) -> pd.DataFrame:
    """Gather lines from ingested play-by-play game tables (and the committed history file)."""
    frames = [pd.read_parquet(LINES)] if LINES.exists() else []
    for d in sorted((PROC / "pbp").glob("*/games.parquet")):
        s = int(d.parent.name)
        if seasons and s not in seasons:
            continue
        g = pd.read_parquet(d)
        if "home_line" not in g:
            continue
        g = g[g["home_line"].notna() | g["total_line"].notna()]
        frames.append(pd.DataFrame({"season": s, "event_id": g["game_id"].astype(str), "home_id": g["home_id"].astype(str),
                                    "away_id": g["away_id"].astype(str), "home_line": g["home_line"].astype(float),
                                    "total_line": g["total_line"].astype(float), "provider": g["line_provider"]}))
    if not frames:
        return pd.DataFrame(columns=["season", "event_id", "home_id", "away_id", "home_line", "total_line", "provider"])
    return apply_close(pd.concat(frames, ignore_index=True).drop_duplicates("event_id", keep="last"))


def apply_close(lines: pd.DataFrame, close: pd.DataFrame | None = None) -> pd.DataFrame:
    """Put the sportsbooks' closing spread in place of the pickcenter line for every game in lines_close.parquet
    (a missing value there means no sportsbook listed the game, so it gets no line)."""
    if close is None:
        close = pd.read_parquet(CLOSE) if CLOSE.exists() else None
    if close is None or close.empty or lines.empty:
        return lines
    fix = dict(zip(close["event_id"].astype(str), close["home_line"].astype(float)))
    out = lines.copy()
    ev = out["event_id"].astype(str)
    has = ev.isin(fix.keys())
    out.loc[has, "home_line"] = ev[has].map(fix).astype(float)
    return out


def book_close(odds: dict) -> float | None:
    """Median home spread across the sportsbooks in one ESPN odds list (negative = home favored). None when no book
    is listed, or when the books and teamrankings name opposite favorites by 2+ points (a garbled entry)."""
    vals, check = [], None
    for it in odds.get("items") or []:
        name = ((it.get("provider") or {}).get("name") or "").lower()
        try:
            sp = float(it["spread"])
        except (KeyError, TypeError, ValueError):
            continue
        if name == "teamrankings":
            check = sp
        if not any(k in name for k in NOT_BOOKS):
            vals.append(sp)
    if not vals:
        return None
    med = float(np.median(vals))
    if check is not None and abs(med) >= 2 and abs(check) >= 2 and np.sign(med) != np.sign(check):
        return None
    return med


def build_close(seasons=CLOSE_SEASONS) -> pd.DataFrame:
    """Write lines_close.parquet from the odds lists in data/<league>/raw/espn/odds/<season>/<event>.json (every game
    with a list gets a row; NaN where no sportsbook is in it)."""
    rows = []
    for s in seasons:
        for f in sorted((RAW / "espn" / "odds" / str(s)).glob("*.json")):
            v = book_close(json.loads(f.read_text() or "{}"))
            rows.append({"season": s, "event_id": f.stem, "home_line": np.nan if v is None else v})
    out = pd.DataFrame(rows, columns=["season", "event_id", "home_line"])
    HIST.mkdir(exist_ok=True)
    out.to_parquet(CLOSE, compression="zstd", compression_level=19, index=False)
    return out


def save(lines: pd.DataFrame):
    HIST.mkdir(exist_ok=True)
    lines.to_parquet(LINES, compression="zstd", compression_level=19, index=False)


def for_games(feat: pd.DataFrame, games: pd.DataFrame, lines: pd.DataFrame) -> pd.DataFrame:
    """Line from team_a's perspective (expected margin of team_a), keyed by (season, gid)."""
    g = games[["season", "gid", "event_id", "a_id"]].dropna(subset=["event_id"]).copy()
    g["event_id"] = g["event_id"].astype(str)
    g = g.merge(lines[["event_id", "home_id", "home_line", "total_line", "provider"]], on="event_id")
    g = g[g["home_line"].notna()]
    g["line_a"] = (-g["home_line"]).where(g["a_id"].astype(str) == g["home_id"], g["home_line"])
    g["line_a"] = g["line_a"].astype(float)
    g["book"] = g["provider"].map(is_book)  # a real sportsbook's line
    return g[["season", "gid", "line_a", "total_line", "book"]]


def is_book(provider) -> bool:
    """Whether a pickcenter provider is a sportsbook (the consensus and rating sites like teamrankings aren't)."""
    name = "" if provider is None or pd.isna(provider) else str(provider).lower().strip()
    return bool(name) and not any(k in name for k in NOT_BOOKS)
