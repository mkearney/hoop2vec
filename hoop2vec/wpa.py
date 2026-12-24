"""Win probability added (WPA): how much each player moved his team's chance to win, in wins above an average player.

Every play moves the home team's chance to win. A player gets credit two ways, the plays he makes and what happens
while he's on the floor, and three adjustments keep good teams from inflating or shrinking it.

1. Even start. Every game is scored as if the teams were even at tip-off on a neutral floor. With a real pregame
   forecast, a 90 percent favorite has only 10 points left to gain, so the same basket counts for less on a great
   team. A lead still shrinks what later plays are worth, so garbage time counts for almost nothing.

2. Plays. Each play's change goes to the players it names, by ``SHARES``: half for a shot, turnover, rebound, or
   foul, all of a free throw, steal, or block, and a third each to the shooter and passer on an assisted basket. A
   player's plays are measured against the league's average player for the same time on the floor.

3. Schedule. The same play is easier against a weak team. Each player's plays move by ``SCHEDULE`` times a fifth of
   his opponents' strength, which comes from a small ridge regression of game results on the two teams. It matters a
   lot in college, where schedules differ, and barely in the pros.

4. Floor. The rest shows up in what happens with him on the floor. A ridge regression of every stint's change on the
   ten players in it starts each player at his own plays (steadied with ``PAD`` average minutes) and moves him toward
   the lineup results, after accounting for the other nine. A strong penalty (``PULL``) keeps lineup luck out. This is
   the third adjustment: a player isn't credited for his teammates, because their own numbers already explain them.

A total adds up the parts: +1.00 is one win more than an average player would have added in the same minutes. With
the playoffs, an NBA team's players add up to about 80 percent of its wins above .500, and a WNBA team's to about 70
percent. (In college, the wins need adjusting for schedule first.)
The rate is per full game (48 minutes in the NBA, 40 elsewhere), in percentage points of one game, steadied the same
way. Time on the floor is weighted by how much a point mattered at that moment (leverage), scaled so the league's
average second counts as one second.

The win probability model is the live game page's (winprob.py). It doesn't say how much a loose ball is worth, so
possession is added here: ``BALL`` points for having the ball, and after a miss, its chance of being kept.

The game forecasts use part of this. The pros' player values (rapm.py) add each player's credit for his plays, measured
in points instead of win probability and without garbage time (``play_credit``). Women's college values add the same
credit worked out from box scores (``box_credit``).

Shares and penalties were chosen on the 2013 to 2018 NBA seasons and checked on 2019 to 2025, by how well one half of
a season's games predicts lineups in the other half, and how well a season predicts the next. The schedule term was
chosen the same way on the 2025-26 college seasons (research/wpa.md).
"""
from __future__ import annotations

import json
import pickle

import numpy as np
import pandas as pd
from scipy import sparse

from . import floor as FL
from . import winprob as WP
from .config import ARTIFACTS, COLLEGE, FIRST_SEASON, GAME_MINUTES, HIST, LEAGUE, current_season
from .phase import POST, REG, tag

SHARES = {"make": 1 / 2, "assisted": 1 / 3, "assist": 1 / 3, "miss": 1 / 2, "ft": 1.0, "tov": 1 / 2, "oreb": 1 / 2,
          "dreb": 1 / 2, "foul": 1 / 2, "stl": 1.0, "blk": 1.0}
PULL = 8000.0      # ridge penalty, in minutes at average leverage: how hard lineup results have to push
PAD = 500.0        # average minutes added to a player's plays before they become his starting point
SCHEDULE = 1.5     # share of his opponents' strength (a fifth of the team's) added to a player's plays
TEAM_GAMES = 2.0   # average games at zero added to each team in the strength regression
BALL = 0.53        # points: half the swing between having the ball and the other team having it
BALL_SECONDS = 6   # with fewer seconds left in the period, having the ball is worth proportionally less
KEEP = {FL.MISS: 0.28, FL.FT_MISS: 0.15}     # how often the shooting team gets a miss back
SLOTS = list(FL.COLUMNS[9:])                  # h1..h5, a1..a5
HISTORY = HIST / "wpa.parquet"
# the WNBA has no win probability model of its own; the women's college one runs on the same clock (four 10-minute
# quarters) and, from an even start, is about as well calibrated on WNBA games
WP_DIR = ARTIFACTS.parent / "womens" if LEAGUE == "wnba" else ARTIFACTS
WP_FILES = WP_DIR / WP.WP_PATH.name, WP_DIR / WP.WP_BACKTEST.name
# first season with the play-by-play it needs: before 2013 the WNBA's doesn't say who stole the ball, and college games
# didn't list substitutions until partway through 2024-25
FIRST = {"wnba": 2013, "nba": FIRST_SEASON}.get(LEAGUE, 2026)
MAX_OFF = 2.0      # drop a game when its lineups miss the box score's minutes by more than this, on average
NEAR = 3           # points a game's play-by-play can end off the final score and still count
MIN_LEV = 1e-4
OFFENSE = {"make", "assisted", "assist", "miss", "ft", "tov", "oreb"}      # the other plays count as defense
GARBAGE = 0.002    # play_points skips a play when a point is worth less than this much of a win
MAX_PLAY = 3 + 2 * BALL + 1e-6   # the most points a play can be worth (a three, and the ball); more is a scoring typo
FOUL = 0.1         # box_credit: points a foul costs on average, at the share above of the free throws it leads to
CREDIT = HIST / "play_credit.parquet"         # completed seasons' play_credit, committed


# ------------------------------------------------------------------ win probability on an even scale
def even(model, temp: float, diff, q, clock) -> np.ndarray:
    """The home team's chance to win from this score and clock with nobody holding the ball, in a game that started
    even on a neutral floor. Averaged over both ways of naming the teams, so an even score is exactly 50 percent."""
    d = np.asarray(diff, float)
    z = np.zeros_like(d)
    p = lambda x: WP.predict(model, WP.features(x, z, q, clock, z, 0.5), temp)  # noqa: E731
    return 0.5 * (p(d) + 1 - p(-d))


def _free_throw_next(kind, side, gid, clock) -> np.ndarray:
    """True for a free throw followed by another by the same team at the same clock reading: the ball stays dead."""
    ft = np.isin(kind, (FL.FT_MAKE, FL.FT_MISS))
    out = np.zeros(len(kind), bool)
    for j in range(1, 6):
        n = len(kind) - j
        if n > 0:
            out[:n] |= ft[:n] & ft[j:] & (gid[:n] == gid[j:]) & (clock[:n] == clock[j:]) & (side[:n] == side[j:])
    return out


def score_plays(F: pd.DataFrame, G: pd.DataFrame, model, temp: float) -> pd.DataFrame:
    """Each play's change in the home team's chance to win (``dw``), the same change in points (``pts``: the score plus
    what having the ball is worth), what a point was worth just before it (``lev``), and the seconds since the play
    before (``dt``). ``F`` is the floor table (floor.plays) for whole games, in order; ``G`` has game_id, home_score,
    away_score."""
    F = F.reset_index(drop=True)
    gid = F["game_id"].to_numpy()
    first = np.r_[True, gid[1:] != gid[:-1]]
    last = np.r_[gid[1:] != gid[:-1], True]
    kind, side = F["kind"].to_numpy(), F["side"].to_numpy(float)
    q, clock = F["q"].to_numpy(), F["clock"].to_numpy(float)
    diff = (F["hs"] - F["as_"]).to_numpy(float)
    ball = F["poss"].to_numpy(float).copy()               # who has the ball, or after a miss, how likely each side is to
    k = kind == FL.MISS
    ball[k] = side[k] * (2 * KEEP[FL.MISS] - 1)
    k = (kind == FL.FT_MISS) & ~_free_throw_next(kind, side, gid, clock)
    ball[k] = side[k] * (2 * KEEP[FL.FT_MISS] - 1)
    w, up, down = (even(model, temp, diff + x, q, clock) for x in (0, 1, -1))
    lev = (up - down) / 2
    held = BALL * np.minimum(1, clock / BALL_SECONDS) * ball
    w = np.clip(w + lev * held, 0, 1)
    won = F["game_id"].map(pd.Series((G["home_score"] > G["away_score"]).astype(float).to_numpy(), index=G["game_id"]))
    after = np.where(last, won, w)
    dw = after - np.r_[0, after[:-1]]
    after = np.where(last, diff, diff + held)
    pts = after - np.r_[0, after[:-1]]
    start = first | (kind == FL.START)
    dw[start] = pts[start] = 0                              # tip-off and the break between periods are nobody's play
    same = ~first & (q == np.r_[0, q[:-1]])
    dt = np.where(same, np.r_[0, clock[:-1]] - clock, 0.0)
    return F.assign(dw=dw, pts=pts, lev=np.where(first, lev, np.r_[0, lev[:-1]]), dt=np.maximum(dt, 0))


# ------------------------------------------------------------------ credit for the plays a player makes
def named(F: pd.DataFrame) -> pd.DataFrame:
    """Credit for each play to the players it names, from ``score_plays`` rows: game_id, pid, credit, and whether it
    counts as offense (``off``)."""
    kind, side, dw = F["kind"].to_numpy(), F["side"].to_numpy(float), F["dw"].to_numpy(float)
    p1, p2, gid, clock = (F[c].to_numpy() for c in ("p1", "p2", "game_id", "clock"))
    before = np.r_[0, F["poss"].to_numpy(float)[:-1]]
    own = side * dw                                         # the change from the side of the team that made the play
    ast = (kind == FL.MAKE) & (p2 > 0)
    ft = np.isin(kind, (FL.FT_MAKE, FL.FT_MISS))
    with_ball = (kind == FL.FOUL) & (side == before)        # fouling with the ball is a turnover
    fouler = _fouler(kind, p1, clock, gid, side, with_ball)
    parts = [("make", (kind == FL.MAKE) & ~ast, p1, 1), ("assisted", ast, p1, 1), ("assist", ast, p2, 1),
             ("miss", kind == FL.MISS, p1, 1), ("blk", (kind == FL.MISS) & (p2 > 0), p2, -1), ("ft", ft, p1, 1),
             ("foul", ft & (fouler > 0), fouler, -1), ("tov", (kind == FL.TOV) | with_ball, p1, 1),
             ("stl", (kind == FL.TOV) & (p2 > 0), p2, -1), ("oreb", kind == FL.OREB, p1, 1),
             ("dreb", kind == FL.DREB, p1, 1)]
    out = [pd.DataFrame({"game_id": gid[m & (who > 0)], "pid": who[m & (who > 0)], "off": k in OFFENSE,
                         "credit": SHARES[k] * sign * own[m & (who > 0)]}) for k, m, who, sign in parts]
    return pd.concat(out, ignore_index=True)


def play_points(F: pd.DataFrame) -> pd.DataFrame:
    """The credit ``named`` gives, in points and without garbage time, by player-game: game_id, pid, off, def. Win
    probability weighs a play by the moment it came in, and that says little about who's good, so points predict the
    next season's lineups better (research/wpa.md)."""
    counts = (F["lev"] >= GARBAGE) & (F["pts"].abs() <= MAX_PLAY)
    c = named(F.assign(dw=F["pts"].where(counts, 0.0)))
    c = c.assign(off=c["credit"].where(c["off"], 0.0), **{"def": c["credit"].mask(c["off"], 0.0)})
    return c.groupby(["game_id", "pid"], as_index=False)[["off", "def"]].sum()


def box_credit(p: pd.DataFrame) -> pd.DataFrame:
    """``play_points`` for college, where past seasons' play-by-play isn't kept, only each player-game's counts
    (sources.pbp's player_games, with rebounds as ``orb`` and ``drb``). The shares and ball values are the same, and the
    play-by-play counts say which baskets were assisted. Garbage time stays in, a trip to the line is two shots, and
    every foul costs ``FOUL``. Indexed like ``p``: off and def, in points; missing in a game with no play-by-play."""
    n = lambda *cols: sum(p[c].fillna(0.0).to_numpy(float) if c in p else 0.0 for c in cols)  # noqa: E731
    made3, made2 = n("tpm"), n("fgm") - n("tpm")
    fed3 = np.minimum(n("p_ab3_ast", "p_c3_ast"), made3)                              # baskets a teammate set up
    fed2 = np.minimum(n("p_rim_ast", "p_smid_ast", "p_lmid_ast"), made2)
    gave3 = np.minimum(n("p_ast_given_ab3", "p_ast_given_c3"), n("ast"))              # and the ones he set up
    two, three = 2 - 2 * BALL, 3 - 2 * BALL                                           # the other team gets the ball
    board = 2 * BALL * (1 - KEEP[FL.MISS])                                            # what getting a miss back is worth
    baskets = lambda n2, n3: two * n2 + three * n3  # noqa: E731
    line = n("ftm") - BALL * (n("ftm") + (1 - KEEP[FL.FT_MISS]) * (n("fta") - n("ftm")))
    off = (SHARES["make"] * baskets(made2 - fed2, made3 - fed3) + SHARES["assisted"] * baskets(fed2, fed3)
           + SHARES["assist"] * baskets(n("ast") - gave3, gave3) - SHARES["miss"] * board * (n("fga") - n("fgm"))
           + SHARES["ft"] * line + SHARES["oreb"] * board * n("orb") - SHARES["tov"] * 2 * BALL * n("tov"))
    de = (SHARES["stl"] * 2 * BALL * n("stl") + SHARES["blk"] * board * n("blk")
          + SHARES["dreb"] * 2 * BALL * KEEP[FL.MISS] * n("drb") - FOUL * n("pf"))
    known = p["p_fga"].notna().groupby(p["game_id"]).transform("any")
    return pd.DataFrame({"off": off, "def": de}, index=p.index).where(known)


def _fouler(kind, p1, clock, gid, side, with_ball) -> np.ndarray:
    """For each free throw, the player whose foul (same game, same clock, other team) sent the shooter to the line."""
    out = np.zeros(len(kind), dtype="int64")
    f = (0, None, None, 0)
    for i in np.flatnonzero(np.isin(kind, (FL.FOUL, FL.FT_MAKE, FL.FT_MISS))):
        if kind[i] == FL.FOUL:
            f = (0, None, None, 0) if with_ball[i] else (p1[i], gid[i], clock[i], side[i])
        elif f[1] == gid[i] and f[2] == clock[i] and f[3] == -side[i]:
            out[i] = f[0]
    return out


# ------------------------------------------------------------------ time on the floor and lineup stints
def on_floor(F: pd.DataFrame) -> pd.DataFrame:
    """Per player and game: his side (1 home, -1 away), seconds on the floor, and the same seconds weighted by
    leverage."""
    base = pd.DataFrame({"game_id": F["game_id"], "sec": F["dt"], "lsec": F["dt"] * F["lev"]})
    t = pd.concat([base.assign(pid=F[c].to_numpy(), side=1 if c[0] == "h" else -1) for c in SLOTS], ignore_index=True)
    return t[t["pid"] > 0].groupby(["game_id", "pid"], as_index=False).agg(side=("side", "first"), sec=("sec", "sum"),
                                                                           lsec=("lsec", "sum"))


def stints(F: pd.DataFrame) -> pd.DataFrame:
    """Each game's time split by the ten players on the floor: the ten ids, leverage-weighted seconds, and the change
    in the home team's chance to win."""
    X = F[["game_id"] + SLOTS].assign(dw=F["dw"], lsec=F["dt"] * np.maximum(F["lev"], MIN_LEV))
    X = X[(X[SLOTS] > 0).all(axis=1)]
    S = X.groupby(["game_id"] + SLOTS, as_index=False, sort=False)[["dw", "lsec"]].sum()
    return S[S["lsec"] > 0]


# ------------------------------------------------------------------ the ridge
def ridge(S: pd.DataFrame, players: pd.Index, start: np.ndarray, pull: float, home: np.ndarray) -> np.ndarray:
    """Each player's effect on his team's chance to win per leverage-weighted second, pulled toward ``start``.
    ``home`` is 1 for a stint on the home team's floor and 0 on a neutral one; home court gets its own free term."""
    n, m = len(players), len(S)
    rows = np.repeat(np.arange(m), 10)
    cols = players.get_indexer(S[SLOTS].to_numpy().ravel())
    X = sparse.csr_matrix((np.tile(np.r_[np.ones(5), -np.ones(5)], m), (rows, cols)), shape=(m, n))
    X = sparse.hstack([X, sparse.csr_matrix(np.asarray(home, float)[:, None])]).tocsr()
    w = S["lsec"].to_numpy(float)
    pen = np.r_[np.full(n, pull), 1e-9 + 1e-6 * w.sum()]
    A = (X.T @ X.multiply(w[:, None]).tocsr()).toarray()
    A[np.diag_indices_from(A)] += pen
    b = X.T @ S["dw"].to_numpy(float) + pen * np.r_[start, 0.0]
    from scipy.linalg import solve
    return solve(A, b, assume_a="pos", overwrite_a=True, overwrite_b=True)[:-1]


def teams(S: pd.DataFrame, G: pd.DataFrame) -> pd.Series:
    """Each team's strength, as its effect on the chance to win per leverage-weighted second: a ridge regression of
    every game's total change on the two teams and home court. The average team is 0."""
    t = S.groupby("game_id")[["dw", "lsec"]].sum()
    g = G.set_index("game_id").reindex(t.index)
    ids = pd.Index(sorted(set(g["home_id"]) | set(g["away_id"])))
    n, rows = len(ids), np.arange(len(t))
    X = np.zeros((len(t), n + 1))
    X[rows, ids.get_indexer(g["home_id"])] += 1
    X[rows, ids.get_indexer(g["away_id"])] -= 1
    X[:, n] = 1.0 - g["neutral"].astype(float).to_numpy()
    w = t["lsec"].to_numpy(float)
    pen = np.r_[np.full(n, TEAM_GAMES * w.mean()), 1e-9 + 1e-6 * w.sum()]
    b = np.linalg.solve(X.T @ (X * w[:, None]) + np.diag(pen), X.T @ t["dw"].to_numpy(float))[:n]
    return pd.Series(b - b.mean(), index=ids)


def values(PG: pd.DataFrame, S: pd.DataFrame, G: pd.DataFrame, pull: float = PULL, pad: float = PAD,
           schedule: float = SCHEDULE) -> tuple[pd.DataFrame, pd.DataFrame]:
    """A season's WPA by player, from player-game rows (pid, side, sec, lsec, credit), stints, and games (game_id,
    home_id, away_id, neutral). Columns: ``wpa`` (wins above an average player), its parts ``plays``, ``sched``, and
    ``floor``, ``rate`` (percentage points per full game, steadied), ``min`` and ``lmin`` (minutes, and minutes
    weighted by leverage). ``reg_wpa``, ``reg_rate``, and ``post_wpa`` cover the regular season and the postseason
    (phase.py; all of it is regular season when ``G`` has no phase). The second table splits games, min, and wpa by the
    teams (team_id) he played for and the phase."""
    a = PG.groupby("pid").agg(games=("game_id", "nunique"), sec=("sec", "sum"), lsec=("lsec", "sum"),
                              credit=("credit", "sum"))
    a = a[a["lsec"] > 0]
    S = S[np.isin(S[SLOTS].to_numpy(), a.index.to_numpy()).all(axis=1)]
    g = G.set_index("game_id")
    avg = a["lsec"].sum() / a["sec"].sum()                  # leverage of the league's average second
    L = a["lsec"].to_numpy(float)
    plays = a["credit"].to_numpy(float) - a["credit"].sum() / L.sum() * L
    home, away, side = PG["game_id"].map(g["home_id"]), PG["game_id"].map(g["away_id"]), PG["side"] > 0
    own, opp = home.where(side, away), away.where(side, home)
    faced = schedule / 5 * opp.map(teams(S, G)).fillna(0.0) * PG["lsec"]
    sched = faced.groupby(PG["pid"]).sum().reindex(a.index).to_numpy(float)
    even = sched.sum() / L.sum()
    sched = sched - even * L
    start = (plays + sched) / (L + pad * 60 * avg)
    level = np.average(start, weights=L)
    start = start - level
    beta = ridge(S, a.index, start, pull * 60 * avg, 1.0 - S["game_id"].map(g["neutral"]).astype(float).to_numpy())
    floor = beta - start
    floor -= np.average(floor, weights=L)
    out = pd.DataFrame({"games": a["games"], "min": a["sec"] / 60, "lmin": L / avg / 60, "plays": plays,
                        "sched": sched, "floor": floor * L, "wpa": plays + sched + floor * L,
                        "rate": 100 * (start + floor) * avg * 60 * GAME_MINUTES}, index=a.index)
    # the same total a game at a time, so a season splits by team (for a traded player) and by phase
    base = a["credit"].sum() / L.sum() + even
    phase = PG["game_id"].map(g["phase"]) if "phase" in g else pd.Series(REG, index=PG.index)
    split = pd.DataFrame({"pid": PG["pid"], "team_id": own.astype(str), "phase": phase, "games": 1, "min": PG["sec"] / 60,
                          "wpa": PG["credit"] + faced + (PG["pid"].map(pd.Series(floor, index=a.index)) - base) * PG["lsec"]})
    split = split[PG["pid"].isin(a.index)].groupby(["pid", "team_id", "phase"], as_index=False).sum()
    for k in (REG, POST):
        out[f"{k}_wpa"] = split[split["phase"] == k].groupby("pid")["wpa"].sum().reindex(a.index)
    # the regular season's rate: its own plays, steadied the same way, and the season's floor term
    r = PG[phase == REG].assign(faced=faced).groupby("pid")[["credit", "faced", "lsec"]].sum().reindex(a.index)
    mine = (r["credit"] + r["faced"] - base * r["lsec"]).to_numpy(float) / (r["lsec"].to_numpy(float) + pad * 60 * avg)
    out["reg_rate"] = 100 * (mine - level + floor) * avg * 60 * GAME_MINUTES
    return out.sort_values("wpa", ascending=False), split


# ------------------------------------------------------------------ seasons
def ready() -> bool:
    return all(f.exists() for f in WP_FILES)


def _model() -> tuple:
    return pickle.loads(WP_FILES[0].read_bytes()), float(json.loads(WP_FILES[1].read_text()).get("temp", 1.0))


def minutes_off(F: pd.DataFrame, box: pd.DataFrame) -> pd.Series:
    """Per game, how far the floor rows' minutes are from the box score's, averaged over the players who played.
    ``box`` has game_id, pid, min."""
    gid, q, clock = F["game_id"].to_numpy(), F["q"].to_numpy(), F["clock"].to_numpy(float)
    same = np.r_[False, (gid[1:] == gid[:-1]) & (q[1:] == q[:-1])]
    F = F.assign(dt=np.where(same, np.r_[0, clock[:-1]] - clock, 0) / 60, lev=0.0)
    on = on_floor(F).set_index(["game_id", "pid"])["sec"]
    m = box[box["min"] > 0].drop_duplicates(["game_id", "pid"]).set_index(["game_id", "pid"])["min"]
    return (on.reindex(m.index).fillna(0) - m).abs().groupby(level=0).mean()


def _mend(F: pd.DataFrame, G: pd.DataFrame) -> pd.DataFrame:
    """Floor rows of the games that end on the final score, or close enough. ESPN's running score sometimes changes on a
    play that isn't a basket and never comes back, so a game that ends wrong is added up again from its makes. Whichever
    version comes closer is kept, and a game still off counts if the same team won and it's off by ``NEAR`` or less."""
    final = G.set_index("game_id")[["home_score", "away_score"]]

    def miss(x):
        end = x.groupby("game_id")[["hs", "as_"]].last()
        f = final.reindex(end.index)
        off = (end["hs"] - f["home_score"]).abs() + (end["as_"] - f["away_score"]).abs()
        return off.where((off == 0) | ((end["hs"] > end["as_"]) == (f["home_score"] > f["away_score"])), np.inf)

    feed = miss(F)
    F = F[F["game_id"].isin(feed.index[feed.notna()])].reset_index(drop=True)
    x = F[F["game_id"].isin(feed.index[feed > 0])].copy()
    made = x["kind"].isin((FL.MAKE, FL.FT_MAKE))
    for c, side in (("hs", 1), ("as_", -1)):
        step = x.groupby("game_id")[c].diff().fillna(x[c]).where(made & (x["side"] == side), 0).clip(0, 3)
        x[c] = step.groupby(x["game_id"]).cumsum()
    added = miss(x)
    x = x[x["game_id"].isin(added.index[added < feed.reindex(added.index)])]
    F.loc[x.index, ["hs", "as_"]] = x[["hs", "as_"]].astype(F.dtypes[["hs", "as_"]])
    best = np.minimum(feed, added.reindex(feed.index).fillna(np.inf))
    return F[F["game_id"].isin(best.index[best <= NEAR])].reset_index(drop=True)


def _games(season: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The season's floor rows and games, for games whose play-by-play adds up to the final score (``_mend``) and whose
    lineups match the box score's minutes (``MAX_OFF``; a few old box scores have no minutes to check, and those games
    stay). Only games between the league's own teams count. That leaves out All-Star games, and college games against
    teams outside Division I: those players have a game or two each, so nothing says how much easier they are to play
    against."""
    from .ingest import season_dir
    d = season_dir(season)
    F = pd.read_parquet(d / "floor.parquet")
    G = pd.read_parquet(d / "games.parquet", columns=["game_id", "home_id", "away_id", "home_score", "away_score",
                                                      "neutral"])
    G["phase"] = tag(G["game_id"], season)
    G = G.astype({"game_id": "int64"}).drop_duplicates("game_id")
    ids = pd.read_csv(ARTIFACTS / "team_meta.csv", dtype={"espn_id": str}).set_index("team")["espn_id"]
    if COLLEGE:
        from .features import conferences
        ids = ids.reindex(conferences([season])["team"].unique())
    ids = set(ids.dropna())
    G = G[G["home_id"].astype(str).isin(ids) & G["away_id"].astype(str).isin(ids)]
    F = _mend(F[F["game_id"].isin(G["game_id"])], G)
    box = pd.read_parquet(d / "player_games.parquet", columns=["game_id", "athlete_id", "min"])
    box = box[box["athlete_id"].astype(str).str.isdigit()].astype({"game_id": "int64", "athlete_id": "int64"})
    off = minutes_off(F, box.rename(columns={"athlete_id": "pid"}))
    F = F[~F["game_id"].isin(off.index[off > MAX_OFF])]
    return F, G[G["game_id"].isin(F["game_id"])]


def scored(season: int) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """(player-game rows, stints, games) for a season. Scored games are kept in data/<league>/
    processed/wpa/, so a refresh during the day only runs the win probability model on new ones. A refit model or a
    changed setting starts over."""
    from . import memo
    from .config import PROC
    F, G = _games(season)
    model, temp = _model()
    key = memo.key(WP_FILES[0].read_bytes(), temp, SHARES, BALL, BALL_SECONDS, KEEP, FL.COLUMNS, GARBAGE, MAX_PLAY)
    f = PROC / "wpa" / f"{season}.{key}.pkl"
    P, S = pd.read_pickle(f) if f.exists() else (None, None)
    new = F if P is None else F[~F["game_id"].isin(P["game_id"])]
    if len(new):
        X = score_plays(new, G, model, temp)
        p = on_floor(X).merge(named(X).groupby(["game_id", "pid"], as_index=False)["credit"].sum(), how="left",
                              on=["game_id", "pid"])
        p = p.merge(play_points(X), how="left", on=["game_id", "pid"]).fillna({"credit": 0.0, "off": 0.0, "def": 0.0})
        s = stints(X)
        P, S = (p, s) if P is None else (pd.concat([P, p], ignore_index=True), pd.concat([S, s], ignore_index=True))
        f.parent.mkdir(parents=True, exist_ok=True)
        for old in f.parent.glob(f"{season}.*.pkl"):
            old.unlink(missing_ok=True)
        pd.to_pickle((P, S), f)
    keep = set(G["game_id"])
    return P[P["game_id"].isin(keep)], S[S["game_id"].isin(keep)], G


def season_values(season: int) -> tuple[pd.DataFrame, pd.DataFrame] | None:
    """This season's WPA by ESPN athlete id, and by athlete and team (``values``), or None before there's enough to go
    on. Kept on disk until a game or a setting changes."""
    from . import memo
    from .ingest import season_dir
    if not ready() or not (season_dir(season) / "floor.parquet").exists():
        return None
    P, S, G = scored(season)
    if not len(S):
        return None
    G = G.sort_values("game_id").reset_index(drop=True)
    return memo.cached(f"wpa-{season}", (P, S, G, PULL, PAD, SCHEDULE, TEAM_GAMES), lambda: values(P, S, G))


def save_credit():
    """Completed seasons' play credit (``play_points``) -> history/<league>/play_credit.parquet, for the pros' player
    values. Covers every season whose floor table is on disk, and keeps the file's other seasons as they are. Kept in
    hundredths of a point."""
    from .ingest import season_dir
    out = []
    for s in range(FIRST_SEASON, current_season()):
        if ready() and (season_dir(s) / "floor.parquet").exists():
            P = scored(s)[0].rename(columns={"pid": "athlete_id"})
            out.append(P.assign(season=s, **{c: (100 * P[c]).round() for c in ("off", "def")}))
    if not out:
        return
    d = pd.concat(out)
    if CREDIT.exists():
        old = pd.read_parquet(CREDIT)
        d = pd.concat([old[~old["season"].isin(d["season"])], d])
    types = {"season": "int16", "game_id": "int32", "athlete_id": "int32", "off": "int16", "def": "int16"}
    d = d[list(types)].astype(types).sort_values(["season", "game_id", "athlete_id"])
    CREDIT.parent.mkdir(parents=True, exist_ok=True)
    d.to_parquet(CREDIT, index=False, compression="zstd", compression_level=19)
    print(f"play credit: {len(d):,} player-games, {d['season'].min()}-{d['season'].max()} -> {CREDIT}")


def play_credit(seasons) -> pd.DataFrame:
    """Every player-game's play credit in points (season, game_id, athlete_id, off, def): the committed history, and
    this season's play-by-play. A game is missing when its play-by-play doesn't add up."""
    from .ingest import season_dir
    out, done = [], set()
    if CREDIT.exists():
        h = pd.read_parquet(CREDIT)
        h = h[h["season"].isin([s for s in seasons if s < current_season()])]
        out.append(h.assign(**{c: h[c] / 100 for c in ("off", "def")}))
        done = set(h["season"])
    for s in seasons:
        if s not in done and ready() and (season_dir(s) / "floor.parquet").exists():
            out.append(scored(s)[0].rename(columns={"pid": "athlete_id"}).assign(season=s))
    types = {"season": int, "game_id": "int64", "athlete_id": "int64", "off": float, "def": float}
    return pd.concat([x[list(types)] for x in out] or [pd.DataFrame(columns=list(types))],
                     ignore_index=True).astype(types)


def save_history():
    """Completed seasons' WPA -> history/<league>/wpa.parquet, for the career lines on player pages. Covers every
    season whose floor table is on disk, and keeps the file's other seasons as they are."""
    from .config import PRO_LEAGUE
    from .ingest import season_dir
    if PRO_LEAGUE:
        save_credit()
    out = []
    for s in range(FIRST, current_season()):
        if (season_dir(s) / "floor.parquet").exists() and (v := season_values(s)) is not None:
            out.append(v[1].assign(season=s))
            print(f"  wpa {s}: {len(v[0]):,} players, best {v[0]['wpa'].max():+.1f}", flush=True)
    if not out:
        print("wpa: no completed season has a floor table (python -m hoop2vec floor SEASONS)")
        return
    d = pd.concat(out).rename(columns={"pid": "athlete_id"})
    if HISTORY.exists():
        old = _phased(pd.read_parquet(HISTORY))
        d = pd.concat([old[~old["season"].isin(d["season"])], d])
    d = d.astype({"season": "int16", "athlete_id": "int32", "team_id": "int32", "games": "int16", "min": "float32",
                  "wpa": "float32"}).sort_values(["season", "athlete_id", "team_id", "phase"], ascending=[True] * 3 + [False])
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    d[["season", "athlete_id", "team_id", "phase", "games", "min", "wpa"]].to_parquet(HISTORY, index=False,
                                                                                     compression="zstd")
    print(f"wpa: {len(d):,} player-seasons, {d['season'].min()}-{d['season'].max()} -> {HISTORY}")


def _phased(d: pd.DataFrame) -> pd.DataFrame:
    """Rows from before the regular season and postseason were told apart (college's still are) all count as regular."""
    return d if "phase" in d else d.assign(phase=REG)


def by_season(season: int, now: tuple[pd.DataFrame, pd.DataFrame] | None = None) -> pd.DataFrame:
    """Every season's WPA by athlete, team, and phase (season, athlete_id, team_id, phase, wpa) for the career lines:
    the committed history, any later completed season still on disk (until `history` commits it), and this season's
    ``season_values`` (``now``)."""
    out, last = [], season - 1
    if HISTORY.exists():
        h = _phased(pd.read_parquet(HISTORY))
        out.append(h[h["season"] < season])
        last = int(h["season"].max())
    later = {s: season_values(s) for s in range(last + 1, season)}
    for s, v in {**later, season: now}.items():
        if v is not None:
            out.append(_phased(v[1]).rename(columns={"pid": "athlete_id"}).assign(season=s))
    cols = ["season", "athlete_id", "team_id", "phase", "wpa"]
    if not out:
        return pd.DataFrame(columns=cols)
    return pd.concat(out)[cols].astype({"season": int, "athlete_id": int, "team_id": int, "wpa": float})
