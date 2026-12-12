"""Prop-bet study: ESPN's per-game odds lists for NBA seasons whose game lines aren't in the games table (2023-24,
2024-25), saved where research/fetch_odds.py and hoop2vec/lines.py keep them: data/nba/raw/espn/odds/<season>/<event>.json.
Run scripts/s3_data.sh pull nba espn/odds/<season> first and push afterward.

    python research/props/fetch_game_odds.py 2024 2025
"""
import json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
UA = "hoop2vec-research/1.0 (non-commercial academic research)"
URL = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba/events/{e}/competitions/{e}/odds?limit=100"


def get(job):
    s, e = job
    f = ROOT / f"data/nba/raw/espn/odds/{s}/{e}.json"
    if f.exists():
        return 0
    f.parent.mkdir(parents=True, exist_ok=True)
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(URL.format(e=e), headers={"User-Agent": UA}), timeout=30) as r:
                f.write_text(r.read().decode())
                return 1
        except urllib.error.HTTPError as x:
            if x.code == 404:
                f.write_text("{}")
                return 1
            time.sleep(2 ** i)
        except Exception:
            time.sleep(2 ** i)
    return 0


if __name__ == "__main__":
    jobs = []
    for s in map(int, sys.argv[1:]):
        sch = pd.read_parquet(ROOT / f"data/nba/raw/pbp_schedule/{s}.parquet")
        sch = sch[sch["completed"].astype(bool) & sch["season_type"].isin([2, 3, 5])]
        jobs += [(s, str(g)) for g in sch["game_id"]]
    with ThreadPoolExecutor(4) as ex:
        print(len(jobs), "games, fetched", sum(ex.map(get, jobs)))
