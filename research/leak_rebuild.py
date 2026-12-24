"""Does any model input know something that hadn't happened yet?

Rebuilds a league's inputs the way they looked on one morning, with every later game, box score, and season total taken
out, then compares them with the full build. Every game played by then should get the same inputs both times. So should
the next day's games, since those are the forecasts the site would have made that morning.

    python research/leak_rebuild.py --nba 2026-01-20

The date can be in any season. Needs the league's processed data (data/<league>/processed), and takes about as long as
building the features twice. tests/test_leakage.py does the same with a small made-up league on every test run.
"""
import datetime as dt
import os
import sys
import tempfile
from pathlib import Path

LEAGUE = next((a[2:] for a in sys.argv[1:] if a.startswith("--")), "mens")
CUT = dt.date.fromisoformat(next(a for a in sys.argv[1:] if not a.startswith("--")))
os.environ["HOOP2VEC_LEAGUE"] = LEAGUE
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from hoop2vec import espn_data, features as F, memo, players as PL  # noqa: E402
from hoop2vec.config import FIRST_SEASON, PROC, season_for  # noqa: E402
from hoop2vec.sources.injuries import load_archive  # noqa: E402

SEASON = season_for(CUT)
NOT_INPUTS = {"season", "pts_a", "pts_b", "margin", "poss", "torvik_p_a"}


def build(tables, today: dt.date) -> pd.DataFrame:
    """The inputs as they'd be built on ``today``, with that day's injury report, without touching the real build's
    files."""
    os.environ["HOOP2VEC_TODAY"] = today.isoformat()
    r = load_archive(tables[1])
    r = r[pd.to_datetime(r["date"]) == pd.Timestamp(today)]
    out = {(t, int(p)): float(v) for t, p, v in zip(r["team"], r["pid"], r["avail"])}
    with tempfile.TemporaryDirectory() as tmp:
        F.PROC = memo.DIR = Path(tmp)
        return F.build(*tables, availability=out)[0]


def that_morning(games, pg, ps, conf):
    """The tables without anything from after CUT."""
    g = games.copy()
    late = pd.to_datetime(g["date"]) > pd.Timestamp(CUT)
    stats = [c for c in g if c[:2] in ("a_", "b_") and c not in ("a_id", "b_id")] + ["poss", "torvik_p_a"]
    for c in stats:
        g.loc[late, c] = False if g[c].dtype == bool else np.nan
    g.loc[late, "played"] = False
    g.loc[late, ["pts_a", "pts_b"]] = 0
    day = pd.to_datetime(games.drop_duplicates(["season", "gid"]).set_index(["season", "gid"])["date"])
    q = pg[~(day.reindex(pd.MultiIndex.from_frame(pg[["season", "muid"]])) > pd.Timestamp(CUT)).to_numpy()]
    if LEAGUE == "mens":        # the season's totals come from a feed, so blank them
        known = {"season", "pid", "inches", "rec_rank"}
        s = ps.copy()
        s.loc[s["season"] == SEASON, [c for c in s.select_dtypes("number") if c not in known]] = np.nan
    else:                       # elsewhere they're added up from the game logs
        now = espn_data.player_seasons(q[q["season"] == SEASON], conf[conf["season"] == SEASON])
        s = espn_data.recruiting(pd.concat([ps[ps["season"] < SEASON], now], ignore_index=True))
    return g, q, s, conf


def report(a: pd.DataFrame, b: pd.DataFrame, spread: pd.Series, title: str):
    """Which inputs aren't the same for these games, and by how much (``spread``: each input's standard deviation)."""
    cols = [c for c in a.select_dtypes("number") if c in b and c not in NOT_INPUTS]
    x, y = a[cols].astype(float), b[cols].astype(float).reindex(a.index)
    gap = (x - y).abs().mask(x.isna() != y.isna(), np.inf).fillna(0)
    off = pd.DataFrame({"games_off": (gap > 1e-6).sum(), "average_sds": gap.mean() / spread[cols],
                        "largest_sds": gap.max() / spread[cols]})
    off = off[off["games_off"] > 0].sort_values("largest_sds", ascending=False)
    print(f"\n{title}: {len(a):,} games, {len(cols)} inputs, {len(off)} differ")
    if len(off):
        print(off.round(4).head(25).to_string())


if __name__ == "__main__":
    seasons = list(range(FIRST_SEASON, SEASON + 1))
    games = pd.read_parquet(PROC / "games.parquet")
    games = games[games["season"] <= SEASON]
    pg, ps = (load(seasons, refresh_current=False) for load in (PL.load_player_games, PL.load_player_seasons))
    tables = games, pg, ps, F.conferences(seasons)
    key = ["season", "gid"]
    whole = build(tables, CUT + dt.timedelta(days=370)).drop_duplicates(key).set_index(key)
    then = build(that_morning(*tables), CUT + dt.timedelta(days=1)).drop_duplicates(key).set_index(key)
    day, cut, spread = pd.to_datetime(whole["date"]), pd.Timestamp(CUT), whole.std(numeric_only=True)
    report(whole[whole["played"] & (day <= cut)], then, spread, f"Played by {CUT}")
    nxt = whole[whole["played"] & (day == cut + pd.Timedelta(days=1))].copy()
    for side in "ab":           # training uses that morning's guess at who plays, not who did (backtest.pregame_view)
        nxt[f"{side}_avail_delta"] = nxt[f"{side}_avail_delta_pre"]
    report(nxt, then, spread, "The next day")
