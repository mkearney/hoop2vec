"""Betting-market tracker: timed snapshots of the lines and of our own published forecasts, all six leagues.

ESPN keeps a game's opening and closing line, but not the path between them, and the site keeps no history of what it
forecast before a game (the "recent" forecasts on the games page are recomputed after the fact). Both can only be
recorded as they happen, so this module records them. With a season of snapshots we can measure closing line value
(did the line move toward our forecast after we saw it?) and fit models of line moves and of the residuals between
our forecasts and the market.

snapshot  Standard library only, so the live workflow's check job runs it every 10 minutes without installing
          anything. For each league in season it reads ESPN's scoreboard (today and tomorrow, US Eastern; NFL and
          college football look 8 days ahead once an hour, since their lines post a week early) and the forecasts
          the public site shows right now (games.json, meta.json, and each component model's margin in parts.json,
          on hoop2vec.net and hike2vec.com). It writes one
          gzipped JSON-lines file per run: data/market/raw/ticks/YYYY/MM/DD/HHMMSSZ.jsonl.gz. Every 6 hours it also
          saves each league's futures prices (title, conference, awards) under data/market/raw/futures/.
report    Needs pandas. Reads every tick, builds one row per game (games()), and prints closing line value and
          market comparisons by league. Pull the ticks first: scripts/s3_data.sh pull market.

The workflow pushes each run's files to s3://$S3_BUCKET/hoop2vec/market/raw/ (scripts/s3_data.sh push market).
design/market.md describes the record format and the plan for using it.

Lines are the sportsbook ESPN shows (DraftKings in 2026), with its open and current price. Spreads are from the home
team's side, so -5 means the home team is favored by 5. Our forecasts are stored from the home side too.
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import os
import sys
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "market" / "raw"
EASTERN = ZoneInfo("America/New_York")
UA = os.environ.get("HOOP2VEC_UA", "hoop2vec-research/1.0 (non-commercial academic research)")
SITE = "https://site.api.espn.com/apis/site/v2/sports"
CORE = "https://sports.core.api.espn.com/v2/sports"

# league: (sport, ESPN slug, scoreboard groups, site that publishes our forecasts, days of scoreboard to read, months)
LEAGUES = {
    "mens": ("basketball", "mens-college-basketball", ["50"], "https://hoop2vec.net/mens", 2, {11, 12, 1, 2, 3, 4}),
    "womens": ("basketball", "womens-college-basketball", ["50"], "https://hoop2vec.net/womens", 2, {11, 12, 1, 2, 3, 4}),
    "nba": ("basketball", "nba", [None], "https://hoop2vec.net/nba", 2, {10, 11, 12, 1, 2, 3, 4, 5, 6}),
    "wnba": ("basketball", "wnba", [None], "https://hoop2vec.net/wnba", 2, {5, 6, 7, 8, 9, 10}),
    "nfl": ("football", "nfl", [None], "https://hike2vec.com/nfl", 8, {9, 10, 11, 12, 1, 2}),
    "cfb": ("football", "college-football", ["80", "81"], "https://hike2vec.com/cfb", 8, {8, 9, 10, 11, 12, 1}),
}
NEAR_DAYS = 2           # today and tomorrow are read every run; later days once an hour
FUTURES_EVERY_H = 6     # futures prices move slowly


def _get(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _num(v) -> float | None:
    """ESPN's price and line strings ("-110", "+6.5", "o221.5", "EVEN", "OFF") as numbers (None when off the board)."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower().lstrip("ou")
    if s in ("even", "ev", "pk", "pick"):
        return 100.0 if s.startswith("ev") else 0.0
    try:
        return float(s)
    except ValueError:
        return None


def _strip(x):
    """An odds object without links, logos, and team blocks (kept only when parsing finds no line)."""
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if k not in ("link", "links", "logos", "team", "header", "footer")}
    if isinstance(x, list):
        return [_strip(v) for v in x]
    return x


def parse_odds(o: dict) -> dict:
    """One provider's entry in a scoreboard competition's odds list, flattened. "cur" is the current price (ESPN
    calls it "close"; the last snapshot before tip-off is the closing line)."""
    out = {"provider": (o.get("provider") or {}).get("name"), "details": o.get("details"),
           "spread": _num(o.get("spread")), "total": _num(o.get("overUnder"))}
    ps, ml, tot = o.get("pointSpread") or {}, o.get("moneyline") or {}, o.get("total") or {}
    for when, key in (("open", "open"), ("cur", "close")):
        for side in ("home", "away"):
            leg = (ps.get(side) or {}).get(key) or {}
            out[f"{side}_spread_{when}"] = _num(leg.get("line"))
            out[f"{side}_spread_odds_{when}"] = _num(leg.get("odds"))
            out[f"{side}_ml_{when}"] = _num(((ml.get(side) or {}).get(key) or {}).get("odds"))
        for side in ("over", "under"):
            leg = (tot.get(side) or {}).get(key) or {}
            out[f"{side}_odds_{when}"] = _num(leg.get("odds"))
            if side == "over":
                out[f"total_{when}"] = _num(leg.get("line"))
    out["home_fav_open"] = (o.get("homeTeamOdds") or {}).get("favoriteAtOpen")
    if out["spread"] is None and out["home_spread_cur"] is None and out["home_ml_cur"] is None:
        out["raw"] = _strip(o)
    return out


def scoreboard_rows(league: str, day: dt.date, groups) -> list[dict]:
    """Every game on one scoreboard day: lines for games yet to start, final scores for finished ones."""
    sport, slug = LEAGUES[league][:2]
    rows = []
    for g in groups:
        q = f"dates={day:%Y%m%d}&limit=500" + (f"&groups={g}" if g else "")
        for e in _get(f"{SITE}/{sport}/{slug}/scoreboard?{q}").get("events", []):
            c = (e.get("competitions") or [{}])[0]
            state = ((c.get("status") or e.get("status") or {}).get("type") or {}).get("state")
            teams = {t.get("homeAway"): t for t in c.get("competitors", [])}
            h, a = teams.get("home", {}), teams.get("away", {})
            r = {"league": league, "event_id": str(e.get("id")), "start": e.get("date"), "state": state,
                 "season": (e.get("season") or {}).get("year"), "season_type": (e.get("season") or {}).get("type"),
                 "home_id": str((h.get("team") or {}).get("id")), "away_id": str((a.get("team") or {}).get("id")),
                 "home": (h.get("team") or {}).get("abbreviation"), "away": (a.get("team") or {}).get("abbreviation"),
                 "neutral": c.get("neutralSite")}
            if state == "post":
                r["home_score"], r["away_score"] = _num(h.get("score")), _num(a.get("score"))
                rows.append(r)
            elif state == "pre" and c.get("odds"):
                for i, o in enumerate(c["odds"]):
                    rows.append({**r, **parse_odds(o), "book_rank": i})
    return rows


def forecasts(league: str) -> tuple[dict, str | None]:
    """event id -> our published forecast from the home side (p_home, margin_home, total), and when the site's data
    was last published. Each forecast also carries ``parts``, every component model's margin from parts.json, when the
    site publishes it (the blend's two halves in basketball, all five game models in football), and ``parts_at``."""
    base = LEAGUES[league][3]
    games = _get(f"{base}/data/games.json")
    try:
        at = _get(f"{base}/data/meta.json").get("updated")
    except Exception:
        at = None
    try:
        P = _get(f"{base}/data/parts.json")
        parts, parts_at = P.get("games") or {}, P.get("updated")
    except Exception:
        parts, parts_at = {}, None
    out = {}
    for g in games.get("upcoming") or []:
        if "p_home" in g:            # football: already from the home side
            out[str(g["id"])] = {"p_home": g.get("p_home"), "margin_home": g.get("margin"), "total": g.get("total")}
        else:
            eid = g.get("eid") or g.get("id")    # basketball: team_a's side; eid = ESPN event, a_espn = team_a's ESPN id
            if not eid:
                continue
            tot = (g["pts_a"] + g["pts_b"]) if g.get("pts_a") is not None and g.get("pts_b") is not None else None
            out[str(eid)] = {"p_a": g.get("p_a"), "margin_a": g.get("margin"), "a_espn": g.get("a_espn"),
                             "loc": g.get("loc"), "total": tot}
        k = str(g.get("eid") or g.get("id"))
        if isinstance(parts.get(k), dict):
            out[k]["parts"] = {m: v for m, v in parts[k].items() if m not in ("a_espn", "loc")}
            out[k]["parts_at"] = parts_at
    return out, at


def _home_side(f: dict, home_id: str) -> dict:
    """A basketball forecast turned to the home team's side (None when we can't tell which team is home). Component
    margins (``parts``) turn with it."""
    if "p_home" in f:
        return f
    a_home = None
    if f.get("a_espn") is not None:
        a_home = str(f["a_espn"]) == home_id
    elif f.get("loc") in (1, -1):
        a_home = f["loc"] == 1
    if a_home is None or f.get("p_a") is None:
        return {"p_home": None, "margin_home": None, "total": f.get("total")}
    p, m = f["p_a"], f.get("margin_a")
    out = {"p_home": p if a_home else 1 - p, "margin_home": (m if a_home else -m) if m is not None else None,
           "total": f.get("total")}
    if "parts" in f:
        out["parts"] = {k: (v if a_home else -v) if v is not None else None for k, v in f["parts"].items()}
        out["parts_at"] = f.get("parts_at")
    return out


def in_season(league: str, now: dt.datetime) -> bool:
    return now.astimezone(EASTERN).month in LEAGUES[league][5]


def snapshot(now: dt.datetime | None = None, leagues=None) -> Path | None:
    """One run: lines plus our forecasts for every league in season, written to one ticks file. Returns its path."""
    now = now or dt.datetime.now(dt.timezone.utc)
    ts = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    today = now.astimezone(EASTERN).date()
    hourly = now.minute < 11            # the chain runs about every 10 minutes, so this is about once an hour
    rows, notes = [], []
    for lg in leagues or LEAGUES:
        if not in_season(lg, now):
            continue
        days = LEAGUES[lg][4] if hourly else NEAR_DAYS
        got = []
        for k in range(-1 if hourly else 0, days):     # yesterday too, once an hour, for late finals
            day = today + dt.timedelta(days=k)
            groups = LEAGUES[lg][2] if k < NEAR_DAYS else LEAGUES[lg][2][:1]   # FCS lines only for the next 2 days
            try:
                got += [r for r in scoreboard_rows(lg, day, groups) if r["state"] == "pre" or hourly]  # finals hourly
            except Exception as e:
                notes.append(f"{lg} {day}: {e!r}")
        if pre := [r for r in got if r["state"] == "pre"]:
            try:
                fc, at = forecasts(lg)
            except Exception as e:
                fc, at = {}, None
                notes.append(f"{lg} forecasts: {e!r}")
            for r in pre:
                f = fc.get(r["event_id"])
                if f:
                    h = _home_side(f, r["home_id"])
                    r.update({"model_p_home": h["p_home"], "model_margin_home": h["margin_home"],
                              "model_total": h["total"], "model_at": at})
                    if h.get("parts"):
                        r.update({"model_parts_home": h["parts"], "model_parts_at": h.get("parts_at")})
        rows += [{"ts": ts, **r} for r in got]
        print(f"market {lg}: {sum(r['state'] == 'pre' for r in got)} lines, "
              f"{sum(r.get('model_p_home') is not None for r in got)} with our forecast, "
              f"{sum(r['state'] == 'post' for r in got)} finals", flush=True)
    for n in notes:
        print(f"market: {n}", file=sys.stderr, flush=True)
    if now.hour % FUTURES_EVERY_H == 0 and hourly:
        save_futures(now, leagues)
    if not rows:
        return None
    f = OUT / "ticks" / now.strftime("%Y/%m/%d") / (now.strftime("%H%M%SZ") + ".jsonl.gz")
    f.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(f, "wt") as fh:
        for r in rows:
            fh.write(json.dumps(r, separators=(",", ":")) + "\n")
    return f


def _ref_id(ref: str | None) -> str | None:
    """The trailing id in an ESPN $ref link (".../teams/24?lang=en" -> "24")."""
    return ref.split("?")[0].rstrip("/").rsplit("/", 1)[-1] if ref else None


def save_futures(now: dt.datetime, leagues=None):
    """Each in-season league's futures markets (title, conference, awards) with every team's or player's price."""
    for lg in leagues or LEAGUES:
        if not in_season(lg, now):
            continue
        sport, slug = LEAGUES[lg][:2]
        season = now.year + 1 if sport == "basketball" and now.month >= 7 and lg != "wnba" else now.year
        if sport == "football" and now.month <= 2:
            season = now.year - 1
        try:
            d = _get(f"{CORE}/{sport}/leagues/{slug}/seasons/{season}/futures?limit=100")
        except Exception as e:
            print(f"market futures {lg}: {e!r}", file=sys.stderr)
            continue
        rows = []
        for it in d.get("items") or []:
            for fut in it.get("futures") or []:
                for b in fut.get("books") or []:
                    rows.append({"ts": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "league": lg, "season": season,
                                 "market_id": it.get("id"), "market": it.get("name"), "type": it.get("type"),
                                 "provider": (fut.get("provider") or {}).get("name"),
                                 "team_id": _ref_id((b.get("team") or {}).get("$ref")),
                                 "athlete_id": _ref_id((b.get("athlete") or {}).get("$ref")), "odds": _num(b.get("value"))})
        if rows:
            f = OUT / "futures" / lg / now.strftime("%Y/%m/%d") / (now.strftime("%H%M%SZ") + ".jsonl.gz")
            f.parent.mkdir(parents=True, exist_ok=True)
            with gzip.open(f, "wt") as fh:
                for r in rows:
                    fh.write(json.dumps(r, separators=(",", ":")) + "\n")
            print(f"market futures {lg}: {len(rows)} prices in {len(d.get('items') or [])} markets", flush=True)


# ------------------------------------------------------------------------------------------- analysis (pandas)
def implied(odds):
    """American odds -> implied probability (with the book's margin still in)."""
    import numpy as np
    o = np.asarray(odds, dtype=float)
    return np.where(o < 0, -o / (-o + 100), 100 / (o + 100))


def load_ticks(root: Path = OUT):
    """Every tick row as one DataFrame (lines and finals)."""
    import pandas as pd
    frames = []
    for f in sorted((root / "ticks").rglob("*.jsonl.gz")):
        frames.append(pd.read_json(f, lines=True, dtype={"event_id": str, "home_id": str, "away_id": str}))
    if not frames:
        return pd.DataFrame()
    t = pd.concat(frames, ignore_index=True)
    t["ts"] = pd.to_datetime(t["ts"], utc=True)
    t["start"] = pd.to_datetime(t["start"], utc=True, errors="coerce")
    return t


def games(t=None):
    """One row per game with a line: the opening line, the first and last line we saw before the start (the last is
    the close), our forecast at each of those moments, the no-vig moneyline probability at the close, and the final
    score when we have it. This is the table for closing-line value and residual models."""
    import numpy as np
    import pandas as pd
    t = load_ticks() if t is None else t
    if t.empty:
        return pd.DataFrame()
    pre = t[(t["state"] == "pre") & (t.get("book_rank", 0) == 0)].copy()
    pre = pre[pre["start"].isna() | (pre["ts"] < pre["start"])].sort_values("ts")
    fin = (t[t["state"] == "post"].dropna(subset=["home_score"]).drop_duplicates(["league", "event_id"], keep="last")
           [["league", "event_id", "home_score", "away_score"]])
    keep = ["home_spread_cur", "total_cur", "home_ml_cur", "away_ml_cur", "model_p_home", "model_margin_home",
            "model_total", "model_at", "model_parts_home", "ts"]
    keep = [c for c in keep if c in pre.columns]
    g = pre.groupby(["league", "event_id"])
    first, last = g.first(), g.last()
    out = last[["season", "season_type", "start", "home", "away", "home_id", "away_id", "provider",
                "home_spread_open", "total_open", "home_ml_open", "away_ml_open"]].copy()
    for c in keep:
        out[f"first_{c}"], out[f"close_{c}"] = first[c], last[c]
    # first time we had a forecast and a line together (the moment a bet could have been placed)
    both = pre.dropna(subset=["model_margin_home", "home_spread_cur"]) if "model_margin_home" in pre else pre.iloc[:0]
    if len(both):
        b = both.groupby(["league", "event_id"]).first()
        out["bet_ts"], out["bet_spread"], out["bet_margin"] = b["ts"], b["home_spread_cur"], b["model_margin_home"]
        out["bet_odds_home"], out["bet_odds_away"] = b["home_spread_odds_cur"], b["away_spread_odds_cur"]
        if "model_parts_home" in b:
            out["bet_parts"] = b["model_parts_home"]
    out["n_ticks"] = g.size()
    out = out.reset_index().merge(fin, on=["league", "event_id"], how="left")
    ph, pa = implied(out["close_home_ml_cur"]), implied(out["close_away_ml_cur"])
    out["close_p_home"] = ph / (ph + pa)             # moneyline with the book's margin taken out
    out["margin"] = out["home_score"] - out["away_score"]
    return out


def report(g=None, edges=(1, 2, 3, 5)) -> str:
    """Closing line value and log loss against the close, by league.

    A "bet" is the side our forecast liked the first time we saw a line and a forecast together, when they differed
    by at least the edge in points. CLV is how many points the line then moved toward that side by the close."""
    import numpy as np
    g = games() if g is None else g
    if g is None or g.empty:
        return "no market snapshots yet (pull them with scripts/s3_data.sh pull market)"
    lines = []
    for lg, d in g.groupby("league"):
        lines.append(f"{lg}: {len(d)} games with a line, median {int(d['n_ticks'].median())} snapshots each, "
                     f"{d['bet_margin'].notna().sum() if 'bet_margin' in d else 0} with our forecast")
        if "bet_margin" not in d:
            continue
        b = d.dropna(subset=["bet_margin", "bet_spread", "close_home_spread_cur"]).copy()
        b["edge"] = b["bet_margin"] + b["bet_spread"]          # > 0: we like the home side more than the line does
        b["clv"] = (b["bet_spread"] - b["close_home_spread_cur"]) * np.sign(b["edge"])
        for e in edges:
            x = b[b["edge"].abs() >= e]
            if len(x) < 5:
                continue
            toward, away = (x["clv"] > 0).mean(), (x["clv"] < 0).mean()
            msg = (f"  edge {e}+ pts: {len(x)} bets, line moved our way {toward:.0%}, against {away:.0%}, "
                   f"mean CLV {x['clv'].mean():+.2f} pts (SE {x['clv'].std(ddof=1) / np.sqrt(len(x)):.2f})")
            done = x.dropna(subset=["margin"])
            done = done[(done["margin"] + done["bet_spread"]) != 0]   # pushes don't count
            if len(done) >= 5:
                win = (np.sign(done["margin"] + done["bet_spread"]) == np.sign(done["edge"])).mean()
                msg += f"; {len(done)} graded, {win:.1%} against the line we bet"
            lines.append(msg)
        o = d.dropna(subset=["first_model_margin_home", "home_spread_open", "close_home_spread_cur"])
        o = o[(o["first_model_margin_home"] + o["home_spread_open"]).abs() >= 3]
        if len(o) >= 5:      # against ESPN's opening line, with the first forecast we saw (it may be later than the open)
            mv = (o["home_spread_open"] - o["close_home_spread_cur"]) * np.sign(o["first_model_margin_home"] + o["home_spread_open"])
            lines.append(f"  vs the opener, 3+ pts apart: {len(o)} games, line moved our way {(mv > 0).mean():.0%}, "
                         f"against {(mv < 0).mean():.0%}")
        s = d.dropna(subset=["margin", "close_p_home", "close_model_p_home"])
        s = s[s["margin"] != 0]
        if len(s) >= 20:
            y = (s["margin"] > 0).to_numpy()
            ll = lambda p: float(-np.mean(np.where(y, np.log(np.clip(p, 1e-6, 1)), np.log(np.clip(1 - p, 1e-6, 1)))))  # noqa: E731
            lines.append(f"  log loss on {len(s)} finished games: our last forecast before the start "
                         f"{ll(s['close_model_p_home']):.4f}, closing moneyline {ll(s['close_p_home']):.4f}")
    return "\n".join(lines)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "snapshot"
    if cmd == "snapshot":
        try:
            p = snapshot(leagues=[a for a in sys.argv[2:] if a in LEAGUES] or None)
            print(f"market: wrote {p.relative_to(ROOT)}" if p else "market: nothing in season")
        except Exception as e:      # never stops the live check
            print(f"market: snapshot failed: {e!r}", file=sys.stderr)
    elif cmd == "report":
        print(report())
    else:
        raise SystemExit("usage: python -m hoop2vec.market snapshot [LEAGUE ...] | report")
