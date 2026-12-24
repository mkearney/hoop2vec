"""High school recruiting ranks for women's college players, from ESPN's recruiting feed (T-Rank only has the men's).

The feed lists every class since 2012: 500 or so players a year through 2018, and about 115 a year since 2022. Each has
a grade up to 98, and most classes through 2022 have ranks too. A player's rank here is where she stands in her class,
by grade and then by rank, and players who tie share the average. Her score is T-Rank's formula for the men, 100 for the
top recruit and 0.2 less for each spot after that, so both leagues' priors work the same way (players.player_priors).

``history/womens/recruits.parquet`` keeps the classes already read. A class is read once, in the season it starts college.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..config import ESPN_SPORT, HIST
from ..http import get
from .injuries import norm_name

URL = f"https://sports.core.api.espn.com/v2/sports/basketball/leagues/{ESPN_SPORT}/recruiting"
OUT = HIST / "recruits.parquet"
COLS = ["year", "rid", "athlete_id", "player", "espn_id", "grade", "rank"]
PICKED = ("Signed", "Verbal")   # a school she signed with or committed to; the feed lists her other offers too


def fetch(year: int) -> pd.DataFrame:
    """One high school class: the feed's own player id, her college athlete id (older classes), school, grade, and rank."""
    rows, page, pages = [], 1, 1
    while page <= pages:
        js = get(f"{URL}/{year}/athletes?limit=400&page={page}", timeout=60).json()
        for x in js.get("items", []):
            a = x["athlete"]
            to = [s["team"]["$ref"].split("/teams/")[1].split("?")[0] for s in x.get("schools", [])
                  if "team" in s and s.get("status", {}).get("description") in PICKED]
            rank = {k["name"]: k.get("value") for k in x.get("attributes", [])}.get("rank")
            rows.append((year, a["id"], a.get("alternateId"), a["fullName"], to[0] if to else None, x.get("grade"), rank))
        page, pages = page + 1, js.get("pageCount", 1)
    d = pd.DataFrame(rows, columns=COLS).drop_duplicates("rid")
    d["grade"], d["rank"] = (pd.to_numeric(d[c], errors="coerce").where(lambda v: v > 0) for c in ("grade", "rank"))
    return d.dropna(subset=["grade"])


def classes(first: int, last: int) -> pd.DataFrame:
    """Every class from ``first`` to ``last``, reading (and keeping) the ones we don't have."""
    have = pd.read_parquet(OUT) if OUT.exists() else pd.DataFrame(columns=COLS)
    todo = [y for y in range(first, last + 1) if y not in set(have["year"])]
    new = []
    for y in todo:
        try:
            new.append(fetch(y))
        except Exception as e:  # her prior is the usual newcomer's until a later run gets through
            print(f"  recruiting class {y}: {e}", flush=True)
    if any(len(d) for d in new):
        have = pd.concat([have, *new], ignore_index=True).sort_values(["year", "grade", "rank", "rid"],
                                                                     ascending=[True, False, True, True])
        have.to_parquet(OUT, index=False)
    return have[have["year"].between(first, last)].reset_index(drop=True)


def score(R: pd.DataFrame) -> pd.Series:
    """100 for the top recruit in a class and 0.2 less for each spot after that, down to 0."""
    order = -1000 * R["grade"] + R["rank"].fillna(500)
    return (100 - 0.2 * (order.groupby(R["year"]).rank() - 1)).clip(lower=0)


def match(ps: pd.DataFrame, R: pd.DataFrame, team: dict) -> pd.Series:
    """Recruiting score by player id, for the players in ``ps`` (season, pid, player, team, cls). ``team``: our names by
    ESPN team id. The feed's college ids aren't always right (the Haley Jones ranked first in 2019 went to Stanford, and
    its id is the Air Force one's), so her name and school count first, then the id, then her name alone, then her last
    name and school, which finds nicknames. The school is the one where she started. If two players fit, it's the one who
    started college first, and if they started together, neither gets it."""
    R = R.assign(score=score(R), to=R["espn_id"].map(team), name=R["player"].map(norm_name)).drop(columns="player")
    ps = ps.sort_values("season")
    began = ps["season"] == ps.groupby("pid")["season"].transform("min")
    p = ps.groupby("pid").agg(first=("season", "min"), cls=("cls", "first"), player=("player", "last")).reset_index()
    p["teams"] = p["pid"].map(ps[began].groupby("pid")["team"].agg(set))
    p["name"] = p["player"].map(norm_name)
    # players already in school when the data starts began when their class says they did
    p["start"] = p["first"] - p["cls"].map({"So": 1, "Jr": 2, "Sr": 3}).fillna(0).where(p["first"] == ps["season"].min(), 0)
    for d in (R, p):
        d["last_name"] = d["name"].str.split().str[-1]
    R["pid"] = pd.to_numeric(R["athlete_id"], errors="coerce")
    p["pid"] = p["pid"].astype("float64")
    out, used = {}, set()
    # how each match is made, whether the school has to fit, and how many years after high school she can have started
    # (0 is an early enrollee, and 9 leaves time for junior college)
    for on, school, years in (("name", True, (0, 2)), ("pid", False, (0, 9)), ("name", False, (1, 2)), ("last_name", True, (1, 2))):
        m = R.dropna(subset=[on]).drop(columns="pid" if on != "pid" else []).merge(p, on=on, suffixes=("", "_p"))
        m = m[(m["start"] - m["year"]).between(*years) & ~m["rid"].isin(used) & ~m["pid"].isin(out)]
        if school:
            m = m[np.array([t in ts for t, ts in zip(m["to"], m["teams"])], dtype=bool)]
        m = m[m["start"] == m.groupby("rid")["start"].transform("min")]
        m = m[~m.duplicated("rid", keep=False) & ~m.duplicated("pid", keep=False)]
        out.update(zip(m["pid"], m["score"]))
        used |= set(m["rid"])
    return pd.Series(out, dtype=float)
