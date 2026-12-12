"""Prop-bet feasibility study (research/props.md). Pilot: ESPN prop lines (open and last) next to each player's final box-score stat, for sampled NBA and NFL games.
Writes one CSV row per prop item (over and under are separate items).

    python research/props/pull.py props.csv
"""
import csv, json, re, sys, urllib.request, datetime as dt
from concurrent.futures import ThreadPoolExecutor
U = "https://sports.core.api.espn.com/v2/sports"; S = "https://site.api.espn.com/apis/site/v2/sports"
def get(u):
    try:
        return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research"}), timeout=30).read())
    except Exception:
        return None
NBA = {"Total Points": "points", "Total Rebounds": "rebounds", "Total Assists": "assists",
       "Total 3-Point Field Goals": "3pm", "Total Points, Rebounds, and Assists": "pra"}
NFL = {"Total Receiving Yards (incl. overtime)": "receivingYards", "Total Receptions (incl. overtime)": "receptions",
       "Total Rushing Yards (incl. overtime)": "rushingYards", "Total Passing Yards (incl. overtime)": "passingYards",
       "Total Carries (incl. overtime)": "rushingAttempts"}
PLAN = [  # league, season label, provider prefs, dates
    ("nba", 2023, ["40", "47", "45"], [dt.date(2022, 11, 7) + dt.timedelta(days=17 * i) for i in range(8)]),
    ("nba", 2024, ["58", "47", "45"], [dt.date(2023, 11, 8) + dt.timedelta(days=17 * i) for i in range(8)]),
    ("nba", 2025, ["58"], [dt.date(2024, 11, 6) + dt.timedelta(days=17 * i) for i in range(8)]),
    ("nba", 2027, ["100"], [dt.date(2026, 11, 2) + dt.timedelta(days=5 * i) for i in range(8)]),
    ("nfl", 2024, ["58"], [dt.date(2024, 9, 15) + dt.timedelta(days=21 * i) for i in range(5)]),
    ("nfl", 2025, ["58"], [dt.date(2025, 9, 14) + dt.timedelta(days=14 * i) for i in range(5)]),
    ("nfl", 2026, ["100"], [dt.date(2026, 9, 13) + dt.timedelta(days=21 * i) for i in range(5)]),
]
PER_DATE = {"nba": 4, "nfl": 4}
def box(sport, lg, eid):
    s = get(f"{S}/{sport}/{lg}/summary?event={eid}") or {}
    out = {}
    for t in s.get("boxscore", {}).get("players", []):
        for g in t.get("statistics", []):
            keys = g.get("keys") or []
            for a in g.get("athletes", []):
                st = a.get("stats") or []
                if not st:
                    continue
                d = out.setdefault(a["athlete"]["id"], {})
                for k, v in zip(keys, st):
                    if "-" in k and "/" not in k and isinstance(v, str) and "-" in v:   # "3-7" made-attempted
                        k0 = k.split("-")[0]; v = v.split("-")[0]; k = k0
                    try:
                        d[k] = float(v)
                    except (TypeError, ValueError):
                        pass
    for d in out.values():
        if "threePointFieldGoalsMade" in d:
            d["3pm"] = d["threePointFieldGoalsMade"]
        if {"points", "rebounds", "assists"} <= d.keys():
            d["pra"] = d["points"] + d["rebounds"] + d["assists"]
    return out
def game(args):
    lg, season, provs, eid, start = args
    sport = "basketball" if lg == "nba" else "football"
    M = NBA if lg == "nba" else NFL
    items, used = None, None
    for p in provs:
        r = get(f"{U}/{sport}/leagues/{lg}/events/{eid}/competitions/{eid}/odds/{p}/propBets?limit=1000")
        if r and r.get("items"):
            items, used = r["items"], p
            break
    if not items:
        return []
    fin = box(sport, lg, eid)
    rows = []
    for k, x in enumerate(items):
        ty = (x.get("type") or {}).get("name")
        if ty not in M:
            continue
        m = re.search(r"athletes/(\d+)", (x.get("athlete") or {}).get("$ref", ""))
        if not m:
            continue
        aid = m.group(1)
        f = fin.get(aid, {}).get(M[ty])
        cur, op = x.get("current") or {}, x.get("open") or {}
        side = "over" if "over" in cur else ("under" if "under" in cur else "")
        od = x.get("odds") or {}
        rows.append({"league": lg, "season": season, "provider": used, "event": eid, "start": start, "idx": k,
                     "type": M[ty], "athlete": aid, "side_label": side,
                     "open_line": (op.get("target") or {}).get("value"), "line": (cur.get("target") or {}).get("value"),
                     "open_price": (od.get("american") or {}).get("open"), "price": (od.get("american") or {}).get("value"),
                     "final": f, "played": aid in fin, "updated": x.get("lastUpdated")})
    return rows
jobs = []
for lg, season, provs, dates in PLAN:
    sport, slug = ("basketball", "nba") if lg == "nba" else ("football", "nfl")
    for d in dates:
        sb = get(f"{S}/{sport}/{slug}/scoreboard?dates={d:%Y%m%d}") or {}
        ev = [e for e in sb.get("events", []) if e["status"]["type"]["state"] == "post"]
        step = max(1, len(ev) // PER_DATE[lg])
        for e in ev[::step][:PER_DATE[lg]]:
            jobs.append((lg, season, provs, e["id"], e["date"]))
print("games", len(jobs), file=sys.stderr)
rows = []
with ThreadPoolExecutor(4) as ex:
    for r in ex.map(game, jobs):
        rows += r
with open(sys.argv[1], "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
    w.writeheader(); w.writerows(rows)
print("rows", len(rows), file=sys.stderr)
