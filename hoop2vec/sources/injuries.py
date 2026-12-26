"""Current injury information -> player availability probabilities.

Sources (in priority order):
1. ``overrides/injuries.yaml`` — hand-maintained (team, player, status/availability, until)
2. NBA: the league's official report for today's games (sources/nba_official.py)
3. College: the availability reports seven conferences post before their games (sources/conference_reports.py)
4. NBA / WNBA: ESPN's public injury report. Men's college: the Covers.com injury page.
5. Heuristic from recent missed games (applied later in players.py when nothing else known)

A listing only counts until the player plays. When a box score dated after the listing has minutes for the player, the
listing is dropped (played_since), so a page that stops updating can't keep a healthy player out. stale_warning() says
when that happens: it prints a GitHub Actions warning once a list has had no new entry for STALE_DAYS in season.
"""
from __future__ import annotations

import datetime as dt
import re
import unicodedata

import numpy as np
import pandas as pd
import yaml

from ..config import EASTERN, OVERRIDES, today
from ..http import get

STATUS = {"out": 0.0, "out for season": 0.0, "suspended": 0.0, "doubtful": 0.2, "game time decision": 0.5,
          "questionable": 0.5, "day-to-day": 0.6, "probable": 0.9, "available": 1.0, "active": 1.0, "out for a half": 0.5}


def norm_name(s: str) -> str:
    """Lowercase ASCII, no punctuation or suffix. Torvik writes "Dennis Parker, Jr." where ESPN writes "Dennis Parker
    Jr.", so commas go too, and curly apostrophes count as straight ones."""
    s = str(s).replace("\u2019", "'").replace("\u2018", "'")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9 ]", " ", s.lower().replace(".", "").replace("'", ""))  # commas, quotes, hyphens...
    s = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


NICK = re.compile(r"\s*(?:\"([^\"]+)\"|\(([^)]+)\))\s*")


def name_keys(s: str) -> list[str]:
    """Every normalized form a player's name may take in another source. A nickname in quotes or parentheses
    (Torvik's 'Fawaz "Tacko" Ifaola', 'Semetri (TT) Carr') adds the name without it and the nickname with the
    last name, since ESPN uses one or the other ("Semetri Carr", "Tacko Ifaola")."""
    keys = [norm_name(s)]
    m = NICK.search(str(s))
    if m:
        plain = NICK.sub(" ", str(s))
        keys.append(norm_name(plain))
        last = norm_name(plain).split()
        if last:
            keys.append(norm_name(f"{m.group(1) or m.group(2)} {last[-1]}"))
    return list(dict.fromkeys(k for k in keys if k))


def norm_team(s: str) -> str:
    s = norm_name(s).replace("&", "and")
    s = re.sub(r"\bstate\b", "st", s)
    s = re.sub(r"\bsaint\b", "st", s)
    s = re.sub(r"\buniversity\b|\bof\b", "", s)
    return re.sub(r"\s+", " ", s).strip()


def team_matcher(meta: pd.DataFrame):
    keys = {}
    for r in meta.itertuples():
        for v in (r.team, getattr(r, "location", None), getattr(r, "short", None), getattr(r, "name", None)):
            if isinstance(v, str) and v:
                keys.setdefault(norm_team(v), r.team)
    return lambda name: keys.get(norm_team(name))


def player_matcher(players: pd.DataFrame):
    """(team, name) -> the player's id on that team, or None. ``players``: team, pid, player. A name that isn't on the
    team word for word still counts when one teammate has the last name and the first initial: "Nikolas Khamenia" is Nik
    Khamenia, but "Jordan Miller" isn't Baba Miller."""
    idx = {(t, k): p for t, n, p in zip(players["team"], players["player"], players["pid"]) for k in name_keys(n)}
    nk = players["player"].map(norm_name)
    first = dict(zip(players["pid"], nk.str[:1]))
    lastc = players.assign(last=nk.str.split().str[-1]).groupby(["team", "last"])["pid"].agg(list)
    by_last = {k: v[0] for k, v in lastc.items() if len(v) == 1}

    def find(team, name):
        k = norm_name(name)
        pid = idx.get((team, k))
        if pid is None and k:
            pid = by_last.get((team, k.split()[-1]))
            pid = pid if pid is not None and first[pid] == k[0] else None
        return pid
    return find


COVERS = "https://www.covers.com/sport/basketball/ncaab/injuries"
FEED = ["player", "team", "status", "injury", "asof"]   # asof: the date the source posted the listing
STALE_DAYS = 3


def listing_date(text: str, now: dt.date | None = None) -> str | None:
    """The date in a Covers listing ("Out - Knee (Tue, Dec 8)") as YYYY-MM-DD. The page leaves the year out, so it's
    the latest one that isn't in the future."""
    m = re.search(r"\(\s*[A-Za-z]{3},\s*([A-Za-z]{3})\s+(\d{1,2})\s*\)", text)
    now = now or today()
    for year in (now.year, now.year - 1) if m else ():
        try:
            d = dt.datetime.strptime(f"{m.group(1)} {m.group(2)} {year}", "%b %d %Y").date()
        except ValueError:      # Feb 29 in the wrong year
            continue
        if d <= now + dt.timedelta(days=1):
            return d.isoformat()
    return None


def covers() -> pd.DataFrame:
    """Covers.com injury page: one header table per team followed by a player table."""
    from bs4 import BeautifulSoup

    try:
        html = get(COVERS, timeout=40).text
    except Exception as e:
        print("covers injuries unavailable:", e)
        return pd.DataFrame(columns=FEED)
    soup = BeautifulSoup(html, "lxml")
    rows = []
    for cnt in soup.select("td.covers-CoversSeasonInjuries-injuryCountColumn"):
        if cnt.get_text(strip=True) in ("(0)", ""):
            continue
        hdr = cnt.find_parent("table")
        name_el = hdr.select_one(".covers-CoversMatchups-teamName a")
        if name_el is None:
            continue
        team = name_el.contents[0].strip() if name_el.contents else name_el.get_text(strip=True)
        body = hdr.find_next("table")
        if body is None:
            continue
        for tr in body.select("tbody tr"):
            tds = tr.find_all("td")
            link = tr.select_one("a.player-link")
            if link is None or len(tds) < 3:
                continue
            slug = link.get("href", "").rstrip("/").split("/")[-1]
            player = " ".join(w.capitalize() for w in slug.split("-")) if slug else link.get_text(" ", strip=True)
            b = tds[2].find("b")
            st = (b.get_text(" ", strip=True) if b else tds[2].get_text(" ", strip=True))
            status, _, injury = st.partition(" - ")
            rows.append({"player": player, "team": team, "status": status.strip(), "injury": injury.strip(),
                         "asof": listing_date(tds[2].get_text(" ", strip=True))})
    return pd.DataFrame(rows, columns=FEED)


def espn() -> pd.DataFrame:
    """ESPN's public injury report (NBA and WNBA; free, updated through the day). Team names come back as our team
    keys (ESPN team id -> team directory), so they always match."""
    from ..config import ESPN_BASE
    try:
        js = get(f"{ESPN_BASE}/injuries", timeout=30).json()
        from ..espn_data import team_directory
        d = team_directory()
        id2team = dict(zip(d["espn_id"].astype(str), d["team"]))
    except Exception as e:
        print("  espn injuries:", e)
        return pd.DataFrame(columns=FEED)
    rows = []
    for t in js.get("injuries", []):
        team = id2team.get(str(t.get("id")), t.get("displayName"))
        for i in t.get("injuries", []):
            det = i.get("details") or {}
            note = i.get("shortComment") or ""
            rows.append({"player": (i.get("athlete") or {}).get("displayName"), "team": team,
                         "status": i.get("status") or "", "injury": det.get("type") or body_part(note),
                         "note": note, "ret": str(det.get("returnDate") or "")[:10] or None,
                         "asof": _eastern_date(i.get("date"))})
    return pd.DataFrame(rows, columns=[*FEED, "note", "ret"]).dropna(subset=["player"])


def _eastern_date(stamp) -> str | None:
    """An ESPN time ("2026-12-19T21:43Z") as a US Eastern date, the calendar games are dated by."""
    t = pd.to_datetime(stamp, utc=True, errors="coerce") if stamp else pd.NaT
    return None if pd.isna(t) else t.tz_convert(EASTERN).date().isoformat()


def body_part(note: str) -> str:
    """ "Landale (hip) is out for Friday's game." -> "hip": ESPN's blurbs name the injury in the first parentheses.
    Used when the feed's own injury type is missing; "" when the blurb doesn't say (surgery news, G League moves)."""
    m = re.search(r"\(([^()]{1,30})\)", note or "")
    return m.group(1).strip() if m else ""


def manual() -> pd.DataFrame:
    p = OVERRIDES / "injuries.yaml"
    if not p.exists():
        return pd.DataFrame(columns=["player", "team", "status", "avail"])
    items = (yaml.safe_load(p.read_text()) or {}).get("injuries") or []
    rows = []
    for it in items:
        until = it.get("until")
        if until and pd.Timestamp(until).date() < today():
            continue
        rows.append({"player": it["player"], "team": it["team"], "status": it.get("status", "out"),
                     "avail": it.get("availability"), "injury": it.get("note", "")})
    return pd.DataFrame(rows)


def last_played(pg: pd.DataFrame | None) -> dict[int, str]:
    """Player id -> the date (YYYY-MM-DD) of their last game with minutes. Completed seasons carry no dates."""
    if pg is None or pg.empty or "date" not in pg.columns:
        return {}
    q = pg.loc[(pg["min"] > 0) & pg["pid"].notna() & pg["date"].notna(), ["pid", "date"]]
    last = pd.to_datetime(q["date"]).groupby(q["pid"].astype(int)).max()
    return last.dt.strftime("%Y-%m-%d").to_dict()


def played_since(pid, asof, last: dict[int, str]) -> bool:
    """Whether the player has logged minutes in a game after the day they were listed. A game on the listing's own day
    doesn't count, since the listing may be about something that happened in it."""
    return pid is not None and isinstance(asof, str) and last.get(int(pid), "") > asof


def stale_warning(src: str, df: pd.DataFrame, now: dt.date | None = None) -> str | None:
    """A warning when a feed's newest listing is STALE_DAYS or more old, or the feed came back empty. None in the
    offseason, and when it's fine."""
    from ..config import LEAGUE_NAME
    from ..live import in_season
    now = now or today()
    if not in_season(dt.datetime.combine(now, dt.time(12), EASTERN)):
        return None
    new = df["asof"].dropna().max() if "asof" in df and len(df) else None
    if not isinstance(new, str):
        return f"{LEAGUE_NAME} injury list ({src}): no dated entries"
    days = (now - dt.date.fromisoformat(new)).days
    return f"{LEAGUE_NAME} injury list ({src}): no new entry since {new} ({days} days)" if days >= STALE_DAYS else None


OFFICIAL = ("nba", "conference")    # reports the teams themselves file, each about one day's game


def feeds() -> list[tuple[str, pd.DataFrame]]:
    """This league's injury lists, weakest first: a later list's word on a player replaces an earlier one's."""
    from ..config import LEAGUE
    out = []
    if LEAGUE == "mens":
        out.append(("covers", covers()))
    elif LEAGUE in ("nba", "wnba"):
        out.append(("espn", espn()))
    for src, df in out:
        if w := stale_warning(src, df):
            print(f"::warning::{w}")
    if LEAGUE == "nba":
        from .nba_official import current
        out.append(("nba", current()))
    elif LEAGUE in ("mens", "womens"):
        from .conference_reports import current
        out.append(("conference", current()))
    return out + [("manual", manual())]


def availability(meta: pd.DataFrame, players: pd.DataFrame, rates: dict | None = None, pg: pd.DataFrame | None = None):
    """Return ({(team, pid): p_available}, report DataFrame).

    ``players``: current-season roster (team, pid, player). ``rates``: measured P(plays) by status
    (status_rates), used in place of the fixed STATUS values where the archive has enough cases. ``pg``: player games,
    which retire a listing once the player has played (played_since)."""
    match_team, find = team_matcher(meta), player_matcher(players)
    teams, last, now = set(players["team"]), last_played(pg), today().isoformat()
    # an official report covers one day's games, so its rows are spent once the team has played that day
    now_team = dict(zip(players["pid"], players["team"]))
    done = {now_team[p] for p, d in last.items() if d == now and p in now_team}
    out, rep, over = {}, [], 0
    for src, df in feeds():
        if src == "conference":     # a team's own report settles who's out, so a news site's list doesn't count
            filed = {match_team(t) for t in df["team"]} - done
            out = {k: v for k, v in out.items() if k[0] not in filed}
        for r in df.itertuples():
            team = match_team(r.team) or (r.team if r.team in teams else None)
            if team is None or pd.isna(r.player) or (src in OFFICIAL and team in done):
                continue
            pid = find(team, r.player)
            asof = getattr(r, "asof", None)
            if played_since(pid, asof, last):
                over += 1
                continue
            a = getattr(r, "avail", None)
            a = float(a) if a is not None and not pd.isna(a) else status_value(r.status, rates, src)
            row = {"team": team, "player": r.player, "pid": pid, "status": r.status,
                   "injury": getattr(r, "injury", ""), "note": getattr(r, "note", None), "ret": getattr(r, "ret", None),
                   "avail": a, "source": src, "asof": asof}
            if src in OFFICIAL:
                rep, row = _official_row(rep, row)
            rep.append(row)
            if pid is not None:
                out[(team, int(pid))] = a  # manual rows come last and win
        if src == "conference":
            rep = [x for x in rep if x["source"] == src or x["team"] not in filed]
    if over:
        print(f"  listings dropped because the player has played since: {over}")
    report = pd.DataFrame(rep)
    archive(report)
    if len(report):     # officially available: the model uses it, but there's nothing to tell a reader
        report = report[~(report["source"].isin(OFFICIAL) & (report["status"].map(_status_key) == "available"))]
    return out, report.reset_index(drop=True)


def _official_row(rep: list[dict], row: dict) -> tuple[list[dict], dict]:
    """Put the official status in place of the weaker list's row for the same player. That row's injury and return date
    stay, and so does its news line unless the two statuses disagree."""
    old = next((r for r in rep if row["pid"] is not None and r["pid"] == row["pid"] and r["team"] == row["team"]), None)
    if old is None:
        return rep, row
    unsure = {"day-to-day", "questionable", "doubtful", "probable"}
    a, b = _status_key(old["status"]), _status_key(row["status"])
    return [r for r in rep if r is not old], {**row, "injury": old["injury"] or row["injury"], "ret": old["ret"],
                                              "note": old["note"] if a == b or {a, b} <= unsure else None}


def archive(report: pd.DataFrame) -> None:
    """Keep each day's injury report in history/<league>/injuries_<season>.parquet, which the daily job commits.
    Injury feeds are snapshots that are gone the next day; a season of them is what it takes to learn what a
    "questionable" tag is worth and to backtest with real injury news. One snapshot per date (the latest run wins)."""
    from ..config import HIST, current_season
    if report is None or report.empty:
        return
    try:
        f = HIST / f"injuries_{current_season()}.parquet"
        snap = report.assign(date=today().isoformat(),
                             fetched=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"))
        snap["pid"] = pd.to_numeric(snap["pid"], errors="coerce").astype("Int64")
        for c in ("team", "player", "status", "injury", "note", "ret", "source", "asof"):
            if c in snap:
                snap[c] = snap[c].astype("string")
        old = pd.read_parquet(f) if f.exists() else None
        if old is not None:
            old = old[old["date"] != snap["date"].iloc[0]]
            snap = pd.concat([old, snap], ignore_index=True)
        HIST.mkdir(parents=True, exist_ok=True)
        snap.to_parquet(f, index=False, compression="zstd", compression_level=19)
    except Exception as e:  # the archive must never stop a refresh
        print("  injury archive:", e)


# ------------------------------------------------------------------ the archive as model input
MIN_STATUS_CASES = 30  # a status's own measured rate replaces its fixed value once it has this many cases


def _pool(key: str, source) -> str:
    """What a row's status is measured with. A "questionable" on a conference's report means the player will probably
    play, and on a news site's list that they probably won't, so the conferences' statuses are measured apart."""
    return f"conference: {key}" if source == "conference" else key


def _status_key(st) -> str:
    st = str(st).strip().lower()
    if "half" in st:    # "Out - (1st Half)"
        return "out for a half"
    if st == "exempt":  # a conference's word for out for the season
        return "out"
    for k in ("out for season", "out", "doubtful", "questionable", "game time decision", "day-to-day", "probable",
              "suspended", "available", "active"):
        if st.startswith(k):
            return k
    return "question" if "question" in st else st


def _raw_archive() -> pd.DataFrame:
    from ..config import HIST
    frames = []
    for f in sorted(HIST.glob("injuries_*.parquet")):
        d = pd.read_parquet(f)
        d["season"] = int(f.stem.split("_")[-1])
        frames.append(d)
    if not frames:
        return pd.DataFrame(columns=["season", "date", "team", "pid", "status", "source", "avail"])
    d = pd.concat(frames, ignore_index=True)
    d = d[d["pid"].notna()].copy()
    d["pid"] = d["pid"].astype(int)
    d["key"] = [_pool(_status_key(s), src) for s, src in zip(d["status"], d["source"])]
    return d


def drop_outdated(d: pd.DataFrame, pg: pd.DataFrame | None) -> pd.DataFrame:
    """The archive without listings the player had already outlived: they'd logged minutes after being listed and before
    the report's date. Only rows from Covers can be that old. Rows saved before listings carried a date (``asof``) count
    from the first day of an unbroken run of the same status."""
    if d.empty or pg is None or pg.empty or "date" not in pg.columns:
        return d
    c = d[d["source"] == "covers"].sort_values(["team", "pid", "date"])
    if c.empty:
        return d
    day = pd.to_datetime(c["date"])
    new = (c["pid"].ne(c["pid"].shift()) | c["team"].ne(c["team"].shift()) | c["key"].ne(c["key"].shift())
           | (day.diff().dt.days > 2))
    first = c["date"].groupby(new.fillna(True).astype(int).cumsum()).transform("first")
    if "asof" in c:
        first = c["asof"].where(c["asof"].notna(), first)
    q = pg.loc[(pg["min"] > 0) & pg["pid"].notna() & pg["date"].notna(), ["pid", "date"]]
    games: dict[int, list[str]] = {}
    for pid, date in zip(q["pid"].astype(int), pd.to_datetime(q["date"]).dt.strftime("%Y-%m-%d")):
        games.setdefault(pid, []).append(date)
    old = [any(str(a) < g < str(b) for g in games.get(p, ())) for p, a, b in zip(c["pid"], first, c["date"])]
    return d.drop(index=c.index[old])


def _dated(pg: pd.DataFrame) -> pd.DataFrame:
    """Player games with a date in every row. The men's completed seasons are stored without one, but their game ids end
    in it ("LIUFordham11-20")."""
    if "muid" not in pg or pg["date"].notna().all():
        return pg
    md = pg["muid"].astype("string").str.extract(r"(\d{1,2})-(\d{1,2})$").astype("Float64")
    year = pg["season"].astype(int) - (md[0] >= 8).fillna(False).astype(int)
    made = pd.to_datetime(pd.DataFrame({"year": year, "month": md[0], "day": md[1]}), errors="coerce")
    return pg.assign(date=pd.to_datetime(pg["date"]).fillna(made))


def status_rates(pg: pd.DataFrame, archive: pd.DataFrame | None = None) -> dict:
    """P(plays) for each report status, measured from the archive: a report dated the day the player's team played,
    and whether the player logged minutes that day. Statuses with fewer than MIN_STATUS_CASES cases keep the fixed STATUS
    values. Hand-entered overrides are left out (they carry their own availability)."""
    d = drop_outdated(_raw_archive(), pg) if archive is None else archive
    d = d[d["source"] != "manual"]
    if d.empty or pg is None or pg.empty or "date" not in pg.columns:  # completed seasons alone carry no dates
        return {}
    q = _dated(pg[pg["season"].isin(d["season"].unique())]) if "season" in d and "season" in pg else pg
    q = q[["date", "team", "pid", "min"]].dropna(subset=["pid", "date"]).copy()
    q["date"] = pd.to_datetime(q["date"]).dt.strftime("%Y-%m-%d")
    q["pid"] = q["pid"].astype(int)
    played_days = set(zip(q["date"], q["team"]))
    on = set(zip(q.loc[q["min"] > 0, "date"], q.loc[q["min"] > 0, "team"], q.loc[q["min"] > 0, "pid"]))
    d = d[[(a, b) in played_days for a, b in zip(d["date"], d["team"])]]
    if d.empty:
        return {}
    d = d.drop_duplicates(["date", "team", "pid"], keep="last")
    d["played"] = [(a, b, c) in on for a, b, c in zip(d["date"], d["team"], d["pid"])]
    g = d.groupby("key")["played"].agg(["mean", "size"])
    return {k: float(r["mean"]) for k, r in g.iterrows() if r["size"] >= MIN_STATUS_CASES}


def status_value(status, rates: dict | None = None, source=None) -> float:
    k = _pool(_status_key(status), source)
    if rates and k in rates:
        return rates[k]
    st = str(status).strip().lower()
    return STATUS.get(st, STATUS.get(_status_key(st), 0.5 if "question" in st else 0.0))


def load_archive(pg: pd.DataFrame | None = None) -> pd.DataFrame:
    """Archived reports as model input: (season, date, team, pid, avail), one row per player and date. Feed rows get
    the measured status rates where the archive has enough cases; hand-entered rows keep their own value."""
    d = drop_outdated(_raw_archive(), pg)
    if d.empty:
        return pd.DataFrame(columns=["season", "date", "team", "pid", "avail"])
    rates = status_rates(pg, d) if pg is not None else {}
    own = d["source"] == "conference"       # as in availability(): a team's own report replaces the news site's list
    filed = set(zip(d.loc[own, "date"], d.loc[own, "team"]))
    spent = [src == "covers" and (day, t) in filed for src, day, t in zip(d["source"], d["date"], d["team"])]
    d = d.loc[[not x for x in spent]].copy()
    feed = (d["source"] != "manual").astype(bool)
    d.loc[feed, "avail"] = [status_value(s, rates, src) for s, src in zip(d.loc[feed, "status"], d.loc[feed, "source"])]
    # official reports beat the news sites' lists, and overrides beat both
    d["rank"] = np.select([~feed, d["source"].isin(OFFICIAL).astype(bool)], [2, 1], 0)
    d = d.sort_values(["date", "rank"]).drop_duplicates(["date", "team", "pid"], keep="last")
    return d[["season", "date", "team", "pid", "avail"]].reset_index(drop=True)
