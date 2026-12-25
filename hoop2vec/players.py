"""Player-quality layer: player values, roster strength, availability (injury) effects.

Value unit = BPM-style points per 100 possessions above an average D-I player.
Team roster strength R = sum_i f_i * v_i where f_i = share of team minutes (sums to 5),
which approximates a team's net rating per 100 possessions.
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd

from . import espn_fallback as espn_season
from . import history
from .config import GAME_MINUTES, LEAGUE, PROC, current_season
from .phase import OTHER, POST, REG
from .sources import torvik

K_MIN = 300.0          # prior strength in minutes for in-season player values
K_NEW = K_MIN          # tested 75 (faster box-score trust for unmatched newcomers): worse agreement
NEW_PRIOR = -3.0       # prior value for unmatched ESPN-fallback newcomers
SYNTH_PID = 90_000_000 # ids >= this are ESPN athletes not matched to a Torvik player
# value of the minutes a missing player hands to the bench; -4 in college (backtest 2026-11-28: missing players cost
# more than -2 implied; -6 was no better). The pros keep -2: lineup-based values already price them, and -4 hurt.
V_REPL = {"mens": -4.0, "womens": -4.0}.get(LEAGUE, -2.0)
PART_DECAY = 0.95      # per-game recency decay for participation (mirrors rating recency)
# A box score that accounts for less than this share of the team's minutes is missing players (or all of them). Nobody
# can tell who sat out of that game, so it doesn't count as an absence for anyone.
FULL_BOX = 0.9
# Who counts toward a team's season start besides the players in its first game (rosters_known). In college, a player who
# shows up later counts from the next day on, and the ratings move the right way when he does. In the NBA they moved
# the wrong way, and in the WNBA it made no difference, so the pros go by the first game (research/model_review.md).
LATE_ARRIVALS = LEAGUE in ("mens", "womens")
# Two switches for the NBA's player inputs, on since December 2026 (research/lineup_rating.md). 0 in the environment turns
# one off for a test. The models have to be retrained whenever LINEUP changes (model.train.load refuses a mismatch).
# FOLLOW_TRADES: past games follow midseason trades the way the live state follows today's rosters (apply_rosters). A
# player's season comes along to the new team, and the old team stops counting it.
# LINEUP: the forecasts' roster strength is tonight's lineup, meaning player values weighted by the minutes each player is
# expected to get tonight, not by the season's. Expected minutes keep EXP_KEEP of the old number after each box score
# and take the rest from that game (0 for someone who sat out). They halve for every EXP_HALF_LIFE days since a
# player's last box score, and then get multiplied by the chance of playing.
FOLLOW_TRADES = LEAGUE == "nba" and os.environ.get("HOOP2VEC_FOLLOW_TRADES", "1") == "1"
LINEUP = LEAGUE == "nba" and os.environ.get("HOOP2VEC_LINEUP", "1") == "1"
EXP_KEEP, EXP_HALF_LIFE = 0.7, 21.0
CLS_NUM = {"Fr": 1, "So": 2, "Jr": 3, "Sr": 4}
# last season's value is shrunk toward replacement as if it were this many extra minutes; 125 in college (backtest
# 2026-11-28: 250 shrank returning players too hard; 60 was no better)
PRIOR_MINUTES = {"mens": 125.0, "womens": 125.0}.get(LEAGUE, 250.0)
# A recruit starts from a line on recruiting score (100 for the country's top recruit, 0.2 less for each spot after that;
# T-Rank's for the men, sources/recruits.py for the women). It gets steeper at REC_BEND, for the top 25. A straight one
# started the men's top 10 about 2.7 points too low (research/player_review.md).
REC_BEND = 95.0
# Player-prior refinements (research/accuracy_plan.md, Phase 3): a recruiting curve from bin averages instead of the
# line in rank, and a transfer term from last season's quality of the old and new teams. Both are fit season-ahead
# like the rest of the priors. Off: they cut the men's player-prior error (RMSE 3.16 to 3.11, transfers
# 2.98 to 2.63), but game forecasts didn't improve in any league (men's +0.00002, women's +0.0004, NBA +0.0001,
# WNBA +0.0001 on dev seasons), since team ratings learn from games within weeks.
PRIOR_V2 = False
REC_BINS = [0, 50, 70, 80, 90, 95, 98, 100.01]
# Growth and shooting luck in returning players' priors (men's; the idea comes from SBPM's projections). Beyond the
# class bump, taller players and high-usage players improve more from one season to the next (about 0.05 BPM per inch
# and 0.04 per usage point, 2009-2026), and three-point shooting above what a player's free throws suggest mostly
# doesn't repeat. The weights are refit each season on earlier seasons only (fit in player_priors).
PRIOR_GROWTH = False
# Returning players' last-season values from the lineup-fitted box model (lineup_values.py) instead of T-Rank's box
# plus/minus, where play-by-play exists (men's, 2014-15 on).
PRIOR_LINEUP = False
LINEUP_KEEP_TEAM = True
LINEUP_WEIGHT = 1.0
# The site's Value for a college newcomer with no recruiting rank starts at what past newcomers did on teams about as good
# as this one was last season (a line, refit each season on earlier ones), not at the flat -4.5 the forecasts use. It
# counts in full at NEWCOMER_MPG minutes a team game, and less for someone who barely plays. NEW_TEAM stands in for a
# team that wasn't in Division I. On December 24, the flat start had these players about 2 points too low for the rest of
# the season (research/player_review.md). The forecasts keep it. A team's rating from last season already says how good
# its newcomers tend to be, and counting that twice made the women's forecasts worse in all five seasons tested.
NEWCOMER_LINE = LEAGUE in ("mens", "womens")
NEWCOMER_MPG = 10.0
NEW_TEAM = -15.0
# The site's men's player values (display_values): the lineup-fitted value in place of box plus/minus, with the same
# prior and prior weight. They predict lineup results better (research/cooper/README.md); forecasts keep box plus/minus,
# which made better game forecasts.
DISPLAY_LINEUP = LEAGUE == "mens"


def cls_num(s: pd.Series) -> pd.Series:
    """College class (Fr..Sr) or pro career year ("R" = rookie, "2", "3", ...) -> 1, 2, 3, ..."""
    def one(x):
        if not isinstance(x, str):  # missing (None / NaN / pd.NA from Arrow-backed string columns)
            return np.nan
        if x in CLS_NUM:
            return CLS_NUM[x]
        if x == "R":
            return 1
        return float(min(int(x), 12)) if isinstance(x, str) and x.isdigit() else np.nan
    return s.map(one).astype("float64")


def load_player_games(seasons, refresh_current=True) -> pd.DataFrame:
    from .config import ESPN_DATA
    frames = []
    if ESPN_DATA:  # built from ESPN box scores by espn_data.build()
        return pd.concat([pd.read_parquet(PROC / f"pg_{s}.parquet") for s in seasons if (PROC / f"pg_{s}.parquet").exists()],
                         ignore_index=True)
    for s in seasons:
        p = PROC / f"pg_{s}.parquet"
        if s >= current_season():
            # current season comes from espn_season.current_player_games (Torvik snapshot + ESPN box
            # scores); the daily job never downloads Torvik's player-game json
            if p.exists():
                frames.append(pd.read_parquet(p))
            continue
        if p.exists():
            frames.append(pd.read_parquet(p))
            continue
        if history.has("pg", s):
            frames.append(history.load_pg(s))
            continue
        try:
            d = torvik.player_games(s)
        except Exception as e:
            print("player games", s, e)
            continue
        d = d.astype({"cls": "string", "loc": "string"})
        d.to_parquet(p)
        frames.append(d)
    return pd.concat(frames, ignore_index=True)


def load_player_seasons(seasons, refresh_current=True) -> pd.DataFrame:
    from .config import ESPN_DATA
    frames = []
    if ESPN_DATA:
        return pd.concat([pd.read_parquet(PROC / f"ps_{s}.parquet") for s in seasons if (PROC / f"ps_{s}.parquet").exists()],
                         ignore_index=True)
    for s in seasons:
        p = PROC / f"ps_{s}.parquet"
        if p.exists() and (espn_season.active(s) or not (refresh_current and s >= current_season())):
            frames.append(pd.read_parquet(p))
            continue
        if history.has("ps", s):
            frames.append(history.load_ps(s))
            continue
        try:
            d = torvik.player_seasons(s)
        except Exception as e:
            print("player seasons", s, e)
            continue
        for c in d.columns:
            if d[c].dtype == object:
                d[c] = d[c].astype("string")
        d.to_parquet(p)
        frames.append(d)
    return pd.concat(frames, ignore_index=True)


def last_played(rows: pd.DataFrame, prev: pd.DataFrame) -> pd.DataFrame:
    """``rows`` (season, pid, ...) joined to ``prev`` (seasons moved up by one) for the last season each player played.
    That's nearly always the season before. A player who sat out a year, hurt or overseas, gets the one before that."""
    a = rows.assign(_id=rows["pid"].astype("float64"), _row=range(len(rows))).sort_values("season")
    b = prev.dropna(subset=["p_bpm"]).assign(_id=lambda d: d["pid"].astype("float64")).drop(columns="pid")
    out = pd.merge_asof(a, b.sort_values("season"), on="season", by="_id").sort_values("_row")
    return out.drop(columns=["_id", "_row"]).reset_index(drop=True)


def _recruit_design(score) -> np.ndarray:
    """One row per recruit: score, 1, and points of score past REC_BEND."""
    x = np.asarray(score, float)
    return np.c_[x, np.ones(len(x)), np.clip(x - REC_BEND, 0, None)]


def player_priors(ps: pd.DataFrame, pg: pd.DataFrame) -> pd.DataFrame:
    """Prior value for each (season, pid) from the last season the player played + class + recruiting."""
    ps = ps.copy()
    ps["mins"] = pd.to_numeric(ps["mpg"], errors="coerce") * pd.to_numeric(ps["gp"], errors="coerce")
    for c in ("bpm", "obpm", "dbpm", "rec_rank"):
        ps[c] = pd.to_numeric(ps[c], errors="coerce")
    ps["cls_n"] = cls_num(ps["cls"])
    prev = ps[["season", "pid", "team", "bpm", "obpm", "dbpm", "mins", "cls_n"]].copy()
    if PRIOR_LINEUP:
        prev = _with_lineup_values(prev, ps)
    grow = _growth_inputs(ps) if PRIOR_GROWTH else None
    if grow is not None:
        prev = prev.merge(grow, on=["season", "pid"], how="left")
    prev["season"] += 1
    prev = prev.rename(columns={"team": "prev_team", "bpm": "p_bpm", "obpm": "p_obpm", "dbpm": "p_dbpm",
                                "mins": "p_mins", "cls_n": "p_cls"} | {c: f"p_{c}" for c in GROW})
    prev = prev.sort_values("p_mins").drop_duplicates(["season", "pid"], keep="last")

    # everyone who appears in a season (from game logs; covers players w/o season row yet)
    roster = (pg.groupby(["season", "pid"]).agg(team=("team", "last"), cls=("cls", "last"),
                                                 inches=("inches", "median")).reset_index())
    rec = ps[["season", "pid", "rec_rank"]].drop_duplicates(["season", "pid"])
    r = last_played(roster, prev).merge(rec, on=["season", "pid"], how="left")

    # Population fits (class progression, the recruiting slope, the pro newcomer level) for each season use only
    # earlier seasons, never the current one, so a backtest season's priors never learn from that season or later.
    both = ps[["season", "pid", "bpm", "mins"]].merge(prev, on=["season", "pid"])
    both = both[(both["mins"] > 200) & (both["p_mins"] > 200)].assign(d=lambda x: x["bpm"] - x["p_bpm"])
    from .config import PRO_LEAGUE
    # newcomers, except in the first season of the data, when everyone looks like one
    is_new = (ps["season"] == ps.groupby("pid")["season"].transform("min")) & (ps["season"] > ps["season"].min())
    new = ps[is_new & (ps["mins"] > 150) & ps["bpm"].notna()]
    first, new = new[new["rec_rank"].notna()], new[new["rec_rank"].isna()]
    # team quality last season (minute-weighted player value x 5), known before this season; transfers' outcomes
    q = ps.dropna(subset=["bpm", "mins"]) if PRIOR_V2 or NEWCOMER_LINE else ps.iloc[:0]
    q = q[q["mins"] >= 40]
    tmin = q["mins"].groupby([q["season"] + 1, q["team"]]).sum()
    tq = ((q["bpm"] * q["mins"]).groupby([q["season"] + 1, q["team"]]).sum() / tmin * 5)
    tq = tq[tmin >= 2000].clip(-40, 40)  # a real season's worth of minutes; no extreme small-sample teams
    strength = lambda d: tq.reindex(pd.MultiIndex.from_frame(d[["season", "team"]])).fillna(NEW_TEAM).to_numpy(float)  # noqa: E731
    trf = ps[["season", "pid", "team", "bpm", "mins"]].merge(prev, on=["season", "pid"])
    trf = trf[(trf["mins"] > 200) & (trf["p_mins"] > 200) & (trf["team"] != trf["prev_team"])].copy()
    trf["tq_dest"] = tq.reindex(pd.MultiIndex.from_arrays([trf["season"], trf["team"]])).to_numpy()
    trf["tq_orig"] = tq.reindex(pd.MultiIndex.from_arrays([trf["season"], trf["prev_team"]])).to_numpy()
    trf = trf.dropna(subset=["tq_dest", "tq_orig", "bpm", "p_bpm"])

    def fit(upto):
        """(class progression, recruiting weights (_recruit_design), newcomer level, ...) from seasons before ``upto``,
        or None for a piece without enough data yet."""
        b = both[both["season"] < upto]
        prog = b.groupby("p_cls")["d"].mean().to_dict() if len(b) > 200 else None
        if prog is not None and grow is not None:
            prog = dict(prog)
            prog["growth"] = _fit_growth(b, prog)
        f = first[first["season"] < upto]
        rec, w = None, np.sqrt(f["mins"].to_numpy(float))
        if len(f) > 50:
            rec = tuple(np.linalg.lstsq(_recruit_design(f["rec_rank"]) * w[:, None], f["bpm"].to_numpy(float) * w, rcond=None)[0])
        base, line = -4.5, None  # unranked newcomers (incl. low-major transfers w/o data)
        n = new[new["season"] < upto]
        if PRO_LEAGUE:  # no recruiting ranks: newcomers start at the minute-weighted mean of past first-season players
            base = float(np.average(n["bpm"], weights=n["mins"])) if len(n) > 50 else None
        elif NEWCOMER_LINE and len(n) > 50:  # (slope on the team's strength, level)
            line = tuple(np.polyfit(strength(n), n["bpm"], 1, w=np.sqrt(n["mins"])))
        curve = tcoef = None
        if PRIOR_V2:
            if len(f) > 300:  # recruiting curve: weighted mean rank and value in each rank bin, interpolated
                wf = np.sqrt(f["mins"])
                gb = pd.cut(f["rec_rank"], REC_BINS, include_lowest=True)
                xc = (f["rec_rank"] * wf).groupby(gb, observed=True).sum() / wf.groupby(gb, observed=True).sum()
                yc = (f["bpm"] * wf).groupby(gb, observed=True).sum() / wf.groupby(gb, observed=True).sum()
                curve = (xc.to_numpy(float), yc.to_numpy(float))
            t = trf[trf["season"] < upto]
            if len(t) > 200 and prog is not None:  # transfers: what the usual prior misses, by old and new team
                sh = t["p_mins"] / (t["p_mins"] + PRIOR_MINUTES)
                res = t["bpm"] - (sh * t["p_bpm"] + (1 - sh) * -3.0) - t["p_cls"].map(prog).fillna(0.0)
                X = np.c_[t["tq_dest"], t["tq_orig"], np.ones(len(t))]
                tcoef = tuple(np.linalg.lstsq(X, res.to_numpy(float), rcond=None)[0])
        return prog, rec, base, curve, tcoef, line

    cur = current_season()
    seasons = sorted(r["season"].unique())
    fits = {s: fit(min(s, cur)) for s in seasons}
    # the first seasons (training data only) borrow the earliest fit that has enough data; failing that, defaults
    default = ({}, (0.08, -6.0, 0.0), -4.5, None, None, (0.0, -4.5))
    earliest = [next((fits[s][k] for s in seasons if fits[s][k] is not None), default[k]) for k in range(6)]
    fits = {s: tuple(v if v is not None else earliest[k] for k, v in enumerate(fs)) for s, fs in fits.items()}
    newcomer_base = r["season"].map({s: f[2] for s, f in fits.items()}).to_numpy(float)

    shrink = r["p_mins"].fillna(0) / (r["p_mins"].fillna(0) + PRIOR_MINUTES)
    bump = pd.Series([fits[s][0].get(c, 0.0) if pd.notna(c) else 0.0 for s, c in zip(r["season"], r["p_cls"])],
                     index=r.index, dtype=float)
    if grow is not None:  # growth by height and usage, and three-point luck that won't repeat
        G = _growth_design(r)
        gb = np.array([fits[s][0].get("growth", np.zeros(G.shape[1])) for s in r["season"]], dtype=float)
        bump = bump + np.where(r["p_bpm"].notna(), (G * gb).sum(1), 0.0)
    rec_v = (_recruit_design(r["rec_rank"].fillna(0)) * np.array([fits[s][1] for s in r["season"]], dtype=float)).sum(1)
    adj = np.zeros(len(r))
    if PRIOR_V2:
        rk = r["rec_rank"].fillna(0).to_numpy(float)
        ss = r["season"].to_numpy()
        for s, fs in fits.items():
            m = ss == s
            if fs[3] is not None:
                rec_v[m] = np.interp(rk[m], fs[3][0], fs[3][1])
            if fs[4] is not None:
                td = tq.reindex(pd.MultiIndex.from_arrays([r.loc[m, "season"], r.loc[m, "team"]])).to_numpy(float)
                to = tq.reindex(pd.MultiIndex.from_arrays([r.loc[m, "season"], r.loc[m, "prev_team"]])).to_numpy(float)
                moved = (r.loc[m, "prev_team"].notna() & (r.loc[m, "prev_team"] != r.loc[m, "team"])
                         & r.loc[m, "p_bpm"].notna()).to_numpy() & np.isfinite(td) & np.isfinite(to)
                bd, bo, a = fs[4]  # lstsq order: destination, origin, intercept
                trust = np.clip(r.loc[m, "p_mins"].fillna(0).to_numpy(float) / 200.0, 0, 1)  # fit on 200+ minutes
                adj[m] = np.where(moved, trust * (a + bd * np.nan_to_num(td) + bo * np.nan_to_num(to)), 0.0)
    fresh = np.where(r["rec_rank"].notna(), rec_v, newcomer_base)
    base = np.where(r["p_bpm"].notna(), shrink * r["p_bpm"].fillna(0) + (1 - shrink) * (-3.0), fresh)
    r["prior_v"] = base + bump
    # split offense/defense in proportion to last season's split (or 60/40 default)
    o_share = (r["p_obpm"] - r["p_dbpm"]).notna()
    r["prior_o"] = np.where(o_share, r["prior_v"] - (shrink * r["p_dbpm"].fillna(0) + (1 - shrink) * -1.0),
                            0.6 * r["prior_v"])
    r["prior_d"] = r["prior_v"] - r["prior_o"]
    # the transfer term goes 60/40 to offense and defense
    r["prior_v"] += adj
    r["prior_o"] += 0.6 * adj
    r["prior_d"] += 0.4 * adj
    r["experience"] = cls_num(r["cls"])
    r["show_v"] = r["prior_v"]  # what the site's Value starts from
    if NEWCOMER_LINE:
        slope, level = (r["season"].map({s: f[5][i] for s, f in fits.items()}).to_numpy(float) for i in (0, 1))
        r["show_v"] = r["show_v"].mask(r["p_bpm"].isna() & r["rec_rank"].isna(), slope * strength(r) + level)
    return r[["season", "pid", "team", "prior_v", "prior_o", "prior_d", "prev_team", "experience",
              "inches", "p_mins", "rec_rank", "show_v"]]


def rosters_known(pg: pd.DataFrame, games: pd.DataFrame) -> pd.DataFrame:
    """Who was on each team when its season started, and from which day we'd have known it (season, team, pid, since).
    The players in a team's first game stand in for its opening roster, which counts from the season's first day. With
    LATE_ARRIVALS, anyone who shows up later, like a player back from an injury, counts from the day after his first
    game. Counting him from the start told a season's first forecasts a little about its future. Players who come over
    from another team midseason weren't there when the season started, so they never count."""
    q = pg.loc[pg["min"] > 0, ["season", "team", "pid", "muid", "min"]]
    when = games.drop_duplicates(["season", "gid"]).set_index(["season", "gid"])["date"]
    q = q.assign(date=when.reindex(pd.MultiIndex.from_arrays([q["season"], q["muid"]])).to_numpy())
    q = q.dropna(subset=["pid", "date"]).sort_values("date", kind="stable")
    full = q.groupby(["season", "team", "muid"])["min"].transform("sum") >= FULL_BOX * 5 * GAME_MINUTES
    opener = full & (q["date"] == q["date"].where(full).groupby([q["season"], q["team"]]).transform("min"))
    day1 = q["season"].map(when.groupby(level="season").min())
    q["since"] = (q["date"] + pd.Timedelta(days=1)).where(~opener, day1)
    counts = opener
    if LATE_ARRIVALS:
        counts = opener | (q["team"] == q.groupby(["season", "pid"])["team"].transform("first"))
    return q[counts].groupby(["season", "team", "pid"], as_index=False)["since"].min()


GROW = ["inch", "usg", "tpm", "tpa", "ftm", "fta"]


def _with_lineup_values(prev: pd.DataFrame, ps: pd.DataFrame) -> pd.DataFrame:
    """Swap T-Rank's season values for the lineup-fitted ones where a player has them (men's, completed seasons)."""
    from .config import LEAGUE
    if LEAGUE != "mens":
        return prev
    from . import lineup_values as LV
    from .features import conferences
    seasons = sorted(s for s in ps["season"].unique() if s < current_season())
    lv = LV.season_values(ps[ps["season"] < current_season()], conferences(seasons), seasons)
    if lv.empty:
        return prev
    lv = lv[lv["l_poss"] >= 100].drop_duplicates(["season", "pid"])
    m = prev.merge(lv[["season", "pid", "l_obpm", "l_dbpm"]], on=["season", "pid"], how="left")
    has = m["l_obpm"].notna()
    if LINEUP_KEEP_TEAM:  # each team's minute-weighted total stays T-Rank's; lineups only decide who gets the credit
        w = m["mins"].where(has, 0.0).fillna(0.0)
        for lc, tc in (("l_obpm", "obpm"), ("l_dbpm", "dbpm")):
            gap = (w * (m[tc] - m[lc]).fillna(0.0)).groupby([m["season"], m["team"]]).transform("sum")
            m[lc] = m[lc] + gap / w.groupby([m["season"], m["team"]]).transform("sum").replace(0, np.nan)
    lw = LINEUP_WEIGHT
    m.loc[has, "obpm"] = lw * m.loc[has, "l_obpm"] + (1 - lw) * m.loc[has, "obpm"]
    m.loc[has, "dbpm"] = lw * m.loc[has, "l_dbpm"] + (1 - lw) * m.loc[has, "dbpm"]
    m.loc[has, "bpm"] = m.loc[has, "obpm"] + m.loc[has, "dbpm"]
    print(f"  player priors: lineup values for {has.mean():.0%} of player-seasons "
          f"({has[m['season'] >= lv['season'].min()].mean():.0%} since {lv['season'].min()})", flush=True)
    return m.drop(columns=["l_obpm", "l_dbpm"])


def _growth_inputs(ps: pd.DataFrame) -> pd.DataFrame | None:
    """Per (season, pid): height, usage, and shooting from the men's season stats (history/college_players)."""
    from .config import LEAGUE
    if LEAGUE != "mens" or not history.path("college_players").exists():
        return None
    c = pd.read_parquet(history.path("college_players"), columns=["season", "pid", "ht", "usg", "tpm", "tpa", "ftm",
                                                                    "fta", "gp", "mpg"])
    for k in ("usg", "tpm", "tpa", "ftm", "fta", "gp", "mpg"):
        c[k] = pd.to_numeric(c[k], errors="coerce")

    def inch(h):
        try:
            f, i = str(h).split("-")
            return int(f) * 12 + int(i)
        except ValueError:
            return np.nan
    c["inch"] = c["ht"].map(inch)
    c["m"] = c["gp"] * c["mpg"]
    c = c.sort_values("m").drop_duplicates(["season", "pid"], keep="last")
    return c[["season", "pid"] + GROW]


def _growth_design(d: pd.DataFrame) -> np.ndarray:
    """Columns: height (inches from 6'6"), usage (from 20), three-point makes above a free-throw-based expectation per
    40 minutes, all from last season ("p_" columns), 0 where unknown."""
    inch = (d["p_inch"] - 78).clip(-12, 12)
    usg = (d["p_usg"] - 20).clip(-15, 20)
    ft = (d["p_ftm"] + 0.7 * 20) / (d["p_fta"] + 20)          # free throws, shrunk toward 70 percent
    e3 = 0.34 + 0.5 * (ft - 0.70)                               # what a shooter like this makes from three
    luck = (d["p_tpm"] - e3 * d["p_tpa"]) / d["p_mins"].clip(lower=40) * 40
    return np.nan_to_num(np.column_stack([inch.to_numpy(float), usg.to_numpy(float), luck.to_numpy(float)]))


def _fit_growth(b: pd.DataFrame, prog: dict) -> np.ndarray:
    """Least squares of what the usual prior missed (this season minus shrunk last season and the class bump) on
    _growth_design, for returning players with 200+ minutes in both seasons."""
    sh = b["p_mins"] / (b["p_mins"] + PRIOR_MINUTES)
    res = b["bpm"] - (sh * b["p_bpm"] + (1 - sh) * -3.0) - b["p_cls"].map(prog).fillna(0.0)
    X = _growth_design(b)
    w = np.sqrt(b["mins"].to_numpy(float))
    ok = np.isfinite(res.to_numpy(float))
    Xc = np.c_[X[ok], np.ones(ok.sum())]  # the intercept is the class bump's job; it's fit here only to stay unbiased
    beta = np.linalg.lstsq(Xc * w[ok, None], res.to_numpy(float)[ok] * w[ok], rcond=None)[0]
    return beta[:-1]


def team_player_features(games: pd.DataFrame, pg: pd.DataFrame, priors: pd.DataFrame,
                         availability: dict | None = None, reports: pd.DataFrame | None = None,
                         rosters: pd.DataFrame | None = None, sat: pd.DataFrame | None = None):
    """Point-in-time player-based features for every team-game, plus a live state.

    Returns (per_game DataFrame keyed by season/gid/team, live dict team->player table).
    ``availability``: {(team, pid): prob_available} used for the live (next game) state.
    ``reports``: archived injury reports (season, date, team, pid, avail; sources/injuries.load_archive). Where a
    player has a report dated the day of a game, it replaces the missed-games estimate in that game's pre-game
    availability, in training and backtests alike.
    ``rosters``: today's rosters (team, pid), pros only. The live state and scheduled games follow them, so a traded
    player counts for his new team before he plays for it (apply_rosters).
    ``sat``: pros, the players each box score lists as not playing (season, team, pid, muid; espn_data.sat_out).
    """
    from . import memo
    g = games[games["type"] != "nond1"]
    pgi = pg[pg["min"] > 0]
    cur = current_season()
    frames, live = [], {}
    for season in sorted(g["season"].unique()):
        gs = g.loc[g["season"] == season, _G_COLS]
        ps_ = pgi.loc[pgi["season"] == season, _PG_COLS]
        pr = priors.loc[priors["season"] == season, _PRI_COLS]
        rp = None if reports is None or reports.empty else reports[reports["season"] == season]
        rp = rp if rp is not None and len(rp) else None
        so = None if sat is None else sat.loc[sat["season"] == season, _SAT_COLS]
        if season < cur:  # completed season: an earlier run's result for the same inputs (no live injuries apply)
            parts = (gs, ps_, pr, _settings()) + ((rp,) if rp is not None else ()) + ((so,) if so is not None else ())
            frames.append(memo.cached(f"player-feats-{season}", parts, lambda: pd.DataFrame(
                _season_player_features(gs, ps_, pr, {}, cur, rp, sat=so)[0], columns=_PF_COLS)))
        else:
            rows, lv = _season_player_features(gs, ps_, pr, availability or {}, cur, rp, rosters, so)
            frames.append(pd.DataFrame(rows, columns=_PF_COLS))
            live.update(lv)
    return pd.concat(frames, ignore_index=True), live


def _settings() -> dict:
    """Everything besides the inputs that shapes the player features, so a stored season is reused only when these
    are unchanged too (part of its memo key)."""
    from .config import LEAGUE
    return {"avail": _miss_probs(), "first_post": AVAIL_FIRST_POST.get(LEAGUE), "k_min": K_MIN, "k_new": K_NEW,
            "new_prior": NEW_PRIOR, "v_repl": V_REPL, "part_decay": PART_DECAY, "curve": MINUTES_CURVE,
            "full_box": FULL_BOX, "trades": FOLLOW_TRADES, "lineup": (LINEUP, EXP_KEEP, EXP_HALF_LIFE)}


_G_COLS = ["season", "date", "gid", "team_a", "team_b", "played", "minutes", "type"]
_PG_COLS = ["season", "team", "pid", "muid", "min", "bpm", "obpm", "dbpm"]
_PRI_COLS = ["season", "pid", "prior_v", "prior_o", "prior_d", "inches", "experience", "prev_team"]
_SAT_COLS = ["season", "team", "pid", "muid"]
_PF_COLS = ["season", "gid", "team", "roster", "roster_o", "roster_d", "avail_delta", "height", "experience",
            "star", "bench", "continuity", "avail_delta_pre", "lineup", "lineup_o", "lineup_d"]


def _lineup(w, V, VO, VD, else_):
    """Tonight's lineup for each row of expected minutes ``w`` (rows x players): the average player value (total, offense,
    defense) weighted by those minutes, times five players. ``else_``: the same three where nobody has any minutes."""
    t = w.sum(1)
    return tuple(np.where(t > 0, 5 * (w * v).sum(1) / np.where(t > 0, t, 1.0), e) for v, e in zip((V, VO, VD), else_))


def _day(d) -> np.ndarray:
    """Dates as whole days."""
    return pd.to_datetime(d).to_numpy().astype("datetime64[D]").astype(float)


class _Clock:
    """One team's played games in order: ids, days, slot minutes (one player's share of a full game), which box scores are
    full, and the slot minutes of the full ones before each game (``cg``)."""

    def __init__(self, played: pd.DataFrame, pgt: pd.DataFrame | None):
        self.gids = played["gid"].tolist()
        self.gidx = {g: j for j, g in enumerate(self.gids)}
        self.day = _day(played["date"])
        self.gm = played["minutes"].to_numpy(float) / 5.0       # minutes per player-slot (40 or 45 ...)
        tot = np.zeros(len(self.gids))
        if pgt is not None:
            sub = pgt[pgt["muid"].isin(self.gidx)]
            np.add.at(tot, sub["muid"].map(self.gidx).to_numpy(int), sub["min"].to_numpy(float))
        self.full = tot >= FULL_BOX * 5 * self.gm               # games whose box score says who sat out
        self.cg = np.concatenate([[0], np.cumsum(self.gm * self.full)])


def _team_log(g: pd.DataFrame, pgi: pd.DataFrame, sat: pd.DataFrame | None, reports: pd.DataFrame | None) -> dict:
    """{pid: (days, teams)} for the players who changed teams this season, from the box scores (a game someone sat out
    counts) and the injury reports. A box score tells us the team from the next day on, so it's stamped half a day late. A
    report counts on its own day. A trade shows up at the player's first game or report with the new team."""
    when = pd.Series(_day(g["date"]), index=g["gid"]).groupby(level=0).first()
    box = pd.concat([x.loc[x["pid"].notna(), ["pid", "team", "muid"]] for x in (pgi, sat) if x is not None and len(x)])
    ev = [pd.DataFrame({"pid": box["pid"].astype(int).to_numpy(), "team": box["team"].to_numpy(object),
                        "day": box["muid"].map(when).to_numpy(float) + 0.5})]
    if reports is not None and len(reports):
        r = reports[reports["pid"].notna()]
        ev.append(pd.DataFrame({"pid": r["pid"].astype(int).to_numpy(), "team": r["team"].to_numpy(object),
                                "day": _day(r["date"])}))
    ev = pd.concat(ev, ignore_index=True).dropna()
    ev = ev[ev["pid"].isin(pgi["pid"].dropna().astype(int))]
    ev = ev[ev.groupby("pid")["team"].transform("nunique") > 1].sort_values("day", kind="stable")
    return {int(p): (x["day"].to_numpy(), x["team"].to_numpy(object)) for p, x in ev.groupby("pid")}


def _expected_minutes(g: pd.DataFrame, pgi: pd.DataFrame, sat: pd.DataFrame | None, start: dict) -> dict:
    """{pid: (days, minutes)}: each player's expected minutes (EXP_KEEP) after every box score of the season, on any team,
    with the day it's from. ``start``: {pid: (day, minutes)} before the first one, from the preseason rotation. Everyone
    fades at the same rate, so instead of shrinking old numbers with time, newer ones come out larger: only the ratios
    between players matter."""
    when = pd.Series(_day(g["date"]), index=g["gid"]).groupby(level=0).first()
    rows = [pgi.loc[pgi["pid"].notna(), ["pid", "muid", "min"]]]
    if sat is not None and len(sat):
        rows.append(sat.loc[sat["pid"].notna(), ["pid", "muid"]].assign(min=0.0))
    q = pd.concat(rows, ignore_index=True)
    q = q.assign(pid=q["pid"].astype(int), day=q["muid"].map(when)).dropna(subset=["day"])
    q = q.groupby(["pid", "day"], as_index=False)["min"].sum()
    out = {p: ([d], [m]) for p, (d, m) in start.items()}
    for p, d, m in zip(q["pid"].tolist(), q["day"].tolist(), q["min"].tolist()):
        if p not in out:
            out[p] = ([d], [m])
            continue
        days, em = out[p]
        days.append(d)
        em.append(EXP_KEEP * em[-1] + (1 - EXP_KEEP) * m)
    day0 = when.min()
    return {p: (np.array(d, float), np.array(m, float) * 2.0 ** ((np.array(d, float) - day0) / EXP_HALF_LIFE))
            for p, (d, m) in out.items()}


def _opening_minutes(pg_by: dict, clocks: dict, pri: dict) -> dict:
    """{pid: (day, minutes)} for the players in each team's first full box score: a typical rotation by prior value
    (expected_shares), dated the day before that team's first game."""
    out = {}
    for (season, team), x in pg_by.items():
        c = clocks.get(team)
        if c is None or not c.full.any():
            continue
        pids = sorted(x.loc[(x["muid"] == c.gids[int(np.argmax(c.full))]) & x["pid"].notna(), "pid"].astype(int).unique())
        share = expected_shares(np.array([pri.get((season, p), _NOPRI)[0] for p in pids], float))
        out.update({p: (c.day[0] - 1, GAME_MINUTES * f) for p, f in zip(pids, share)})
    return out


def _spells(q: pd.DataFrame, clocks: dict) -> dict:
    """{pid: {team: (index of each game played, its day, running totals [minutes, box, box_o, box_d])}}."""
    out = {}
    q = q.dropna(subset=["pid"])
    for (pid, team), x in q.groupby([q["pid"].astype(int), "team"]):
        c = clocks.get(team)
        if c is None:
            continue
        j = x["muid"].map(c.gidx)
        x, j = x[j.notna()], j.dropna().to_numpy(int)
        if not len(j):
            continue
        o = np.argsort(j, kind="stable")
        m = x["min"].to_numpy(float)
        tot = np.column_stack([m] + [m * x[b].fillna(0).to_numpy(float) for b in ("bpm", "obpm", "dbpm")])[o]
        out.setdefault(int(pid), {})[team] = (j[o], c.day[j[o]], np.cumsum(tot, 0))
    return out


def _away(spells: dict, team: str, days: np.ndarray, clocks: dict) -> np.ndarray:
    """A player's season on other teams before each of ``days``: rows x [minutes, box, box_o, box_d, games, slot minutes of
    those teams' games from the player's first one there to the last, how many games that was]."""
    out = np.zeros((len(days), 7))
    for t, (j, d, tot) in spells.items():
        if t == team:
            continue
        k = np.searchsorted(d, days) - 1
        ok = k >= 0
        last, cg = j[k[ok]], clocks[t].cg
        out[ok, :4] += tot[k[ok]]
        out[ok, 4] += k[ok] + 1
        out[ok, 5] += cg[last + 1] - cg[j[0]]
        out[ok, 6] += last - j[0] + 1
    return out


def _follow_trades(x: dict, on: np.ndarray, away: dict, here: dict, known: dict) -> dict:
    """One team's rows of player numbers (``x``: arrays of games x players) with midseason trades followed as
    apply_rosters does: a player on another team that day counts for nothing here, and one who came over brings the
    season along. Then the team's minutes add up again (fill_minutes).

    ``on``: whether each player was on the team at each row. ``away``: {column: rows x [minutes, box, box_o, box_d, games,
    slot minutes, team games]} on other teams before each row. ``here``: the same totals on this team, as arrays, plus the
    prior (``K``, ``pv``, ``po``, ``pd``) and ``played``, whether they had played here yet. ``known``: {(row, column):
    chance of playing} for players who hadn't, from an injury report (1 without one)."""
    x = {k: np.array(v, float) for k, v in x.items()}
    total = x["F"].sum(1)
    changed = (~on & (x["F"] > 0)).any(1)
    for k in ("F", "SP", "part", "A", "Apre", "em"):
        x[k][~on] = 0.0
    for i, a in away.items():
        r = on[:, i] & (a[:, 0] > 0)
        if r.any():
            t = a[r] + here["tot"][r, i]
            mins, w = t[:, 0], here["K"][i] + t[:, 0]
            for k, c, p in (("V", 1, "pv"), ("VO", 2, "po"), ("VD", 3, "pd")):
                x[k][r, i] = (here[p][i] * here["K"][i] + t[:, c]) / w
            x["F"][r, i] = np.where(t[:, 5] > 0, mins / np.maximum(t[:, 5], 1e-9), 0.0)
            x["SP"][r, i] = mins / np.maximum(t[:, 4], 1.0) / GAME_MINUTES
            x["part"][r, i] = np.where(t[:, 6] > 0, t[:, 4] / np.maximum(t[:, 6], 1e-9), 0.0)
            x["ret"][r, i] = 0.0
            changed |= r
        for j in np.flatnonzero(on[:, i] & ~here["played"][:, i]):
            x["Apre"][j, i] = known.get((j, i), 1.0)
    x["A"][-1] = x["Apre"][-1]
    for j in np.flatnonzero(changed):
        x["F"][j] = fill_minutes(x["F"][j], total[j])
    return x


def _roster_feats(F, V, VO, VD, SP, inch, expn, ret):
    """Roster features for each row of minute shares F (rows x players; shares sum to 5): roster value (total, offense,
    defense), share-weighted height and experience (NaN when nobody's is known), best regular's value, bench share, and
    continuity."""
    WF = F / np.maximum(F.sum(1, keepdims=True), 1e-9)

    def mean(x):
        ok = ~np.isnan(x)
        w = WF[:, ok].sum(1)
        return np.where(w > 0, (WF[:, ok] * x[ok]).sum(1) / np.maximum(w, 1e-9), np.nan)
    R = (F * V).sum(1)
    Ro = (F * VO).sum(1)
    Rd = (F * VD).sum(1)
    height, exper = mean(inch), mean(expn)
    reg = SP >= 0.25
    star = np.where(np.where(reg.any(1, keepdims=True), reg, F > 0), V, -99.0).max(1)     # no regulars yet: the roster
    Fs = -np.sort(-F, axis=1)
    bench = Fs[:, 5:].sum(1) / np.maximum(Fs.sum(1), 1e-9)
    cont = (WF * ret).sum(1)
    return R, Ro, Rd, height, exper, star, bench, cont


def _season_player_features(g: pd.DataFrame, pgi: pd.DataFrame, priors: pd.DataFrame, availability: dict, cur: int,
                            reports: pd.DataFrame | None = None, rosters: pd.DataFrame | None = None,
                            sat: pd.DataFrame | None = None):
    """team_player_features for one season's games (D-I only), player games (min > 0) and priors: (rows, live)."""
    def num(col, fill=np.nan):  # nullable/NA-safe -> plain float64
        return pd.to_numeric(priors[col], errors="coerce").astype("float64").fillna(fill).to_numpy()

    pri = {(a, b): (c, d, e, f, g_, h) for a, b, c, d, e, f, g_, h in zip(
        priors["season"].to_numpy(), pd.to_numeric(priors["pid"], errors="coerce").fillna(-1).astype(int).to_numpy(),
        num("prior_v", -3.0), num("prior_o", -1.8), num("prior_d", -1.2), num("inches"), num("experience"),
        priors["prev_team"].astype(object).where(priors["prev_team"].notna(), None).to_numpy())}
    out_rows = []
    live = {}
    long = pd.concat([
        g[["season", "date", "gid", "team_a", "played", "minutes", "type"]].rename(columns={"team_a": "team"}),
        g[["season", "date", "gid", "team_b", "played", "minutes", "type"]].rename(columns={"team_b": "team"}),
    ])
    long["minutes"] = long["minutes"].fillna(5 * GAME_MINUTES)
    pg_by = {k: v for k, v in pgi.groupby(["season", "team"])}
    rep_by = {}
    if reports is not None:
        for t, x in reports.groupby("team"):
            rep_by[t] = {(d, int(p)): float(v) for d, p, v in zip(pd.to_datetime(x["date"]).dt.strftime("%Y-%m-%d"),
                                                                  x["pid"], x["avail"])}
    sched = {k: tg.sort_values("date") for k, tg in long.groupby(["season", "team"])}
    moves, spells, minutes = {}, {}, {}
    if FOLLOW_TRADES or LINEUP:
        clocks = {t: _Clock(tg[tg["played"]], pg_by.get((s, t))) for (s, t), tg in sched.items()}
    if FOLLOW_TRADES:
        moves = _team_log(g, pgi, sat, reports)
        spells = _spells(pgi[pgi["pid"].isin(moves)], clocks)
    if LINEUP:
        minutes = _expected_minutes(g, pgi, sat, _opening_minutes(pg_by, clocks, pri))
    for (season, team), tg in sched.items():
        played = tg[tg["played"]]
        pgt = pg_by.get((season, team))
        gids = played["gid"].tolist()
        n = len(gids)
        if pgt is None or n == 0:
            for r in tg.itertuples():
                out_rows.append((season, r.gid, team) + (np.nan,) * (len(_PF_COLS) - 3))
            continue
        mine = set(pgt["pid"].dropna().astype(int))
        # with trades: also those who joined the team without playing for it yet
        pids = sorted(mine | {p for p, (_, ts) in moves.items() if (ts == team).any()})
        pidx = {p: i for i, p in enumerate(pids)}
        gidx = {gg: j for j, gg in enumerate(gids)}
        M = np.zeros((n, len(pids)))
        B = np.zeros((n, len(pids)))
        BO = np.zeros((n, len(pids)))
        BD = np.zeros((n, len(pids)))
        sub = pgt[pgt["muid"].isin(gidx)]
        jj = sub["muid"].map(gidx).to_numpy()
        ii = sub["pid"].astype(int).map(pidx).to_numpy()
        mins = sub["min"].to_numpy(float)
        M[jj, ii] = mins
        B[jj, ii] = mins * sub["bpm"].fillna(0).to_numpy()
        BO[jj, ii] = mins * sub["obpm"].fillna(0).to_numpy()
        BD[jj, ii] = mins * sub["dbpm"].fillna(0).to_numpy()
        gm = played["minutes"].to_numpy(float) / 5.0  # minutes per player-slot (40 or 45 ...)
        P = (M > 0).astype(float)
        full = M.sum(1) >= FULL_BOX * 5 * gm        # games whose box score says who sat out

        pr = [pri.get((season, p), _NOPRI) for p in pids]
        ret = np.array([x[5] == team for x in pr], dtype=float)     # on this team last season
        pv, po, pdd, inch, expn = (np.array(x, dtype=float) for x in list(zip(*pr))[:5])
        # expected minute shares before the first game: a typical rotation curve assigned by prior value
        # rank (never this season's actual minutes, which would leak who turned out to be good), over the players in
        # the first game (rosters_known)
        there = P[int(np.argmax(full))] > 0 if full.any() else np.isin(pids, sorted(mine))
        f_season = np.zeros(len(pids))
        f_season[there] = expected_shares(pv[there])

        before = lambda x: np.vstack([np.zeros((1, x.shape[1])), np.cumsum(x, 0)])  # noqa: E731  row j = before game j
        cm, cb, cbo, cbd = before(M), before(B), before(BO), before(BD)
        # shares of the team's minutes and of its games, from the full box scores
        cmf, cp = before(M * full[:, None]), before(P * full[:, None])
        cg = np.concatenate([[0], np.cumsum(gm * full)])
        part = np.zeros((n + 1, len(pids)))
        part[0] = (f_season > 0).astype(float)
        acc = np.zeros(len(pids))
        wsum = 0.0
        for j in range(1, n + 1):
            if full[j - 1]:
                acc = acc * PART_DECAY + P[j - 1]
                wsum = wsum * PART_DECAY + 1.0
            part[j] = acc / wsum if wsum > 0 else part[0]

        # ESPN-fallback newcomers (synthetic ids, no recruiting info): trust box scores sooner
        K = np.where(np.array(pids) >= SYNTH_PID, K_NEW, K_MIN)
        pv = np.where(np.array(pids) >= SYNTH_PID, NEW_PRIOR, pv)
        V = (pv * K + cb) / (K + cm)
        VO = (po * K + cbo) / (K + cm)
        VD = (pdd * K + cbd) / (K + cm)
        F = np.where(cg[:, None] > 0, cmf / np.maximum(cg[:, None], 1e-9), f_season[None, :])
        SP = np.where(cp > 0, cmf / np.maximum(cp, 1) / GAME_MINUTES, 0.0)
        A = np.vstack([np.where(full[:, None], P, part[:n]), np.zeros((1, len(pids)))])
        A[n] = [availability.get((team, int(p)), _default_avail(P[full], i)) for i, p in enumerate(pids)]
        # pre-game knowable availability (recent missed games only) for honest backtests
        is_post = played["type"].isin(["post", "conftourney"]).to_numpy()
        Apre = _heuristic_avail_matrix(P, int(np.argmax(is_post)) if is_post.any() else None, full)
        Apre[0] = 1.0                       # nobody has missed a game yet
        rt = rep_by.get(team)
        when = pd.to_datetime(played["date"]).dt.strftime("%Y-%m-%d").tolist()
        if rt:  # an injury report from the morning of a game beats the missed-games guess
            for j, d in enumerate(when):
                for i, p in enumerate(pids):
                    a = rt.get((d, p))
                    if a is not None:
                        Apre[j, i] = a
        Apre[n] = A[n]
        days = np.r_[_day(played["date"]), np.inf]              # the last row is the live one
        em = np.zeros((n + 1, len(pids)))
        for i, p in enumerate(pids if LINEUP else ()):
            at, m = minutes.get(p, (np.zeros(0), np.zeros(0)))
            k = np.searchsorted(at, days) - 1                   # their latest box score before each game
            em[k >= 0, i] = m[k[k >= 0]]
        now = dict(F=F, V=V, VO=VO, VD=VD, SP=SP, part=part, A=A, Apre=Apre, em=em, ret=np.broadcast_to(ret, F.shape))
        if any(p in moves for p in pids):
            games = before(P)
            first = np.where(P.any(0), P.argmax(0), n)
            since = np.maximum(np.arange(n + 1)[:, None] - first, 0)
            tot = np.stack([cm, cb, cbo, cbd, games, cg[:, None] - cg[np.minimum(first, np.arange(n + 1)[:, None])], since], 2)
            on, away, known = np.ones(F.shape, bool), {}, {}
            for i, p in enumerate(pids):
                if p not in moves:
                    continue
                at, ts = moves[p]
                k = np.searchsorted(at, days, side="right") - 1          # the latest word on their team before each game
                on[:, i] = ts[np.maximum(k, 0)] == team
                away[i] = _away(spells.get(p, {}), team, days, clocks)
                known.update({(j, i): rt[(d, p)] for j, d in enumerate(when) if rt and (d, p) in rt})
                known[(n, i)] = availability.get((team, p), 1.0)
            now = _follow_trades(now, on, away, dict(tot=tot, K=K, pv=pv, po=po, pd=pdd, played=games > 0), known)
        R, Ro, Rd, height, exper, star, bench, cont = _roster_feats(now["F"], now["V"], now["VO"], now["VD"], now["SP"],
                                                                    inch, expn, now["ret"])
        delta = ((now["A"] - now["part"]) * now["SP"] * (now["V"] - V_REPL)).sum(1)
        delta[0] = 0.0
        delta_pre = ((now["Apre"] - now["part"]) * now["SP"] * (now["V"] - V_REPL)).sum(1)
        delta_pre[0] = 0.0
        delta_pre[n] = delta[n]
        L = (np.full(n + 1, np.nan),) * 3
        if LINEUP:
            L = _lineup(now["em"] * now["Apre"], now["V"], now["VO"], now["VD"], (R, Ro, Rd))
        feats_by_j = list(zip(R, Ro, Rd, delta, height, exper, star, bench, cont, delta_pre, *L))
        if season >= cur:
            first = np.array([int(np.nonzero(P[:, i])[0].min()) if P[:, i].any() else -1 for i in range(len(pids))])
            last = np.array([int(np.nonzero(P[:, i])[0].max()) if P[:, i].any() else -1 for i in range(len(pids))])
            on = first >= 0
            live[team] = pd.DataFrame({
                "pid": pids, "value": V[n], "o_value": VO[n], "d_value": VD[n], "share": F[n],
                "share_play": SP[n], "participation": part[n], "avail": A[n], "games": P.sum(0),
                "minutes": cm[n], "prior": pv, "prior_o": po, "prior_d": pdd, "k": K,
                "last_played_idx": last, "team_games": n,
                # for apply_rosters: box totals, traits, and the team games (and their slot minutes) from the
                # player's first game here to his last one ("stint") and to today ("since")
                "box": cb[n], "box_o": cbo[n], "box_d": cbd[n], "inches": inch, "experience": expn, "returning": ret,
                "stint_games": np.where(on, last - first + 1, 0), "since_games": np.where(on, n - first, 0),
                "stint_slot": np.where(on, cg[last + 1] - cg[np.maximum(first, 0)], 0.0),
                "since_slot": np.where(on, cg[n] - cg[np.maximum(first, 0)], 0.0),
                "exp_minutes": em[n],
            })[np.isin(pids, sorted(mine))].reset_index(drop=True)
        played_set = set(gids)
        for r in tg.itertuples():
            if r.gid in played_set:
                fj = feats_by_j[gidx[r.gid]]
            else:
                fj = feats_by_j[n]  # scheduled game: latest state
            out_rows.append((season, r.gid, team) + fj)
        if season >= cur:
            out_rows.append((season, "__live__", team) + feats_by_j[n])
    if rosters is not None and len(rosters) and live:
        out_rows = apply_rosters(out_rows, live, rosters, availability, set(g.loc[g["played"], "gid"]))
    return out_rows, live


def fill_minutes(share: np.ndarray, total: float) -> np.ndarray:
    """Minute shares after a trade, adjusted to add up to the team's minutes (``total``, 5 slots) again. Extra players
    take their minutes from the end of the bench: the smallest shares go first, so the starters keep theirs. When a
    team comes up short, everyone's share grows in proportion (at most a full game)."""
    share = np.asarray(share, float).copy()
    extra = float(share.sum()) - total
    if extra > 1e-9:
        for i in np.argsort(share, kind="stable"):
            cut = min(share[i], extra)
            share[i] -= cut
            extra -= cut
            if extra <= 1e-9:
                break
    elif extra < -1e-9 and share.sum() > 0:
        share = np.minimum(share * (total / share.sum()), 1.0)
    return share


def apply_rosters(rows: list, live: dict, rosters: pd.DataFrame, availability: dict, played: set) -> list:
    """Move traded players to their new teams in the live state (pros). Game logs only show a trade once the player
    has played for his new team, and even then his old team kept counting his minutes. Here, with today's rosters:

    * A player on another team's roster now leaves his old team's live state, and one on no roster (waived) leaves too.
    * A player who joined a team mid-season counts for it at his season value (every team's games) and his usual
      share of minutes: his minutes over the slot minutes of his teams' games while he was on them.
    * The team's minutes then add up again (fill_minutes): newcomers push out the end of the bench, and a team that
      lost players spreads their minutes over the rest.

    ``live`` is updated in place: each team's table holds today's roster, with season totals for the players who
    moved. Its "share" column stays each player's actual share (what the site shows). Returns ``rows`` with the live and scheduled-game features of the changed teams rebuilt. Teams that
    ESPN didn't return a roster for, and players on more than one roster, are left as they are."""
    n_team = rosters.groupby("pid")["team"].transform("nunique")
    now = dict(zip(rosters.loc[n_team == 1, "pid"].astype(int), rosters.loc[n_team == 1, "team"]))
    known = set(rosters["team"]) & set(live)
    all_rows = pd.concat([lp.assign(team=t) for t, lp in live.items()], ignore_index=True)
    all_rows["pid"] = all_rows["pid"].astype(int)
    to = all_rows["pid"].map(now)
    keep = np.where(to.notna(), to == all_rows["team"], ~all_rows["team"].isin(known))
    moved_in = to.notna() & (to != all_rows["team"]) & to.isin(list(live))
    movers = set(all_rows.loc[moved_in, "pid"])
    changed = set(all_rows.loc[~keep, "team"]) | set(to[moved_in])
    if not changed:
        return rows
    feats = {}
    for t in sorted(changed):
        lp = live[t]
        old_total = float(lp["share"].sum())
        stay = lp[keep[all_rows["team"].to_numpy() == t] & ~lp["pid"].astype(int).isin(movers)]
        new = []
        for pid in sorted(p for p in movers if now.get(p) == t):
            h = all_rows[all_rows["pid"] == pid]
            here = h[h["team"] == t]
            k, prior = float(h["k"].iloc[0]), h[["prior", "prior_o", "prior_d"]].iloc[0].to_numpy(float)
            mins = float(h["minutes"].sum())
            slot = float(h.loc[h["team"] != t, "stint_slot"].sum() + here["since_slot"].sum())
            tgames = float(h.loc[h["team"] != t, "stint_games"].sum() + here["since_games"].sum())
            v = (prior * k + h[["box", "box_o", "box_d"]].sum().to_numpy(float)) / (k + mins)
            row = h.iloc[-1].copy() if here.empty else here.iloc[0].copy()
            row["value"], row["o_value"], row["d_value"] = v
            row["share"] = mins / slot if slot > 0 else 0.0
            row["share_play"] = mins / max(float(h["games"].sum()), 1.0) / GAME_MINUTES
            row["participation"] = float(h["games"].sum()) / tgames if tgames > 0 else 0.0
            row["avail"] = float(here["avail"].iloc[0]) if len(here) else availability.get((t, pid), 1.0)
            row["games"], row["minutes"] = float(h["games"].sum()), mins
            for c in ("box", "box_o", "box_d"):
                row[c] = float(h[c].sum())
            row["returning"] = 0.0
            new.append(row)
        lp = pd.concat([stay, pd.DataFrame(new)], ignore_index=True).drop(columns="team", errors="ignore")
        live[t] = lp = lp.reset_index(drop=True)
        a = lambda c: lp[c].to_numpy(float)[None, :]  # noqa: E731
        F = fill_minutes(lp["share"].to_numpy(float), old_total)[None, :]
        R, Ro, Rd, height, exper, star, bench, cont = _roster_feats(
            F, a("value"), a("o_value"), a("d_value"), a("share_play"), a("inches")[0], a("experience")[0],
            a("returning"))
        L = (np.array([np.nan]),) * 3
        if LINEUP:
            L = _lineup(a("exp_minutes") * a("avail"), a("value"), a("o_value"), a("d_value"), (R, Ro, Rd))
        delta = float(((a("avail") - a("participation")) * a("share_play") * (a("value") - V_REPL)).sum())
        feats[t] = (R[0], Ro[0], Rd[0], delta, height[0], exper[0], star[0], bench[0], cont[0], delta, *(x[0] for x in L))
    return [r[:3] + feats[r[2]] if r[2] in feats and (r[1] == "__live__" or r[1] not in played) else r for r in rows]


PHASE_COLS = ["games", "minutes", "share", "value", "o_value", "d_value"]


def one_team(live: dict, pg: pd.DataFrame) -> dict:
    """Pros: ``live`` with every player under one team, for the players table. During the season today's rosters see to
    it (apply_rosters). In the offseason a traded player is still under every team he played for, so his season goes to
    the one he finished with. ``pg``: this season's game logs."""
    at = pd.concat([pd.DataFrame({"team": t, "pid": lp["pid"].astype(int)}) for t, lp in live.items()], ignore_index=True)
    twice = at["pid"].duplicated(keep=False)
    if not twice.any():
        return live
    last = pg.dropna(subset=["pid"]).sort_values("date").drop_duplicates("pid", keep="last")
    at.loc[twice, "team"] = at.loc[twice, "pid"].map(dict(zip(last["pid"].astype(int), last["team"])))
    live = dict(live)
    apply_rosters([], live, at.drop_duplicates(), {}, set())
    return live


def by_phase(live: dict, pg: pd.DataFrame, games: pd.DataFrame, phase: pd.Series) -> dict:
    """Pros: ``live`` (team -> players, every game so far) split for the site into {"reg": ..., "post": ...}, each a
    table of PHASE_COLS by (team, pid) with only that part of the season's games (phase.py). Every player is on one
    team (one_team). ``pg`` and ``games`` are this season's; ``phase`` maps game id (gid) -> phase, regular season
    when missing.

    The regular season's Value starts from the preseason prior, like the live one. The postseason's starts from the
    regular season's, with the same weight, so a few playoff games move it only so far. A share of minutes is over the
    team's games in that part of the season; for a player who changed teams, over the games since he joined."""
    L = pd.concat([lp.assign(team=t) for t, lp in live.items()], ignore_index=True)
    L["pid"] = L["pid"].astype(int)
    L["slot"] = L["minutes"] / L["share"].where(L["share"] > 0)      # the team minutes his share is out of
    part = lambda ids: ids.map(phase).fillna(REG).to_numpy()  # noqa: E731
    g = games[games["played"]]
    slots = pd.concat([pd.DataFrame({"team": g[f"team_{x}"], "date": g["date"], "phase": part(g["gid"]),
                                     "slot": g["minutes"].to_numpy(float) / 5}) for x in ("a", "b")])
    slots = slots[slots["phase"] != REG]
    q = pg.dropna(subset=["pid"])
    q = q[q["muid"].isin(set(g["gid"]))]
    q = q.assign(pid=q["pid"].astype(int), phase=part(q["muid"]), games=1,
                 **{b: q["min"] * q[c].fillna(0) for b, c in (("box", "bpm"), ("box_o", "obpm"), ("box_d", "dbpm"))})
    spells = q.groupby(["pid", "team"])["date"].agg(["min", "max"])
    teams = spells.reset_index().groupby("pid")["team"].agg(list)
    sums = q[q["phase"] != REG].rename(columns={"min": "minutes"}).groupby(["pid", "phase"])[
        ["games", "minutes", "box", "box_o", "box_d"]].sum()
    away = {p: x.droplevel(0) for p, x in sums.groupby(level=0)}     # what he did outside the regular season
    out = {REG: [], POST: []}
    for r in L.itertuples(index=False):
        x = away.get(r.pid)
        of = lambda c, k: float(x.at[k, c]) if x is not None and k in x.index else 0.0  # noqa: E731
        mine = {r.team, *teams.get(r.pid, [])}
        team = slots[slots["team"].isin(mine)]
        if len(mine) > 1:
            first, last = (team["team"].map(spells[k].xs(r.pid)) for k in ("min", "max"))
            team = team[(team["date"] >= first) & ((team["date"] <= last) | (team["team"] == r.team))]
        slot = team.groupby("phase")["slot"].sum()
        kinds = (POST, OTHER)
        mins = r.minutes - sum(of("minutes", k) for k in kinds)
        val = [(p * r.k + b - sum(of(c, k) for k in kinds)) / (r.k + mins) for p, b, c in
               ((r.prior, r.box, "box"), (r.prior_o, r.box_o, "box_o"), (r.prior_d, r.box_d, "box_d"))]
        out[REG].append((r.team, r.pid, r.games - sum(of("games", k) for k in kinds), mins,
                         mins / max(r.slot - slot.sum(), 1e-9) if r.slot > 0 else 0.0, *val))
        m = of("minutes", POST)
        if m > 0:
            out[POST].append((r.team, r.pid, of("games", POST), m, m / slot[POST],
                              *((v * r.k + of(c, POST)) / (r.k + m) for v, c in zip(val, ("box", "box_o", "box_d")))))
    return {k: pd.DataFrame(v, columns=["team", "pid", *PHASE_COLS]).set_index(["team", "pid"]) for k, v in out.items()}


# average sorted minute share of a D-I rotation (shares sum to 5); fit on 2009-2026 team-seasons
MINUTES_CURVE = np.array([0.811, 0.746, 0.683, 0.615, 0.542, 0.456, 0.372, 0.287, 0.209, 0.136, 0.080,
                          0.041, 0.022, 0.013, 0.009, 0.006])


def expected_shares(prior_v: np.ndarray) -> np.ndarray:
    """Preseason expected minute shares: best prior value gets the biggest typical share, and so on."""
    n = len(prior_v)
    if n == 0:
        return np.zeros(0)
    order = np.argsort(-np.nan_to_num(prior_v, nan=-10.0), kind="stable")
    curve = np.r_[MINUTES_CURVE, np.full(max(0, n - len(MINUTES_CURVE)), 0.002)][:n]
    out = np.zeros(n)
    out[order] = curve
    return out * 5.0 / max(out.sum(), 1e-9)


def start_strength(known: pd.DataFrame, priors: pd.DataFrame) -> pd.DataFrame:
    """Roster strength at each team's season start: its players' preseason values over a typical rotation. One row per
    team and day its known roster changed (season, team, since, roster_o, roster_d); ``known`` is rosters_known."""
    cols = ["prior_v", "prior_o", "prior_d"]
    v = priors[["season", "pid", *cols]].drop_duplicates(["season", "pid"], keep="last")
    v = v.astype({c: "float64" for c in cols} | {"pid": "float64"})
    k = known.astype({"pid": "float64"}).merge(v, on=["season", "pid"], how="left").sort_values("pid")
    k = k.fillna(dict(zip(cols, _NOPRI)))
    rows = []
    for (season, team), x in k.groupby(["season", "team"]):
        since = x["since"].to_numpy()
        val, off, dfn = x[cols].to_numpy(float).T
        for day in np.unique(since):
            on = since <= day
            f = expected_shares(val[on])
            rows.append((season, team, day, f @ off[on], f @ dfn[on]))
    return pd.DataFrame(rows, columns=["season", "team", "since", "roster_o", "roster_d"])


def minutes_curve(pg: pd.DataFrame) -> np.ndarray:
    """(Re)estimate MINUTES_CURVE from player-game logs."""
    m = pg[pg["min"] > 0].groupby(["season", "team", "pid"])["min"].sum().reset_index()
    m["f"] = 5 * m["min"] / m.groupby(["season", "team"])["min"].transform("sum")
    m["r"] = m.groupby(["season", "team"])["f"].rank(ascending=False, method="first").astype(int)
    return m[m["r"] <= 16].groupby("r")["f"].mean().to_numpy()


# ------------------------------------------------------------------ de-leaking Torvik game values
def deleak_bpm(pg: pd.DataFrame, games: pd.DataFrame, kpre: pd.DataFrame, conf: pd.DataFrame) -> pd.DataFrame:
    """Re-base Torvik's per-game player plus/minus on *pre-game* team strength.

    Torvik's game values are nearly a deterministic blend (R^2 = 0.998 at team level) of the game's raw box-score
    margin, the opponent's end-of-season T-Rank rating and the team's OWN end-of-season T-Rank rating (about half
    of each game value). Summed over a roster that leaks the team's final strength into every early-season game,
    which is why a one-term roster rating used to beat closing betting lines. We estimate the blend per season
    (offense and defense separately) and swap both end-of-season ratings for the pre-game Kalman ratings.
    The same transform is applied to training and live data, so features mean the same thing in both.
    """
    pg = pg.copy()
    tv = conf.dropna(subset=["t_adjoe"]).drop_duplicates(["season", "team"])
    mo = tv.groupby("season")["t_adjoe"].transform("mean")
    md = tv.groupby("season")["t_adjde"].transform("mean")
    fin_o = dict(zip(zip(tv["season"], tv["team"]), tv["t_adjoe"] - mo))   # offense (+ = good)
    fin_d = dict(zip(zip(tv["season"], tv["team"]), md - tv["t_adjde"]))   # defense (+ = good)
    g = games[games["played"] & games["poss"].notna()][["gid", "season", "team_a", "team_b", "pts_a", "pts_b", "poss"]]
    g = g.merge(kpre[["season", "gid", "a_k_o", "a_k_d", "b_k_o", "b_k_d", "k_mu"]], on=["season", "gid"], how="left")
    side = []
    for me, op in (("a", "b"), ("b", "a")):
        side.append(pd.DataFrame({
            "gid": g["gid"], "season": g["season"], "team": g[f"team_{me}"], "opp": g[f"team_{op}"],
            "raw_o": 100 * g[f"pts_{me}"] / g["poss"] - g["k_mu"], "raw_d": g["k_mu"] - 100 * g[f"pts_{op}"] / g["poss"],
            "opp_pre_o": g[f"{op}_k_o"], "opp_pre_d": -g[f"{op}_k_d"],
            "own_pre_o": g[f"{me}_k_o"], "own_pre_d": -g[f"{me}_k_d"]}))
    side = pd.concat(side, ignore_index=True)
    ko = list(zip(side["season"], side["opp"]))
    km = list(zip(side["season"], side["team"]))
    side["opp_fin_o"] = [fin_o.get(k, np.nan) for k in ko]
    side["opp_fin_d"] = [fin_d.get(k, np.nan) for k in ko]
    side["own_fin_o"] = [fin_o.get(k, np.nan) for k in km]
    side["own_fin_d"] = [fin_d.get(k, np.nan) for k in km]
    q = pg[pg["min"] > 0]
    agg = (q.assign(wo=q["min"] * q["obpm"], wd=q["min"] * q["dbpm"])
           .groupby(["season", "muid", "team"]).agg(wo=("wo", "sum"), wd=("wd", "sum"), m=("min", "sum")).reset_index())
    agg["So"], agg["Sd"] = 5 * agg["wo"] / agg["m"], 5 * agg["wd"] / agg["m"]
    side = side.merge(agg[["season", "muid", "team", "So", "Sd"]], left_on=["season", "gid", "team"],
                      right_on=["season", "muid", "team"], how="left")
    coef = {}
    for s, d in side.groupby("season"):
        c = {}
        for y, raw, opp, own in (("So", "raw_o", "opp_fin_d", "own_fin_o"), ("Sd", "raw_d", "opp_fin_o", "own_fin_d")):
            ok = d[[y, raw, opp, own]].notna().all(axis=1)
            if ok.sum() < 500:
                c[y] = (0.0, 0.0)
                continue
            X = np.c_[np.ones(ok.sum()), d.loc[ok, raw], d.loc[ok, opp], d.loc[ok, own]]
            b = np.linalg.lstsq(X, d.loc[ok, y].to_numpy(), rcond=None)[0]
            c[y] = (float(b[2]), float(b[3]))
        coef[int(s)] = c
    co = side["season"].map(lambda s: coef.get(int(s), {}).get("So", (0.0, 0.0)))
    cd = side["season"].map(lambda s: coef.get(int(s), {}).get("Sd", (0.0, 0.0)))

    def gap(pre, fin):  # final -> pre-game; no change where either is unknown
        return (side[pre] - side[fin]).fillna(0.0)
    side["shift_o"] = (co.str[0] * gap("opp_pre_d", "opp_fin_d") + co.str[1] * gap("own_pre_o", "own_fin_o")) / 5
    side["shift_d"] = (cd.str[0] * gap("opp_pre_o", "opp_fin_o") + cd.str[1] * gap("own_pre_d", "own_fin_d")) / 5
    sh = side.drop_duplicates(["season", "gid", "team"]).set_index(["season", "gid", "team"])[["shift_o", "shift_d"]]
    k = pd.MultiIndex.from_arrays([pg["season"].astype(int), pg["muid"].astype(str), pg["team"].astype(str)])
    so = sh["shift_o"].reindex(k).fillna(0.0).to_numpy(copy=True)
    sd = sh["shift_d"].reindex(k).fillna(0.0).to_numpy(copy=True)
    # rows built from ESPN box scores (current-season fallback) never contained Torvik's season terms
    espn_rows = (pd.to_numeric(pg["pid"], errors="coerce").fillna(0).to_numpy() >= SYNTH_PID)
    if "ortg" in pg:
        espn_rows |= (pg["ortg"].isna() & (pg["season"] >= current_season())).to_numpy()
    so[espn_rows] = 0.0
    sd[espn_rows] = 0.0
    pg["obpm"] = pg["obpm"] + so
    pg["dbpm"] = pg["dbpm"] + sd
    pg["bpm"] = pg["obpm"] + pg["dbpm"]
    pg.attrs["deleak_coef"] = coef
    return pg


# P(plays the next game) for a regular who missed the last 1, 2, 3, ... games; the last entry covers longer
# absences too. Men's college, measured on 2009-2026 regulars (10+ minutes a game): 52% after missing one game, 35%
# after two, then 24 / 18 / 13% after three to five and 5% after six or more (the old guess was 65 / 30 / 5% for
# 1 / 2 / 3+). Women's college, measured the same way on 2020-2026: 53 / 37 / 24 / 19 / 14 / 4%. Pros rest a lot
# (back-to-backs, the end of the season), measured on 2008-2026 regulars: NBA 55% / 36% / 12%, WNBA 49% / 34% / 12%.
# In the first postseason game, players who sat the last regular-season games almost always return: NBA 91% / 84% /
# 76%, WNBA 85% / 76% / 63%.
AVAIL_AFTER_MISSES = {"mens": (0.52, 0.35, 0.24, 0.18, 0.13, 0.05), "womens": (0.53, 0.37, 0.24, 0.19, 0.14, 0.04),
                      "nba": (0.55, 0.36, 0.12), "wnba": (0.49, 0.34, 0.12)}
AVAIL_FIRST_POST = {"nba": (0.91, 0.84, 0.76), "wnba": (0.85, 0.76, 0.63)}


def _miss_probs(first_post: bool = False):
    from .config import LEAGUE
    if first_post and LEAGUE in AVAIL_FIRST_POST:
        return AVAIL_FIRST_POST[LEAGUE]
    return AVAIL_AFTER_MISSES.get(LEAGUE, AVAIL_AFTER_MISSES["mens"])


def _absence(P: np.ndarray, j: int, cap: int) -> np.ndarray:
    """Games each player has missed in a row before game j (0 = played game j-1), capped at ``cap``. Games before
    the first one count as played."""
    k = P.shape[1]
    streak = np.zeros(k, int)
    for m in range(1, cap + 1):
        if j - m < 0:
            break
        go = (streak == m - 1) & (P[j - m] <= 0)
        if not go.any():
            break
        streak[go] = m
    return streak


def _avail_from_streak(streak: np.ndarray, probs) -> np.ndarray:
    tab = np.r_[1.0, np.asarray(probs, float)]
    return tab[np.minimum(streak, len(probs))]


def _heuristic_avail_matrix(P: np.ndarray, first_post: int | None = None, full: np.ndarray | None = None) -> np.ndarray:
    """Row j = expected availability for game j using games < j only (rows 0..n). ``first_post``: index of the
    team's first postseason game (pros), where end-of-season rest no longer predicts absence. ``full``: which games have
    a full box score. The others are skipped, since they don't say who sat out."""
    n, k = P.shape
    full = np.ones(n, bool) if full is None else full
    Q = P[full]
    m = np.r_[0, np.cumsum(full)]       # full box scores before game j
    A = np.ones((n + 1, k))
    ever = np.vstack([np.zeros((1, k)), np.cumsum(Q, 0)]) > 0
    for j in range(n + 1):
        probs = _miss_probs(j == first_post)
        a = _avail_from_streak(_absence(Q, m[j], len(probs)), probs)
        A[j] = np.where(ever[m[j]], a, 0.0)
    return A


_NOPRI = (-3.0, -1.8, -1.2, np.nan, np.nan, None)


def _default_avail(P: np.ndarray, i: int) -> float:
    """Heuristic availability from recent participation when no injury info exists."""
    if P.shape[0] == 0:
        return 1.0
    played_ever = P[:, i].any()
    if not played_ever:
        return 0.0
    probs = _miss_probs()
    return float(_avail_from_streak(_absence(P[:, [i]], P.shape[0], len(probs)), probs)[0])


def newcomer_values(live: dict, season: int, priors: pd.DataFrame) -> dict:
    """The site's player values with college newcomers started where newcomers to teams like theirs have been
    (NEWCOMER_LINE; ``priors`` is player_priors). ``live`` is left as it is, for the forecasts."""
    p = priors[priors["season"] == season].drop_duplicates("pid", keep="last")
    show = pd.Series(p["show_v"].to_numpy(float), index=p["pid"].astype(int))
    out = {}
    for team, lp in live.items():
        out[team] = lp
        if "prior" not in lp:
            continue
        gap = (show.reindex(lp["pid"].astype(int)).to_numpy() - lp["prior"]).where(lp["pid"] < SYNTH_PID).fillna(0.0)
        if gap.abs().max() > 1e-9:
            gap = gap * (lp["minutes"] / lp["team_games"].clip(lower=1) / NEWCOMER_MPG).clip(upper=1)
            now = gap * lp["k"] / (lp["k"] + lp["minutes"])
            out[team] = lp.assign(prior=lp["prior"] + gap, prior_o=lp["prior_o"] + 0.6 * gap, prior_d=lp["prior_d"] + 0.4 * gap,
                                  value=lp["value"] + now, o_value=lp["o_value"] + 0.6 * now, d_value=lp["d_value"] + 0.4 * now)
    return out


def display_values(live: dict, season: int, ps: pd.DataFrame, conf: pd.DataFrame) -> dict:
    """The site's player values (men's): each player's prior, updated by this season's minutes at the lineup-fitted
    value (lineup_values.current_values) instead of box plus/minus, with the same prior weight. Players without a
    lineup value keep theirs. ``live`` is left as it is: forecasts and availability keep the box plus/minus values."""
    from . import lineup_values as LV
    lv = LV.current_values(season, ps, conf)
    if lv.empty:
        return live
    lv = lv.set_index("pid")
    out = {}
    for team, lp in live.items():
        if "prior" not in lp:
            out[team] = lp
            continue
        lp = lp.copy()
        lo = lv["l_obpm"].reindex(lp["pid"].astype(int)).to_numpy(float)
        ld = lv["l_dbpm"].reindex(lp["pid"].astype(int)).to_numpy(float)
        ok = np.isfinite(lo) & np.isfinite(ld) & np.isfinite(lp["prior"].to_numpy(float))
        m, k = lp["minutes"].to_numpy(float), lp["k"].to_numpy(float)
        o = (lp["prior_o"].to_numpy(float) * k + m * lo) / (k + m)
        d = (lp["prior_d"].to_numpy(float) * k + m * ld) / (k + m)
        v = (lp["prior"].to_numpy(float) * k + m * (lo + ld)) / (k + m)
        lp["o_value"] = np.where(ok, o, lp["o_value"])
        lp["d_value"] = np.where(ok, d, lp["d_value"])
        lp["value"] = np.where(ok, v, lp["value"])
        out[team] = lp
    return out
