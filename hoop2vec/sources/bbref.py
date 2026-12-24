"""Basketball-Reference tables for the prospect models: pro seasons, drafts, and the NBA player index.

Pages are allowed by robots.txt, requested at most every 6 seconds (robots.txt asks for 3), and cached on disk. Completed
seasons and drafts are committed in ``history/`` (nba_seasons, nba_drafts, nba_players, wnba_drafts), so a normal run
fetches nothing.
"""
from __future__ import annotations

import string
import time

import pandas as pd
from bs4 import BeautifulSoup

from ..config import RAW
from ..http import cached_bytes

BASE = "https://www.basketball-reference.com"
OUT = RAW / "bbref"
NUM = ["age", "g", "gs", "mp", "per", "ts_pct", "usg_pct", "ws", "ws_per_48", "obpm", "dbpm", "bpm", "vorp",
       "tpar", "ftr", "orb_pct", "drb_pct", "trb_pct", "ast_pct", "stl_pct", "blk_pct", "tov_pct", "ows", "dws"]
PER_GAME = ["pts", "trb", "ast", "stl", "blk", "tov", "fg_pct", "fg3_pct", "fg3a", "ft_pct", "mpg"]


def _table(season: int, page: str, table_ids, refresh: bool = False):
    url = f"{BASE}/leagues/NBA_{season}_{page}.html"
    path = OUT / f"NBA_{season}_{page}.html"
    try:
        raw = cached_bytes(url, path, refresh=refresh)
    except Exception as e:
        if "429" not in str(e):
            raise
        time.sleep(90)  # rate limited: wait once, politely
        raw = cached_bytes(url, path, refresh=refresh)
    soup = BeautifulSoup(raw, "lxml")
    for tid in table_ids:
        t = soup.find("table", id=tid)
        if t is not None:
            return t
    raise ValueError(f"no table on {url}")


def _rows(table) -> pd.DataFrame:
    rows = []
    for tr in table.find("tbody").find_all("tr"):
        if "thead" in (tr.get("class") or []):
            continue
        cell = tr.find(attrs={"data-stat": "name_display"}) or tr.find(attrs={"data-stat": "player"})
        if cell is None or not cell.get_text(strip=True):
            continue
        rec = {"bbref_id": cell.get("data-append-csv") or (cell.a["href"].split("/")[-1].split(".")[0] if cell.a else None),
               "name": cell.get_text(strip=True).rstrip("*")}
        for td in tr.find_all("td"):
            rec[td.get("data-stat")] = td.get_text(strip=True)
        rows.append(rec)
    return pd.DataFrame(rows)


def per_game(season: int, refresh: bool = False) -> pd.DataFrame:
    """Per-game box score line per player (season totals row for traded players)."""
    df = _rows(_table(season, "per_game", ("per_game_stats", "per_game"), refresh))
    ren = {"pts_per_g": "pts", "trb_per_g": "trb", "ast_per_g": "ast", "stl_per_g": "stl", "blk_per_g": "blk",
           "tov_per_g": "tov", "fg_pct": "fg_pct", "fg3_pct": "fg3_pct", "fg3a_per_g": "fg3a", "ft_pct": "ft_pct",
           "mp_per_g": "mpg"}
    df = df.rename(columns=ren)
    for c in PER_GAME:
        df[c] = pd.to_numeric(df[c], errors="coerce") if c in df else float("nan")
    df = df.drop_duplicates("bbref_id", keep="first")
    df["season"] = season
    return df[["season", "bbref_id"] + PER_GAME]


def advanced(season: int, refresh: bool = False) -> pd.DataFrame:
    """Per-player advanced stats for an NBA season (season label = year it ends). One row per player (season totals)."""
    df = _rows(_table(season, "advanced", ("advanced", "advanced_stats"), refresh))
    ren = {"team_name_abbr": "team", "team_id": "team", "games": "g", "games_started": "gs",
           "fg3a_per_fga_pct": "tpar", "fta_per_fga_pct": "ftr"}
    df = df.rename(columns={k: v for k, v in ren.items() if k in df.columns})
    for c in NUM:
        df[c] = pd.to_numeric(df[c], errors="coerce") if c in df else float("nan")
    # traded players: keep the season-total row (listed first)
    df = df.drop_duplicates("bbref_id", keep="first")
    df["season"] = season
    return df[["season", "bbref_id", "name", "team", "pos"] + NUM]


def season_table(season: int, refresh: bool = False) -> pd.DataFrame:
    """Advanced + per-game columns for one NBA season."""
    return advanced(season, refresh).merge(per_game(season, refresh), on=["season", "bbref_id"], how="left")


def _draft_rows(table, year: int, college: str) -> list[dict]:
    """Picks on a draft page: overall pick, name, player id (blank for a pick who never played), and college."""
    rows = []
    for tr in table.find("tbody").find_all("tr"):
        pk = tr.find(attrs={"data-stat": "pick_overall"})
        pl = tr.find(attrs={"data-stat": "player"})
        if pk is None or pl is None or not pk.get_text(strip=True).isdigit():
            continue
        col = tr.find(attrs={"data-stat": college})
        rows.append({"year": year, "pick": int(pk.get_text(strip=True)), "name": pl.get_text(strip=True),
                     "bbref_id": pl.a["href"].split("/")[-1].split(".")[0] if pl.a else None,
                     "college": col.get_text(strip=True) if col else None})
    return rows


def nba_draft(year: int, refresh: bool = False) -> pd.DataFrame:
    raw = cached_bytes(f"{BASE}/draft/NBA_{year}.html", OUT / f"NBA_draft_{year}.html", refresh=refresh)
    return pd.DataFrame(_draft_rows(BeautifulSoup(raw, "lxml").find("table", id="stats"), year, "college_name"))


def nba_players(since: int, refresh: bool = False) -> pd.DataFrame:
    """Every NBA player whose first season was ``since`` or later, from the 26 index pages: first season, birthday,
    and colleges (joined with "|")."""
    rows = []
    for letter in string.ascii_lowercase:
        raw = cached_bytes(f"{BASE}/players/{letter}/", OUT / f"NBA_players_{letter}.html", refresh=refresh)
        t = BeautifulSoup(raw, "lxml").find("table", id="players")
        for tr in t.find("tbody").find_all("tr") if t else ():
            th = tr.find("th", attrs={"data-stat": "player"})
            if th is None or th.a is None:
                continue
            td = {x.get("data-stat"): x for x in tr.find_all("td")}
            rows.append({"bbref_id": th.get("data-append-csv") or th.a["href"].split("/")[-1].split(".")[0],
                         "name": th.get_text(strip=True).rstrip("*"), "first": int(td["year_min"].get_text(strip=True)),
                         "born": pd.to_datetime(td["birth_date"].get("csk"), format="%Y%m%d", errors="coerce"),
                         "colleges": "|".join(a.get_text(strip=True) for a in td["colleges"].find_all("a"))})
    d = pd.DataFrame(rows)
    return d[d["first"] >= since].reset_index(drop=True)


# ------------------------------------------------------------------ WNBA (women's prospect models)
WNBA_NUM = ["g", "mp", "per", "ts_pct", "efg_pct", "tpar", "ftr", "orb_pct", "trb_pct", "ast_pct", "stl_pct", "blk_pct",
            "tov_pct", "usg_pct", "off_rtg", "def_rtg", "ows", "dws", "ws", "ws_per_40"]


def _wnba_rows(table) -> pd.DataFrame:
    rows = []
    for tr in table.find("tbody").find_all("tr"):
        if "thead" in (tr.get("class") or []):
            continue
        cell = tr.find(attrs={"data-stat": "player"})
        if cell is None or cell.a is None:
            continue
        rec = {"bbref_id": cell.a["href"].split("/")[-1].split(".")[0], "name": cell.a.get_text(strip=True)}
        for td in tr.find_all("td"):
            rec[td.get("data-stat")] = td.get_text(strip=True)  # repeated stats (team splits): last one wins
        rows.append(rec)
    return pd.DataFrame(rows)


def wnba_season(season: int, refresh: bool = False) -> pd.DataFrame:
    """WNBA advanced + per-game line per player for a season (calendar year)."""
    out = []
    for page in ("advanced", "per_game"):
        url = f"{BASE}/wnba/years/{season}_{page}.html"
        raw = cached_bytes(url, OUT / f"WNBA_{season}_{page}.html", refresh=refresh)
        t = BeautifulSoup(raw, "lxml").find("table", id=page)
        out.append(_wnba_rows(t).drop_duplicates("bbref_id", keep="first"))
    adv, pgm = out
    adv = adv.rename(columns={"fg3a_per_fga_pct": "tpar", "fta_per_fga_pct": "ftr"})
    pgm = pgm.rename(columns={"pts_per_g": "pts", "trb_per_g": "trb", "ast_per_g": "ast", "stl_per_g": "stl",
                              "blk_per_g": "blk", "tov_per_g": "tov", "fg_pct": "fg_pct", "fg3_pct": "fg3_pct",
                              "fg3a_per_g": "fg3a", "ft_pct": "ft_pct", "mp_per_g": "mpg"})
    df = adv.merge(pgm[["bbref_id"] + [c for c in PER_GAME if c in pgm]], on="bbref_id", how="left")
    for c in WNBA_NUM + PER_GAME:
        df[c] = pd.to_numeric(df[c], errors="coerce") if c in df else float("nan")
    df["season"] = season
    return df[["season", "bbref_id", "name", "team", "pos"] + WNBA_NUM + PER_GAME]


def wnba_draft(year: int, refresh: bool = False) -> pd.DataFrame:
    raw = cached_bytes(f"{BASE}/wnba/draft/{year}.html", OUT / f"WNBA_draft_{year}.html", refresh=refresh)
    return pd.DataFrame(_draft_rows(BeautifulSoup(raw, "lxml").find("table", id="stats"), year, "college"))
