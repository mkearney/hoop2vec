"""Prop-bet feasibility study (research/props.md). Sample ESPN core API prop-bet coverage by league and season. Prints one line per league-season.

    python research/props/coverage.py nba,nfl 2023,2024,2025
"""
import json, sys, urllib.request, datetime as dt, collections, re
from concurrent.futures import ThreadPoolExecutor
U = "https://sports.core.api.espn.com/v2/sports"
S = "https://site.api.espn.com/apis/site/v2/sports"
def get(u):
    try:
        return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "research"}), timeout=30).read())
    except Exception as e:
        return {"_err": str(e)}
LG = {  # sport, slug, groups, (months/days sampler)
    "nba": ("basketball", "nba", None), "mens": ("basketball", "mens-college-basketball", "50"),
    "womens": ("basketball", "womens-college-basketball", "50"), "wnba": ("basketball", "wnba", None),
    "nfl": ("football", "nfl", None), "cfb": ("football", "college-football", "80")}
def dates(lg, season):
    out = []
    if lg in ("nba", "mens", "womens"):
        for m, d in ((11, 20), (12, 10), (1, 5), (1, 25), (2, 15), (3, 5)):
            y = season - 1 if m >= 11 else season
            out.append(dt.date(y, m, d))
    elif lg == "wnba":
        out = [dt.date(season, m, d) for m, d in ((5, 25), (6, 15), (7, 5), (7, 25), (8, 15), (9, 5))]
    else:
        wd = 6 if lg == "nfl" else 5  # Sunday / Saturday
        for m, d in ((9, 14), (10, 1), (10, 18), (11, 5), (11, 20), (12, 5)):
            x = dt.date(season, m, d)
            out.append(x + dt.timedelta((wd - x.weekday()) % 7))
    return out
def game(lg, eid):
    sp, sl, _ = LG[lg]
    o = get(f"{U}/{sp}/leagues/{sl}/events/{eid}/competitions/{eid}/odds?limit=50")
    provs = [(i["provider"]["id"], i["provider"]["name"]) for i in o.get("items", []) if "propBets" in i and "Live" not in i["provider"]["name"]]
    res = {"eid": eid, "provs": provs, "n": 0, "types": collections.Counter()}
    for pid, name in provs[:1]:
        pb = get(f"{U}/{sp}/leagues/{sl}/events/{eid}/competitions/{eid}/odds/{pid}/propBets?limit=1000")
        it = pb.get("items", [])
        res["n"] = pb.get("count", 0)
        res["types"] = collections.Counter((x.get("type") or {}).get("name") for x in it if "athlete" in x)
    return res
def season(lg, s):
    sp, sl, g = LG[lg]
    eids = []
    for d in dates(lg, s):
        q = f"dates={d:%Y%m%d}&limit=300" + (f"&groups={g}" if g else "")
        ev = get(f"{S}/{sp}/{sl}/scoreboard?{q}").get("events", [])
        # spread picks across the slate: first, middle
        pick = [ev[i] for i in sorted({0, len(ev) // 2, len(ev) - 1})] if ev else []
        eids += [e["id"] for e in pick]
    with ThreadPoolExecutor(4) as ex:
        rs = list(ex.map(lambda e: game(lg, e), eids))
    have = [r for r in rs if r["n"]]
    provs = collections.Counter(p[1] for r in rs for p in r["provs"])
    types = collections.Counter()
    for r in have:
        types.update(r["types"])
    med = sorted(r["n"] for r in have)[len(have) // 2] if have else 0
    top = ", ".join(f"{k}:{v}" for k, v in types.most_common(6))
    print(f"{lg:6s} {s}  games {len(rs):2d}  with props {len(have):2d}  median items {med:4d}  books {dict(provs)}  | {top}", flush=True)
lgs = sys.argv[1].split(","); seasons = [int(x) for x in sys.argv[2].split(",")]
for lg in lgs:
    for s in seasons:
        season(lg, s)
