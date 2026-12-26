"""College conferences' player availability reports: today's for the forecasts, and past games' for the injury archive.

Seven conferences (CONFS) make their teams say before each conference game who's out, for the men's and women's games
alike. The first report comes the night before, and the last one about 90 minutes before tip-off. They're posted on
public pages, which read them from three addresses:

  get-publish-public          the reports up now, one per game
  get-archive-public          this season's games: each player's status on the first report and on game day
  get-archive-legacy-public   last season's games, the same way

Nonconference games have no report, so a player who's out for one isn't listed anywhere here. A player whose status
never changed from "available" isn't listed either. The archive writes "Available" or "-" in the first report's place for
a player who was only added on game day.

current() asks for the reports up now, only for conferences with a game still to play today. It keeps the answers and asks
again a few times a day (due), however many refreshes there are.

Raw answers are kept under data/<league>/raw/injuries/conference/ (mirrored to S3 by scripts/s3_data.sh).

    python -m hoop2vec injuries 2026 --mens
"""
from __future__ import annotations

import datetime as dt
import json
import re

import pandas as pd

from ..config import EASTERN, HIST, LEAGUE, RAW, current_season, today
from ..http import post_json
from ..live import COLLEGE, REPORTING, upcoming

API = "https://app.hdintelligence.com/api/"
SPORT = {"mens": "Men's Basketball", "womens": "Women's Basketball"}
CONFS = tuple(REPORTING.values())
SOURCE = "conference"
FIRST_SEASON = 2026         # the archive starts with the 2025-26 season
DIR = RAW / "injuries" / "conference"
KEEP = 4                    # hours an answer lasts when no game is close (due)

# the reports' team names that don't match ours -> ones that do, in both leagues
TEAMS = {"UNI": "Northern Iowa", "Southern California": "USC", "Southern Ill.": "Southern Illinois",
         "St. John's (NY)": "St. John's", "Miami (FL)": "Miami Hurricanes"}
COLS = ["date", "tip", "team", "player", "status", "report", "posted"]


def fetch(what: str, conf: str) -> dict:
    """One of the public pages' three answers for a conference ({} when there's nothing to show)."""
    d = post_json(f"{API}get-{what}-public", {"sport": SPORT[LEAGUE], "organization": conf, "conference": conf}, timeout=30)
    return d if isinstance(d, dict) else {}


# ------------------------------------------------------------------ today's reports
def parse_current(d: dict) -> pd.DataFrame:
    """The reports up now as rows of game date / tip-off / team / player / status / which report / when it was posted.
    Each team's first row has no player, so a team with nobody to list still shows up."""
    rows = []
    for key, x in d.items():
        if str(key).startswith("_") or not isinstance(x, dict) or x.get("ReportType") == "Report Pending":
            continue
        foot = x.get("footer") or {}
        base = {"date": foot.get("date"), "tip": foot.get("time"), "report": x.get("ReportType"),
                "posted": " ".join(str(v) for v in (x.get("publishDate"), x.get("postedTime")) if v) or None}
        for t in x.get("games") or []:
            team = t.get("teamDisplayName") or t.get("team")
            rows.append({**base, "team": team, "player": None, "status": None})
            rows += [{**base, "team": team, "player": player_name(r.get("name")), "status": r.get("status")}
                     for r in t.get("rows") or [] if r.get("name")]
    return pd.DataFrame(rows, columns=COLS)


def due(asked: dt.datetime | None, now: dt.datetime, tips: list[dt.datetime]) -> bool:
    """Whether to ask for a conference's reports again: when we haven't in KEEP hours, or not since one of the marks for
    its games still to play today (``tips``) passed (live.COLLEGE)."""
    marks = [t - dt.timedelta(minutes=m) for t in tips for m in COLLEGE]
    return asked is None or now - asked >= dt.timedelta(hours=KEEP) or any(asked < m <= now for m in marks)


def answer(conf: str, now: dt.datetime, tips: list[dt.datetime]) -> dict:
    """The conference's reports up now: the last answer we got, or a new one when it's due."""
    f = DIR / "current" / f"{conf}.json"
    old = json.loads(f.read_text()) if f.exists() else None
    if old and not due(dt.datetime.fromisoformat(old["asked"]), now, tips):
        return old["answer"]
    try:
        new = fetch("publish", conf)
    except Exception as e:
        print(f"  {conf} availability reports: {e}")
        return old["answer"] if old else {}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"asked": now.isoformat(), "answer": new}))
    return new


def current(now: dt.datetime | None = None) -> pd.DataFrame:
    """The reports up now for today's games as an injury list. Each team that filed one also has a row without a player."""
    now = now or dt.datetime.now(dt.timezone.utc)
    tips: dict[str, list] = {}
    try:
        for _, tip, _, conf in upcoming(now):
            if conf:
                tips.setdefault(conf, []).append(tip)
    except Exception as e:      # the other lists still stand
        print("  conference availability reports:", e)
    frames = [pd.DataFrame(columns=COLS)]
    for conf, at in tips.items():
        x = answer(conf, now, at)
        frames.append(parse_current(x))
        if frames[-1].empty and any(isinstance(v, dict) and v.get("games") for v in x.values()):
            print(f"::warning::{conf} availability reports: nothing readable in the answer")
    d = pd.concat(frames, ignore_index=True)
    d = d[d["date"] == now.astimezone(EASTERN).date().isoformat()]
    if tips:
        last = d.loc[d["report"] == "Game Day", "team"].nunique()
        print(f"  conference availability reports ({', '.join(tips)}): {d['player'].notna().sum()} players on "
              f"{d['team'].nunique()} teams, {last} of them with the last report before the game")
    return d.assign(team=[TEAMS.get(t, t) for t in d["team"]], injury="", asof=d["date"])[["player", "team", "status", "injury", "asof"]]


def player_name(s) -> str:
    """ "G #12 Jane Doe" or "#12 Jane Doe" -> "Jane Doe"."""
    return re.sub(r"^\s*(?:[A-Z/]{1,4}\s+)?#\d+\s+", "", str(s or "")).strip()


# ------------------------------------------------------------------ past games
def parse_archive(rows: list[dict]) -> pd.DataFrame:
    """Archive rows as game date / team / player / status, the last status each player was given before the game."""
    out = []
    for r in rows:
        first, last = (str(r.get(k) or "").strip() for k in ("Initial", "Game Day"))
        last = last or str(r.get("Gameday") or "").strip()
        day = pd.to_datetime(r.get("Week"), errors="coerce", utc=True)
        status = next((s for s in (last, first) if s not in ("", "-")), None)
        if status is None or pd.isna(day) or not r.get("Player"):
            continue
        out.append({"date": day.strftime("%Y-%m-%d"), "team": r.get("Team"), "player": player_name(r["Player"]),
                    "status": status})
    d = pd.DataFrame(out, columns=["date", "team", "player", "status"])
    return d.drop_duplicates(["date", "team", "player"], keep="last").reset_index(drop=True)


def match(d: pd.DataFrame, meta: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """The rows with our team names (rows for teams we don't have are dropped) and player ids (missing when the player
    isn't in ``players``: team, pid, player)."""
    from .injuries import player_matcher, team_matcher
    team_of, find = team_matcher(meta), player_matcher(players)
    d = d.assign(team=[team_of(TEAMS.get(t, t)) for t in d["team"]])
    if d["team"].isna().any():
        print(f"  conference reports: {int(d['team'].isna().sum())} rows for teams we don't know")
    d = d[d["team"].notna()]
    return d.assign(pid=[find(t, p) for t, p in zip(d["team"], d["player"])])


def raw_archive(season: int, refresh: bool = False) -> dict[str, list[dict]]:
    """Every conference's rows for a season, from disk when they're there."""
    out = {}
    for c in CONFS:
        f = DIR / "archive" / str(season) / f"{c}.json"
        if refresh or not f.exists():
            d = fetch("archive" if season == current_season() else "archive-legacy", c)
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(d))
        out[c] = json.loads(f.read_text()).get("data") or []
    return out


def season_rows(season: int, refresh: bool = False) -> pd.DataFrame:
    """Every past game's reported players for a season: date, team, player, status, conf, pid."""
    from ..config import ARTIFACTS, season_for
    from ..players import load_player_seasons
    d = pd.concat([parse_archive(v).assign(conf=c) for c, v in raw_archive(season, refresh).items()], ignore_index=True)
    d = d[[season_for(dt.date.fromisoformat(x)) == season for x in d["date"]]]
    ps = load_player_seasons([season], refresh_current=False)
    return match(d, pd.read_csv(ARTIFACTS / "team_meta.csv"), ps[ps["season"] == season]).reset_index(drop=True)


def update(season: int | None = None, refresh: bool = True) -> int:
    """Put a season's past games into history/<league>/injuries_<season>.parquet, the archive that features and measured
    rates are built from, in place of what it had from these reports. Returns the number of rows."""
    from .injuries import status_value
    season = season or current_season()
    d = season_rows(season, refresh)
    d = d[d["date"] < today().isoformat()]
    f = HIST / f"injuries_{season}.parquet"
    old = pd.read_parquet(f) if f.exists() else None
    if d.empty:
        return 0
    new = d[["team", "player", "pid", "status", "date"]].assign(
        injury="", avail=[status_value(s) for s in d["status"]], source=SOURCE, asof=d["date"])
    new["pid"] = pd.to_numeric(new["pid"], errors="coerce").astype("Int64")
    for c in ("team", "player", "status", "injury", "source", "asof", "date"):
        new[c] = new[c].astype("string")
    if old is not None:
        old = old[~((old["source"] == SOURCE) & (old["date"] < today().isoformat()))]
        new = pd.concat([old, new], ignore_index=True).sort_values("date", kind="stable")
    HIST.mkdir(parents=True, exist_ok=True)
    new.to_parquet(f, index=False, compression="zstd", compression_level=19)
    return len(d)


def run(first: int, last: int) -> None:
    for s in range(max(first, FIRST_SEASON), last + 1):
        print(f"  [injuries {s}] {update(s, refresh=s == current_season())} rows from the conferences' reports")
