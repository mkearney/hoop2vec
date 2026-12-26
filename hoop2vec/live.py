"""Live updates: re-publish a league as its games finish, between the full overnight refreshes.

The overnight job (``daily``) rebuilds everything. In season the live workflow runs every 10 minutes (each run starts
the next one; see .github/workflows/live.yml):

check     Standard library only (nothing to install): reads ESPN's scoreboard for yesterday and today (US Eastern)
          for every league in season and prints the leagues with a finished game that the last live publish had
          not seen. A run with nothing new ends here, in a few seconds. Some games also get a refresh shortly before
          tip-off (pregame_due), since who plays often isn't known until then: pro games, which get another when a
          team's injury list changes in the hours before, and college games whose conference makes both teams report.
run       ``python -m hoop2vec live --<league>``: the daily pipeline in its live form (pipeline.run("live")): only the
          new games are fetched, past seasons come from the cache, and slow pieces that a game doesn't move (NBA
          prospects, the model training) are skipped. Then the league's site data is kept under live/<league>/
          with the list of finished games it includes.
overlay   Before a Pages deploy: puts each league's live data over the committed docs/ wherever the live copy is
          newer than the committed one (so the next overnight refresh takes over again by itself).

live/ is not committed: the workflow keeps it in the Actions cache, so live updates never touch the git history.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import (ESPN_BASE, LEAGUE, LEAGUES, PRO_LEAGUE, ROOT, SITE_ROOT, USER_AGENT, current_season,
                     season_dates)
from .news import team_changes

LIVE = ROOT / "live"
EASTERN = ZoneInfo("America/New_York")  # ESPN's scoreboard dates are US Eastern
PRO_TYPES = {2, 3, 5}  # regular season, playoffs, NBA play-in (the same filter as the ingest)
# ESPN's ids for the college conferences that post availability reports, and the reports' own codes for them
REPORTING = {"23": "SEC", "2": "ACC", "8": "B12", "7": "B10", "4": "BE", "3": "A10", "18": "MVC"}

# Refreshes before a pro game, in minutes before tip-off. The two in PREGAME catch the day's injury reports (the NBA
# posts one every 15 minutes) and the last of the game-time decisions. A forecast made up to SLACK minutes early counts.
# NEWS is how early a change on either team's injury list starts to call for a refresh of its own. None starts with less
# than LEAD minutes to go, because it takes about 5 to finish.
PREGAME, SLACK, NEWS, LEAD = (75, 35), 10, 180, 12
# The same for a college game with availability reports. The last report comes out about 90 minutes before tip-off, so a
# forecast made any earlier than the first mark hasn't seen it. The second is for a report that's late.
COLLEGE = (85, 45)


def state_dir(league: str = LEAGUE) -> Path:
    return LIVE / league


def in_season(now: dt.datetime | None = None) -> bool:
    d = (now or dt.datetime.now(EASTERN)).date()
    start, end = season_dates(current_season())
    return start <= d <= end + dt.timedelta(days=1)


def _scoreboard(day: dt.date) -> dict:
    url = f"{ESPN_BASE}/scoreboard?dates={day:%Y%m%d}" + ("&limit=100" if PRO_LEAGUE else "&groups=50&limit=500")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def finished_games(now: dt.datetime | None = None) -> list[str]:
    """ESPN ids of the games finished yesterday or today (US Eastern), sorted."""
    today = (now or dt.datetime.now(EASTERN)).date()
    out = set()
    for day in (today - dt.timedelta(days=1), today):
        for e in _scoreboard(day).get("events", []):
            comp = (e.get("competitions") or [{}])[0]
            st = comp.get("status", e.get("status", {})).get("type", {})
            if not st.get("completed"):
                continue
            if PRO_LEAGUE and (e.get("season") or {}).get("type") not in PRO_TYPES:
                continue  # preseason, All-Star games
            out.add(str(e["id"]))
    return sorted(out)


def seen() -> set[str] | None:
    f = state_dir() / "seen.json"
    try:
        return set(json.loads(f.read_text())["games"])
    except (OSError, ValueError, KeyError):
        return None


def new_games() -> list[str]:
    """Finished games the last live publish of this league doesn't include ([] out of season)."""
    if not in_season():
        return []
    done, have = finished_games(), seen()
    if os.environ.get("HOOP2VEC_LIVE_FORCE"):  # manual run: refresh whatever is in season
        return done or ["?"]
    if have is None:  # no live publish yet (or the cache expired): one run to catch up
        return done or ["?"]
    return [g for g in done if g not in have]


def refreshed() -> dt.datetime | None:
    """When the last live publish of this league began. Anything that came out later isn't in it."""
    try:
        x = json.loads((state_dir() / "seen.json").read_text())
        return _utc(x.get("from") or x["at"])
    except (OSError, ValueError, KeyError):
        return None


def _utc(s: str) -> dt.datetime:
    """An ESPN time ("2026-12-25T23:00Z"), or one of ours ("2026-12-25 23:00 UTC")."""
    return dt.datetime.fromisoformat(s.replace(" UTC", "Z").replace("Z", "+00:00"))


def pregame_due(now: dt.datetime | None = None) -> list[str]:
    """ESPN ids of today's games that need a new forecast before they start (in season). A game does when one of its marks
    has passed since the last refresh, or in the pros when either team's injury list has changed since then. College games
    have a mark only when their conference posts availability reports (sources/conference_reports.py)."""
    if not in_season():
        return []
    now = now or dt.datetime.now(dt.timezone.utc)
    last = refreshed() or dt.datetime.min.replace(tzinfo=dt.timezone.utc)
    news = {t: _utc(v) for t, v in team_changes(now).get(LEAGUE, {}).items()} if PRO_LEAGUE else {}
    marks, slack = (PREGAME, SLACK) if PRO_LEAGUE else (COLLEGE, 0)
    out = []
    for gid, tip, teams, conf in upcoming(now):
        left = (tip - now).total_seconds() / 60
        if not LEAD <= left <= NEWS or not (PRO_LEAGUE or conf):
            continue
        times = [tip - dt.timedelta(minutes=m) for m in marks]
        stale = any(now >= t and last < t - dt.timedelta(minutes=slack) for t in times)
        if stale or any(t in news and last < news[t] for t in teams):
            out.append(gid)
    return out


def upcoming(now: dt.datetime) -> list[tuple[str, dt.datetime, list[str], str | None]]:
    """Today's games that haven't started: ESPN id, tip-off, the two team ids, and in college the conference whose
    availability reports cover the game (None when there isn't one)."""
    out = []
    for e in _scoreboard(now.astimezone(EASTERN).date()).get("events", []):
        c = (e.get("competitions") or [{}])[0]
        state = ((c.get("status") or e.get("status") or {}).get("type") or {}).get("state")
        if state != "pre" or not e.get("date") or c.get("timeValid") is False or (
                PRO_LEAGUE and (e.get("season") or {}).get("type") not in PRO_TYPES):
            continue
        teams = [t.get("team") or {} for t in c.get("competitors", [])]
        confs = {str(t.get("conferenceId")) for t in teams}
        conf = REPORTING.get(confs.pop()) if len(confs) == 1 and not PRO_LEAGUE else None
        out.append((str(e["id"]), _utc(e["date"]), [str(t.get("id")) for t in teams], conf))
    return out


def check_all() -> tuple[list[str], bool]:
    """Leagues that need a refresh (new finished games, or games about to start), and whether any league is in
    season (or couldn't be checked).

    Each league is checked in its own process (config is per league)."""
    leagues, active = [], False
    for lg in LEAGUES:
        env = {**os.environ, "HOOP2VEC_LEAGUE": lg}
        r = subprocess.run([sys.executable, "-m", "hoop2vec.live", "check-one"], env=env, cwd=ROOT,
                           capture_output=True, text=True)
        out = (r.stdout.strip().splitlines() or ["error"])[-1]
        print(f"{lg}: {out}" + (f"\n{r.stderr.strip()}" if r.returncode else ""), flush=True)
        if r.returncode == 0 and out.startswith("new"):
            leagues.append(lg)
        active = active or out != "off-season"
    return leagues, active


def run():
    """Live refresh of this league; keeps the site data and the finished games it includes under live/."""
    begun = _now_utc()       # both before the refresh: what happens during the run is picked up next time
    done = finished_games()
    from .pipeline import run as pipeline_run
    pipeline_run("live")
    src = SITE_ROOT / LEAGUE / "data"
    dst = state_dir() / "data"
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst)
    (state_dir() / "seen.json").write_text(json.dumps({"games": done, "from": begun, "at": _now_utc()}))


def _now_utc() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _updated(d: Path) -> str:
    try:
        return json.loads((d / "meta.json").read_text()).get("updated") or ""
    except (OSError, ValueError):
        return ""


def overlay() -> list[str]:
    """Copy live data over docs/<league>/data where it is newer than the committed data. Returns the leagues used."""
    used = []
    for lg in LEAGUES:
        live, docs = LIVE / lg / "data", SITE_ROOT / lg / "data"
        if not live.is_dir():
            continue
        lu, du = _updated(live), _updated(docs)
        if lu > du:  # "%Y-%m-%d %H:%M UTC" strings sort by time
            shutil.copytree(live, docs, dirs_exist_ok=True)
            used.append(lg)
        print(f"{lg}: live {lu or '-'} vs committed {du or '-'} -> {'live' if lg in used else 'committed'}")
    return used


def _github_output(**kv):
    f = os.environ.get("GITHUB_OUTPUT")
    if f:
        with open(f, "a") as fh:
            for k, v in kv.items():
                fh.write(f"{k}={v}\n")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "check-one":
        n, due = new_games(), pregame_due()
        print(f"new {len(n)}" + (f", {len(due)} about to start" if due else "") if n or due else
              ("none" if in_season() else "off-season"))
    elif cmd == "check":
        lg, active = check_all()
        print(json.dumps(lg))
        _github_output(leagues=json.dumps(lg), active=str(active).lower(), news=json.dumps(team_changes()))
    elif cmd == "overlay":
        overlay()
    else:
        raise SystemExit("usage: python -m hoop2vec.live check | check-one | overlay  (live refresh: python -m hoop2vec live --<league>)")
