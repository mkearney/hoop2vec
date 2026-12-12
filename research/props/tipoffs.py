"""Prop-bet study: tip-off time and closing spread/total for every NBA game in the given seasons, from ESPN's
scoreboard (one request per date). Writes the table to the path given.

    python research/props/tipoffs.py out.parquet 2022 2023 2024 2025 2026 2027
"""
import json, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
SB = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates={}&limit=100"
UA = "hoop2vec-research/1.0 (non-commercial academic research)"


def get(u):
    for i in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=30) as r:
                return json.loads(r.read())
        except Exception:
            time.sleep(2 ** i)
    return {}


def day(d):
    rows = []
    for e in get(SB.format(d.replace("-", ""))).get("events", []):
        c = (e.get("competitions") or [{}])[0]
        o = (c.get("odds") or [{}])[0] if c.get("odds") else {}
        rows.append({"game_id": str(e["id"]), "start": e.get("date"), "spread": o.get("spread"),
                     "total": o.get("overUnder"), "odds_provider": (o.get("provider") or {}).get("name")})
    return rows


if __name__ == "__main__":
    out, seasons = sys.argv[1], [int(x) for x in sys.argv[2:]]
    dates = sorted({str(d)[:10] for s in seasons
                    for d in pd.read_parquet(ROOT / "data/nba/raw/pbp_schedule" / f"{s}.parquet")["date"]})
    with ThreadPoolExecutor(4) as ex:
        rows = [r for rs in ex.map(day, dates) for r in rs]
    pd.DataFrame(rows).drop_duplicates("game_id").to_parquet(out, index=False)
    print(len(dates), "dates", len(rows), "games")
