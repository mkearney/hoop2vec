"""Men's college ratings from other sites, for the Ratings page's compare view (docs/mens/data/compare.json).

Each site publishes one team rating, each on its own scale:

* T-Rank (barttorvik.com ``{year}_team_results.csv``): adjusted offense minus adjusted defense, points per 100
  possessions. The same file features.py already downloads as an external benchmark.
* BPI (ESPN's power index API): expected margin per 70 possessions against an average team on a neutral floor.
* Haslametrics (haslametrics.com ``ratings.xml``, the file its ratings page loads): offensive minus defensive
  efficiency. Teams carry ESPN ids.
* TeamRankings (teamrankings.com predictive ratings page): points per game against an average team. Its team menu
  gives each team's ESPN logo, which maps its own team ids to ESPN ids. Its robots.txt asks for a 10s crawl delay.

KenPom and EvanMiya aren't here: KenPom sits behind a bot check and a subscription, and EvanMiya draws its tables in
the browser. Massey's comparison page is behind the same bot check.

The file keeps each site's own number. The page (docs/assets/js/compare.js) puts them on one scale and joins them to
ratings.json, so our Power stays current when the live job updates it during the day. A site that fails is left out
and the others still publish."""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET

import pandas as pd

from .config import RAW, current_season
from .http import cached_bytes

OUT = RAW / "compare"
BPI_URL = ("https://site.web.api.espn.com/apis/fitt/v3/sports/basketball/mens-college-basketball/powerindex"
           "?region=us&lang=en&limit=400")
HASLAM_URL = "https://haslametrics.com/ratings.xml"
TR_URL = "https://www.teamrankings.com/ncaa-basketball/ranking/predictive-by-other"

# key, label, what the site's own number means (the page's tooltips)
SITES = [
    ("trank", "T-Rank", "points per 100 possessions"),
    ("bpi", "BPI", "points per 70 possessions"),
    ("haslam", "Haslametrics", "efficiency margin"),
    ("tr", "TeamRankings", "points per game"),
]


def trank(season: int) -> dict[str, float]:
    """Team name (Torvik's, which the men's data uses) -> adjusted efficiency margin."""
    from .sources import torvik
    t = torvik.team_results(season)
    return {r.team: float(r.t_adjoe - r.t_adjde) for r in t.itertuples() if pd.notna(r.t_adjoe) and pd.notna(r.t_adjde)}


def parse_bpi(d: dict) -> dict[str, float]:
    """ESPN id -> BPI."""
    out = {}
    for row in d.get("teams", []):
        cat = next((c for c in row.get("categories", []) if c.get("name") == "bpi"), None)
        if cat and cat.get("values") and cat["values"][0] is not None:
            out[str(row["team"]["id"])] = float(cat["values"][0])
    return out


def parse_haslam(raw: bytes) -> dict[str, float]:
    """ESPN id -> offensive minus defensive efficiency."""
    out = {}
    for m in ET.fromstring(raw).iter("mr"):
        try:
            out[str(m.get("id"))] = float(m.get("oe")) - float(m.get("de"))
        except (TypeError, ValueError):
            continue
    return out


def parse_tr(raw: bytes) -> dict[str, float]:
    """ESPN id -> predictive rating. Rows carry the site's team id (class team_<id>); the team menu's options pair that
    id with the team's ESPN logo (/logos-teams/ncaa/<size>/<espn id>.png)."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(raw, "lxml")
    espn = {}
    for o in soup.select("option[data-logo-url]"):
        m = re.search(r"/ncaa/\d+/(\d+)\.png", o["data-logo-url"])
        if m and o.get("value"):
            espn[o["value"]] = m.group(1)
    out = {}
    for tr in soup.select("tr[class*=team_]"):
        tid = next((c[5:] for c in tr.get("class", []) if c.startswith("team_")), None)
        tds = tr.find_all("td")
        if tid not in espn or len(tds) < 3:
            continue
        try:
            out[espn[tid]] = float(tds[2].get_text(strip=True))
        except ValueError:
            continue
    return out


def fetch(season: int) -> dict[str, dict]:
    """Every site that answers: key -> {team name or ESPN id -> rating}, with "by" saying which."""
    import json
    got = {}
    pulls = {
        "trank": lambda: ("team", trank(season)),
        "bpi": lambda: ("espn", parse_bpi(json.loads(cached_bytes(BPI_URL, OUT / "bpi.json", refresh=True)))),
        "haslam": lambda: ("espn", parse_haslam(cached_bytes(HASLAM_URL, OUT / "haslam.xml", refresh=True))),
        "tr": lambda: ("espn", parse_tr(cached_bytes(TR_URL, OUT / "teamrankings.html", refresh=True))),
    }
    for key, pull in pulls.items():
        try:
            by, vals = pull()
        except Exception as e:  # one site down shouldn't stop the others
            print(f"  compare: {key} skipped ({e!r})")
            continue
        got[key] = {"by": by, "vals": vals}
    return got


def build(teams: pd.DataFrame, got: dict[str, dict], updated: str, season: int | None = None) -> dict:
    """compare.json from the ratings table (index: team name, with espn_id) and the sites' ratings. A site that matches
    fewer than 90 percent of the teams is left out: its season or its team ids have likely changed under us."""
    season = season or current_season()
    by_espn = {str(e): t for t, e in teams["espn_id"].items() if pd.notna(e)}
    sites, vals = [], {t: {} for t in teams.index}
    for key, label, unit in SITES:
        if key not in got:
            continue
        g = got[key]
        named = {(t if g["by"] == "team" else by_espn.get(str(t))): v for t, v in g["vals"].items()}
        hit = {t: v for t, v in named.items() if t in vals}
        if len(hit) < 0.9 * len(teams):
            print(f"  compare: {key} matched {len(hit)} of {len(teams)} teams; left out")
            continue
        sites.append({"key": key, "name": label, "unit": unit})
        for t, v in hit.items():
            vals[t][key] = round(float(v), 2)
    return {"season": season, "updated": updated, "sites": sites,
            "teams": {t: v for t, v in vals.items() if v}}


def publish(teams: pd.DataFrame, write_json, updated: str) -> int:
    season = current_season()
    d = build(teams, fetch(season), updated, season)
    if not d["sites"]:
        print("  compare: no site answered; keeping the last file")
        return 0
    write_json("compare.json", d)
    return len(d["sites"])
