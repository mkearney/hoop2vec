"""Injury news log: every status change on ESPN's injury lists, with the time we first saw it (NBA, WNBA, and NFL).

An injury list only shows the present. To learn how much a piece of news moves a line or a game, we need to know when
it came out, and that can only be recorded as it happens. The live workflow's check job runs this every 10 minutes,
next to the betting-line snapshots (hoop2vec/market.py), so the two can be lined up later.

Each run reads a league's list and compares it with the last one it saw. It writes a row for each player whose status
changed, who was added, or who dropped off, to data/market/raw/news/changes/YYYY/MM/DD/HHMMSSZ.jsonl.gz. The last list
is kept in data/market/raw/news/state/<league>.json, along with the time of each team's latest change. The workflow
pulls that folder from S3 before each run and pushes it back with the snapshots.

No forecast reads the log. The live check does read the team times: a change close to tip-off is a reason to refresh
a league (live.pregame_due). College lists aren't logged, because ESPN's are empty or dead.

Standard library only: the check job installs nothing.

    python3 -m hoop2vec.news
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

from .market import LEAGUES as MARKET_LEAGUES
from .market import OUT, SITE, UA, in_season

LEAGUES = ("nba", "wnba", "nfl")
NEWS = OUT / "news"
RECENT_H = 6            # team changes older than this can't matter to a pregame refresh


def _get(url: str, timeout: int = 40) -> dict:
    """JSON over gzip (the NFL's list is 9 MB without it)."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        b = r.read()
        return json.loads(gzip.decompress(b) if r.headers.get("Content-Encoding") == "gzip" else b)


def fetch(league: str) -> dict:
    sport, slug = MARKET_LEAGUES[league][:2]
    return _get(f"{SITE}/{sport}/{slug}/injuries")


def listed(js: dict) -> dict[str, dict]:
    """ESPN's list as player id -> their team, name, status, and the time and text of the newest entry about them."""
    out: dict[str, dict] = {}
    for t in js.get("injuries") or []:
        for i in t.get("injuries") or []:
            a = i.get("athlete") or {}
            name = a.get("displayName")
            if not name or not i.get("status"):
                continue
            ids = re.findall(r"/id/(\d+)", " ".join(x.get("href") or "" for x in a.get("links") or []))
            key = str(a.get("id") or (ids[0] if ids else f"{t.get('id')}:{name}"))   # the links carry the player's id
            row = {"team_id": str(t.get("id")), "team": t.get("displayName"), "player": name,
                   "pos": (a.get("position") or {}).get("abbreviation"), "status": i["status"], "date": i.get("date"),
                   "note": i.get("shortComment")}
            if key not in out or (row["date"] or "") > (out[key]["date"] or ""):
                out[key] = row
    return out


def changes(old: dict[str, dict], new: dict[str, dict]) -> list[dict]:
    """One row per player whose status, or team, isn't what it was. ``new`` is None for a player who dropped off the
    list, and ``old`` is None for one who joined it."""
    rows = []
    for k in [*new, *(k for k in old if k not in new)]:
        a, b = old.get(k), new.get(k)
        if a and b and (a["status"], a["team_id"]) == (b["status"], b["team_id"]):
            continue
        x = b or a
        rows.append({"team_id": x["team_id"], "team": x["team"], "player_id": k, "player": x["player"],
                     "pos": x.get("pos"), "old": a and a["status"], "new": b and b["status"],
                     "date": b and b["date"], "note": b and b["note"], "source": "espn"})
    return rows


def _load(league: str, root: Path) -> dict | None:
    try:
        return json.loads((root / "state" / f"{league}.json").read_text())
    except (OSError, ValueError):
        return None


def update(league: str, now: dt.datetime, root: Path | None = None) -> list[dict]:
    """Read one league's list, save it as the new state, and return what changed ([] the first time)."""
    root = root or NEWS
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    new, state = listed(fetch(league)), _load(league, root)
    old = (state or {}).get("players") or {}
    if len(new) < len(old) / 2:             # a bad read, not half the league getting well at once
        raise ValueError(f"{len(new)} players listed, down from {len(old)}")
    rows = changes(old, new) if state else []
    teams = dict((state or {}).get("teams") or {})
    teams.update({r["team_id"]: ts for r in rows})
    f = root / "state" / f"{league}.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"ts": ts, "teams": teams, "players": new}, separators=(",", ":")))
    print(f"news {league}: {len(new)} listed, " + (f"{len(rows)} changed" if state else "first read"), flush=True)
    return [{"ts": ts, "league": league, **r} for r in rows]


def run(now: dt.datetime | None = None, root: Path | None = None) -> Path | None:
    """Every league in season. Returns the file of changes, when there are any."""
    now, root = now or dt.datetime.now(dt.timezone.utc), root or NEWS
    rows = []
    for lg in LEAGUES:
        if not in_season(lg, now):
            continue
        try:
            rows += update(lg, now, root)
        except Exception as e:              # the next run compares with the same state, so nothing is lost
            print(f"news {lg}: {e!r}", file=sys.stderr, flush=True)
    if not rows:
        return None
    f = root / "changes" / now.strftime("%Y/%m/%d") / (now.strftime("%H%M%SZ") + ".jsonl.gz")
    f.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(f, "wt") as fh:
        fh.writelines(json.dumps(r, separators=(",", ":")) + "\n" for r in rows)
    return f


def team_changes(now: dt.datetime | None = None, root: Path | None = None) -> dict[str, dict[str, str]]:
    """league -> {ESPN team id: when its newest status change was seen}, for the last RECENT_H hours. The refresh job
    has no copy of the state, so the check job hands it these in HOOP2VEC_NEWS."""
    if (given := os.environ.get("HOOP2VEC_NEWS")) is not None:
        try:
            return json.loads(given or "{}")
        except ValueError:
            return {}
    since = ((now or dt.datetime.now(dt.timezone.utc)) - dt.timedelta(hours=RECENT_H)).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for lg in LEAGUES:
        if t := {k: v for k, v in ((_load(lg, root or NEWS) or {}).get("teams") or {}).items() if v >= since}:
            out[lg] = t
    return out


if __name__ == "__main__":
    run()
