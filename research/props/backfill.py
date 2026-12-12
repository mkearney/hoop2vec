"""Prop-bet study (research/props.md): save ESPN's NBA prop boards for every completed game, 2022-23 on.

One gzipped JSON file per game and book: data/nba/raw/espn/props/<season>/<event>_<book>.json.gz, the propBets
response as ESPN sends it (all pages merged into "items"). A game whose book has no props gets an empty marker file
(<event>_<book>.none) so a rerun skips it. Files already on disk are skipped, so run scripts/s3_data.sh pull nba
espn/props first and push afterward.

Books per season: 2022-23 DraftKings (40, whose "current" numbers are in-game, so openers only) and MGM (47);
2023-24 ESPN BET (58) and MGM; 2024-25 ESPN BET; 2025-26 ESPN BET, then DraftKings (100); 2026-27 DraftKings.

    python research/props/backfill.py 2023 2024 2025 2026 2027
"""
import gzip
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "nba" / "raw"
OUT = RAW / "espn" / "props"
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba"
UA = "hoop2vec-research/1.0 (non-commercial academic research)"
BOOKS = {2023: ["40", "47"], 2024: ["58", "47"], 2025: ["58"], 2026: ["58", "100"], 2027: ["100"]}


def get(url, tries=4):
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 ** i)
        except Exception:
            time.sleep(2 ** i)
    raise RuntimeError(url)


def one(job):
    season, eid, book = job
    d = OUT / str(season)
    f, none = d / f"{eid}_{book}.json.gz", d / f"{eid}_{book}.none"
    if f.exists() or none.exists():
        return "skip"
    r = get(f"{CORE}/events/{eid}/competitions/{eid}/odds/{book}/propBets?limit=1000&page=1")
    if not r or not r.get("items"):
        none.touch()
        return "none"
    items = list(r["items"])
    for p in range(2, int(r.get("pageCount") or 1) + 1):
        items += (get(f"{CORE}/events/{eid}/competitions/{eid}/odds/{book}/propBets?limit=1000&page={p}") or {}).get("items", [])
    r["items"] = items
    with gzip.open(f, "wt") as fh:
        json.dump(r, fh, separators=(",", ":"))
    return "ok"


def main(seasons):
    jobs = []
    for s in seasons:
        sch = pd.read_parquet(RAW / "pbp_schedule" / f"{s}.parquet")
        sch = sch[sch["completed"].astype(bool) & sch["season_type"].isin([2, 3, 5])]
        (OUT / str(s)).mkdir(parents=True, exist_ok=True)
        jobs += [(s, str(g), b) for g in sch["game_id"] for b in BOOKS[s]]
    print("jobs", len(jobs), flush=True)
    n = {"ok": 0, "none": 0, "skip": 0}
    with ThreadPoolExecutor(6) as ex:
        for i, res in enumerate(ex.map(one, jobs)):
            n[res] += 1
            if i % 500 == 0:
                print(i, n, flush=True)
    print("done", n, flush=True)


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]])
