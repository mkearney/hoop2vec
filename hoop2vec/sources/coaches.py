"""Head coaches by team and season (men's college), from Sports-Reference's school pages.

Each school's page (``/cbb/schools/<slug>/men/``, allowed by robots.txt) lists every season with its coaches and their
records in that season, in the order they coached. A coach's link (``/cbb/coaches/<id>.html``) is the same person at
every school, so a coach who moves keeps the id. ESPN's core API was tried first: its team-season coach lists only
start in 2013-14, and its season-wide lists name today's coaches for past seasons.

One page per school, at most one request every 6 seconds, cached under data/mens/raw/sportsref/ (pull it from S3 before
a backfill, see design/s3_data.md). ``python -m hoop2vec coaches`` writes history/mens/coaches.parquet: one row per
team, season, and coach, with the coach's order and games that season. The current season comes from the season's
coaches page (one request, refreshed every few days).
"""
from __future__ import annotations

import re

import pandas as pd

from ..config import HIST, RAW, current_season
from ..http import cached_bytes

BASE = "https://www.sports-reference.com"
OUT = RAW / "sportsref"
COLS = ["season", "team", "coach_id", "coach", "order", "games", "wins", "srs"]
FIRST = 2008  # the first season hoop2vec rates; earlier seasons are kept for coaches' records (SRS back to 1950)

# Sports-Reference school slug -> our team name, where the names don't match after normalizing.
ALIAS = {"brigham-young": "BYU", "college-of-charleston": "Charleston", "fairleigh-dickinson": "Fairleigh Dickinson",
         "le-moyne": "Le Moyne", "long-island-university": "LIU", "loyola-il": "Loyola Chicago",
         "maryland-baltimore-county": "UMBC", "massachusetts-lowell": "UMass Lowell", "mercyhurst": "Mercyhurst",
         "nevada-las-vegas": "UNLV", "new-haven": "New Haven", "texas-pan-american": "UT Rio Grande Valley",
         "west-georgia": "West Georgia", "winston-salem": "Winston Salem St.", "louisiana-state": "LSU",
         "louisiana-lafayette": "Louisiana", "southern-california": "USC", "southern-illinois-edwardsville":
         "SIU Edwardsville", "southern": "Southern", "southern-methodist": "SMU", "southern-mississippi": "Southern Miss",
         "texas-christian": "TCU", "texas": "Texas", "virginia": "Virginia", "virginia-commonwealth": "VCU",
         "virginia-military-institute": "VMI"}


def _soup(raw: bytes):
    from bs4 import BeautifulSoup
    return BeautifulSoup(raw, "lxml")


def schools(refresh: bool = False) -> pd.DataFrame:
    """Every men's program: slug, full name (with nickname), location, first and last season."""
    raw = cached_bytes(f"{BASE}/cbb/schools/", OUT / "schools.html", refresh=refresh)
    t = _soup(raw).find("table", id="NCAAM_schools")
    rows = []
    for r in t.find("tbody").find_all("tr"):
        if r.get("class"):
            continue
        c = {x.get("data-stat"): x for x in r.find_all(["th", "td"])}
        a = c["school_name"].find("a")
        if a is None:
            continue
        rows.append({"slug": a["href"].split("/")[3], "name": c["school_name"].get_text(strip=True),
                     "location": c["location"].get_text(strip=True),
                     "year_min": int(c["year_min"].get_text() or 0), "year_max": int(c["year_max"].get_text() or 0)})
    return pd.DataFrame(rows)


REC = re.compile(r"\((\d+)-(\d+)\)")


def school_seasons(slug: str, refresh: bool = False) -> pd.DataFrame:
    """One row per season and coach on a school's page: season, coach_id, coach, order, games, wins."""
    raw = cached_bytes(f"{BASE}/cbb/schools/{slug}/men/", OUT / "schools" / f"{slug}.html", refresh=refresh)
    t = _soup(raw).find("table", id=slug)
    if t is None:
        return pd.DataFrame(columns=["season"] + COLS[2:])
    rows = []
    for r in t.find("tbody").find_all("tr"):
        c = {x.get("data-stat"): x for x in r.find_all(["th", "td"])}
        if "season" not in c or "coaches" not in c:
            continue
        sa = c["season"].find("a")
        if sa is None:
            continue
        season = int(sa["href"].rstrip("/").split("/")[-1].split(".")[0])
        cell = c["coaches"]
        links = cell.find_all("a")
        recs = REC.findall(cell.get_text())
        try:
            srs = float(c["srs"].get_text()) if "srs" in c else float("nan")
        except ValueError:
            srs = float("nan")
        for k, a in enumerate(links):
            w, lo = (int(recs[k][0]), int(recs[k][1])) if k < len(recs) else (0, 0)
            rows.append({"season": season, "coach_id": a["href"].split("/")[-1].replace(".html", ""),
                         "coach": a.get_text(strip=True), "order": k, "games": w + lo, "wins": w, "srs": srs})
    return pd.DataFrame(rows, columns=["season"] + COLS[2:])


def _norm(s: str) -> str:
    s = s.lower().replace("&", "and").replace("state", "st").replace("saint", "st")
    return re.sub(r"[^a-z0-9]", "", s)


def match_schools(sch: pd.DataFrame, teams: dict) -> dict:
    """slug -> our team name. ``teams``: {our team name: ESPN full name (with nickname)}. A school matches when its full
    name equals the ESPN full name after normalizing, else when the school name without the nickname equals ours."""
    by_full = {_norm(v): k for k, v in teams.items() if isinstance(v, str)}
    by_team = {_norm(k): k for k in teams}
    out = {}
    for r in sch.itertuples():
        t = ALIAS.get(r.slug) or by_full.get(_norm(r.name))
        if t is None:
            words = r.name.split()
            for k in range(len(words) - 1, 0, -1):  # drop nickname words from the end
                t = by_team.get(_norm(" ".join(words[:k])))
                if t:
                    break
        if t:
            out[r.slug] = t
    return out


def build(seasons=None, refresh_current: bool = True) -> pd.DataFrame:
    """Fetch every program active since FIRST and return coach rows keyed by our team names, for every season each
    page lists up to the last of ``seasons`` (a coach's earlier career counts too)."""
    from ..config import ARTIFACTS
    seasons = list(seasons) if seasons is not None else list(range(FIRST, current_season() + 1))
    sch = schools()
    sch = sch[sch["year_max"] >= min(seasons)]
    meta = pd.read_csv(ARTIFACTS / "team_meta.csv")
    slug2team = match_schools(sch, dict(zip(meta["team"], meta["name"])))
    frames = []
    for slug, team in slug2team.items():
        try:
            d = school_seasons(slug, refresh=refresh_current and max(seasons) >= current_season())
        except Exception as e:
            print("coaches", slug, e)
            continue
        frames.append(d[d["season"] <= max(seasons)].assign(team=team))
    out = pd.concat(frames, ignore_index=True)[COLS]
    return out.sort_values(["season", "team", "order"]).reset_index(drop=True)


def season_coaches(season: int, refresh: bool = False) -> pd.DataFrame:
    """Every coach of a season from its one coaches page (``/cbb/seasons/men/<season>-coaches.html``): the current
    season's source, refreshed when the cached copy is more than REFRESH_DAYS old. Rows as build() gives them, without
    SRS. A coach replaced during the season is listed with the school too, so order follows the page."""
    import time as _t
    from ..config import ARTIFACTS
    path = OUT / "seasons" / f"{season}-coaches.html"
    stale = path.exists() and (_t.time() - path.stat().st_mtime) > REFRESH_DAYS * 86400
    raw = cached_bytes(f"{BASE}/cbb/seasons/men/{season}-coaches.html", path, refresh=refresh or stale)
    t = _soup(raw).find("table", id="coaches")
    sch = schools()
    meta = pd.read_csv(ARTIFACTS / "team_meta.csv")
    slug2team = match_schools(sch[sch["year_max"] >= season - 1], dict(zip(meta["team"], meta["name"])))
    rows = []
    for r in t.find("tbody").find_all("tr"):
        c = {x.get("data-stat"): x for x in r.find_all(["th", "td"])}
        a, sa = c.get("coach") and c["coach"].find("a"), c.get("school") and c["school"].find("a")
        if not a or not sa:
            continue
        team = slug2team.get(sa["href"].split("/")[3])
        if team is None:
            continue
        w = int(c["wins_seas"].get_text() or 0)
        lo = int(c["losses_seas"].get_text() or 0)
        rows.append({"season": season, "team": team, "coach_id": a["href"].split("/")[-1].replace(".html", ""),
                     "coach": a.get_text(strip=True), "games": w + lo, "wins": w, "srs": float("nan")})
    d = pd.DataFrame(rows)
    if len(d):
        d["order"] = d.groupby("team").cumcount()
    return d.reindex(columns=COLS)


REFRESH_DAYS = 3


def save_history(df: pd.DataFrame):
    done = df[(df["season"] < current_season()) & (df["season"] >= 1950)].copy()  # SRS starts in 1950
    done["season"] = done["season"].astype("int16")
    HIST.mkdir(parents=True, exist_ok=True)
    done.to_parquet(HIST / "coaches.parquet", index=False)
    print(f"coaches: {len(done):,} rows, {done['season'].nunique()} seasons -> {HIST / 'coaches.parquet'}")


def load(seasons) -> pd.DataFrame:
    """Coach rows for ``seasons``: completed seasons from history/, the current one from its season coaches page."""
    seasons = list(seasons)
    f = HIST / "coaches.parquet"
    hist = pd.read_parquet(f) if f.exists() else pd.DataFrame(columns=COLS)
    hist = hist[hist["season"].isin(seasons)]
    for s in [s for s in seasons if s >= current_season()]:
        try:
            hist = pd.concat([hist, season_coaches(s)], ignore_index=True)
        except Exception as e:  # coaches only feed the preseason prior; a failed fetch leaves teams unknown
            print("coaches", s, e)
    hist["season"] = hist["season"].astype(int)
    return hist
