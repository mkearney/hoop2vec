"""NBA prospect models: who gets drafted (and how high), and who succeeds in the NBA.

Data (free, public):
* barttorvik.com player-season tables, 2008 onward: box-score rates, Torvik BPM/PORPAG, shot locations,
  recruiting score, height, role, and date of birth.
* basketball-reference.com: draft results (the draft label), and advanced tables, one page per NBA season, with minutes,
  Win Shares, BPM and VORP (the NBA-success label), matched to college players by draft pick, name, timing, and birthday.

Labels
* drafted / pick: the pick a player went at in the draft right after a season ("drafted this June"). Every other season
  of a future pick is "not drafted this year".
* NBA outcome: the player's first four NBA seasons after leaving college: minutes, Win Shares, VORP, BPM. A player
  counts as an **NBA success** if the player averaged rotation-level production: 4-year Win Shares >= SUCCESS_WS.
  A player who never reaches the NBA has an outcome of zero.

Everything a model sees is knowable at the time: rates through that season, age on draft day, team strength,
recruiting, the previous season. The current season (still in progress) is shrunk toward last season and the
population average, the same way for training and live rows.
"""
from __future__ import annotations

import datetime as dt
import json

import numpy as np
import pandas as pd

from . import history
from .config import ARTIFACTS, PRO, PROC, WOMENS, current_season
from .sources.injuries import norm_name

if WOMENS:
    # WNBA: 3-round draft in April, rookie season the same calendar year; 40-44 game seasons (so smaller Win Shares)
    FIRST, PRO_FIRST = 2019, 2018   # college data (ESPN box scores) / first WNBA season fetched
    WINDOW, OFFSET = 3, 0           # outcome = WNBA seasons S..S+2 after a final college season S
    OUTCOME_LAG = 1                 # the WNBA season of year Y starts after the April draft of year Y
    SUCCESS_WS, STAR_WS = 2.5, 5.0  # 3-year WNBA Win Shares: a rotation player (~top 15% of picks) / a star-level start
    THRESHOLDS = (4, 15, 30, 45)    # top 4, then one, two, and three rounds of a 15-team league (12 teams through 2024)
    FIRST_ROUND = 15
else:
    FIRST, PRO_FIRST = 2008, 2009
    WINDOW, OFFSET = 4, 1           # outcome = NBA seasons S+1..S+4 after a final college season S
    OUTCOME_LAG = 0                 # the NBA season that ends in June of year Y is over by the draft of year Y
    SUCCESS_WS = 8.0                # 4-year Win Shares: an established NBA rotation player
    STAR_WS = 20.0                  # 4-year Win Shares: a starter-plus / star-level start
    THRESHOLDS = (5, 14, 30, 60)
    FIRST_ROUND = 30
HT_RANGE = (60, 84) if WOMENS else (66, 91)  # believable heights, in inches
MIN_TRAIN_SUCCESS = 10  # backtest: a class is scored only when its training classes hold at least this many successes
K_TOP, K_LOT, K_3, K_ALL = (f"p{k}" for k in THRESHOLDS)  # column names of the cumulative draft probabilities
K_FR = f"p{FIRST_ROUND}"
ROLES = ["Pure PG", "Scoring PG", "Combo G", "Wing G", "Wing F", "Stretch 4", "PF/C", "C"]
GUARDS, CENTERS = ROLES[:4], ROLES[6:]
USUAL_AGE = {1: 19.8, 2: 20.9, 3: 22.0, 4: 23.1}  # on draft day, by class (2011-21, when most birthdays were known)
CLS_N = {"Fr": 1, "So": 2, "Jr": 3, "Sr": 4}
PRIOR_PREV_MIN = 400.0    # last season's weight (minutes) in this season's shrunk rates
PRIOR_POP_MIN = 150.0     # population mean's weight (minutes)

RATES = ["ortg", "usg", "efg", "ts", "orb_pct", "drb_pct", "ast_pct", "to_pct", "blk_pct", "stl_pct", "ftr", "pfr",
         "bpm", "obpm", "dbpm", "gbpm", "porpag", "dporpag", "drtg", "ft_pct", "tp_pct", "tpa40", "pts40", "rim_rate",
         "rim_pct", "mid_rate", "dunk40", "ast_tov"]
FEATURES = (["age", "ht", "cls_n", "rec", "has_rec", "n_seasons", "min_pct", "mpg", "team_em", "conf_em"]
            + [f"r_{c}" for c in RATES] + ["prev_bpm", "d_bpm"] + [f"role_{r}" for r in ROLES])
if WOMENS:  # no free birth dates for women's college players, and recruiting ranks didn't help (research/player_review.md)
    FEATURES = [c for c in FEATURES if c not in ("age", "rec", "has_rec", "r_ortg", "r_drtg", "r_gbpm", "r_porpag",
                                                 "r_dporpag", "r_dunk40")]  # nor Torvik-only ratings
    # ESPN lists nearly everyone as a guard, a forward, or a center. As eight roles, the few odd listings ("Wing G" was
    # one player) sat 100+ standard deviations out and threw the pro projections off.
    FEATURES = [c for c in FEATURES if not c.startswith("role_")] + ["guard", "center"]


# ------------------------------------------------------------------ data


def draft_value(df):
    """Projected draft order: the probability-weighted value of where a player lands, on a steep pick-value curve
    (pick 1 = 1, pick 5 ~ .5, pick 14 ~ .2, last pick ~ .05, undrafted = 0; scaled to the draft's length).
    Unlike draft_score (the plain sum of the cumulative tier probabilities, kept for the backtests), it puts the
    likeliest high picks first. app.js computes the same thing for older prospects.json files."""
    import numpy as np
    s = 4 * THRESHOLDS[-1] / 60
    val = lambda k: 1 / (1 + (k - 1) / s)  # noqa: E731
    out, lo, prev = np.zeros(len(df)), 0, 0
    for t in THRESHOLDS:
        c = df[f"p{t}"].to_numpy()
        out += (c - prev) * np.mean([val(k) for k in range(lo + 1, t + 1)])
        lo, prev = t, c
    return out


def college(seasons=None, refresh_current: bool = False) -> pd.DataFrame:
    """Torvik player-season tables: committed history for completed seasons + live file for the current one.
    Women's: the same columns built from ESPN box scores. Draft picks come from the real draft results."""
    from .sources import torvik
    cur = current_season()
    seasons = seasons or list(range(FIRST, cur + 1))
    if WOMENS:
        from .espn_data import college_players
        return attach_picks(join_split_ids(college_players(seasons)), drafts())
    frames = []
    hist = pd.read_parquet(history.path("college_players")) if history.path("college_players").exists() else None
    for s in seasons:
        if hist is not None and s < cur and (hist["season"] == s).any():
            frames.append(hist[hist["season"] == s])
            continue
        try:
            d = torvik.player_seasons_full(s, refresh=refresh_current if s >= cur else False)
            frames.append(d)
            if s >= cur:  # keep a committed snapshot for runs that can't reach Torvik
                history._w(d.astype({c: "string" for c in d.columns if d[c].dtype == object}),
                           history.path("snap_college_players", s))
        except Exception as e:  # current season unreachable: use the snapshot if there is one
            snap = history.path("snap_college_players", s)
            if snap.exists():
                frames.append(pd.read_parquet(snap))
            else:
                print("college players", s, e)
    c = pd.concat(frames, ignore_index=True)
    c["pid"] = pd.to_numeric(c["pid"], errors="coerce")
    c = c.dropna(subset=["pid"]).drop_duplicates(["season", "pid"], keep="last")
    c["pid"] = c["pid"].astype(int)
    for col in c.columns:
        if col not in ("player", "team", "conf", "cls", "ht", "role", "dob"):
            c[col] = pd.to_numeric(c[col], errors="coerce")
    # a few seasons come without per-game stats: a player's share of the team's minutes is out of 40 a game
    c["mpg"] = c["mpg"].fillna(0.4 * c["min_pct"])
    return attach_picks(join_split_ids(c), drafts())


def join_split_ids(c: pd.DataFrame) -> pd.DataFrame:
    """Put a returning player's seasons back under one id (the newer one). Now and then the source starts a new id for a
    player it already has, which cut the player off from earlier seasons. Same name, back within two seasons, at the
    same team or with the same birthday, and in a class that fits: that's one player."""
    s = c.assign(nk=c["player"].map(_nk), born=birthdays(c), n=c["cls"].map(CLS_N)).sort_values("season")
    s = s[["pid", "season", "team", "nk", "born", "n"]]
    m = s.drop_duplicates("pid", keep="last").merge(s.drop_duplicates("pid"), on="nk", suffixes=("", "_2"))
    gap = m["season_2"] - m["season"]
    m = m[(m["pid"] != m["pid_2"]) & gap.between(1, 2) & (m["n_2"] - m["n"]).between(0, gap)
          & ((m["team"] == m["team_2"]) | (m["born"] == m["born_2"]))]
    m = m.sort_values("season_2").drop_duplicates("pid").drop_duplicates("pid_2")
    newer = dict(zip(m["pid"], m["pid_2"]))
    for a in list(newer):  # three ids in a row: follow them to the last one
        while newer[a] in newer:
            newer[a] = newer[newer[a]]
    return c.assign(pid=c["pid"].replace(newer))


def nba_seasons() -> pd.DataFrame:
    """Pro seasons (NBA, or WNBA for the women's site) from basketball-reference (committed history)."""
    p = history.path("nba_seasons")
    if p.exists():
        n = pd.read_parquet(p)
    else:
        from .sources import bbref
        fetch = bbref.wnba_season if WOMENS else bbref.season_table
        n = pd.concat([fetch(s) for s in range(PRO_FIRST, current_season())], ignore_index=True)
    for c in ("age", "vorp", "bpm"):
        if c not in n:
            n[c] = np.nan
    return n


def drafts() -> pd.DataFrame:
    """Real draft results (year, pick, name, bbref_id, college): the committed file, plus any draft since."""
    from .sources import bbref
    p = history.path("wnba_drafts" if WOMENS else "nba_drafts")
    out = [pd.read_parquet(p)] if p.exists() else []
    have = set(out[0]["year"]) if out else set()
    for y in range(FIRST, current_season()):
        if y not in have:
            try:
                out.append((bbref.wnba_draft if WOMENS else bbref.nba_draft)(y))
            except Exception as e:  # attach_picks falls back on the source's own picks
                print("draft", y, e)
    return pd.concat(out, ignore_index=True)


def pro_players() -> pd.DataFrame | None:
    """The NBA player index: every player's real first season, birthday, and colleges (men's only)."""
    p = history.path("nba_players")
    return pd.read_parquet(p) if p.exists() else None


COLLEGE_ALIAS = {"unc": "north carolina", "uconn": "connecticut", "pitt": "pittsburgh", "ole miss": "mississippi",
                 "iupui": "iu indianapolis", "umass": "massachusetts", "central florida": "ucf"}


def _college_key(name) -> str:
    """One word to match a school on across sources ("Ohio State" and "Ohio St." are both "ohio")."""
    k = norm_name(str(name))
    k = COLLEGE_ALIAS.get(k, k)
    return k.removeprefix("university of ").removeprefix("the ").split(" ")[0]


def attach_picks(c: pd.DataFrame, dr: pd.DataFrame) -> pd.DataFrame:
    """Each college player's real draft pick and draft year (on every season of the player), and the drafted players' pro
    ids (attrs["link"]). Players match on name and college, then on last name and college ("Zee" for "Lazaria"), then
    on name alone. The source's own pick can stand in for the college. A draft can come up to two years after the last
    college season."""
    c = c.copy()
    src = pd.to_numeric(c["pick"], errors="coerce").groupby(c["pid"]).transform("max")
    s = pd.DataFrame({"pid": c["pid"], "season": c["season"], "ck": c["team"].map(_college_key), "src": src,
                      "nk": c["player"].map(_nk)})
    s["ln"] = s["nk"].str.split().str[-1]
    d = dr.assign(nk=dr["name"].map(_nk), dk=dr["college"].fillna("").map(_college_key))
    d["ln"] = d["nk"].str.split().str[-1]

    def pairs(on):
        m = s.merge(d, on=on, suffixes=("", "_d"))
        m["gap"] = m["year"] - m["season"]
        m = m.assign(ok=(m["ck"] == m["dk"]) | (m["src"] == m["pick"]))[m["gap"].between(0, 2)]
        return m.sort_values(["season", "ok"]).drop_duplicates(["pid", "year"], keep="last")

    name, last = pairs("nk"), pairs("ln")
    last = last[last["ok"] & (last["gap"] == 0)]
    last = last[(last["src"] == last["pick"]) | ~last.duplicated(["year", "pick"], keep=False)]
    now = name["gap"] == 0
    m = pd.concat([name[now & name["ok"]], last, name[now], name[~now & (name["ok"] | (name["dk"] == ""))]])
    m = m.drop_duplicates(["year", "pick"]).drop_duplicates("pid")
    by = m.set_index("pid")
    year, pick = c["pid"].map(by["year"]), c["pid"].map(by["pick"]).astype(float)
    # a draft we couldn't fetch: the source's pick, in the draft after the player's last season
    end = c.groupby("pid")["season"].transform("max")
    gone = src.notna() & year.isna() & (end < current_season()) & ~end.isin(set(dr["year"]))
    c["pick"], c["draft_year"] = pick.where(~gone, src), year.where(~gone, end).astype(float)
    c.attrs["link"] = m[["pid", "bbref_id"]].dropna()
    return c


HIST_COLS = ["season", "pid", "player", "team", "conf", "cls", "ht", "role", "dob", "pick", "rec_rank", "gp", "mpg",
             "min_pct", "ortg", "usg", "efg", "ts", "orb_pct", "drb_pct", "ast_pct", "to_pct", "blk_pct", "stl_pct", "ftr",
             "pfr", "bpm", "obpm", "dbpm", "gbpm", "porpag", "dporpag", "drtg", "ast_tov", "ftm", "fta", "tpm", "tpa",
             "twopa", "rim_m", "rim_a", "mid_a", "dunk_m", "pts_pg", "trb_pg", "ast_pg", "stl_pg", "blk_pg"]


def save_history(col: pd.DataFrame, nba: pd.DataFrame):
    """Compact committed copies (completed seasons only)."""
    keep = col[col["season"] < current_season()].copy()
    keep = keep[[c for c in keep.columns if c in HIST_COLS]]
    for c in keep.columns:
        if keep[c].dtype == "float64":
            keep[c] = keep[c].astype("float32")
        elif keep[c].dtype == object:
            keep[c] = keep[c].astype("string")
    history._w(keep, history.path("college_players"))
    history._w(nba, history.path("nba_seasons"))


def _inches(s):
    try:
        a, b = str(s).split("-")
        v = int(a) * 12 + int(b)
        return float(v) if HT_RANGE[0] <= v <= HT_RANGE[1] else np.nan
    except ValueError:
        return np.nan


def draft_age(season: pd.Series, born: pd.Series) -> pd.Series:
    """Age on draft day (June 25)."""
    return (pd.to_datetime(season.astype(str) + "-06-25") - born).dt.days / 365.25


def birthdays(c: pd.DataFrame) -> pd.Series:
    """Each row's date of birth, blank where the source doesn't have a real one. It fills in October 15 when it doesn't
    know (70 percent of players in 2026-27), and has a few that can't be right, like a senior who's 19 on draft day."""
    born = pd.to_datetime(c["dob"], errors="coerce")
    age = draft_age(c["season"], born)
    n = c["cls"].map(CLS_N).astype(float).fillna(1)
    return born.mask((born.dt.month.eq(10) & born.dt.day.eq(15)) | (age < 16.75 + n) | (age > 35))


# ------------------------------------------------------------------ NBA matching + outcomes
def _nk(s) -> str:
    return norm_name(str(s).replace(",", " "))


def match_nba(col: pd.DataFrame, nba: pd.DataFrame, who: pd.DataFrame | None = None) -> pd.DataFrame:
    """College pid -> basketball-reference id, one-to-one.

    Drafted players link through the draft page (attach_picks). Everyone else: the same name, or the same last name and
    first initial at the same college ("Ish" for "Ishmael" Smith), an NBA debut 1-5 seasons after the last college
    season, and matching ages. ``who`` (pro_players) has every NBA player's real first season, birthday, and colleges.
    Without it, NBA players already in the first season of our NBA data can't be told apart from debuts, so they're
    never matched."""
    if "dob" not in col:
        col = col.assign(dob=None)
    s = col.assign(born=birthdays(col)).sort_values("season")
    car = s.groupby("pid").agg(name=("player", "last"), last=("season", "max"), born=("born", "last"), cls=("cls", "last"),
                               team=("team", "last"))
    car["nk"] = car["name"].map(_nk)
    deb = nba.sort_values("season").groupby("bbref_id").agg(name=("name", "first"), debut=("season", "min"),
                                                            age=("age", "first"))
    who = who if who is not None else pd.DataFrame(columns=["bbref_id", "first", "born", "colleges"])
    deb = deb.join(who.drop_duplicates("bbref_id").set_index("bbref_id")[["first", "born", "colleges"]], rsuffix="_n")
    deb = deb[(deb["debut"] > nba["season"].min()) | (deb["first"] == deb["debut"])]
    deb["nk"] = deb["name"].map(_nk)
    for d in (car, deb):
        d["key"] = d["nk"].str.split().str[-1] + "|" + d["nk"].str[:1]
    deb["schools"] = deb["colleges"].fillna("").map(lambda x: {_college_key(t) for t in x.split("|") if t})

    used_p, used_b, out = set(), set(), []

    def take(rows):
        for r in rows.itertuples():
            if r.pid not in used_p and r.bbref_id not in used_b:
                used_p.add(r.pid); used_b.add(r.bbref_id)
                out.append((r.pid, r.bbref_id))

    take(getattr(col, "attrs", {}).get("link", pd.DataFrame(columns=["pid", "bbref_id"])))

    def candidates(key):
        pr = car.reset_index().merge(deb.reset_index(), on=key, suffixes=("", "_n"))
        pr["gap"] = pr["debut"] - pr["last"]
        pr = pr[(pr["gap"] >= OFFSET) & (pr["gap"] <= OFFSET + WINDOW)]
        # ages: birthdays within a year (the source has a few typos), or the league's listed age on February 1
        feb1 = np.floor(draft_age(pr["debut"], pr["born"]) - 0.4)
        off = ((pr["born"] - pd.to_datetime(pr["born_n"])).dt.days.abs() / 365.25).fillna((feb1 - pr["age"]).abs())
        # no real birthday in the college data: the age the player would have been is within three years of the class's usual
        usual = pr["cls"].map(CLS_N).astype(float).map(USUAL_AGE)
        off = off.fillna(((draft_age(pr["last"], pd.to_datetime(pr["born_n"])) - usual).abs() - 2).clip(lower=0))
        pr = pr[off.fillna(0) <= 1]
        return pr.assign(school=[_college_key(t) in c for t, c in zip(pr["team"], pr["schools"])])

    take(candidates("nk").sort_values(["school", "gap"], ascending=[False, True]))
    p2 = candidates("key")
    p2 = p2[p2["school"] & ~p2["pid"].isin(used_p) & ~p2["bbref_id"].isin(used_b)]
    take(p2[~p2["pid"].duplicated(keep=False) & ~p2["bbref_id"].duplicated(keep=False)])
    return pd.DataFrame(out, columns=["pid", "bbref_id"])


def outcomes(col: pd.DataFrame, nba: pd.DataFrame, link: pd.DataFrame, who: pd.DataFrame | None = None) -> pd.DataFrame:
    """First WINDOW NBA seasons after leaving college, per pid (zeros if the player never played)."""
    last = col.groupby("pid")["season"].max().rename("last")
    o = link.merge(last, left_on="pid", right_index=True).merge(nba, on="bbref_id")
    o = o[(o["season"] >= o["last"] + OFFSET) & (o["season"] < o["last"] + OFFSET + WINDOW)]
    o["bpm_x_mp"] = o["bpm"] * o["mp"]
    g = o.groupby("pid").agg(nba_seasons=("season", "nunique"), nba_mp=("mp", "sum"), nba_ws=("ws", "sum"),
                             nba_vorp=("vorp", "sum"), bpm_x_mp=("bpm_x_mp", "sum"), nba_g=("g", "sum"))
    g["nba_bpm"] = g["bpm_x_mp"] / g["nba_mp"].clip(lower=1)
    g = g.drop(columns="bpm_x_mp")
    out = pd.DataFrame(index=last.index).join(g).join(link.set_index("pid"))
    for c in ("nba_seasons", "nba_mp", "nba_ws", "nba_vorp", "nba_g"):
        out[c] = out[c].fillna(0.0)
    out["last"] = last
    # complete outcome window, and a class whose debuts we can tell apart from veterans (see match_nba)
    start = nba["season"].min() - OFFSET + (who is None)
    out["mature"] = (out["last"] + OFFSET + WINDOW - 1 <= nba["season"].max()) & (out["last"] >= start)
    out["success"] = out["nba_ws"] >= SUCCESS_WS
    out["star"] = out["nba_ws"] >= STAR_WS
    return out


# ------------------------------------------------------------------ features
def team_context(seasons) -> pd.DataFrame:
    from .features import conferences
    c = conferences(seasons)
    if WOMENS:  # no T-Rank: our own adjusted efficiency margin, as of each team's last game of the season
        sn = pd.read_parquet(PROC / "snapshots.parquet").sort_values("snap")
        em = sn.groupby(["season", "team"])["adjem"].last().rename("team_em").reset_index()
        c = c.drop(columns=["team_em"], errors="ignore").merge(em, on=["season", "team"], how="left")
    else:
        c = c.assign(team_em=c["t_adjoe"] - c["t_adjde"])
    c["conf_em"] = c.groupby(["season", "conf"])["team_em"].transform("mean")
    return c[["season", "team", "team_em", "conf_em"]].drop_duplicates(["season", "team"])


def _raw_rates(c: pd.DataFrame) -> pd.DataFrame:
    mins = (c["mpg"] * c["gp"]).clip(lower=1)
    fga = (c["twopa"] + c["tpa"]).clip(lower=1)
    r = pd.DataFrame(index=c.index)
    for k in ("ortg", "usg", "efg", "ts", "orb_pct", "drb_pct", "ast_pct", "to_pct", "blk_pct", "stl_pct", "ftr", "pfr",
              "bpm", "obpm", "dbpm", "gbpm", "porpag", "dporpag", "drtg", "ast_tov"):
        r[k] = c[k]
    r["ft_pct"] = c["ftm"] / c["fta"].where(c["fta"] > 0)
    r["tp_pct"] = c["tpm"] / c["tpa"].where(c["tpa"] > 0)
    r["tpa40"] = 40 * c["tpa"] / mins
    r["pts40"] = 40 * c["pts_pg"] * c["gp"] / mins
    r["rim_rate"] = c["rim_a"] / fga
    r["rim_pct"] = c["rim_m"] / c["rim_a"].where(c["rim_a"] > 0)
    r["mid_rate"] = c["mid_a"] / fga
    r["dunk40"] = 40 * c["dunk_m"] / mins
    r["minutes"] = mins
    return r.replace([np.inf, -np.inf], np.nan)


def features(col: pd.DataFrame) -> pd.DataFrame:
    """One row per player-season with leak-free features (rates shrunk toward the last season played + population)."""
    c = col.sort_values(["pid", "season"]).reset_index(drop=True)
    c = c[c["gp"].fillna(0) > 0].reset_index(drop=True)
    raw = _raw_rates(c)
    # A rate a whole season has no data for stays missing, so the models impute it: Torvik has no shot locations
    # before 2010, and ESPN-built seasons without play-by-play sum their shot zones to zero. Read as numbers, those
    # seasons said nobody ever shot at the rim, from mid-range, or dunked.
    have = (raw[RATES].notna() & raw[RATES].ne(0)).groupby(c["season"]).transform("any")
    raw[RATES] = raw[RATES].where(have)
    m = raw["minutes"].to_numpy()
    has_prev = c["pid"].shift(1) == c["pid"]  # the last season they played, even if they sat one out since
    pop = raw.groupby(c["season"])[RATES].transform("mean")  # this season's population average (prior)
    X = pd.DataFrame(index=c.index)
    w_prev = np.where(has_prev, np.minimum(raw["minutes"].shift(1).fillna(0), PRIOR_PREV_MIN), 0.0)
    for k in RATES:
        cur = raw[k].to_numpy(float)
        prv = raw[k].shift(1).to_numpy(float)
        pv = pop[k].to_numpy(float)
        w_pop = np.where(np.isnan(pv), 0.0, PRIOR_POP_MIN)
        num = np.nan_to_num(cur) * np.where(np.isnan(cur), 0, m) + np.nan_to_num(prv) * np.where(np.isnan(prv), 0, w_prev) \
            + np.nan_to_num(pv) * w_pop
        den = np.where(np.isnan(cur), 0, m) + np.where(np.isnan(prv), 0, w_prev) + w_pop
        X[f"r_{k}"] = np.where(den > 0, num / np.where(den > 0, den, 1.0), np.nan)  # no data at all: missing
    X["ht"] = c["ht"].map(_inches)
    X["cls_n"] = c["cls"].map(CLS_N)
    age = draft_age(c["season"], birthdays(c))
    X["age"] = age.fillna(X["cls_n"].map(USUAL_AGE))  # an unknown age is the usual one for the class
    X["rec"] = c["rec_rank"].fillna(0.0)
    X["has_rec"] = c["rec_rank"].notna().astype(float)
    X["n_seasons"] = c.groupby("pid").cumcount() + 1
    # players already in school when the data starts have the seasons their class says they do
    opening = c.groupby("pid")["season"].transform("min") == c["season"].min()
    X["n_seasons"] += (X["cls_n"].groupby(c["pid"]).transform("first") - 1).where(opening, 0).fillna(0)
    X["min_pct"], X["mpg"] = c["min_pct"], c["mpg"]
    X["prev_bpm"] = np.where(has_prev, X["r_bpm"].shift(1), np.nan)  # shrunk too: raw, two minutes of play could say 200
    X["d_bpm"] = X["r_bpm"] - X["prev_bpm"]
    listed = c["role"].notna().groupby(c["season"]).transform("any")  # no roles at all before 2010
    for r in ROLES:
        X[f"role_{r}"] = (c["role"] == r).astype(float).where(listed)
    X["guard"], X["center"] = c["role"].isin(GUARDS).astype(float), c["role"].isin(CENTERS).astype(float)
    ctx = team_context(sorted(c["season"].unique()))
    X = X.join(c[["season", "team"]].merge(ctx, on=["season", "team"], how="left")[["team_em", "conf_em"]])
    meta = c[["season", "pid", "player", "team", "conf", "cls", "ht", "role", "dob", "pick", "draft_year", "gp",
              "pts_pg", "trb_pg", "ast_pg", "stl_pg", "blk_pg", "bpm", "obpm", "dbpm", "usg", "ts", "ortg", "ast_pct",
              "to_pct", "blk_pct", "stl_pct", "orb_pct", "drb_pct", "rec_rank", "tpm", "tpa"]].rename(
        columns={"ht": "ht_str", "usg": "usg_raw", "ts": "ts_raw", "bpm": "bpm_raw"}).assign(age_known=age.notna())
    return pd.concat([meta, X[FEATURES]], axis=1)


def build_table(refresh_current: bool = False):
    """Features + labels for every player-season 2008..now."""
    col = college(refresh_current=refresh_current)
    nba, who = nba_seasons(), pro_players()
    done = col[col["season"] < current_season()]
    done.attrs = col.attrs
    link = match_nba(done, nba, who)
    out = outcomes(col, nba, link, who)  # this season too: someone back in college after years away isn't done
    T = features(col)
    last = col.groupby("pid")["season"].max()
    T["final"] = (T["season"] == T["pid"].map(last)) & (T["season"] < current_season())
    T["drafted"] = T["season"] == T["draft_year"]
    T["pick_now"] = np.where(T["drafted"], T["pick"], np.nan)
    o = out.reindex(T["pid"])
    for c in ("nba_seasons", "nba_mp", "nba_ws", "nba_vorp", "nba_bpm", "nba_g", "success", "star", "mature", "bbref_id"):
        T[c] = o[c].to_numpy()
    T["last"] = T["pid"].map(last)
    for c in ("age", "rec", "has_rec"):  # not modeled for women, kept as empty columns
        if c not in T:
            T[c] = np.nan
    return T, col, nba, link


# ------------------------------------------------------------------ models
CAP = 4.0                         # linear models: an input counts up to this many standard deviations from average
TREE_FITS = 1 if WOMENS else 5    # boosted fits averaged per tier, each with its own draw of the unknown ages
USUAL = 10                        # drafts that say how many college players usually go in each tier


def _trees():
    """100 boosted trees. Left to stop on their own, they watched a random tenth of the rows, with about seven top-five
    picks in it, and quit anywhere from 58 to 107 trees in."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_iter=100, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40,
                                          l2_regularization=1.0, early_stopping=False, random_state=0)


def linear(est):
    """``est`` on blanks filled with the median and inputs in standard deviations from average, capped at CAP."""
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import FunctionTransformer, StandardScaler
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True), StandardScaler(),
                         FunctionTransformer(np.clip, kw_args={"a_min": -CAP, "a_max": CAP}), est)


def _logistic(C):
    from sklearn.linear_model import LogisticRegression
    return linear(LogisticRegression(C=C, max_iter=4000))


# the "simple scout" baseline: recruiting + BPM + age (women's: class + BPM + height, with no ages to go on)
BASE_COLS = ["cls_n", "r_bpm", "ht"] if WOMENS else ["rec", "has_rec", "r_bpm", "age"]


def draft_rows(T):
    """Rows a draft model learns from: completed seasons with real playing time."""
    return T[(T["season"] < current_season()) & (T["mpg"].fillna(0) >= 5)]


def known_by(last, draft_year: int):
    """Whether a class that left college after season ``last`` had its whole pro outcome window played by the draft
    of ``draft_year``. A forward-chained test of the draft-year class may train only on those: the class that left a
    year earlier has no pro results yet, so its labels would come from seasons after the draft being scored."""
    return last + OFFSET + WINDOW - 1 + OUTCOME_LAG <= draft_year


def success_rows(T):
    """Rows the success model learns from: every season of players whose NBA outcome window is complete."""
    return T[T["mature"].fillna(False).astype(bool) & (T["mpg"].fillna(0) >= 5)]


def draft_sizes() -> pd.Series:
    """Picks in each draft. The WNBA's went from 36 to 45 as teams joined."""
    return drafts().groupby("year")["pick"].max()


def _spread_ages(D, seed):
    """Training rows with each unknown age drawn from the known ages in the same class. Left at the usual age, the trees
    could spot who's missing a birthday, and those are mostly players who went undrafted."""
    if WOMENS or D["age_known"].all():
        return D
    rng, age = np.random.default_rng(seed), D["age"].copy()
    for _, g in D.groupby("cls_n"):
        known = g.loc[g["age_known"], "age"].to_numpy()
        blank = g.index[~g["age_known"].to_numpy(bool)]
        if len(known):
            age.loc[blank] = rng.choice(known, len(blank))
    return D.assign(age=age)


def _add_up(z, n: float, least) -> np.ndarray:
    """Chances from the log-odds ``z``, all shifted by the same amount so they add up to ``n``. None is under ``least``,
    the player's chance in the tier above."""
    from scipy.optimize import brentq
    from scipy.special import expit
    p = lambda d: np.maximum(expit(z + d), least)  # noqa: E731
    return p(brentq(lambda d: p(d).sum() - n, -40, 40) if np.sum(least) < n < len(z) else 0.0)


class DraftModel:
    """Cumulative classifiers P(pick <= k this June) for k in THRESHOLDS; the board orders by expected draft value.

    "mix": boosted trees (TREE_FITS sets) and a ridge logistic regression on the same features, averaged in log-odds.
    Then each tier is shifted so a season's chances add up to the number of college players who usually go in it. Left
    alone they came in low: 38 top-five picks expected from 15 drafts that had 61. See research/player_review.md."""

    def __init__(self, kind="mix"):
        self.kind = kind

    def fit(self, D):
        n = pd.DataFrame({k: (D["pick_now"] <= k).groupby(D["season"]).sum() for k in THRESHOLDS}).tail(USUAL)
        self.usual = n.mean()
        size = draft_sizes().reindex(n.index)  # the last tier is everyone drafted, so it grows with the draft
        self.usual[THRESHOLDS[-1]] *= size.iloc[-1] / size.mean() if size.notna().all() else 1.0
        self.m = {}
        for k in THRESHOLDS:
            y = (D["pick_now"] <= k).to_numpy()
            if self.kind == "mix":
                self.m[k] = ([_trees().fit(_spread_ages(D, i)[FEATURES], y) for i in range(TREE_FITS)],
                             _logistic(0.5).fit(D[FEATURES], y))
            else:
                self.m[k] = _logistic(0.5).fit(D[BASE_COLS], y)
        return self

    def _log_odds(self, D, k):
        lo = lambda m, X: m.decision_function(X)  # noqa: E731
        if self.kind != "mix":
            return lo(self.m[k], D[BASE_COLS])
        trees, line = self.m[k]
        return (np.mean([lo(m, D[FEATURES]) for m in trees], axis=0) + lo(line, D[FEATURES])) / 2

    def predict(self, D) -> pd.DataFrame:
        """One season's players, all of them: the chances are scaled to add up over the whole class."""
        from scipy.special import expit
        out, prev = pd.DataFrame(index=D.index), np.zeros(len(D))
        for k in THRESHOLDS:  # cumulative probabilities must not decrease with k
            z = self._log_odds(D, k)
            out[f"p{k}"] = prev = _add_up(z, self.usual[k], prev) if self.kind == "mix" else np.maximum(expit(z), prev)
        out["draft_score"] = out[[f"p{k}" for k in THRESHOLDS]].sum(axis=1)
        return out


class SuccessModel:
    """P(NBA success), P(star start) and expected 4-year NBA Win Shares from college features only.

    Regularized GLMs on every feature (standardized): ridge logistic for the two probabilities, Poisson regression
    for Win Shares. With ~15-20 NBA successes per class, these beat gradient boosting out of sample (boosting
    overfits; see the backtest), and feeding them the draft model's projection added nothing."""

    def __init__(self, kind="glm", C=0.02 if WOMENS else 0.05):  # women: fewer successes -> more shrinkage (backtest-tuned)
        self.kind, self.C = kind, C

    def fit(self, D):
        from sklearn.linear_model import PoissonRegressor
        ys, yst = D["success"].astype(bool).to_numpy(), D["star"].astype(bool).to_numpy()
        if self.kind == "glm":
            self.cols = FEATURES
            self.s = _logistic(self.C).fit(D[self.cols], ys)
            self.st = _logistic(self.C).fit(D[self.cols], yst)
            self.r = linear(PoissonRegressor(alpha=0.5, max_iter=3000)).fit(D[self.cols], D["nba_ws"].clip(lower=0).to_numpy(float))
        else:  # baseline: recruiting + BPM + age
            self.cols = BASE_COLS
            self.s = _logistic(0.5).fit(D[self.cols], ys)
        return self

    def predict(self, D) -> pd.DataFrame:
        out = pd.DataFrame(index=D.index)
        out["p_success"] = self.s.predict_proba(D[self.cols])[:, 1]
        if self.kind == "glm":
            out["p_star"] = np.minimum(self.st.predict_proba(D[self.cols])[:, 1], out["p_success"])
            out["exp_ws"] = self.r.predict(D[self.cols])
        return out

    def coefficients(self) -> pd.Series:
        """What drives P(success): log-odds per standard deviation. Inputs that measure the same thing split its weight
        between them, so those are added up."""
        same = {f: label for label, fs in SAME.items() for f in fs}
        w = pd.Series(self.s[-1].coef_[0], index=self.cols)
        return w.groupby([same.get(f, LABELS.get(f, f)) for f in w.index]).sum().sort_values()


# ------------------------------------------------------------------ backtest
def _auc(y, s):
    from sklearn.metrics import roc_auc_score
    y = np.asarray(y, bool)
    return float(roc_auc_score(y, s)) if 0 < y.sum() < len(y) else np.nan


def _ll(y, p):
    p = np.clip(np.asarray(p, float), 1e-4, 1 - 1e-4)
    y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def backtest(T, first=None):
    """Forward-chained by draft year: train on seasons before Y, score season Y (draft) / players leaving in Y
    (success). Benchmarks: a recruiting+BPM+age logistic baseline, and for success the actual draft slot."""
    from scipy.stats import spearmanr
    first = first or (2021 if WOMENS else 2012)  # first test class (needs >= 2 earlier classes to train on)
    D = draft_rows(T)
    res_d, rows_d = [], []
    for Y in range(first, current_season()):
        tr, te = D[D["season"] < Y], D[D["season"] == Y]
        if te.empty or te["drafted"].sum() == 0:
            continue
        pm = DraftModel().fit(tr).predict(te)
        pb = DraftModel("logit").fit(tr).predict(te)
        g = te[["season", "pid", "player", "team", "pick_now", "drafted"]].join(pm).join(pb.add_prefix("base_"))
        rows_d.append(g)
        dr = g[g["drafted"]]
        rank_m = g["draft_score"].rank(ascending=False)
        rank_b = g["base_draft_score"].rank(ascending=False)
        res_d.append({"year": Y, "n_drafted": int(len(dr)),
                      "auc_drafted": _auc(g["drafted"], g[K_ALL]), "auc_drafted_base": _auc(g["drafted"], g["base_" + K_ALL]),
                      "ll_drafted": _ll(g["drafted"], g[K_ALL]), "ll_drafted_base": _ll(g["drafted"], g["base_" + K_ALL]),
                      "auc_lottery": _auc(g["pick_now"] <= THRESHOLDS[1], g[K_LOT]), "auc_lottery_base": _auc(g["pick_now"] <= THRESHOLDS[1], g["base_" + K_LOT]),
                      "spearman_pick": float(spearmanr(rank_m[dr.index], dr["pick_now"]).statistic),
                      "spearman_pick_base": float(spearmanr(rank_b[dr.index], dr["pick_now"]).statistic),
                      "top30_hits": int(g.sort_values("draft_score", ascending=False).head(FIRST_ROUND)["drafted"].sum()),
                      "top30_hits_base": int(g.sort_values("base_draft_score", ascending=False).head(FIRST_ROUND)["drafted"].sum())})
    S = success_rows(T)
    res_s, rows_s = [], []
    for Y in range(first, int(S["last"].max()) + 1):
        tr = S[known_by(S["last"], Y)]
        te = S[(S["last"] == Y) & (S["season"] == Y)]  # draft-time view: each player's final college season
        if te.empty or te["success"].sum() == 0 or tr["success"].sum() < MIN_TRAIN_SUCCESS:
            continue
        pm = SuccessModel("glm").fit(tr).predict(te)
        pb = SuccessModel("base").fit(tr).predict(te)
        g = te[["season", "pid", "player", "team", "pick_now", "drafted", "success", "star", "nba_ws", "nba_mp"]].join(pm) \
            .join(pb.add_prefix("base_"))
        rows_s.append(g)
        dr = g[g["drafted"]]
        res_s.append({"year": Y, "n": int(len(g)), "n_success": int(g["success"].sum()), "n_drafted": int(len(dr)),
                      "auc": _auc(g["success"], g["p_success"]), "auc_base": _auc(g["success"], g["base_p_success"]),
                      "ll": _ll(g["success"], g["p_success"]), "ll_base": _ll(g["success"], g["base_p_success"]),
                      "auc_drafted_model": _auc(dr["success"], dr["p_success"]),
                      "auc_drafted_pick": _auc(dr["success"], -dr["pick_now"]),
                      "spearman_ws_model": float(spearmanr(dr["exp_ws"], dr["nba_ws"]).statistic) if len(dr) > 5 else np.nan,
                      "spearman_ws_pick": float(spearmanr(-dr["pick_now"], dr["nba_ws"]).statistic) if len(dr) > 5 else np.nan})
    gs = pd.concat(rows_s) if rows_s else pd.DataFrame(columns=["season", "success", "drafted", "p_success"])
    return pd.DataFrame(res_d), pd.concat(rows_d), pd.DataFrame(res_s), gs


def summarize_backtest(rd, gd, rs, gs) -> dict:
    """Pooled metrics (all test years together) + per-year tables for the site."""
    from scipy.stats import spearmanr
    out = {"draft": {}, "success": {}}
    dr = gd[gd["drafted"]]
    rm = gd.groupby("season")["draft_score"].rank(ascending=False)
    rb = gd.groupby("season")["base_draft_score"].rank(ascending=False)
    out["draft"] = {
        "years": [int(gd["season"].min()), int(gd["season"].max())], "n_rows": int(len(gd)), "n_drafted": int(len(dr)),
        "first_round": FIRST_ROUND,  # how many of the board's top players top30_hits counts
        "model": {"auc_drafted": _auc(gd["drafted"], gd[K_ALL]), "auc_lottery": _auc(gd["pick_now"] <= THRESHOLDS[1], gd[K_LOT]),
                  "ll_drafted": _ll(gd["drafted"], gd[K_ALL]), "spearman_pick": float(spearmanr(rm[dr.index], dr["pick_now"]).statistic),
                  "top30_hits": float(rd["top30_hits"].mean())},
        "baseline": {"auc_drafted": _auc(gd["drafted"], gd["base_" + K_ALL]), "auc_lottery": _auc(gd["pick_now"] <= THRESHOLDS[1], gd["base_" + K_LOT]),
                     "ll_drafted": _ll(gd["drafted"], gd["base_" + K_ALL]), "spearman_pick": float(spearmanr(rb[dr.index], dr["pick_now"]).statistic),
                     "top30_hits": float(rd["top30_hits_base"].mean())},
        "per_year": rd.to_dict(orient="records"),
    }
    if gs.empty:  # no class has an honest training set yet (pro outcomes take three or four seasons to arrive)
        return out
    d2 = gs[gs["drafted"]]
    out["success"] = {
        "years": [int(gs["season"].min()), int(gs["season"].max())], "n": int(len(gs)), "n_success": int(gs["success"].sum()),
        "n_drafted": int(len(d2)), "success_ws": SUCCESS_WS, "star_ws": STAR_WS, "window": WINDOW,
        "model": {"auc_all": _auc(gs["success"], gs["p_success"]), "ll_all": _ll(gs["success"], gs["p_success"]),
                  "auc_drafted": _auc(d2["success"], d2["p_success"]),
                  "spearman_ws_drafted": float(spearmanr(d2["exp_ws"], d2["nba_ws"]).statistic)},
        "baseline": {"auc_all": _auc(gs["success"], gs["base_p_success"]), "ll_all": _ll(gs["success"], gs["base_p_success"]),
                     "auc_drafted": _auc(d2["success"], d2["base_p_success"])},
        "draft_slot": {"auc_drafted": _auc(d2["success"], -d2["pick_now"]),
                       "spearman_ws_drafted": float(spearmanr(-d2["pick_now"], d2["nba_ws"]).statistic)},
        "per_year": rs.to_dict(orient="records"),
    }
    # combined: does the model add to the draft slot? (logistic on both, pooled, forward-chained by year)
    from sklearn.linear_model import LogisticRegression
    p = np.full(len(d2), np.nan)
    d2 = d2.assign(lp=np.log(d2["pick_now"]), lm=np.log(d2["p_success"].clip(1e-4)))
    for Y in sorted(d2["season"].unique()):
        tr, te = d2[d2["season"] < Y], d2["season"] == Y
        if tr["season"].nunique() < 3:
            continue
        m = LogisticRegression().fit(tr[["lp", "lm"]], tr["success"].astype(bool))
        p[te.to_numpy()] = m.predict_proba(d2.loc[te, ["lp", "lm"]])[:, 1]
    ok = ~np.isnan(p)
    out["success"]["combined"] = {"auc_drafted": _auc(d2["success"].to_numpy()[ok], p[ok]),
                                  "slot_only_auc_same_games": _auc(d2["success"].to_numpy()[ok], -d2["pick_now"].to_numpy()[ok]),
                                  "model_only_auc_same_games": _auc(d2["success"].to_numpy()[ok], d2["p_success"].to_numpy()[ok])}
    return out


# ------------------------------------------------------------------ live board + site JSON
def _sanitize(x):
    """JSON-safe: numpy -> python, NaN/inf -> None, floats rounded."""
    if isinstance(x, dict):
        return {k: _sanitize(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_sanitize(v) for v in x]
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else round(float(x), 4)
    if x is pd.NA or x is pd.NaT:
        return None
    return x


LABELS = {
    "age": "Age on draft day", "ht": "Height", "cls_n": "Class", "rec": "Recruiting score", "has_rec": "Ranked recruit",
    "n_seasons": "College seasons", "min_pct": "Share of team minutes", "mpg": "Minutes per game",
    "team_em": "Team strength (adjusted margin)" if WOMENS else "Team strength (adjusted margin)", "conf_em": "Conference strength", "r_ortg": "Offensive rating",
    "r_usg": "Usage", "r_efg": "eFG%", "r_ts": "True shooting", "r_orb_pct": "Off. rebound rate", "r_drb_pct": "Def. rebound rate",
    "r_ast_pct": "Assist rate", "r_to_pct": "Turnover rate", "r_blk_pct": "Block rate", "r_stl_pct": "Steal rate",
    "r_ftr": "Free-throw rate", "r_pfr": "Fouls per 40", "r_bpm": "Box plus/minus", "r_obpm": "Offensive BPM",
    "r_dbpm": "Defensive BPM", "r_gbpm": "Game BPM", "r_porpag": "Points over replacement", "r_dporpag": "Def. points over replacement",
    "r_drtg": "Defensive rating", "r_ft_pct": "FT%", "r_tp_pct": "3P%", "r_tpa40": "3PA per 40", "r_pts40": "Points per 40",
    "r_rim_rate": "Rim attempt share", "r_rim_pct": "Rim FG%", "r_mid_rate": "Mid-range share", "r_dunk40": "Dunks per 40",
    "r_ast_tov": "Assist/turnover", "prev_bpm": "Last season's BPM", "d_bpm": "BPM improvement",
    **{f"role_{r}": f"Role: {r}" for r in ROLES}, "guard": "Guard", "center": "Center",
}
SAME = {"Age and class": ["age", "cls_n", "n_seasons"], "Minutes": ["min_pct", "mpg"], "Shooting efficiency": ["r_efg", "r_ts"],
        "Box plus/minus and its parts": ["r_bpm", "r_obpm", "r_dbpm", "r_gbpm", "r_porpag", "r_dporpag", "prev_bpm", "d_bpm"],
        "Team and conference strength": ["team_em", "conf_em"], "Recruiting": ["rec", "has_rec"]}
COMP_COLS = ["age", "ht", "r_bpm", "r_obpm", "r_dbpm", "r_usg", "r_ts", "r_ast_pct", "r_to_pct", "r_blk_pct", "r_stl_pct",
             "r_tpa40", "r_drb_pct", "r_orb_pct", "r_ftr", "rec"]
BT_PATH = ARTIFACTS / "prospects_backtest.json"


def comps(hist: pd.DataFrame, rows: pd.DataFrame, k: int = 3) -> list[list[dict]]:
    """Nearest drafted college players (final season, complete NBA outcome) in standardized feature space."""
    H = hist.dropna(subset=["age", "ht", "r_bpm"])
    mu, sd = H[COMP_COLS].mean(), H[COMP_COLS].std().replace(0, 1)
    A = ((H[COMP_COLS] - mu) / sd).fillna(0).to_numpy()
    B = ((rows[COMP_COLS] - mu) / sd).fillna(0).to_numpy()
    out = []
    for b in B:
        d = np.sqrt(((A - b) ** 2).sum(1))
        idx = np.argsort(d)[:k]
        out.append([{"name": H.iloc[i]["player"], "season": int(H.iloc[i]["season"]), "team": H.iloc[i]["team"],
                     "pick": int(H.iloc[i]["pick_now"]), "ws": round(float(H.iloc[i]["nba_ws"]), 1)} for i in idx])
    return out


def run_backtest(T) -> dict:
    """Forward-chained backtest + retrospectives; stored in artifacts (rerun in `backtest`/`all` modes)."""
    rd, gd, rs, gs = backtest(T)
    S = summarize_backtest(rd, gd, rs, gs)
    ly = int(gd["season"].max())
    last = gd[gd["season"] == ly].sort_values("draft_score", ascending=False).head(30)
    S["draft"]["last_draft"] = {"year": ly, "board": [
        {"rank": i + 1, "name": r.player, "team": r.team, K_FR: round(float(getattr(r, K_FR)), 3), "pick": None if pd.isna(r.pick_now) else int(r.pick_now)}
        for i, r in enumerate(last.itertuples())]}
    if not gs.empty:
        # calibration of P(success) (pooled forward predictions)
        bins = [0, 0.02, 0.05, 0.15, 0.3, 0.5, 1.01]
        cal = []
        for lo, hi in zip(bins[:-1], bins[1:]):
            m = (gs["p_success"] >= lo) & (gs["p_success"] < hi)
            if m.sum():
                cal.append({"lo": lo, "hi": min(hi, 1.0), "n": int(m.sum()), "pred": float(gs.loc[m, "p_success"].mean()),
                            "obs": float(gs.loc[m, "success"].mean())})
        S["success"]["calibration"] = cal
        # Platt map fitted on the out-of-sample predictions (applied to the live P(success); slope < 1 = less extreme)
        from sklearn.linear_model import LogisticRegression
        lg = np.log(gs["p_success"].clip(1e-5, 1 - 1e-5) / (1 - gs["p_success"].clip(1e-5, 1 - 1e-5))).to_numpy()[:, None]
        pc = LogisticRegression(C=1e6).fit(lg, gs["success"].astype(bool))
        S["success"]["platt"] = {"a": float(pc.intercept_[0]), "b": float(pc.coef_[0][0])}
        my = int(gs["season"].max())
        cls = gs[gs["season"] == my].sort_values("p_success", ascending=False).head(20)
        S["success"]["last_class"] = {"year": my, "board": [
            {"rank": i + 1, "name": r.player, "team": r.team, "p_success": round(float(r.p_success), 3),
             "pick": None if pd.isna(r.pick_now) else int(r.pick_now), "ws": round(float(r.nba_ws), 1), "success": bool(r.success)}
            for i, r in enumerate(cls.itertuples())]}
    try:
        from . import comps as CP
        col = college()
        nba = nba_seasons()
        done = col[col["season"] < current_season()]
        done.attrs = col.attrs
        v = CP.validate(T, nba, match_nba(done, nba, pro_players()), done.groupby("pid")["season"].max(),
                        ht_sd=CP.HT_SD)  # the raw-stat baseline doesn't use height either way
        S["comps"] = {"translation_r2": v["translation_r2"], "learned": v["comp_r2"]["learned"], "raw": v["comp_r2"]["raw"],
                      "n_players": v["n_players"], "classes": v["classes"], "labels": CP.DIM_LABELS,
                      "plays_like": v.get("plays_like"), "league_relative": True}
    except Exception as e:  # comps validation is informative only
        print("comps validation skipped:", e)
    BT_PATH.write_text(json.dumps(_sanitize(S), indent=1))
    from .model_cards import stamp
    stamp("prospects_backtest")
    return S


def publish(T, write_json, season=None, n_board=400, nba=None, link=None):
    """Fit the final models on all completed seasons and write docs/data/prospects.json."""
    season = season or current_season()
    D, S = draft_rows(T), success_rows(T)
    dm, sm = DraftModel().fit(D), SuccessModel("glm").fit(S)
    # everyone with real minutes who hasn't been drafted yet (a pick can go back to school, but not back in the draft)
    cur = T[(T["season"] == season) & (T["mpg"].fillna(0) >= 5) & T["draft_year"].isna()].copy()
    if cur.empty:
        return None
    cur = cur.join(dm.predict(cur)).join(sm.predict(cur))
    bt = json.loads(BT_PATH.read_text()) if BT_PATH.exists() else None
    platt = (bt or {}).get("success", {}).get("platt")
    if platt and platt["b"] <= 1:  # only ever soften: a slope > 1 fitted on a few dozen successes would sharpen noise
        z = np.log(cur["p_success"].clip(1e-5, 1 - 1e-5) / (1 - cur["p_success"].clip(1e-5, 1 - 1e-5)))
        cur["p_success"] = 1 / (1 + np.exp(-(platt["a"] + platt["b"] * z)))
        cur["p_star"] = np.minimum(cur["p_star"], cur["p_success"])
    cur["draft_value"] = draft_value(cur)
    cur["board"] = cur["draft_value"].rank(ascending=False, method="first").astype(int)
    cur["succ_rank"] = cur["p_success"].rank(ascending=False, method="first").astype(int)
    show = cur[(cur["board"] <= n_board) | (cur["succ_rank"] <= 200)].sort_values("board")
    hist = T[T["final"] & T["drafted"] & T["mature"].fillna(False).astype(bool)]
    from . import comps as CP
    nba = nba if nba is not None else nba_seasons()
    done = T[T["season"] < season]
    if link is None:
        link = T.drop_duplicates("pid")[["pid", "bbref_id"]].dropna()
    early, car = CP.nba_profiles(nba, link, done.groupby("pid")["season"].max())
    cp = CP.build(T, early, car, show, league_now=CP.league_avg(nba).iloc[-1])
    coef = sm.coefficients()
    players = []
    for (i, r), c in zip(show.iterrows(), cp):
        players.append({
            "pid": int(r.pid), "name": r.player, "team": r.team, "conf": r.conf, "cls": r.cls, "age": r.age if r.age_known else None, "ht": r.ht_str,
            "role": r.role if isinstance(r.role, str) else None, "rec": r.rec_rank, "g": r.gp, "mpg": r.mpg,
            "pts": r.pts_pg, "reb": r.trb_pg, "ast": r.ast_pg, "stl": r.stl_pg, "blk": r.blk_pg, "bpm": r.bpm_raw,
            "obpm": r.obpm, "dbpm": r.dbpm, "usg": r.usg_raw, "ts": r.ts_raw, "ast_pct": r.ast_pct, "to_pct": r.to_pct,
            "blk_pct": r.blk_pct, "stl_pct": r.stl_pct, "tp_pct": (100 * r.tpm / r.tpa) if r.tpa else None, "tpa": r.tpa / max(r.gp, 1),
            "board": int(r.board), "succ_rank": int(r.succ_rank), "draft_score": r.draft_score, "draft_value": r.draft_value, **{f"p{k}": r[f"p{k}"] for k in THRESHOLDS},
            "p_success": r.p_success, "p_star": r.p_star, "exp_ws": r.exp_ws, **c})
    hist_rates = {}
    tiers = list(zip((1,) + tuple(t + 1 for t in THRESHOLDS[:-1]), THRESHOLDS))
    for lo, hi in tiers:
        x = hist[hist["pick_now"].between(lo, hi)]
        hist_rates[f"{lo}-{hi}"] = {"n": int(len(x)), "success": float(x["success"].mean()), "star": float(x["star"].mean()),
                                    "median_ws": float(x["nba_ws"].median())}
    out = {"season": season, "draft_year": season, "n_players": int(len(cur)), "window": WINDOW, "pro": PRO,
           "womens": WOMENS, "thresholds": list(THRESHOLDS), "pro_first": PRO_FIRST, "pro_last": int(nba["season"].max()),
           "success_ws": SUCCESS_WS, "star_ws": STAR_WS, "train": {"draft_years": [int(D["season"].min()), int(D["season"].max())],
           "success_classes": [int(S["last"].min()), int(S["last"].max())], "n_draft_rows": int(len(D)), "n_success_rows": int(len(S))},
           "by_slot": hist_rates,
           "drivers": {"up": [{"f": k, "w": round(float(v), 3)} for k, v in coef.tail(6)[::-1].items()],
                       "down": [{"f": k, "w": round(float(v), 3)} for k, v in coef.head(6).items() if v < 0]},
           "backtest": bt, "players": players}
    out = _sanitize(out)
    write_json("prospects.json", out)
    return out


def update_history():
    """After an NBA season ends: refetch completed NBA seasons and refresh the committed college history."""
    from .sources import bbref
    fetch = bbref.wnba_season if WOMENS else bbref.season_table
    nba = pd.concat([fetch(s) for s in range(PRO_FIRST, current_season())], ignore_index=True)
    if WOMENS:
        history._w(pd.concat([bbref.wnba_draft(y) for y in range(FIRST, current_season())]), history.path("wnba_drafts"))
    else:
        history._w(pd.concat([bbref.nba_draft(y) for y in range(FIRST, current_season())]), history.path("nba_drafts"))
        history._w(bbref.nba_players(PRO_FIRST, refresh=True), history.path("nba_players"))
    save_history(college(), nba)
