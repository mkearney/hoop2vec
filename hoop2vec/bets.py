"""Simulated bets: a public, timestamped record of what our forecasts would have bet, and how those bets did.

No money is involved. Each run of the live workflow's check job reads the market snapshot it just saved
(hoop2vec/market.py: one sportsbook's lines next to the forecast our site was showing at that moment) and does three
things, for all six leagues:

pick    Once a game is inside its pick window (WINDOW_H before the start) and the snapshot has both a line and our
        forecast, it records one pick per market (spread and total): the side our forecast likes against the line,
        at the line and price posted right then. A pick is made once and never changed. The edge model (below) says
        how likely the pick is to win; when the price makes that worth more than MIN_EV per unit risked, the pick is
        flagged as a bet. Every other pick stays in the record as the control: what happens if you bet our side of
        every line.
close   In the last CLOSE_MIN minutes before the start it stores the line again. That's the closing line, for
        closing line value: did the line move toward our side after we picked?
grade   When the snapshot has the final score, the pick is graded at the line it was made at. A bet risks 1 unit. A
        game with no final VOID_DAYS after its start is void (stake back).

ESPN sometimes trades the home and away teams of a neutral-site game after the pick. The close and the grade follow the
teams, not the sides (swapped). Grades made before that rule existed are fixed once from bets_corrections.json.

The edge model is the layer between our forecasts and the market. It predicts the residual, result minus line, from
the gap between our forecast and the line: residual = b * gap. The game models never see a line. b and the
residual's spread sd come from each league's season-ahead backtest against sportsbook closing lines
(hoop2vec/edge.py here, hike2vec/edge.py for football; artifacts/<league>/edge.json). P(pick wins) =
Phi(b * |gap| / sd). The gap is capped at "cap" points: a bigger gap usually means news our forecast hasn't seen,
not a bigger edge. Past 2 * cap the pick is recorded but never flagged as a bet.

The record is kept two ways. The flat one risks 1 unit on every bet. The sized one makes the same bets and risks more
when the edge is bigger (stake(), the Kelly share of a fixed bankroll). It uses only the chance and price saved with
each pick, so it can be worked out for every bet since the first one, and a past stake never changes.

The record lives on the repository's `bets` branch (scripts/bets_data.sh), one commit per change, so every pick has
a public commit time before its game started. ledger.jsonl is the full record, one pick per line. bets.json is the
summary the site's page reads (docs/bets/).

Standard library only: the check job installs nothing.

    python3 -m hoop2vec.bets run       read the newest snapshot, update the ledger; prints "changed" when it did
    python3 -m hoop2vec.bets summary   rebuild bets.json from the ledger and print the record
    python3 -m hoop2vec.bets alert OLD [--email]   the bets added since OLD (a copy of ledger.jsonl), printed or
                                                   emailed (SMTP_USER, SMTP_PASS; see send_email)
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import math
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TICKS = ROOT / "data" / "market" / "raw" / "ticks"
OUT = ROOT / "data" / "bets"
LEDGER, PAGE, TRACK = "ledger.jsonl", "bets.json", "track.json"
CORRECTIONS = Path(__file__).with_name("bets_corrections.json")   # grades to fix, once each (design/market.md)

FOOTBALL = ("nfl", "cfb")
LEAGUE_ORDER = ("mens", "womens", "nba", "wnba", "nfl", "cfb")
# Hours before the start when a pick can first be made. Football teams have a week between games, so our forecast
# is current two days out. Basketball teams can play the night before, so picks wait for the morning of the game.
WINDOW_H = {"basketball": 12, "football": 48}
CLOSE_MIN = 25          # the line this close to the start counts as the closing line (two or three snapshots)
STALE_MIN = 30          # a snapshot older than this isn't a price anyone could still get
VOID_DAYS = 5
MIN_EV = 0.0            # a pick is a bet when its expected return per unit risked is above this
DEFAULT_ODDS = -110.0   # when the snapshot has a line but no price
# The sized record's bankroll, in units. It never grows or shrinks, and changing it would rewrite past stakes. At 25 the
# average bet in the backtests (men's, NFL, and college football; design/market.md) risks about 1 unit, like a flat bet.
BANKROLL = 25.0
VERSION = 1
# Each league's edge model is read from its repository's main branch: football's are fit in hike2vec. A local copy
# (artifacts/<league>/edge.json in a full checkout) is used first; the check job's sparse checkout doesn't have one.
EDGE_URL = "https://raw.githubusercontent.com/mkearney/{repo}/main/artifacts/{league}/edge.json"
MARKETS = {  # market -> (line field, forecast field, price field for the high side, price field for the low side)
    "spread": ("home_spread_cur", "model_margin_home", "home_spread_odds_cur", "away_spread_odds_cur"),
    "total": ("total_cur", "model_total", "over_odds_cur", "under_odds_cur"),
}
SIDES = {"spread": ("home", "away"), "total": ("over", "under")}


# ------------------------------------------------------------------------------------------------ edge model
def _fetch(url: str, timeout: int = 20):
    req = urllib.request.Request(url, headers={"User-Agent": "hoop2vec-research/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


_PARAMS: dict[str, dict | None] = {}


def params(league: str) -> dict | None:
    """The league's edge model: {"spread": {"b", "sd", "cap"}, "total": {...}}. None when it can't be read (no picks
    are made for the league on that run; the next run tries again)."""
    if league not in _PARAMS:
        try:
            local = ROOT / "artifacts" / league / "edge.json"
            if league not in FOOTBALL and local.exists():
                _PARAMS[league] = json.loads(local.read_text())
            else:
                repo = "hike2vec" if league in FOOTBALL else "hoop2vec"
                _PARAMS[league] = _fetch(EDGE_URL.format(repo=repo, league=league))
        except Exception as e:
            print(f"bets: no edge model for {league}: {e!r}", file=sys.stderr)
            _PARAMS[league] = None
    return _PARAMS[league]


def payout(odds: float) -> float:
    """Profit per unit risked at an American price (-110 pays 0.909, +120 pays 1.2)."""
    return 100.0 / -odds if odds < 0 else odds / 100.0


def stake(rec: dict) -> float:
    """Units the sized record risks on a bet: the Kelly share, expected return over payout, of BANKROLL. At -110 a 54
    percent chance risks 0.85 units and a 57 percent chance 2.43."""
    return round(BANKROLL * max(rec["ev"], 0.0) / payout(rec["odds"]), 4)


def win_prob(gap: float, m: dict) -> float:
    """P(the side our forecast likes beats the line), from the edge model."""
    edge = m["b"] * min(abs(gap), m["cap"])
    return 0.5 * (1.0 + math.erf(edge / m["sd"] / math.sqrt(2.0)))


def _f(v) -> float | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def _time(s) -> dt.datetime | None:
    if not s:
        return None
    try:
        t = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def no_vig(row: dict) -> float | None:
    """The home team's chance from the moneyline, with the book's margin taken out."""
    h, a = _f(row.get("home_ml_cur")), _f(row.get("away_ml_cur"))
    if h is None or a is None or abs(h) < 100 or abs(a) < 100:
        return None
    imp = lambda o: -o / (-o + 100.0) if o < 0 else 100.0 / (o + 100.0)  # noqa: E731
    return imp(h) / (imp(h) + imp(a))


def make_pick(row: dict, market: str, prm: dict | None) -> dict | None:
    """One pick from one snapshot row, or None when the row lacks the line, our forecast, or an edge model."""
    line_k, model_k, hi_k, lo_k = MARKETS[market]
    line, model = _f(row.get(line_k)), _f(row.get(model_k))
    m = (prm or {}).get(market)
    if line is None or model is None or not m or not m.get("sd"):
        return None
    gap = model + line if market == "spread" else model - line     # spread: our home margin minus the market's
    if gap == 0:
        return None
    hi = gap > 0                                                    # home covers, or the game goes over
    odds = _f(row.get(hi_k if hi else lo_k))
    assumed = odds is None or abs(odds) < 100
    if assumed:
        odds = DEFAULT_ODDS
    p = win_prob(gap, m)
    ev = p * payout(odds) - (1.0 - p)
    trusted = abs(gap) <= 2 * m["cap"]
    rec = {"id": f"{row['league']}:{row['event_id']}:{market}", "league": row["league"], "event_id": str(row["event_id"]),
           "market": market, "season": row.get("season"), "start": row.get("start"), "home": row.get("home"),
           "away": row.get("away"), "at": row.get("ts"), "model_at": row.get("model_at"), "line": line,
           "model": round(model, 2), "gap": round(gap, 2), "side": SIDES[market][0 if hi else 1], "odds": odds,
           "p": round(p, 4), "ev": round(ev, 4), "bet": bool(trusted and ev > MIN_EV), "b": m["b"], "sd": m["sd"],
           "cap": m["cap"], "v": VERSION}
    if market == "spread":                      # locked with the pick, for the track record's win chances and logos
        for k, v in (("model_p", _f(row.get("model_p_home"))), ("market_p", no_vig(row)),
                     ("home_id", row.get("home_id")), ("away_id", row.get("away_id"))):
            if v is not None:
                rec[k] = round(v, 4) if isinstance(v, float) else str(v)
    if assumed:
        rec["odds_assumed"] = True
    if not trusted:
        rec["note"] = "gap too large to trust"
    return rec


def swapped(rec: dict, row: dict) -> bool:
    """Whether ESPN has traded the home and away teams since the pick. It does that to some neutral-site games in the
    hours before the start. The pick keeps the sides it was made with, so the row's line and score have to be turned
    around to match."""
    if rec.get("home_id") and row.get("home_id"):
        return str(row["home_id"]) != str(rec["home_id"]) and str(row["home_id"]) == str(rec.get("away_id"))
    return bool(row.get("home")) and row["home"] != rec.get("home") and row["home"] == rec.get("away")


def crossed(row: dict) -> bool:
    """Whether a row's spread favors one team and its own label ("ISU -30.5") the other. ESPN shows this for a few
    minutes while it trades a game's home and away teams, and the line can't be trusted until it's done."""
    line, words = _f(row.get("home_spread_cur")), str(row.get("details") or "").split()
    n = _f(words[1]) if len(words) == 2 else None
    if not line or not n or words[0] not in (row.get("home"), row.get("away")):
        return False
    return (n if words[0] == row.get("home") else -n) * line < 0


def cover(rec: dict, home_score: float, away_score: float) -> float:
    """How far the pick beat its line, in points (negative: it lost; zero: a push)."""
    if rec["market"] == "spread":
        d = home_score - away_score + rec["line"]
        return d if rec["side"] == "home" else -d
    d = home_score + away_score - rec["line"]
    return d if rec["side"] == "over" else -d


def grade(rec: dict, home_score: float, away_score: float):
    c = cover(rec, home_score, away_score)
    rec["home_score"], rec["away_score"] = home_score, away_score
    rec["result"] = "win" if c > 0 else "loss" if c < 0 else "push"
    rec["units"] = round(payout(rec["odds"]), 4) if c > 0 else -1.0 if c < 0 else 0.0


def clv(rec: dict) -> float | None:
    """Closing line value in points: how far the line moved toward our side after the pick."""
    if rec.get("close") is None:
        return None
    d = rec["line"] - rec["close"]              # home spread fell, or the total fell
    return d if rec["side"] in ("home", "under") else -d


# ------------------------------------------------------------------------------------------------ the ledger
def load(out: Path | None = None) -> dict[str, dict]:
    return load_file((out or OUT) / LEDGER)


def load_file(f: Path) -> dict[str, dict]:
    if not f.exists():
        return {}
    recs = (json.loads(x) for x in f.read_text().splitlines() if x.strip())
    return {r["id"]: r for r in recs}


def save(ledger: dict[str, dict], now: dt.datetime, out: Path | None = None):
    out = out or OUT
    out.mkdir(parents=True, exist_ok=True)
    (out / LEDGER).write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in ledger.values()))
    (out / PAGE).write_text(json.dumps(page(ledger, now), separators=(",", ":")))
    (out / TRACK).write_text(json.dumps(track(ledger, now), separators=(",", ":")))


def newest_tick(root: Path | None = None) -> list[dict]:
    files = sorted((root or TICKS).rglob("*.jsonl.gz"))
    if not files:
        return []
    with gzip.open(files[-1], "rt") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def sport(league: str) -> str:
    return "football" if league in FOOTBALL else "basketball"


def update(ledger: dict[str, dict], rows: list[dict], now: dt.datetime, get_params=params) -> int:
    """Apply one snapshot to the ledger: new picks, closing lines, grades, voids. Returns how many records changed."""
    n = 0
    for row in rows:
        lg, ts, start = row.get("league"), _time(row.get("ts")), _time(row.get("start"))
        if lg not in LEAGUE_ORDER or ts is None:
            continue
        if row.get("state") == "post":
            hs, as_ = _f(row.get("home_score")), _f(row.get("away_score"))
            if hs is None or as_ is None:
                continue
            for market in MARKETS:
                rec = ledger.get(f"{lg}:{row['event_id']}:{market}")
                if rec and "result" not in rec:
                    grade(rec, *((as_, hs) if swapped(rec, row) else (hs, as_)))
                    n += 1
            continue
        fresh = (now - ts).total_seconds() <= STALE_MIN * 60
        if row.get("state") != "pre" or row.get("book_rank", 0) not in (0, None) or start is None or not fresh:
            continue
        left = (start - ts).total_seconds() / 60.0
        if left <= 0 or crossed(row):
            continue                             # listed as not started, but past its start time: no price to take
        for market, (line_k, _, hi_k, lo_k) in MARKETS.items():
            rid = f"{lg}:{row['event_id']}:{market}"
            rec = ledger.get(rid)
            if rec is None:
                if left <= WINDOW_H[sport(lg)] * 60 and (new := make_pick(row, market, get_params(lg))):
                    ledger[rid] = new
                    n += 1
            elif "result" not in rec and left <= CLOSE_MIN:
                line, side, turn = _f(row.get(line_k)), rec["side"], market == "spread" and swapped(rec, row)
                if turn and line is not None:
                    line, side = -line + 0.0, "away" if side == "home" else "home"
                if line is not None and (rec.get("close") != line or rec.get("close_at") is None):
                    rec["close"], rec["close_at"] = line, row.get("ts")
                    rec["close_odds"] = _f(row.get(hi_k if side in ("home", "over") else lo_k))
                    n += 1
    for rec in ledger.values():                  # never played (postponed, cancelled): stake back
        start = _time(rec.get("start"))
        if "result" not in rec and start and now - start > dt.timedelta(days=VOID_DAYS):
            rec["result"], rec["units"] = "void", 0.0
            n += 1
    return n


def correct(ledger: dict[str, dict], fixes: dict | None = None) -> int:
    """Fix past closes and grades that were read with the teams the wrong way around (CORRECTIONS). Each record is
    fixed once and keeps the date it was. The pick itself (side, line, price, forecast) never changes."""
    if fixes is None:
        fixes = json.loads(CORRECTIONS.read_text()) if CORRECTIONS.exists() else {"picks": {}}
    n = 0
    for rid, new in fixes["picks"].items():
        rec = ledger.get(rid)
        if rec and "result" in rec and "corrected" not in rec:
            rec.update(new, corrected=fixes["date"])
            n += 1
    return n


# ------------------------------------------------------------------------------------------------ the page's data
def _record(recs: list[dict]) -> dict:
    w = sum(r["result"] == "win" for r in recs)
    l = sum(r["result"] == "loss" for r in recs)
    push = sum(r["result"] == "push" for r in recs)
    units = sum(r["units"] for r in recs)
    cl = [c for r in recs if (c := clv(r)) is not None]
    out = {"n": w + l + push, "w": w, "l": l, "push": push, "units": round(units, 2),
           "roi": round(units / (w + l + push), 4) if w + l + push else None,
           "win": round(w / (w + l), 4) if w + l else None}
    if cl:
        out["clv"], out["clv_n"] = round(sum(cl) / len(cl), 3), len(cl)
        out["clv_beat"] = round(sum(c > 0 for c in cl) / len(cl), 4)
    return out


def _sized(bets: list[dict]) -> dict:
    """The same bets with sized stakes: units risked, units won or lost, and the return per unit risked."""
    risked = sum(stake(r) for r in bets)
    units = sum(stake(r) * r["units"] for r in bets)
    return {"risked": round(risked, 2), "units": round(units, 2), "roi": round(units / risked, 4) if risked else None}


def _slim(r: dict) -> dict:
    keep = ("league", "market", "start", "home", "away", "at", "line", "model", "side", "odds", "p", "ev", "close",
            "home_score", "away_score", "result", "units")
    return {k: r[k] for k in keep if r.get(k) is not None} | {"stake": stake(r)}


def page(ledger: dict[str, dict], now: dt.datetime, recent: int = 400) -> dict:
    """bets.json: the record by league and market (bets, flat and sized, and every pick as the control), open bets, the
    latest settled bets, and running units by day for each league: [day, flat, bets that day, sized]."""
    recs = list(ledger.values())
    done = [r for r in recs if r.get("result") in ("win", "loss", "push")]
    rows = []
    for lg in ("all",) + LEAGUE_ORDER:
        for market in ("all",) + tuple(MARKETS):
            d = [r for r in done if lg in ("all", r["league"]) and market in ("all", r["market"])]
            if d:
                bets = [r for r in d if r["bet"]]
                rows.append({"league": lg, "market": market, "bets": _record(bets) | {"sized": _sized(bets)},
                             "picks": _record(d)})
    curves = {}
    for lg in ("all",) + LEAGUE_ORDER:           # running units by the day the game started
        days: dict[str, list[float]] = {}
        for r in done:
            if r["bet"] and lg in ("all", r["league"]):
                d = days.setdefault((r["start"] or "")[:10], [0.0, 0, 0.0])
                d[0] += r["units"]
                d[1] += 1
                d[2] += stake(r) * r["units"]
        total, sized, pts = 0.0, 0.0, []
        for day, (u, k, z) in sorted(days.items()):
            total += u
            sized += z
            pts.append([day, round(total, 2), k, round(sized, 2)])
        if pts:
            curves[lg] = pts
    openb = sorted((r for r in recs if r["bet"] and "result" not in r), key=lambda r: r["start"] or "")
    settled = sorted((r for r in done if r["bet"]), key=lambda r: r["start"] or "", reverse=True)
    first = min((r["at"] for r in recs if r.get("at")), default=None)
    return {"updated": _iso(now), "since": first, "picks": len(recs), "summary": rows, "curves": curves,
            "open": [_slim(r) for r in openb], "settled": [_slim(r) for r in settled[:recent]],
            "rules": {"window_h": WINDOW_H, "min_ev": MIN_EV, "stake": 1, "bankroll": BANKROLL}}


# ------------------------------------------------------------------------------------------------ the track record
def miss(rec: dict) -> tuple[float, float] | None:
    """How far our forecast and the line each missed the final margin, in points (spread picks with a score)."""
    hs, as_ = _f(rec.get("home_score")), _f(rec.get("away_score"))
    if rec["market"] != "spread" or hs is None or as_ is None:
        return None
    m = hs - as_
    return abs(m - rec["model"]), abs(m + rec["line"])      # the line is the home spread: -5 means home by 5


def _track_row(r: dict) -> dict:
    keep = ("start", "home", "away", "home_id", "away_id", "at", "model_at", "line", "model", "close", "side",
            "result", "home_score", "away_score", "model_p", "market_p")
    out = {k: r[k] for k in keep if r.get(k) is not None}
    if (mm := miss(r)) is not None:
        out["closer"] = "model" if mm[0] < mm[1] else "line" if mm[1] < mm[0] else "tie"
    return out


def track(ledger: dict[str, dict], now: dt.datetime, recent: int = 400) -> dict:
    """track.json: for each league, how our locked spread forecasts did against the line they were locked next to.
    Both sites' Track record pages read it (hoop2vec here, hike2vec for football). It only reads the ledger, whose
    picks never change, so a model update can't change a past result."""
    leagues = {}
    for lg in LEAGUE_ORDER:
        recs = [r for r in ledger.values() if r["league"] == lg]
        if not recs:
            continue
        spread = [r for r in recs if r["market"] == "spread"]
        graded = sorted((r for r in spread if r.get("result") in ("win", "loss", "push") and miss(r)),
                        key=lambda r: r.get("start") or "")
        ms = [miss(r) for r in graded]
        n = len(ms)
        cn, ln = sum(a < b for a, b in ms), sum(b < a for a, b in ms)
        summ = {"n": n, "closer": round(cn / n, 4) if n else None, "closer_n": cn, "line_closer_n": ln,
                "tie_n": n - cn - ln, "miss_model": round(sum(a for a, _ in ms) / n, 2) if n else None,
                "miss_line": round(sum(b for _, b in ms) / n, 2) if n else None}
        for key, market in (("ats", "spread"), ("total", "total")):
            done = [r for r in recs if r["market"] == market and r.get("result") in ("win", "loss", "push")]
            if done or market == "spread":
                x = _record(done)
                summ[key] = {k: x[k] for k in ("w", "l", "push", "win")}
                if market == "spread" and "clv" in x:
                    summ.update(clv=x["clv"], clv_beat=x["clv_beat"], clv_n=x["clv_n"])
        series, days, tm, tl = [], {}, 0.0, 0.0
        for r, (a, b) in zip(graded, ms):
            days.setdefault((r.get("start") or "")[:10], []).append((a, b))
        k = 0
        for day, xs in sorted(days.items()):
            tm += sum(a for a, _ in xs)
            tl += sum(b for _, b in xs)
            k += len(xs)
            series.append([day, round(tm / k, 2), round(tl / k, 2), k])
        openr = sorted((r for r in spread if "result" not in r), key=lambda r: r.get("start") or "")
        leagues[lg] = {"since": min((r["at"] for r in recs if r.get("at")), default=None), "summary": summ,
                       "series": series, "open": [_track_row(r) for r in openr],
                       "graded": [_track_row(r) for r in reversed(graded[-recent:])]}
    return {"updated": _iso(now), "v": 1, "leagues": leagues}


def run(now: dt.datetime | None = None, rows: list[dict] | None = None, out: Path | None = None) -> int:
    now = now or dt.datetime.now(dt.timezone.utc)
    rows = newest_tick() if rows is None else rows
    ledger = load(out)
    n = correct(ledger) + update(ledger, rows, now)
    if n or not ((out or OUT) / PAGE).exists():
        save(ledger, now, out)
    return n


def text_summary(ledger: dict[str, dict], now: dt.datetime) -> str:
    lines = []
    for r in page(ledger, now)["summary"]:
        b, p = r["bets"], r["picks"]
        fmt = lambda x: (f"{x['w']}-{x['l']}-{x['push']}, {x['units']:+.2f} units"  # noqa: E731
                         + (f", CLV {x['clv']:+.2f} on {x['clv_n']}" if "clv" in x else ""))
        z = b["sized"]
        lines.append(f"{r['league']:7s} {r['market']:7s} bets {fmt(b)} | sized {z['units']:+.2f} on {z['risked']:.2f} "
                     f"| every pick {fmt(p)}")
    pending = sum("result" not in r for r in ledger.values())
    return "\n".join(lines + [f"{len(ledger)} picks, {pending} waiting on a result"])


# ------------------------------------------------------------------------------------------------ alerts
ALERT_TZ = "America/New_York"
ALERT_STAKE = 5.0
LEAGUE_NAME = {"mens": "Men's college", "womens": "Women's college", "nba": "NBA", "wnba": "WNBA", "nfl": "NFL",
               "cfb": "College football"}


def new_bets(before: dict[str, dict], after: dict[str, dict]) -> list[dict]:
    """Picks flagged as bets in ``after`` that ``before`` didn't have, soonest game first."""
    return sorted((r for k, r in after.items() if r.get("bet") and k not in before),
                  key=lambda r: (r.get("start") or "", r["id"]))


def _local(s) -> str:
    t = _time(s)
    if t is None:
        return "time unknown"
    try:
        from zoneinfo import ZoneInfo
        t = t.astimezone(ZoneInfo(ALERT_TZ))
    except Exception:          # no time zone data: show UTC
        return t.strftime("%a %b %d, %H:%M UTC")
    return t.strftime("%a %b %d, %I:%M %p ET").replace(" 0", " ")


def bet_line(r: dict, stake: float = ALERT_STAKE) -> str:
    """One bet in plain words: the side and line, the game, the start, the price, and our chance."""
    if r["market"] == "spread":
        home = r["side"] == "home"
        line = r["line"] if home else -r["line"]
        pick = f"{r['home'] if home else r['away']} {'pick' if line == 0 else f'{line:+g}'}"
    else:
        pick = f"{r['side'].capitalize()} {r['line']:g} total points"
    win = stake * payout(r["odds"])
    return (f"{LEAGUE_NAME.get(r['league'], r['league'])}: {pick}. {r['away']} at {r['home']}, {_local(r['start'])}. "
            f"Price {r['odds']:+g}, our chance {100 * r['p']:.1f} percent, a ${stake:g} bet wins ${win:.2f}.")


def alert_text(recs: list[dict]) -> tuple[str, str] | None:
    """Subject and body for an alert about new bets, or None when there are none."""
    if not recs:
        return None
    n = len(recs)
    subject = f"hoop2vec: {n} new bet{'s' if n > 1 else ''}"
    body = "\n".join(bet_line(r) for r in recs)
    body += "\n\nThe line and price are what the sportsbook showed when we picked. Check yours before betting."
    return subject, body


def alert(old: Path | None, email: bool = False, out: Path | None = None) -> str:
    """The bets added since ``old`` (an earlier copy of ledger.jsonl): emailed, or returned as text to post."""
    msg = alert_text(new_bets(load_file(old) if old else {}, load(out)))
    if msg is None:
        return ""
    if email:
        send_email(*msg)
        return f"emailed: {msg[0]}"
    return msg[0] + "\n\n" + msg[1]


def send_email(subject: str, body: str) -> None:
    """Send with SMTP over SSL. SMTP_USER and SMTP_PASS are required; SMTP_HOST defaults to Gmail, ALERT_TO to the
    sender."""
    import os
    import smtplib
    from email.message import EmailMessage
    user, pw = os.environ["SMTP_USER"], os.environ["SMTP_PASS"]
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = user, os.environ.get("ALERT_TO") or user, subject
    msg.set_content(body)
    with smtplib.SMTP_SSL(os.environ.get("SMTP_HOST") or "smtp.gmail.com", int(os.environ.get("SMTP_PORT") or 465),
                          timeout=30) as s:
        s.login(user, pw)
        s.send_message(msg)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        try:
            k = run()
            print("changed" if k else "unchanged", k)
        except Exception as e:      # never stops the live check
            print(f"bets: run failed: {e!r}", file=sys.stderr)
            print("unchanged 0")
    elif cmd == "summary":
        t = dt.datetime.now(dt.timezone.utc)
        led = load()
        save(led, t)
        print(text_summary(led, t))
    elif cmd == "alert":       # alert BEFORE_LEDGER [--email]: new bets since that copy of the ledger
        print(alert(Path(sys.argv[2]) if len(sys.argv) > 2 else None, email="--email" in sys.argv))
    else:
        raise SystemExit("usage: python -m hoop2vec.bets run | summary | alert BEFORE_LEDGER [--email]")
