"""Incrementally ingest ESPN game summaries (box score + play-by-play + closing line) for one season.

Each summary is parsed on the fly into compact tables under data/processed/pbp/<season>/ (raw JSON is
never kept): games, team_games, player_games, lineups, shots. Completed seasons only need this once (to build the
style tables in artifacts/style/); the daily job fetches just the new games of the current season.

``shots`` (located field-goal attempts for player shot charts) came later than the other tables. ``shot_games``
lists the games whose summaries were parsed with it, so games ingested before it can be fetched again once for their
shots: automatically for the current season, and with ``python -m hoop2vec shots 2008-2026`` for past ones.

``states`` (leagues with live game pages: score, clock, and possession through each game, for in-game win probability)
works the same way, with ``state_games``: ``python -m hoop2vec states 2012-2026 --nba`` fetches past seasons once.
So does ``floor`` (every league: the players on the floor for every play, for win probability added), with
``floor_games`` and ``python -m hoop2vec floor 2012-2026 --nba``. Its games are also fetched again, once, when the way
they're read changes (floor.READING).

A game whose summary is on disk (data/<league>/raw/espn/summary/<season>/<game>.json.gz, pulled from S3 with
scripts/s3_data.sh) is read from there instead of from ESPN.
"""
from __future__ import annotations

import gzip
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import timedelta

import pandas as pd

from .config import PROC, RAW, current_season, today
from .floor import READING
from .sources.pbp import BASE, get_json, parse_summary, scoreboard, season_dates

TABLES = ("games", "team_games", "player_games", "lineups", "shots", "shot_games", "states", "state_games", "floor",
          "floor_games")
SHOT_TABLES = ("shots", "shot_games")
PBP = PROC / "pbp"
# tables added after the first ingest: (rows, games parsed with it). Games ingested before one was kept get fetched
# again once, for that table alone.
LATER = {"shots": "shot_games", "states": "state_games", "floor": "floor_games"}


def season_dir(season: int):
    return PBP / str(season)


def load_schedule(season: int, refresh_recent: bool) -> pd.DataFrame:
    f = RAW / "pbp_schedule" / f"{season}.parquet"
    f.parent.mkdir(parents=True, exist_ok=True)
    t = today()
    old = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=["game_id", "date", "completed", "season_type"])
    have = set(old["date"]) if len(old) else set()
    days = [d for d in season_dates(season, end=t)
            if d.isoformat() not in have or (refresh_recent and (t - d) <= timedelta(days=3))]
    rows = []
    with ThreadPoolExecutor(8) as ex:
        for res in ex.map(scoreboard, days):
            rows += res
    new = pd.DataFrame(rows)
    if len(new):
        old = old[~old["date"].isin(set(new["date"]))] if len(old) else old
    empty = sorted({d.isoformat() for d in days} - (set(new["date"]) if len(new) else set()))
    filler = pd.DataFrame({"game_id": [None] * len(empty), "date": empty, "completed": False, "season_type": None})
    sched = pd.concat([x for x in (old, new, filler) if len(x)], ignore_index=True)
    # never cache "no games" for recent days: they may be filled in later
    sched = sched[~(sched["game_id"].isna() & (pd.to_datetime(sched["date"]).dt.date >= t - timedelta(days=1)))]
    sched.to_parquet(f, index=False)
    return sched[sched["game_id"].notna()].drop_duplicates("game_id")


def summary(gid, season: int) -> dict | None:
    """A game's summary, from disk when it's there."""
    f = RAW / "espn" / "summary" / str(season) / f"{gid}.json.gz"
    if f.exists():
        with gzip.open(f, "rt") as fh:
            return json.load(fh)
    return get_json(f"{BASE}/summary?event={gid}")


def _fetch(gid: str, season: int):
    js = summary(gid, season)
    if not js:
        return None
    try:
        return parse_summary(js, season)
    except Exception as e:  # keep crawling; log
        print(f"  parse error {gid}: {e!r}", flush=True)
        return None


def _blank(existing: dict) -> set:
    """Games stored without a box score: neither team has a shot."""
    t = existing["team_games"]
    if t is None or t.empty:
        return set()
    shots = t["fga"].astype(float).fillna(0).groupby(t["game_id"].astype(str)).sum()
    return set(shots.index[shots <= 0])


def _drop_old_readings(tables: dict, season: int):
    """Take out the floor rows of games read under an older floor.READING, so they get read again."""
    g = tables["floor_games"]
    now = g.get("reading", pd.Series(1, index=g.index)).fillna(1) == READING
    if now.all():
        return
    old = set(g.loc[~now, "game_id"].astype(str))
    tables["floor_games"] = g[now]
    if tables["floor"] is not None:
        tables["floor"] = tables["floor"][~tables["floor"]["game_id"].astype(str).isin(old)]
    for f in (PROC / "wpa").glob(f"{season}.*.pkl"):      # games scored from the old rows (wpa.scored)
        f.unlink()


def ingest_season(season: int, workers: int = 8, refresh_recent: bool | None = None, shots: bool | None = None,
                  states: bool | None = None, floor: bool | None = None):
    """Fetch this season's new completed games. ``shots`` (default: current season only) also fetches, once, the
    games ingested before shot locations were kept, and stores only their shots. ``states`` does the same for game
    states (leagues with live game pages), and ``floor`` for who was on the floor for each play."""
    from .config import LIVE_GAMES
    refresh_recent = season >= current_season() if refresh_recent is None else refresh_recent
    shots = season >= current_season() if shots is None else shots
    states = LIVE_GAMES and (season >= current_season() if states is None else states)
    floor = season >= current_season() if floor is None else floor
    t0 = time.time()
    sched = load_schedule(season, refresh_recent)
    sched = sched[sched["completed"].astype(bool)]
    from .config import PRO_LEAGUE
    if PRO_LEAGUE:  # regular season (2), playoffs (3), NBA play-in (5); no preseason or All-Star exhibitions
        st = pd.to_numeric(sched["season_type"], errors="coerce")
        sched = sched[st.isin([2, 3, 5]) & ~sched.get("note", pd.Series("", index=sched.index)).fillna("")
                      .str.contains("All-Star|Rising Stars|Celebrity", case=False)]
    out = season_dir(season)
    out.mkdir(parents=True, exist_ok=True)
    existing = {t: pd.read_parquet(out / f"{t}.parquet") if (out / f"{t}.parquet").exists() else None for t in TABLES}
    done = set(existing["games"]["game_id"].astype(str)) if existing["games"] is not None else set()
    blank = _blank(existing) if season >= current_season() else set()   # ESPN may have posted the box score since
    done -= blank
    if floor and existing["floor_games"] is not None:
        _drop_old_readings(existing, season)
    todo = [g for g in sched["game_id"] if g not in done]
    missing = {}   # game -> the later tables it lacks
    for t, on in (("shots", shots), ("states", states), ("floor", floor)):
        if on and done:
            have = set(existing[LATER[t]]["game_id"].astype(str)) if existing[LATER[t]] is not None else set()
            for g in done - have:
                missing.setdefault(g, set()).add(t)
    redo = sorted(missing)
    print(f"[pbp {season}] {len(sched)} completed games, {len(todo)} to fetch"
          + (f", {len(redo)} to re-fetch for {' and '.join(sorted(set().union(*missing.values())))}" if redo else ""),
          flush=True)
    acc = {t: [] for t in TABLES}
    n = 0

    def flush():
        for t in TABLES:
            if not acc[t]:
                continue
            df = pd.concat(acc[t], ignore_index=True) if t == "floor" else pd.DataFrame(acc[t])
            if existing[t] is not None:
                old = existing[t]
                if blank:       # a game asked for again replaces its old rows
                    old = old[~old["game_id"].astype(str).isin(blank & set(df["game_id"].astype(str)))]
                df = pd.concat([old, df], ignore_index=True)
            df.to_parquet(out / f"{t}.parquet", index=False)
            existing[t] = df
            acc[t] = []

    jobs = [(g, None) for g in todo] + [(g, missing[g]) for g in redo]
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(_fetch, g, season): (g, only) for g, only in jobs}
        for fu in as_completed(futs):
            gid, only = futs[fu]
            r = fu.result()
            if r is None:
                continue
            g, tg, pg, lu, sh, st, fl = r
            if only is None:
                acc["games"].append(g)
                acc["team_games"] += tg
                acc["player_games"] += pg
                acc["lineups"] += lu
            if only is None or "shots" in only:
                acc["shots"] += sh
                acc["shot_games"].append({"game_id": str(g["game_id"])})
            if LIVE_GAMES and (only is None or "states" in only):
                acc["states"] += st
                acc["state_games"].append({"game_id": str(g["game_id"])})
            if only is None or "floor" in only:
                if fl is not None:
                    acc["floor"].append(fl)
                acc["floor_games"].append({"game_id": str(g["game_id"]), "reading": READING})
            n += 1
            if n % 1000 == 0:
                flush()
                print(f"  [pbp {season}] {n}/{len(jobs)} ({time.time() - t0:.0f}s)", flush=True)
    flush()
    print(f"[pbp {season}] {n} games fetched in {time.time() - t0:.0f}s", flush=True)
    return n
