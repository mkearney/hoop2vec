"""The NBA's own play-by-play for completed seasons, which fills the holes in ESPN's.

ESPN's feed for past seasons leaves things out. It's missing plays (about four a game in 2015-16), and in about 440 games
the score or the lineups come out wrong. The box scores are all zeros in every Bulls and Pelicans game from 2012-13 to
2017-18, about 1,020 of them. Team totals are wrong for two whole seasons: offensive rebounds in 2007-08, and turnovers
in 2017-18, which cost every game 13 possessions. The NBA's events are complete. Added up, they give a player's exact box
score line 99.8 percent of the time.

They come from a public archive of the league's stats site, two files a season (regular season and playoffs), kept in
data/nba/raw/nba_pbp/ and mirrored to S3 like every other download. The archive adds a season once it's over. It has
its own ids, so games are paired with ESPN's by the two teams and the final score, and players by their stat lines.

``build`` does a season once ``ingest`` has ESPN's tables (``python -m hoop2vec floor 2008-2026 --nba`` runs both):

- The floor table (floor.py), which win probability added is built from, is made over from the NBA's events. Games the
  archive doesn't have (the play-in, the in-season cup final) keep ESPN's.
- The box scores ESPN has wrong go to history/nba/box_fill.parquet, which is committed. ``fill`` copies them into the
  season's tables, so nothing downstream sees the zeros. The archive doesn't have the six play-in games of 2021, whose
  box scores are blank too, so theirs are added up from ESPN's plays (``feed``).
"""
from __future__ import annotations

import io
import re
import tarfile
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from ..config import HIST, PROC, RAW, USER_AGENT
from .pbp import clock_secs

ARCHIVE = "https://raw.githubusercontent.com/shufinskiy/nba_data/main/datasets/{}.tar.xz"
FOLDER = RAW / "nba_pbp"
FILL = HIST / "box_fill.parquet"
CDN = 2026         # from this season on, the archive's files come in a newer format
UNLISTED = 10**9   # added to the NBA's id for a player ESPN's box score leaves out
SLACK = 1          # how far off a team's total can be before it's replaced

TEAMS = {1610612737: 1, 1610612738: 2, 1610612751: 17, 1610612766: 30, 1610612741: 4, 1610612739: 5, 1610612742: 6,
         1610612743: 7, 1610612765: 8, 1610612744: 9, 1610612745: 10, 1610612754: 11, 1610612746: 12, 1610612747: 13,
         1610612763: 29, 1610612748: 14, 1610612749: 15, 1610612750: 16, 1610612740: 3, 1610612752: 18, 1610612760: 25,
         1610612753: 19, 1610612755: 20, 1610612756: 21, 1610612757: 22, 1610612758: 23, 1610612759: 24, 1610612761: 28,
         1610612762: 26, 1610612764: 27}      # the NBA's team ids -> ESPN's

STATS = ["pts", "fgm", "fga", "tpm", "tpa", "ftm", "fta", "oreb", "dreb", "ast", "tov", "stl", "blk", "pf"]

# the older format's event codes, and its foul codes that aren't technicals
WHAT = {1: "shot", 2: "shot", 3: "ft", 4: "reb", 5: "tov", 6: "foul", 7: "violation", 8: "sub", 9: "timeout", 10: "jump",
        11: "ejection"}
FOULS = {1: "Personal", 2: "Shooting", 3: "Loose Ball", 4: "Offensive", 5: "Inbound", 6: "Away from Play", 8: "Punching",
         9: "Clear Path", 10: "Double Personal", 14: "Flagrant", 15: "Flagrant", 26: "Offensive", 27: "Personal",
         28: "Personal Take", 29: "Shooting", 31: "Transition Take"}


# ------------------------------------------------------------------ the archive
def _read(name: str) -> pd.DataFrame:
    """One file of the archive, downloaded the first time."""
    f = FOLDER / f"{name}.tar.xz"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(urllib.request.Request(ARCHIVE.format(name), headers={"User-Agent": USER_AGENT}),
                                    timeout=120) as r:
            f.write_bytes(r.read())
    with tarfile.open(f, "r:xz") as t:
        return pd.read_csv(io.BytesIO(t.extractfile(f"{name}.csv").read()), low_memory=False)


def events(season: int) -> tuple[pd.DataFrame, dict]:
    """Every event of a season in order, the same shape for both formats, and the players' names. Columns: nba_id,
    playoffs, q, clock (seconds left in the period), what, team, p1, p2, three, made, and detail (the kind of foul, which
    free throw). Teams and players are the NBA's ids, 0 for nobody. ``p2`` is the passer on a make, the blocker on a
    miss, whoever stole the ball or drew the foul, and the player coming in on a substitution."""
    old = season < CDN
    out, who = [], {}
    for playoffs in (False, True):
        d = _read(f"{'nbastats' if old else 'cdnnba'}_{'po_' if playoffs else ''}{season - 1}")
        out.append((_stats if old else _cdn)(d).assign(playoffs=playoffs))
        for i, n in [(f"PLAYER{k}_ID", f"PLAYER{k}_NAME") for k in (1, 2, 3)] if old else [("personId", "playerNameI")]:
            x = d[[i, n]].dropna().drop_duplicates(i)
            who |= dict(zip(x[i].astype("int64"), x[n]))
    e = pd.concat(out, ignore_index=True)
    return e.astype({"nba_id": "int64", "q": int, "clock": float, "team": "int64", "p1": "int64", "p2": "int64"}), who


def _stats(d: pd.DataFrame) -> pd.DataFrame:
    d = d[d["EVENTMSGTYPE"].isin(WHAT)].drop_duplicates(["GAME_ID", "EVENTNUM"]).reset_index(drop=True)
    ids = {i: pd.to_numeric(d[f"PLAYER{i}_ID"], errors="coerce").fillna(0).astype("int64") for i in (1, 2, 3)}
    side = {i: pd.to_numeric(d[f"PLAYER{i}_TEAM_ID"], errors="coerce").fillna(0).astype("int64") for i in (1, 2, 3)}
    text = d["HOMEDESCRIPTION"].fillna("") + "|" + d["VISITORDESCRIPTION"].fillna("")
    code = d["EVENTMSGTYPE"]
    a_team = ids[1] > 10**9                                   # the team did it: a team rebound, a shot clock violation
    p2 = ids[2].where(code != 2, ids[3])                      # a miss names the blocker third
    p1 = ids[1].mask(a_team, 0).where(code != 10, ids[3])     # a jump ball names whoever got the tip third
    team = side[1].mask(a_team, ids[1]).where(code != 10, side[3].mask(side[3] == 0, ids[3]))
    n = text.str.extract(r"(\d) of (\d)")
    ft = text.str.extract(r"Free Throw (Technical|Flagrant|Clear Path)", expand=False).fillna("")
    detail = np.select([code == 3, code == 6], [ft + " " + (n[0] + " of " + n[1]).fillna(""),
                                                d["EVENTMSGACTIONTYPE"].map(FOULS).fillna("Technical")], "")
    left = d["PCTIMESTRING"].str.split(":", expand=True).astype(float)
    made = (code == 1) | ((code == 3) & text.str.contains("PTS"))       # a few missed free throws don't say MISS
    return pd.DataFrame({"nba_id": d["GAME_ID"], "q": d["PERIOD"], "clock": 60 * left[0] + left[1],
                         "what": code.map(WHAT), "team": team, "p1": p1.where(p1 < 10**9, 0), "p2": p2.where(p2 < 10**9, 0),
                         "three": text.str.contains("3PT"), "made": made,
                         "detail": pd.Series(detail, index=d.index).str.strip()})


def _cdn(d: pd.DataFrame) -> pd.DataFrame:
    num = lambda c: pd.to_numeric(d[c], errors="coerce").fillna(0).astype("int64")  # noqa: E731
    act, sub, des = d["actionType"], d["subType"].fillna(""), d["descriptor"].fillna("")
    what = act.map({"2pt": "shot", "3pt": "shot", "freethrow": "ft", "rebound": "reb", "turnover": "tov", "foul": "foul",
                    "violation": "violation", "substitution": "sub", "timeout": "timeout", "jumpball": "jump",
                    "ejection": "ejection"})
    made = d["shotResult"] == "Made"
    p2 = np.select([(what == "shot") & made, what == "shot", what == "tov", (what == "foul") & (des != "double")],
                   [num("assistPersonId"), num("blockPersonId"), num("stealPersonId"), num("foulDrawnPersonId")], 0)
    foul = np.select([sub == "technical", sub == "offensive", des.str.contains("flagrant"), des == "clear-path",
                      des == "shooting"], ["Technical", "Offensive", "Flagrant", "Clear Path", "Shooting"], "Personal")
    ft = des.map({"technical": "Technical ", "flagrant": "Flagrant ", "clear-path": "Clear Path "}).fillna("") + sub
    left = d["clock"].str.extract(r"PT(\d+)M([\d.]+)S").astype(float)
    p1, coming = num("personId"), (what == "sub") & (sub == "in")      # a substitution is two rows: one out, one in
    out = pd.DataFrame({"nba_id": d["gameId"], "q": d["period"], "clock": 60 * left[0] + left[1], "what": what,
                        "team": num("teamId"), "p1": p1.mask(coming, 0), "p2": np.where(coming, p1, p2),
                        "three": act == "3pt", "made": made,
                        "detail": np.select([what == "ft", what == "foul"], [ft, foul], "")})
    return out[what.notna()]


def feed(raw: list) -> pd.DataFrame:
    """ESPN's plays for one game in the shape of ``events``, with ESPN's ids. Its text doesn't call a step-back three a
    three, so a jumper worth 3 points or from 24 feet or more is one."""
    from .. import floor as FL
    what = {FL.MAKE: "shot", FL.MISS: "shot", FL.FT_MAKE: "ft", FL.FT_MISS: "ft", FL.OREB: "reb", FL.DREB: "reb",
            FL.TOV: "tov", FL.FOUL: "foul"}
    out = []
    for p in raw:
        kind, low = FL._kind(p), str(p.get("text") or "").lower()
        if kind not in what:
            continue
        who = [int((x.get("athlete") or {}).get("id") or 0) for x in p.get("participants") or []] + [0, 0]
        both = {FL.MAKE: "assist", FL.MISS: "block", FL.TOV: "steal"}.get(kind, "-") in low
        feet = re.search(r"(\d+)-foot", low)
        three = "three point" in low or p.get("scoreValue") == 3 or (feet is not None and int(feet[1]) >= 24)
        out.append({"q": p["period"]["number"], "clock": clock_secs(p["clock"]["displayValue"]), "what": what[kind],
                    "team": int((p.get("team") or {}).get("id") or 0), "p1": who[0], "p2": who[1] if both else 0,
                    "three": three, "made": kind in (FL.MAKE, FL.FT_MAKE), "detail": ""})
    return pd.DataFrame(out)


# ------------------------------------------------------------------ box scores
def offensive(e: pd.DataFrame) -> pd.Series:
    """True for a rebound by the team that missed: the game's last missed shot or free throw was its own."""
    miss = e["what"].isin(["shot", "ft"]) & ~e["made"]
    return (e["what"] == "reb") & (e["team"] == e["team"].where(miss).groupby(e["nba_id"]).ffill())


def box(e: pd.DataFrame) -> pd.DataFrame:
    """Every player's box score line, added up from the events: nba_id, team, pid, and STATS. A team's own turnovers
    (a shot clock violation, say) come under player 0."""
    e = e[(e["team"] > 0) & (e["what"] != "ejection") & ~((e["what"] == "foul") & (e["detail"] == "Technical"))]
    shot, ft, reb, tov, foul = (e["what"] == w for w in ("shot", "ft", "reb", "tov", "foul"))
    three, made, off, us = e["three"].astype(int), e["made"].astype(int), offensive(e), e["team"]
    them = e["nba_id"].map(us.groupby(e["nba_id"]).agg(lambda t: t.unique().sum())) - us
    p1, p2, miss = e["p1"] > 0, e["p2"] > 0, shot & ~e["made"]
    parts = [(p1, "p1", us, {}), (p2 & (e["what"] == "sub"), "p2", us, {}),          # anyone in the game has a line
             (shot & p1, "p1", us, dict(fga=1, tpa=three, fgm=made, tpm=three * made, pts=(2 + three) * made)),
             (ft & p1, "p1", us, dict(fta=1, ftm=made, pts=made)), (shot & e["made"] & p2, "p2", us, dict(ast=1)),
             (reb & p1 & off, "p1", us, dict(oreb=1)), (reb & p1 & ~off, "p1", us, dict(dreb=1)),
             (tov, "p1", us, dict(tov=1)), (tov & p2, "p2", them, dict(stl=1)), (miss & p2, "p2", them, dict(blk=1)),
             (foul & p1, "p1", us, dict(pf=1)), (foul & p2 & (e["detail"] == "Double Personal"), "p2", them, dict(pf=1))]
    out = [pd.DataFrame({"nba_id": e["nba_id"], "team": team, "pid": e[who]})[m]
           .assign(**{k: v[m] if isinstance(v, pd.Series) else v for k, v in stats.items()})
           for m, who, team, stats in parts]
    d = pd.concat(out, ignore_index=True).reindex(columns=["nba_id", "team", "pid", *STATS]).fillna(0)
    return d.groupby(["nba_id", "team", "pid"], as_index=False).sum().astype({k: int for k in STATS})


# ------------------------------------------------------------------ matching the two sources
def match_games(e: pd.DataFrame, games: pd.DataFrame) -> dict:
    """The archive's game id -> ESPN's, for one season's ``events`` and ESPN's games (game_id, date, home_id, away_id,
    home_score, away_score, season_type). When two teams play to the same score twice, the archive's ids run in date
    order. A game whose events don't add up to the final goes to the only game its teams have left."""
    s = e[e["what"].isin(["shot", "ft"])]
    pts = np.where(s["what"] == "ft", 1, 2 + s["three"]) * s["made"]
    t = s.assign(pts=pts, team=s["team"].map(TEAMS)).groupby(["nba_id", "playoffs", "team"], as_index=False)["pts"].sum()
    ours = t.groupby(["nba_id", "playoffs"]).agg(t1=("team", "first"), s1=("pts", "first"), t2=("team", "last"),
                                                 s2=("pts", "last")).reset_index()
    g = games.drop_duplicates("game_id")
    h = g["home_id"].astype(int) < g["away_id"].astype(int)
    pick = lambda first, c: np.where(first, g[f"home_{c}"], g[f"away_{c}"]).astype(float)  # noqa: E731
    theirs = pd.DataFrame({"game_id": g["game_id"], "date": g["date"], "playoffs": g["season_type"].astype(int) == 3,
                           "t1": pick(h, "id"), "s1": pick(h, "score"), "t2": pick(~h, "id"), "s2": pick(~h, "score")})
    out = {}
    for keys in (["playoffs", "t1", "t2", "s1", "s2"], ["playoffs", "t1", "t2"]):
        a = ours[~ours["nba_id"].isin(out)].sort_values("nba_id")
        b = theirs[~theirs["game_id"].isin(out.values())].sort_values(["date", "game_id"])
        a, b = (x.assign(n=x.groupby(keys).cumcount(), of=x.groupby(keys)["t1"].transform("size")) for x in (a, b))
        m = a.merge(b, on=[*keys, "n", "of"])
        if "s1" not in keys:
            m = m[m["of"] == 1]
        out |= dict(zip(m["nba_id"], m["game_id"]))
    return out


def _name(s, short: bool = False) -> str:
    """A name in plain letters, or just the first initial and last name."""
    s = unicodedata.normalize("NFKD", str(s).lower().replace("-", " ")).encode("ascii", "ignore").decode()
    w = re.sub(r"\b(jr|sr|ii|iii|iv)\b", "", re.sub(r"[^a-z ]", "", s)).split()
    return (w[0][0] + w[-1] if short else "".join(w)) if w else ""


def match_players(lines: pd.DataFrame, espn: pd.DataFrame, who: dict) -> pd.Series:
    """ESPN's athlete id for everyone in ``lines`` (``box`` with ESPN's game_id), by game_id and pid. ``espn`` is ESPN's
    box scores: game_id, team_id, athlete_id, name, STATS. A player's match is the one whose line equals his in the most
    games. If the names differ (Flip Murray is Ronald Murray), it has to be most of his games. Anyone who isn't in a
    game's box score under that id is looked up in his team's by name: ESPN gave a few players a second id partway
    through a season, and some have nothing but blank box scores. A player ESPN never lists gets the NBA's id plus
    UNLISTED."""
    on = ["game_id", "pts", "fga", "oreb", "dreb", "ast", "pf"]
    espn_has = espn.loc[espn[on[1:]].sum(axis=1) > 0, "game_id"].unique()                  # the rest are blank
    some = lines[(lines["pid"] > 0) & (lines[on[1:]].sum(axis=1) > 0) & lines["game_id"].isin(espn_has)]
    n = some.merge(espn, on=on).groupby(["pid", "athlete_id"]).size().rename("n").reset_index()
    called = espn.drop_duplicates("athlete_id").set_index("athlete_id")["name"].map(_name)
    same = np.array([_name(who.get(p)) == called[a] for p, a in zip(n["pid"], n["athlete_id"])], bool)
    most = (n["n"] > 1) & (n["n"] > n["pid"].map(some.groupby("pid").size()) / 2)
    n = n.assign(same=same)[same | most].sort_values(["n", "same"]).drop_duplicates("pid", keep="last")
    d = lines.loc[lines["pid"] > 0, ["game_id", "team_id", "pid"]].drop_duplicates(["game_id", "pid"])
    d["athlete_id"] = d["pid"].map(dict(zip(n["pid"], n["athlete_id"]))).fillna(0).astype("int64")
    ids = d.set_index(["game_id", "pid"])["athlete_id"]
    at = ["game_id", "team_id"]
    box = espn[[*at, "athlete_id", "name"]]
    for short in (False, True):                 # the full name first: Jrue and Justin Holiday have played each other
        listed = d.merge(box[["game_id", "athlete_id"]].assign(ok=True), how="left", on=["game_id", "athlete_id"])["ok"]
        lost = d[listed.isna().to_numpy()].drop(columns="athlete_id")
        left = box.merge(d[["game_id", "athlete_id"]].assign(ok=True), how="left", on=["game_id", "athlete_id"])
        left = left[left["ok"].isna()].drop(columns="ok")
        lost["key"], left["key"] = ([_name(x, short) for x in s] for s in (lost["pid"].map(who), left["name"]))
        found = lost.merge(left, on=[*at, "key"]).drop_duplicates([*at, "key"], keep=False)
        ids.update(found.set_index(["game_id", "pid"])["athlete_id"])
        d["athlete_id"] = ids.to_numpy("int64")
    return ids.where(ids > 0, ids.index.get_level_values("pid") + UNLISTED).astype("int64")


# ------------------------------------------------------------------ a game the way ESPN lists it
def plays(e: pd.DataFrame, home: int, away: int) -> list[dict]:
    """One game's events, with ESPN's team and player ids and ``offensive`` as ``off``, as ESPN-style plays for
    ``floor.plays``: the wording it looks for, and the score added up from the makes."""
    out, hs, as_ = [], 0, 0
    cols = ("q", "clock", "what", "team", "p1", "p2", "three", "made", "detail", "off")
    for q, clock, what, team, p1, p2, three, made, detail, off in zip(*(e[c].tolist() for c in cols)):
        verb, pts = "makes" if made else "misses", 0
        if what in ("shot", "ft"):
            pts = (1 if what == "ft" else 3 if three else 2) * made
            hs, as_ = hs + pts * (team == home), as_ + pts * (team == away)
        if what == "shot":
            typ, text = "Jump Shot", f"{verb} shot" + ((" (assists)" if made else " (blocks)") if p2 else "")
        elif what == "ft":
            typ, text = f"Free Throw - {detail}", f"{verb} free throw {detail.lower()}"
        elif what == "reb":
            typ = text = "Offensive Rebound" if off else "Defensive Rebound"
        elif what == "tov":
            typ, text = "Turnover", "turnover" + (" (steals)" if p2 else "")
        elif what == "foul":
            typ, text = f"{detail} Foul", f"{detail.lower()} foul"
        elif what == "sub":
            typ = "Substitution"
            text = ("player enters the game for player" if p1 and p2 else "player enters" if p2
                    else "player goes to the bench")
        else:
            typ = text = {"jump": "Jumpball"}.get(what, what.title())
        out.append({"period": {"number": q}, "clock": {"displayValue": f"{int(clock // 60)}:{clock % 60:04.1f}"},
                    "type": {"text": typ}, "text": text, "team": {"id": str(team)}, "homeScore": hs, "awayScore": as_,
                    "shootingPlay": what in ("shot", "ft"), "scoringPlay": bool(made), "scoreValue": pts,
                    "participants": [{"athlete": {"id": str(x)}}
                                     for x in ((p2, p1) if what == "sub" else (p1, p2)) if x]})
    return out


def _starters(e: pd.DataFrame, listed: list) -> list:
    """ESPN's starting five for a team, or nobody when the events rule it out: one of them never shows up, or first
    shows up coming off the bench. ``floor.lineups`` works it out from the plays then."""
    first = {}
    for what, p1, p2 in zip(e["what"], e["p1"], e["p2"]):
        first.setdefault(p1, True)
        first.setdefault(p2, what != "sub")
    return [str(x) for x in listed] if len(listed) == 5 and all(first.get(x) for x in listed) else []


# ------------------------------------------------------------------ a season
def _espn_ids(e: pd.DataFrame, who: dict, G: pd.DataFrame, B: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """A season's ``events``, and the box score lines they add up to, with ESPN's game, team, and player ids."""
    lines = box(e)
    gid = match_games(e, G.reset_index())
    e, lines = (x.assign(game_id=x["nba_id"].map(gid), team=x["team"].map(TEAMS).fillna(0).astype(int))
                .dropna(subset="game_id").astype({"game_id": "int64"}).drop(columns="nba_id") for x in (e, lines))
    lines = lines.rename(columns={"team": "team_id"})
    ids = match_players(lines, B, who)
    for x, cols in ((e, ("p1", "p2")), (lines, ("pid",))):
        for c in cols:
            x[c] = ids.reindex(pd.MultiIndex.from_arrays([x["game_id"], x[c]])).fillna(0).to_numpy("int64")
    return e, lines.rename(columns={"pid": "athlete_id"})


def build(season: int) -> pd.DataFrame:
    """Make over a season's floor table from the NBA's events, and return the box score lines ESPN has wrong
    (``wrong_lines``). A season the archive doesn't have yet is left alone."""
    from .. import floor as FL
    from ..ingest import season_dir, summary
    d = season_dir(season)
    G = pd.read_parquet(d / "games.parquet").astype({"game_id": "int64", "home_id": int, "away_id": int})
    G = G[G["home_id"].isin(TEAMS.values()) & G["away_id"].isin(TEAMS.values())]
    G = G.drop_duplicates("game_id").set_index("game_id")
    B = pd.read_parquet(d / "player_games.parquet", columns=["game_id", "team_id", "athlete_id", "name", "starter", "min",
                                                             *STATS])
    B = B[B["athlete_id"].astype(str).str.isdigit()].astype({"game_id": "int64", "team_id": int, "athlete_id": "int64"})
    B = B.drop_duplicates(["game_id", "athlete_id"]).fillna({c: 0 for c in ("min", *STATS)})
    try:
        e, who = events(season)
    except urllib.error.HTTPError as err:
        print(f"[nba {season}] the archive doesn't have this season yet ({err})", flush=True)
        return pd.DataFrame(columns=["game_id", "team_id", "athlete_id", "min", *STATS])
    e["off"] = offensive(e)
    e, lines = _espn_ids(e, who, G, B)
    listed, played = dict(list(B.groupby("game_id"))), dict(list(lines[lines["athlete_id"] > 0].groupby("game_id")))
    floors, mins = {}, []
    for g, x in e.groupby("game_id"):
        home, away, b = int(G.at[g, "home_id"]), int(G.at[g, "away_id"]), listed.get(g, B.iloc[:0])
        team = {str(a): (str(t), 0.0) for a, t in zip(played[g]["athlete_id"], played[g]["team_id"])}
        team |= {str(a): (str(t), m) for a, t, m in zip(b["athlete_id"], b["team_id"], b["min"])}
        five = {str(t): _starters(x, y["athlete_id"].tolist())
                for t, y in b[b["starter"].astype(bool)].groupby("team_id")}
        rows = FL.plays(plays(x, home, away), home, away, five, team)
        if (rows[-1]["hs"], rows[-1]["as_"]) != (G.at[g, "home_score"], G.at[g, "away_score"]):
            print(f"  [nba {season}] {g} doesn't add up to the final score, so it keeps ESPN's plays", flush=True)
            continue
        floors[g] = FL.table(rows, g)
        mins += [(g, a, sec / 60) for a, sec in FL.seconds(rows).items()]
    old = pd.read_parquet(d / "floor.parquet")
    old = old[~old["game_id"].isin(list(floors))]
    pd.concat([old, *floors.values()], ignore_index=True).to_parquet(d / "floor.parquet", index=False)
    for f in (PROC / "wpa").glob(f"{season}.*.pkl"):        # games scored from the old rows (wpa.scored)
        f.unlink()
    lines = [lines[lines["game_id"].isin(list(floors))]]
    blank = B.groupby("game_id")["min"].sum() < 100
    for g, rows in old[old["game_id"].isin(blank.index[blank].intersection(G.index))].groupby("game_id"):
        x = box(feed(summary(g, season)["plays"]).assign(nba_id=g))
        lines.append(x.rename(columns={"nba_id": "game_id", "team": "team_id", "pid": "athlete_id"}))
        mins += [(g, a, sec / 60) for a, sec in FL.seconds(rows.to_dict("records")).items()]
    T = pd.read_parquet(d / "team_games.parquet").astype({"game_id": "int64", "team_id": int})
    out = wrong_lines(pd.concat(lines), pd.DataFrame(mins, columns=["game_id", "athlete_id", "min"]), B, T)
    print(f"[nba {season}] {len(floors):,} of {len(G):,} games from the NBA's play-by-play, "
          f"{out['game_id'].nunique():,} with a box score to fix", flush=True)
    return out


def wrong_lines(lines: pd.DataFrame, mins: pd.DataFrame, B: pd.DataFrame, T: pd.DataFrame) -> pd.DataFrame:
    """The box score lines to fix: game_id, team_id, athlete_id (0 for a team's totals), min (rounded to whole minutes,
    as ESPN's are), and STATS. ``lines`` and ``mins`` come from the events, ``B`` and ``T`` are ESPN's players and
    teams. Everyone in a game whose box score is blank gets a line, and so does anyone with plays that it lists as not
    playing or leaves out. A player it lists twice, under two ids, gets a line of zeros for the second. A team's totals
    are fixed when any of them is off by more than ``SLACK``."""
    key = ["game_id", "athlete_id"]
    p = lines[lines["athlete_id"].between(1, UNLISTED - 1)].merge(mins, how="left", on=key)
    p["min"] = np.floor(p["min"].fillna(0) + 0.5)
    p = p.merge(B[key + ["min", *STATS]], how="left", on=key, suffixes=("", "_had")).fillna(0)
    blank = p["game_id"].map(B.groupby("game_id")["min"].sum()) < 100
    differ = (p[STATS].to_numpy() != p[[f"{c}_had" for c in STATS]].to_numpy()).any(axis=1)
    p = p[blank | ((p["min_had"] == 0) & differ)]
    twice = B.assign(called=B["name"].map(_name)).merge(lines[key].assign(here=True), how="left", on=key)
    twice = twice[(twice["min"] > 0) & twice["here"].isna()
                  & twice.duplicated(["game_id", "team_id", "called"], keep=False)]
    twice = twice[["game_id", "team_id", "athlete_id"]].assign(**{c: 0 for c in ("min", *STATS)})
    t = lines.groupby(["game_id", "team_id"], as_index=False)[STATS].sum().assign(athlete_id=0, min=0)
    at = ["game_id", "team_id"]
    was = t[at].merge(T.drop_duplicates(at), how="left", on=at)
    t = t[(np.abs(t[STATS].to_numpy() - was[STATS].fillna(0).to_numpy()) > SLACK).any(axis=1)]
    out = pd.concat([p, twice, t], ignore_index=True)[["game_id", "team_id", "athlete_id", "min", *STATS]]
    small = {c: "int16" for c in ("min", *STATS)}
    return out.astype({"game_id": "int64", "team_id": "int8", "athlete_id": "int32"} | small)


def run(seasons, jobs: int = 4):
    """``build`` every season, then save the box score lines to fix (FILL) and copy them in (``fill``). A line in the
    file stays there until a later build replaces it: once it's been copied in, ESPN's table no longer looks wrong."""
    if not seasons:
        return
    with ProcessPoolExecutor(jobs) as ex:
        new = pd.concat([d.assign(season=s) for s, d in zip(seasons, ex.map(build, seasons))])
    key = ["season", "game_id", "team_id", "athlete_id"]
    d = (pd.concat([pd.read_parquet(FILL), new]) if FILL.exists() else new).drop_duplicates(key, keep="last")
    d = d[[*key, "min", *STATS]].astype({"season": "int16"}).sort_values(key)
    FILL.parent.mkdir(parents=True, exist_ok=True)
    d.to_parquet(FILL, index=False, compression="zstd", compression_level=19)
    print(f"box scores: {d['game_id'].nunique():,} games with lines to fix -> {FILL}")
    for s in seasons:
        fill(s)


def fill(season: int):
    """Copy a season's fixed box score lines (FILL) into its tables. Does nothing when they're already there."""
    from ..ingest import season_dir
    d = season_dir(season)
    if not FILL.exists() or not (d / "player_games.parquet").exists():
        return
    f = pd.read_parquet(FILL, filters=[("season", "==", season)])
    f = f.astype({c: str for c in ("game_id", "team_id", "athlete_id")})
    team = f["athlete_id"] == "0"
    for name, x, key, cols in (("team_games", f[team], ["game_id", "team_id"], STATS),
                               ("player_games", f[~team], ["game_id", "athlete_id"], ["min", *STATS])):
        if x.empty:
            continue
        x = x.set_index(key)
        now = pd.read_parquet(d / f"{name}.parquet", columns=[*key, *cols])
        at = pd.MultiIndex.from_frame(now[key].astype(str))
        left_out = x[~x.index.isin(at)].reset_index()
        new, m = x[cols].reindex(at), at.isin(x.index)
        if left_out.empty and np.array_equal(now.loc[m, cols].to_numpy(float), new[m].to_numpy(float)):
            continue
        t = pd.read_parquet(d / f"{name}.parquet")
        t.loc[m, cols] = new[m].to_numpy(float)
        if name == "team_games":
            t.loc[m, "reb"] = t.loc[m, "oreb"] + t.loc[m, "dreb"]
        else:
            t.loc[m, "dnp"] = (t.loc[m, cols] == 0).all(axis=1)
            who = t.drop_duplicates("athlete_id", keep="last")[["athlete_id", "name", "pos", "jersey"]]
            left_out = left_out.merge(who.astype({"athlete_id": str}), on="athlete_id").assign(starter=False, dnp=False)
            t = pd.concat([t, left_out.reindex(columns=t.columns)], ignore_index=True)
        t.to_parquet(d / f"{name}.parquet", index=False)
        print(f"[nba {season}] {m.sum() + len(left_out):,} lines of {name} fixed", flush=True)
