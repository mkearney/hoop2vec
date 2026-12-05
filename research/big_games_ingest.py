"""NBA play-by-play ingest for research/big_games.py: fetch past seasons' game summaries with the normal ingest (box
scores, lineups, play-by-play tables), and on the same pass keep each player's shooting in clutch time (the last 5
minutes of the 4th quarter or overtime, with the score within 5) and outside it, in data/nba/processed/clutch/.

    python research/big_games_ingest.py 2008 2026
"""
import os
import sys
import threading
from pathlib import Path

os.environ["HOOP2VEC_LEAGUE"] = "nba"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pandas as pd  # noqa: E402

from hoop2vec import ingest  # noqa: E402
from hoop2vec.config import PROC  # noqa: E402
from hoop2vec.sources.pbp import clock_secs  # noqa: E402

OUT = str(PROC / "clutch")
os.makedirs(OUT, exist_ok=True)
LOCK = threading.Lock()
ROWS: list[dict] = []
_orig = ingest.parse_summary


def clutch_rows(js: dict, season: int) -> list[dict]:
    comp = js["header"]["competitions"][0]
    teams = {c["homeAway"]: c["team"]["id"] for c in comp["competitors"]}
    gid = js["header"]["id"]
    stype = js["header"].get("season", {}).get("type")
    plays = js.get("plays") or []
    if len(plays) < 150:
        return []
    acc: dict[tuple, dict] = {}
    ph, pa = 0, 0
    for p in plays:
        per = (p.get("period") or {}).get("number", 1)
        left = clock_secs((p.get("clock") or {}).get("displayValue", "0:00"))
        clutch = per >= 4 and left <= 300 and abs(ph - pa) <= 5
        hs, as_ = p.get("homeScore"), p.get("awayScore")
        tid = (p.get("team") or {}).get("id")
        parts = [x.get("athlete", {}).get("id") for x in p.get("participants", []) or []]
        actor = parts[0] if parts else None
        txt = (p.get("text") or "").lower()
        typ = ((p.get("type") or {}).get("text") or "").lower()
        if actor and tid:
            is_ft = "free throw" in txt or "free throw" in typ
            is_shot = bool(p.get("shootingPlay")) and not is_ft
            is_tov = "turnover" in typ or ("turnover" in txt and "shot clock" not in txt and actor)
            if is_ft or is_shot or is_tov:
                k = (actor, tid)
                d = acc.setdefault(k, {"c_pts": 0, "c_fga": 0, "c_fgm": 0, "c_fta": 0, "c_ftm": 0, "c_tov": 0,
                                       "c_3pa": 0, "a_pts": 0, "a_fga": 0, "a_fgm": 0, "a_fta": 0, "a_ftm": 0,
                                       "a_tov": 0, "a_3pa": 0})
                made = bool(p.get("scoringPlay"))
                val = int(p.get("scoreValue") or 0) if made else 0
                three = p.get("pointsAttempted") == 3 or "three point" in txt or "3-pt" in txt
                for pre, on in (("a_", True), ("c_", clutch)):
                    if not on:
                        continue
                    if is_ft:
                        if "technical" in txt:
                            continue
                        d[pre + "fta"] += 1
                        d[pre + "ftm"] += int(made)
                        d[pre + "pts"] += val
                    elif is_shot:
                        d[pre + "fga"] += 1
                        d[pre + "fgm"] += int(made)
                        d[pre + "3pa"] += int(bool(three))
                        d[pre + "pts"] += val
                    elif is_tov:
                        d[pre + "tov"] += 1
        if hs is not None and as_ is not None:
            ph, pa = int(hs), int(as_)
    return [{"game_id": gid, "season": season, "season_type": stype, "athlete_id": a, "team_id": t,
             "is_home": t == teams.get("home"), **d} for (a, t), d in acc.items()]


def parse_summary(js, season):
    r = _orig(js, season)
    try:
        rows = clutch_rows(js, season)
    except Exception as e:
        print("clutch parse error", e, flush=True)
        rows = []
    with LOCK:
        ROWS.extend(rows)
    return r


ingest.parse_summary = parse_summary

if __name__ == "__main__":
    a, b = int(sys.argv[1]), int(sys.argv[2])
    for s in range(a, b + 1):
        f = f"{OUT}/{s}.parquet"
        done = (ingest.season_dir(s) / "games.parquet").exists()
        if done and os.path.exists(f):
            print(f"[clutch {s}] already have it", flush=True)
            continue
        ROWS.clear()
        ingest.ingest_season(s, workers=8, refresh_recent=False, shots=False, states=False)
        if ROWS:
            df = pd.DataFrame(ROWS)
            if os.path.exists(f):
                df = pd.concat([pd.read_parquet(f), df]).drop_duplicates(["game_id", "athlete_id", "team_id"], keep="last")
            df.to_parquet(f, index=False)
            print(f"[clutch {s}] {df['game_id'].nunique()} games, {len(df)} rows", flush=True)
