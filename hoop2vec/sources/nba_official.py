"""The NBA's official injury reports: today's for the forecasts, and past seasons' for the injury archive.

The league posts a PDF report many times each game day: hourly at half past (09:30 AM to 10:30 PM ET) through
December 21, 2025, and every 15 minutes after that. The archive reaches back to the 2021-22 season. Each report lists,
for every game that day, the players with a status (Out, Doubtful, Questionable, Probable, Available) and the reason.

For each game we take the latest report published at least ``LEAD`` minutes before tip-off (tip times come from the
ESPN scoreboards already on disk), so a backtest only sees what was known before the game. Later reports still list
games that already started, which is why the report is picked per game, not per day. The rows go into
history/nba/injuries_<season>.parquet in the same shape as the daily ESPN archive (sources/injuries.archive), with
source "nba", so training and backtests pick them up through sources/injuries.load_archive.

For the forecasts, current() reads the newest report posted today, so a refresh shortly before a game has each player's
last listed status (hoop2vec/live.py times those refreshes).

Raw PDFs are kept under data/nba/raw/injuries/nba_official/<date>/ (mirrored to S3 by scripts/s3_data.sh).

    python -m hoop2vec injuries 2022-2026 --nba
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from zoneinfo import ZoneInfo

import pandas as pd

from ..config import HIST, RAW
from ..http import get
from .injuries import name_keys, norm_name, norm_team

URL = "https://ak-static.cms.nba.com/referee/injury/Injury-Report_{date}_{label}.pdf"
FIRST_SEASON = 2022          # the archive starts with the 2021-22 season
NEW_FORMAT = dt.date(2025, 12, 22)  # 15-minute reports, labels like 06_45PM
LEAD = 30                    # minutes before tip-off a report must be published to count
ET = ZoneInfo("America/New_York")
DIR = RAW / "injuries" / "nba_official"
STATUSES = ("Out", "Doubtful", "Questionable", "Probable", "Available")


# ------------------------------------------------------------------ report times and files
def slots(day: dt.date) -> list[dt.datetime]:
    """Every publish time a report may carry on ``day`` (Eastern), earliest first."""
    if day < NEW_FORMAT:
        return [dt.datetime.combine(day, dt.time(h, 30)) for h in range(9, 23)]
    return [dt.datetime.combine(day, dt.time(h, m)) for h in range(8, 24) for m in (0, 15, 30, 45)]


def label(t: dt.datetime) -> str:
    """The file label for a publish time: the old reports are named for the hour (06PM is the 6:30 PM report)."""
    h12, ap = t.hour % 12 or 12, "AM" if t.hour < 12 else "PM"
    return f"{h12:02d}{ap}" if t.date() < NEW_FORMAT else f"{h12:02d}_{t.minute:02d}{ap}"


def fetch(t: dt.datetime) -> bytes | None:
    """The report published at ``t`` (cached on disk). A missing report is remembered as an empty file once it's an hour
    late; until then it may still be on its way."""
    f = DIR / t.date().isoformat() / f"{label(t)}.pdf"
    if f.exists():
        return f.read_bytes() or None
    f.parent.mkdir(parents=True, exist_ok=True)
    try:
        b = get(URL.format(date=t.date().isoformat(), label=label(t)), timeout=30, retries=3).content
    except Exception:
        b = b""
    b = b if b.startswith(b"%PDF") else b""
    if not b and dt.datetime.now(ET).replace(tzinfo=None) - t < dt.timedelta(hours=1):
        return None
    tmp = f.with_suffix(f".{threading.get_ident()}.tmp")  # workers may ask for the same report at once
    tmp.write_bytes(b)
    tmp.replace(f)
    return b or None


def latest_before(cutoff: dt.datetime) -> tuple[dt.datetime, bytes] | None:
    """The newest report published at or before ``cutoff`` on the same day, stepping back through missing ones."""
    for t in reversed([s for s in slots(cutoff.date()) if s <= cutoff]):
        b = fetch(t)
        if b:
            return t, b
    return None


# ------------------------------------------------------------------ parsing
HEAD = re.compile(r"Injury Report:\s*(\d\d/\d\d/\d\d)\s+(\d\d:\d\d\s*[AP]M)")
MATCHUP = re.compile(r"^[A-Z]{2,3}@[A-Z]{2,3}$")
PLAYER = re.compile(r"^[^,]+,\s*\S")


def parse(pdf: bytes) -> tuple[dt.datetime | None, pd.DataFrame]:
    """(publish time, rows of matchup / team / player / status / reason). Columns are found from the header words'
    x positions on each page, since wrapped reasons and long names break plain text extraction."""
    import pdfplumber

    rows, stamp, cols = [], None, None
    matchup = team = None
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        for page in doc.pages:
            words = page.extract_words(keep_blank_chars=False, use_text_flow=False, x_tolerance=1.5)
            text = " ".join(w["text"] for w in words[:40])
            m = HEAD.search(text)
            if m and stamp is None:
                stamp = dt.datetime.strptime(f"{m.group(1)} {m.group(2).replace(' ', '')}", "%m/%d/%y %I:%M%p")
            here = _columns(words)  # the header row is printed on the first page only (newer reports)
            if here is not None:
                cols, top = here, here["top"]
            elif cols is not None:
                top = max((w["bottom"] for w in words if w["text"] == "Report:"), default=0)
            else:
                continue
            for line in _lines(words, top):
                line = _drop_footer(line)
                cell = {k: " ".join(w["text"] for w in line if cols[k][0] <= (w["x0"] + w["x1"]) / 2 < cols[k][1])
                        for k in ("matchup", "team", "player", "status", "reason")}
                if MATCHUP.match(cell["matchup"]):
                    matchup = cell["matchup"]
                if cell["team"]:
                    team = cell["team"]
                if cell["status"] in STATUSES and PLAYER.match(cell["player"]) and matchup and team:
                    rows.append({"matchup": matchup, "team_name": team, "player_raw": cell["player"],
                                 "status": cell["status"], "reason": cell["reason"]})
    return stamp, pd.DataFrame(rows, columns=["matchup", "team_name", "player_raw", "status", "reason"])


def _columns(words) -> dict | None:
    """x ranges for each column from the header row (Game Date, Game Time, Matchup, Team, Player Name, Current
    Status, Reason). Each column runs from its header's left edge to the next one's."""
    head = [w for w in words if w["text"] == "Matchup"]
    if not head:
        return None
    y = head[0]["top"]
    find = {w["text"]: w for w in words if abs(w["top"] - y) < 3
            and w["text"] in ("Matchup", "Team", "Player", "Current", "Reason")}
    if len(find) < 5:
        return None
    lefts = [find[k]["x0"] - 4 for k in ("Matchup", "Team", "Player", "Current", "Reason")]
    edges = lefts + [1e9]
    keys = ("matchup", "team", "player", "status", "reason")
    out = {k: (edges[i], edges[i + 1]) for i, k in enumerate(keys)}
    out["top"] = find["Reason"]["bottom"]
    return out


FOOTER = re.compile(r"^Page$|^\d+$|^of$")


def _drop_footer(line):
    """Remove the "Page 3 of 10" footer, which can share a line with a wrapped row."""
    for i in range(len(line) - 3):
        if [w["text"] for w in line[i:i + 4]][0::2] == ["Page", "of"] and all(
                FOOTER.match(w["text"]) for w in line[i:i + 4]):
            return line[:i] + line[i + 4:]
    return line


def _lines(words, top: float, tol: float = 2.5):
    """Words below the header grouped into lines by their vertical position."""
    ws = sorted((w for w in words if w["top"] > top), key=lambda w: (round(w["top"]), w["x0"]))
    line, y = [], None
    for w in ws:
        if y is not None and abs(w["top"] - y) > tol:
            yield sorted(line, key=lambda v: v["x0"])
            line = []
        y = w["top"] if not line else y
        line.append(w)
    if line:
        yield sorted(line, key=lambda v: v["x0"])


def first_last(s: str) -> str:
    """"Bagley III, Marvin" -> "Marvin Bagley III"."""
    last, _, first = s.partition(",")
    return f"{first.strip()} {last.strip()}".strip()


# ------------------------------------------------------------------ today's report
def reason_label(reason: str) -> str:
    """The report's reason in a few words: "Injury/Illness - Left Knee; Soreness" -> "Left Knee"."""
    kind, _, what = str(reason or "").partition(" - ")
    return what.partition(";")[0].strip() if kind.strip() == "Injury/Illness" else kind.strip()


def current(now: dt.datetime | None = None) -> pd.DataFrame:
    """Today's newest official report as an injury list, empty before the first one is posted."""
    cols = ["player", "team", "status", "injury"]
    now = (now or dt.datetime.now(ET)).astimezone(ET).replace(tzinfo=None)
    try:
        hit = latest_before(now)
        if hit is None:
            return pd.DataFrame(columns=cols)
        stamp, rep = parse(hit[1])
    except Exception as e:  # ESPN's list still stands
        print("  official injury report:", e)
        return pd.DataFrame(columns=cols)
    print(f"  official injury report of {stamp or hit[0]:%b %d, %I:%M %p} ET: {len(rep)} players")
    return pd.DataFrame({"player": rep["player_raw"].map(first_last), "team": rep["team_name"],
                         "status": rep["status"], "injury": rep["reason"].map(reason_label)}, columns=cols)


# ------------------------------------------------------------------ backfill
def _games(season: int) -> pd.DataFrame:
    """The season's NBA games with tip-off in Eastern time, from the scoreboards on disk."""
    recs = []
    for f in sorted((RAW / "espn" / "sb50" / str(season)).glob("*.json")):
        recs += [r for r in json.loads(f.read_text()) if r.get("completed") and r.get("season_type") != 1]  # no preseason reports
    g = pd.DataFrame(recs).drop_duplicates("event_id")
    g = g[g["time_valid"].fillna(True).astype(bool)]
    g["tip"] = pd.to_datetime(g["start"], utc=True).dt.tz_convert(ET).dt.tz_localize(None)
    return g


def _player_index(season: int) -> dict:
    """{(espn team id, name key): athlete id} from every box score row (DNPs included) of the season."""
    from ..ingest import season_dir
    p = pd.read_parquet(season_dir(season) / "player_games.parquet", columns=["team_id", "athlete_id", "name"])
    idx = {}
    for t, a, n in p.drop_duplicates(["team_id", "athlete_id"]).itertuples(index=False):
        for k in name_keys(n):
            idx.setdefault((str(t), k), str(a))
    return idx


def backfill(season: int, workers: int = 4) -> pd.DataFrame:
    """Archive rows for every completed game of ``season`` from the report each game's teams would have had."""
    from ..espn_data import team_directory
    td = team_directory()
    key = dict(zip(td["espn_id"].astype(str), td["team"]))
    g = _games(season)
    idx = _player_index(season)
    by_last: dict = {}
    for (t, k), a in idx.items():
        by_last.setdefault((t, k.split()[-1]), set()).add(a)

    cutoffs = sorted({t - dt.timedelta(minutes=LEAD) for t in g["tip"]})
    with ThreadPoolExecutor(workers) as ex:  # one report per cutoff; reports on disk cost nothing
        found = dict(zip(cutoffs, ex.map(latest_before, cutoffs)))
    parsed: dict = {}
    out, miss = [], 0
    for r in g.itertuples():
        hit = found.get(r.tip - dt.timedelta(minutes=LEAD))
        if hit is None:
            miss += 1
            continue
        t, b = hit
        if t not in parsed:
            parsed[t] = parse(b)
        stamp, rep = parsed[t]
        if stamp is not None and stamp > r.tip:  # never trust a label over the stamp printed on the report
            miss += 1
            continue
        for side in ("home", "away"):
            tid, name = str(getattr(r, f"{side}_id")), getattr(r, f"{side}_name")
            rows = rep[rep["team_name"].map(norm_team) == norm_team(name)]
            for x in rows.itertuples():
                full = first_last(x.player_raw)
                nk = norm_name(full)
                pid = idx.get((tid, nk))
                if pid is None and nk:
                    c = by_last.get((tid, nk.split()[-1]), set())
                    pid = next(iter(c)) if len(c) == 1 else None
                out.append({"team": key.get(tid, name), "player": full, "pid": pid, "status": x.status,
                            "injury": x.reason, "avail": None, "source": "nba", "date": r.date,
                            "fetched": (stamp or t).strftime("%Y-%m-%dT%H:%M") + " ET", "note": None, "ret": None})
    d = pd.DataFrame(out)
    print(f"  [injuries {season}] {len(g)} games, {miss} without a report, {len(d)} rows, "
          f"{d['pid'].notna().mean() if len(d) else 0:.1%} matched to a player")
    return d


def write(season: int, d: pd.DataFrame) -> None:
    """Save one past season's rows as history/nba/injuries_<season>.parquet (the archive's own shape)."""
    from .injuries import STATUS
    d = d.copy()
    d["avail"] = d["status"].str.lower().map(STATUS).astype("float64")
    d["pid"] = pd.to_numeric(d["pid"], errors="coerce").astype("Int64")
    for c in ("team", "player", "status", "injury", "note", "ret", "source", "date", "fetched"):
        d[c] = d[c].astype("string")
    HIST.mkdir(parents=True, exist_ok=True)
    d.to_parquet(HIST / f"injuries_{season}.parquet", index=False, compression="zstd", compression_level=19)


def run(first: int, last: int) -> None:
    from ..config import current_season
    for s in range(max(first, FIRST_SEASON), last + 1):
        if s >= current_season():  # the current season's file belongs to the daily job's ESPN archive
            print(f"  [injuries {s}] skipped: current season")
            continue
        write(s, backfill(s))
