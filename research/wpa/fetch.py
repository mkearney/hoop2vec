"""Save past seasons' game summaries (play-by-play and box scores) so the floor tables can be built without asking the
source twice.

    scripts/s3_data.sh pull nba espn/summary                 # what S3 already has
    python research/wpa/fetch.py 2012-2026 --nba [--jobs 4]  # the rest
    python -m hoop2vec floor 2012-2026 --nba                 # floor tables, read from the saved files
    python -m hoop2vec wpa --nba                             # history/nba/wpa.parquet
    scripts/s3_data.sh push nba espn/summary

Each game is one gzipped file, data/<league>/raw/espn/summary/<season>/<game>.json.gz, trimmed to the parts
sources/pbp.py reads. That's about 16 KB a game, a tenth of the full summary.
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

for lg in ("mens", "womens", "nba", "wnba"):
    if f"--{lg}" in sys.argv:
        os.environ["HOOP2VEC_LEAGUE"] = lg
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import pandas as pd  # noqa: E402

from hoop2vec.config import PRO_LEAGUE, RAW, current_season  # noqa: E402
from hoop2vec.ingest import load_schedule  # noqa: E402
from hoop2vec.sources.pbp import BASE, get_json  # noqa: E402

KEEP = ("header", "boxscore", "gameInfo", "pickcenter", "plays")
DROP = ("wallclock", "sequenceNumber", "pointsAttempted", "shortDescription", "id")


def trim(js: dict) -> dict:
    out = {k: js.get(k) for k in KEEP}
    out["plays"] = [{k: v for k, v in p.items() if k not in DROP} for p in js.get("plays") or []]
    for team in (out.get("boxscore") or {}).get("players") or []:
        for table in team.get("statistics") or []:
            for row in table.get("athletes") or []:
                a = row.get("athlete") or {}
                row["athlete"] = {k: a.get(k) for k in ("id", "displayName", "position", "jersey")}
    return out


def season(s: int, jobs: int):
    t0 = time.time()
    games = load_schedule(s, s >= current_season())
    games = games[games["completed"].astype(bool)]
    if PRO_LEAGUE:                                  # regular season, playoffs, and play-in, as in ingest.py
        kind = pd.to_numeric(games["season_type"], errors="coerce")
        show = games["note"].fillna("").str.contains("All-Star|Rising Stars|Celebrity", case=False)
        games = games[kind.isin([2, 3, 5]) & ~show]
    d = RAW / "espn" / "summary" / str(s)
    d.mkdir(parents=True, exist_ok=True)
    todo = [g for g in games["game_id"].astype(str) if not (d / f"{g}.json.gz").exists()]

    def one(g: str) -> int:
        full = d / f"{g}.json"                      # a full summary saved by an earlier project
        js = json.loads(full.read_text()) if full.exists() else get_json(f"{BASE}/summary?event={g}")
        if not js:
            return 0
        tmp = d / f"{g}.tmp"
        with gzip.open(tmp, "wt", compresslevel=6) as fh:
            json.dump(trim(js), fh, separators=(",", ":"))
        tmp.rename(d / f"{g}.json.gz")
        return 1

    with ThreadPoolExecutor(jobs) as ex:
        n = sum(ex.map(one, todo))
    print(f"{s}: {len(games):,} games, {n:,} of {len(todo):,} missing ones saved in {time.time() - t0:.0f}s", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("seasons")
    ap.add_argument("--jobs", type=int, default=4)
    for lg in ("mens", "womens", "nba", "wnba"):
        ap.add_argument(f"--{lg}", action="store_true")
    args = ap.parse_args()
    a, _, b = args.seasons.partition("-")
    for s in range(int(a), int(b or a) + 1):
        season(s, args.jobs)
