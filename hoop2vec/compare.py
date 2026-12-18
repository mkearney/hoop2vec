"""Men's college ratings from other sites, for the Ratings page's compare view (docs/mens/data/compare.json).

Each site publishes one team rating, each on its own scale:

* KenPom (kenpom.com's API, ``endpoint=ratings``): adjusted efficiency margin, points per 100 possessions. The API
  needs a paid key, read from the ``KENPOM_API_KEY`` environment variable (a repository secret on Actions); without
  one the site is skipped. Its team names follow the same style as T-Rank's, so they match ours by name. The website
  itself forbids automated access, so nothing here reads it.
* T-Rank (barttorvik.com ``{year}_team_results.csv``): adjusted offense minus adjusted defense, points per 100
  possessions. The same file features.py already downloads as an external benchmark.
* BPI (ESPN's power index API): expected margin per 70 possessions against an average team on a neutral floor.
* Haslametrics (haslametrics.com ``ratings.xml``, the file its ratings page loads): offensive minus defensive
  efficiency. Teams carry ESPN ids.
* TeamRankings (teamrankings.com predictive ratings page): points per game against an average team. Its team menu
  gives each team's ESPN logo, which maps its own team ids to ESPN ids. Its robots.txt asks for a 10s crawl delay.
* COOPER (Silver Bulletin): an Elo-style rating. Only the top 25 is free (the full table is for subscribers), so the
  site carries ``top``: the page places its teams by rank among all D-I teams and leaves the rest blank. The data is
  the CSV behind the free Top 25 chart; if its name changes, the chart's embed on the post gives the new one.

EvanMiya isn't here: it draws its tables in the browser. Massey's comparison page is behind a bot check.

The file keeps each site's own number. The page (docs/assets/js/compare.js) puts them on one scale and joins them to
ratings.json, so our Power stays current when the live job updates it during the day. A site that fails is left out
and the others still publish."""
from __future__ import annotations

import io
import os
import re
import xml.etree.ElementTree as ET

import pandas as pd

from .config import ARTIFACTS, RAW, current_season
from .http import cached_bytes

OUT = RAW / "compare"
BPI_URL = ("https://site.web.api.espn.com/apis/fitt/v3/sports/basketball/mens-college-basketball/powerindex"
           "?region=us&lang=en&limit=400")
HASLAM_URL = "https://haslametrics.com/ratings.xml"
TR_URL = "https://www.teamrankings.com/ncaa-basketball/ranking/predictive-by-other"
COOPER_URL = "https://cooper-b2f.pages.dev/top-25/data/cooper_25_men_1B.csv"
COOPER_POST = "https://www.natesilver.net/p/cooper-college-basketball-rankings"
KENPOM_API = "https://kenpom.com/api.php"

# key, name, what the site's own number means, and how many teams it rates (None: all). The page's short column labels
# live in compare.js (SHORT), so they change without waiting on the daily run.
SITES = [
    ("kenpom", "KenPom", "points per 100 possessions", None),
    ("trank", "T-Rank", "points per 100 possessions", None),
    ("bpi", "BPI", "points per 70 possessions", None),
    ("haslam", "Haslametrics", "efficiency margin", None),
    ("tr", "TeamRankings", "points per game", None),
    ("cooper", "COOPER", "Elo-style rating", 25),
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


def _slug(s: str) -> str:
    s = re.sub(r"\bst\.?$", "state", str(s).lower().strip()).replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", s)


def _name_keys(meta: pd.DataFrame) -> dict[str, str]:
    """Slug of each of our names, ESPN locations, full names, and short names -> our team name."""
    keys = {}
    for c in ("team", "location", "name", "short"):
        if c in meta:
            for t, v in zip(meta["team"], meta[c]):
                if pd.notna(v):
                    keys.setdefault(_slug(v), t)
    return keys


def parse_cooper(raw: bytes, meta: pd.DataFrame) -> dict[str, float]:
    """Team name (ours) -> COOPER rating, from the Top 25 chart's CSV. Its team ids are school slugs ("michiganstate",
    "brighamyoung"), matched to our names, ESPN locations, and full names; then its display name ("BYU")."""
    d = pd.read_csv(io.BytesIO(raw))
    keys = _name_keys(meta)
    out = {}
    for r in d.itertuples():
        t = keys.get(_slug(r.team_id)) or keys.get(_slug(r.team_name)) or keys.get(_slug(r.team_short))
        if t is not None and pd.notna(r.rating):
            out[t] = float(r.rating)
    return out


def cooper_csv() -> bytes:
    """The Top 25 CSV, found again through the post's chart embed when its file name has changed."""
    try:
        return cached_bytes(COOPER_URL, OUT / "cooper.csv", refresh=True)
    except Exception:
        from .http import get
        page = get(COOPER_POST).text
        for emb in re.findall(r'https://[\w-]+\.substackcode\.com/api/v1/code-embeds/render/[^"&\\]+\?token=[\w.-]+', page):
            m = re.search(r"https://[\w.-]+/top-25/data/cooper_25_men_\w+\.csv", get(emb).text)
            if m:
                return cached_bytes(m.group(0), OUT / "cooper.csv", refresh=True)
        raise


def parse_kenpom(d, meta: pd.DataFrame) -> dict[str, float]:
    """Team name (ours) -> adjusted efficiency margin, from the API's ratings rows (TeamName, AdjEM). Names match ours
    as they are, or else by slug; the ones that don't are printed so the next fix is easy."""
    rows = d.get("data", d) if isinstance(d, dict) else d
    ours, keys = set(meta["team"]), _name_keys(meta)
    out, miss = {}, []
    for r in rows:
        name, em = r.get("TeamName"), r.get("AdjEM")
        if name is None or em is None:
            continue
        t = name if name in ours else keys.get(_slug(name))
        if t is None:
            miss.append(name)
        else:
            out[t] = float(em)
    if miss:
        print(f"  compare: kenpom names with no match: {', '.join(sorted(miss))}")
    return out


def kenpom(season: int) -> dict[str, float]:
    """The season's ratings from the API. Its y is the season's ending year, as ours is. The key travels only in the
    request header, never in the URL or a log line."""
    import requests
    from .config import USER_AGENT
    key = os.environ.get("KENPOM_API_KEY", "").strip()
    r = requests.get(KENPOM_API, params={"endpoint": "ratings", "y": season}, timeout=60,
                     headers={"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT, "Accept": "application/json"})
    if r.status_code != 200:
        raise RuntimeError(f"HTTP {r.status_code} from the KenPom API")
    return parse_kenpom(r.json(), pd.read_csv(ARTIFACTS / "team_meta.csv"))


def fetch(season: int) -> dict[str, dict]:
    """Every site that answers: key -> {team name or ESPN id -> rating}, with "by" saying which."""
    import json
    got = {}
    pulls = {
        "kenpom": lambda: ("team", kenpom(season)),
        "trank": lambda: ("team", trank(season)),
        "bpi": lambda: ("espn", parse_bpi(json.loads(cached_bytes(BPI_URL, OUT / "bpi.json", refresh=True)))),
        "haslam": lambda: ("espn", parse_haslam(cached_bytes(HASLAM_URL, OUT / "haslam.xml", refresh=True))),
        "tr": lambda: ("espn", parse_tr(cached_bytes(TR_URL, OUT / "teamrankings.html", refresh=True))),
        "cooper": lambda: ("team", parse_cooper(cooper_csv(), pd.read_csv(ARTIFACTS / "team_meta.csv"))),
    }
    if not os.environ.get("KENPOM_API_KEY", "").strip():
        print("  compare: kenpom skipped (no KENPOM_API_KEY)")
        pulls.pop("kenpom")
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
    fewer than 90 percent of the teams (of its own list, for a top-N site) is left out: its season or its team ids
    have likely changed under us."""
    season = season or current_season()
    by_espn = {str(e): t for t, e in teams["espn_id"].items() if pd.notna(e)}
    sites, vals = [], {t: {} for t in teams.index}
    for key, label, unit, top in SITES:
        if key not in got:
            continue
        g = got[key]
        named = {(t if g["by"] == "team" else by_espn.get(str(t))): v for t, v in g["vals"].items()}
        hit = {t: v for t, v in named.items() if t in vals}
        need = 0.9 * (min(top, len(teams)) if top else len(teams))
        if len(hit) < need or (top and len(g["vals"]) < 0.9 * top):
            print(f"  compare: {key} matched {len(hit)} of {top or len(teams)} teams; left out")
            continue
        sites.append({"key": key, "name": label, "unit": unit, **({"top": top} if top else {})})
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
