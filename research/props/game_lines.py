"""Prop-bet study: closing spread (home side) and total for 2023-24 and 2024-25 NBA games, from the saved odds lists
(fetch_game_odds.py), for the seasons the games table has no lines. First pregame sportsbook in the list wins.

    python research/props/game_lines.py <out.parquet> 2024 2025
"""
import json, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
rows = []
for s in map(int, sys.argv[2:]):
    for f in sorted((ROOT / f"data/nba/raw/espn/odds/{s}").glob("*.json")):
        for it in json.loads(f.read_text() or "{}").get("items", []):
            name = (it.get("provider") or {}).get("name", "")
            if "Live" in name or it.get("spread") is None or it.get("overUnder") is None:
                continue
            rows.append({"game_id": f.stem, "home_line": float(it["spread"]), "total_line": float(it["overUnder"]),
                         "provider": name})
            break
pd.DataFrame(rows).to_parquet(sys.argv[1], index=False)
print(len(rows), "games with lines")
