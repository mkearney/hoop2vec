"""Do the draft and success models know anything that happened after a draft?

Rebuilds the prospect table the way it looked the night of one draft: no later college seasons, pro seasons, or drafts,
and none of that draft's own picks. Then it trains both models on that table and on the full one, runs them on the
draft's players, and compares. Every input and every chance should match.

    python research/leak_prospects.py --mens 2022

Takes about two minutes. tests/test_prospects.py checks the pro comps the same way on made-up players.
"""
import os
import sys
from pathlib import Path

LEAGUE = next((a[2:] for a in sys.argv[1:] if a.startswith("--")), "mens")
YEAR = int(next(a for a in sys.argv[1:] if not a.startswith("--")))
os.environ["HOOP2VEC_LEAGUE"] = LEAGUE
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from hoop2vec import prospects as P  # noqa: E402


def table(col, nba, who, picks, now: int) -> pd.DataFrame:
    """The prospect table from these college seasons, pro seasons, and drafts, with season ``now`` under way."""
    P.current_season = lambda: now
    P.college = lambda refresh_current=False: P.attach_picks(P.join_split_ids(col), picks)
    P.nba_seasons, P.pro_players, P.drafts = (lambda: nba), (lambda: who), (lambda: picks)
    return P.build_table()[0]


def ordered(D) -> pd.DataFrame:
    """Rows by name. Ids can't do it: a player whose seasons sit under two ids goes by the newer one, which might not
    have existed yet, and the order of the rows changes the trees a little."""
    return D.sort_values(["season", "player", "team"], kind="stable").set_index(["season", "player", "team"])


def gone(T) -> pd.DataFrame:
    """What the success model learns from: players who'd left college long enough ago to have a pro career or not."""
    S = ordered(P.success_rows(T))
    return S[P.known_by(S["last"], YEAR)]


def forecasts(T, S) -> pd.DataFrame:
    """Both models trained on what was known at the draft, for everyone in that season."""
    D = ordered(P.draft_rows(T))
    year = D.index.get_level_values("season")
    te = D[year == YEAR]
    draft = P.DraftModel().fit(D[year < YEAR].reset_index()).predict(te)
    return te[P.FEATURES].join(draft).join(P.SuccessModel().fit(S).predict(te))


if __name__ == "__main__":
    nba, who, picks, cur = P.nba_seasons(), P.pro_players(), P.drafts(), P.current_season()
    keep = P.attach_picks, P.join_split_ids
    P.attach_picks, P.join_split_ids = (lambda c, d: c), (lambda c: c)
    col = P.college()                       # as the source has it, before picks and split ids
    P.attach_picks, P.join_split_ids = keep
    full = table(col, nba, who, picks, cur)
    later = P.attach_picks(P.join_split_ids(col), picks)["draft_year"] >= YEAR     # the source lists every pick by now
    col["pick"] = pd.to_numeric(col["pick"], errors="coerce").mask(later)
    then = table(col[col["season"] <= YEAR].reset_index(drop=True), nba[nba["season"] <= YEAR],
                 None if who is None else who[who["first"] <= YEAR], picks[picks["year"] < YEAR], YEAR + 1)
    S, S_then = gone(full), gone(then)
    back = ~S_then.index.isin(S.index)      # they looked done with college that night, then came back
    a, b = forecasts(full, S).astype(float), forecasts(then, S_then[~back]).astype(float)
    b = b.reindex(a.index)
    gap = (a - b).abs().mask(a.isna() != b.isna(), np.inf).fillna(0)
    off = pd.DataFrame({"players_off": (gap > 1e-9).sum(), "largest": gap.max()})
    off = off[off["players_off"] > 0]
    print(f"{LEAGUE}, {YEAR} draft: {len(a):,} players, {len(P.FEATURES)} inputs, {a.shape[1] - len(P.FEATURES)} forecasts. "
          f"Left out {back.sum()} of {len(S_then):,} training rows for players who later came back to college.")
    print(off.to_string() if len(off) else "Everything matches.")
