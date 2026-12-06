"""Fetch ESPN's per-game odds list (every provider, with open/close where kept) into data/<league>/raw/espn/odds/."""
import json, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd, requests

ROOT = Path(__file__).resolve().parents[1]
PATH = {"nba": "basketball/leagues/nba", "mens": "basketball/leagues/mens-college-basketball",
        "womens": "basketball/leagues/womens-college-basketball"}
lg, seasons = sys.argv[1], [int(s) for s in sys.argv[2].split(",")]
lines = pd.read_parquet(ROOT / f"history/{lg}/lines.parquet")
todo = lines[lines.season.isin(seasons)][["season", "event_id"]].drop_duplicates()
S = requests.Session()

def get(row):
    s, e = row
    f = ROOT / f"data/{lg}/raw/espn/odds/{s}/{e}.json"
    if f.exists():
        return 0
    f.parent.mkdir(parents=True, exist_ok=True)
    url = f"https://sports.core.api.espn.com/v2/sports/{PATH[lg]}/events/{e}/competitions/{e}/odds?limit=100"
    for i in range(4):
        try:
            r = S.get(url, timeout=30)
            if r.status_code == 404:
                f.write_text("{}"); return 1
            r.raise_for_status()
            f.write_text(json.dumps(r.json())); return 1
        except Exception:
            time.sleep(2 ** i)
    return 0

with ThreadPoolExecutor(8) as ex:
    n = sum(ex.map(get, todo.itertuples(index=False, name=None)))
print(lg, seasons, len(todo), "fetched", n)
