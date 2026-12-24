"""Who was on the floor, and what happened, at every play of a game: the rows win probability added is built from.

``plays`` turns one ESPN play-by-play into a compact table, one row per play: the period and clock, both scores and who
has the ball after it (the same rules as ``sources.pbp.game_states``, so the in-game win probability model reads them
the same way), what kind of play it was, the players it names, and all ten players on the floor.

ESPN lists substitutions during a period but not the changes made between periods. So each period's starting five is
worked out from the plays that follow: anyone who does something, or is taken out, before he's put in was already on
the floor. Whoever that leaves open is filled from the players who finished the last period and the box score's
minutes. In the NBA the seconds this gives each player come within about 0.3 minutes of his box score, which rounds
to whole minutes (``seconds``).
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd

from .config import LEAGUE, PERIODS
from .sources.pbp import FT_OF, clock_secs, possession_after

# What a play was. MAKE and MISS are field goals, FT_MAKE and FT_MISS free throws; p1 is the player who did it, and
# p2 the passer on a make, the blocker on a miss, or the player who stole the ball on a turnover.
OTHER, MAKE, MISS, FT_MAKE, FT_MISS, OREB, DREB, TOV, FOUL, START = range(10)
FOULS = "Foul", "Personal", "Offensive Charge", "Shooting Block"       # some of ESPN's foul types don't say foul
# Raise a league's number when ``plays`` starts to read its feed differently. Games read under an older one are read
# again, once: this season's on the next refresh, and past seasons' the next time ``floor`` runs on them (ingest.py).
READING = {"nba": 2, "wnba": 2}.get(LEAGUE, 1)
COLUMNS = ("q", "clock", "hs", "as_", "poss", "side", "kind", "p1", "p2",
           "h1", "h2", "h3", "h4", "h5", "a1", "a2", "a3", "a4", "a5")


def _kind(p: dict) -> int:
    typ = str((p.get("type") or {}).get("text") or "").replace("\n", " ")
    low = str(p.get("text") or "").lower()
    if "free throw" in low or typ.startswith("Free Throw"):
        return FT_MAKE if p.get("scoringPlay") else FT_MISS
    if p.get("shootingPlay"):
        return MAKE if p.get("scoringPlay") else MISS
    if "Offensive Rebound" in typ:
        return OREB
    if "Defensive Rebound" in typ:
        return DREB
    if "Turnover" in typ or "turnover" in low or "Traveling" in typ:
        return TOV
    if any(f in typ for f in FOULS) and "Technical" not in typ:
        return FOUL
    return OTHER


def _sub(p: dict, parts: list, team: dict) -> tuple[list, list] | None:
    """(players in, players out) for a substitution, else None."""
    typ = str((p.get("type") or {}).get("text") or "")
    if typ != "Substitution":
        return None
    low = str(p.get("text") or "").lower()
    if "enters the game for" in low:
        return parts[:1], parts[1:2]
    if "subbing in" in low or " enters" in low:
        return parts[:1], []
    if "subbing out" in low or " goes to the bench" in low:
        return [], parts[:1]
    return [], []


def _bench(p: dict) -> bool:
    """Plays a player can be named in from the bench: technicals, ejections, reviews."""
    s = (str((p.get("type") or {}).get("text") or "") + " " + str(p.get("text") or "")).lower()
    return "technical" in s or "eject" in s or "challenge" in s or "review" in s or "delay" in s


def lineups(plays: list, hid: str, aid: str, starters: dict, box: dict, league: str = LEAGUE) -> list[tuple]:
    """The five players on the floor for each side during every play: [(home five, away five)], ids as strings. A side
    can come out with fewer than five when the play-by-play doesn't settle it. ``box`` is {player: (team, minutes)}."""
    reg, plen = PERIODS[league]
    out: list = [None] * len(plays)
    by_q = defaultdict(list)
    for i, p in enumerate(plays):
        q = int((p.get("period") or {}).get("number") or 0)
        if q >= 1:
            by_q[q].append(i)
    sec = defaultdict(float)                                    # seconds given to each player so far
    last = {hid: list(starters.get(hid, ())), aid: list(starters.get(aid, ()))}
    team = {k: v[0] for k, v in box.items()}
    need = {k: 60.0 * v[1] for k, v in box.items()}
    parts = [[str(x.get("athlete", {}).get("id")) for x in (p.get("participants") or [])] for p in plays]
    for q in sorted(by_q):
        idx = by_q[q]
        on = {}
        for t in (hid, aid):
            seen, came_in = [], set()
            for i in idx:
                s = _sub(plays[i], parts[i], team)
                if s is not None:
                    for x in s[1]:
                        if team.get(x) == t and x not in came_in and x not in seen:
                            seen.append(x)
                    came_in.update(x for x in s[0] if team.get(x) == t)
                    continue
                if _bench(plays[i]):
                    continue
                for x in parts[i]:
                    if team.get(x) == t and x not in came_in and x not in seen:
                        seen.append(x)
            five = list(starters[t]) if q == 1 and len(starters.get(t, ())) == 5 else seen[:5]
            if len(five) < 5:                                   # nobody else is named before a sub: fill the gaps
                pool = [x for x in last[t] if x not in five and x not in came_in]
                pool += sorted((x for x, tm in team.items() if tm == t and x not in five and x not in came_in
                                and x not in pool and need[x] - sec[x] > 60), key=lambda x: sec[x] - need[x])
                five += pool[:5 - len(five)]
            on[t] = set(five)
        length = plen if q <= reg else 300
        prev = float(length)
        recent = {}
        for i in idx:
            p = plays[i]
            c = min(clock_secs((p.get("clock") or {}).get("displayValue")), prev)
            for t in (hid, aid):
                for x in on[t]:
                    sec[x] += prev - c
            prev = c
            s = _sub(p, parts[i], team)
            if s is not None:
                for x in s[1]:
                    on.get(team.get(x), set()).discard(x)
                for x in s[0]:
                    if team.get(x) in on:
                        on[team[x]].add(x)
                        recent[x] = i
            elif not _bench(p):
                for x in parts[i]:
                    t = team.get(x)
                    if t not in on:
                        continue
                    if x not in on[t] and len(on[t]) < 5:       # he's playing: an entry the feed left out
                        on[t].add(x)
                    recent[x] = i
            out[i] = (tuple(sorted(on[hid])), tuple(sorted(on[aid])))
        for t in (hid, aid):
            for x in on[t]:
                sec[x] += prev
            last[t] = list(on[t])
    return out


def _score(raw: list, hid: str, aid: str) -> list[tuple] | None:
    """(home, away) after every play, added up from the baskets. ESPN's own running score often moves on the wrong play:
    the points from a trip to the line can show up on the foul before it. None when the two don't end in the same place,
    because a basket is missing."""
    total, out, end = {hid: 0, aid: 0}, [], None
    for p in raw:
        team = str((p.get("team") or {}).get("id") or "")
        if p.get("scoringPlay") and team in total:
            total[team] += 1 if _kind(p) == FT_MAKE else int(p.get("scoreValue") or 0)
        out.append((total[hid], total[aid]))
        if isinstance(p.get("homeScore"), (int, float)) and isinstance(p.get("awayScore"), (int, float)):
            end = int(p["homeScore"]), int(p["awayScore"])
    return out if out and out[-1] == end else None


def plays(raw: list, hid: str, aid: str, starters: dict, box: dict, league: str | None = None) -> list[dict]:
    """One row per play (see COLUMNS), plus a START row at each period's full clock. ``side`` is 1 when the home team
    made the play, -1 the visitors, 0 nobody; ``poss`` is who has the ball after it, the same way. Players are ESPN
    ids as integers, 0 for nobody."""
    league = league or LEAGUE
    reg, plen = PERIODS[league]
    nba_rule = league in ("nba", "wnba")
    hid, aid = str(hid), str(aid)
    five, score = lineups(raw, hid, aid, starters, box, league), _score(raw, hid, aid)
    rows, poss, opener, q0 = [], None, None, 0
    hs = as_ = 0

    def num(x):
        return int(x) if x and str(x).isdigit() else 0

    def row(i, q, clock, side, kind, p1=0, p2=0):
        h, a = five[i] or ((), ())
        h = [num(x) for x in h[:5]] if len(h) == 5 else [0] * 5
        a = [num(x) for x in a[:5]] if len(a) == 5 else [0] * 5
        return (q, clock, hs, as_, 1 if poss == hid else -1 if poss == aid else 0, side, kind, num(p1), num(p2), *h, *a)

    for i, p in enumerate(raw):
        q = int((p.get("period") or {}).get("number") or 0)
        if q < 1:
            continue
        if q != q0:
            if q > 1 and q0:
                if nba_rule and opener and q <= reg:
                    poss = opener if q == reg else (aid if opener == hid else hid)
                else:
                    poss = None
            q0 = q
            rows.append(row(i, q, float(plen if q <= reg else 300), 0, START))
        poss = possession_after(p, poss, hid, aid)
        if opener is None and q == 1 and poss is not None:
            opener = poss
        if score:
            hs, as_ = score[i]
        elif isinstance(p.get("homeScore"), (int, float)) and isinstance(p.get("awayScore"), (int, float)):
            hs, as_ = int(p["homeScore"]), int(p["awayScore"])
        typ = str((p.get("type") or {}).get("text") or "")
        if typ in ("End Period", "End Game", "Substitution"):
            continue
        tid = str((p.get("team") or {}).get("id") or "")
        side = 1 if tid == hid else -1 if tid == aid else 0
        who = [str(x.get("athlete", {}).get("id")) for x in (p.get("participants") or [])]
        kind = _kind(p)
        low = str(p.get("text") or "").lower()
        c = clock_secs((p.get("clock") or {}).get("displayValue"))
        if typ in ("Steal", "Block Shot") and rows:             # college lists these as their own plays
            want = TOV if typ == "Steal" else MISS
            for k in range(len(rows) - 1, max(-1, len(rows) - 4), -1):
                if rows[k][6] == want and rows[k][5] == -side and not rows[k][8]:
                    rows[k] = rows[k][:8] + (num(who[0]) if who else 0,) + rows[k][9:]
                    break
            continue
        p1 = who[0] if who else 0
        p2 = who[1] if len(who) > 1 and (("assist" in low and kind == MAKE) or ("block" in low and kind == MISS)
                                         or ("steal" in low and kind == TOV)) else 0
        rows.append(row(i, q, c, side, kind, p1, p2))
    return [dict(zip(COLUMNS, r)) for r in rows]


def table(rows: list[dict], game_id) -> pd.DataFrame:
    """``plays`` rows as a compact data frame with the game's id."""
    d = pd.DataFrame(rows, columns=COLUMNS)
    small = {c: "int8" for c in ("q", "poss", "side", "kind")} | {c: "int16" for c in ("hs", "as_")}
    d = d.astype(small | {"clock": "float32"} | {c: "int32" for c in COLUMNS[7:]})
    d.insert(0, "game_id", np.int64(game_id))
    return d


def seconds(rows: list[dict], league: str | None = None) -> dict:
    """{player: seconds on the floor} from ``plays`` rows."""
    reg, plen = PERIODS[league or LEAGUE]
    out = defaultdict(float)
    for a, b in zip(rows, rows[1:] + [None]):
        dt = a["clock"] - (b["clock"] if b is not None and b["q"] == a["q"] else 0.0)
        nxt = b if b is not None and b["q"] == a["q"] else a
        for k in COLUMNS[9:]:
            if nxt[k]:
                out[nxt[k]] += max(0.0, dt)
    return out
