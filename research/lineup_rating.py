"""Does rating a team by tonight's lineup make better NBA forecasts? Applies the rule set before the results were in.

Run the three versions first (each needs its own copy of data/nba when they run at the same time):

    HOOP2VEC_FOLLOW_TRADES=0 HOOP2VEC_LINEUP=0 python research/experiment.py lineup-base --nba
    HOOP2VEC_FOLLOW_TRADES=1 HOOP2VEC_LINEUP=0 python research/experiment.py lineup-trades --nba
    HOOP2VEC_FOLLOW_TRADES=1 HOOP2VEC_LINEUP=1 python research/experiment.py lineup-lineup --nba
    python research/lineup_rating.py

The rule (written December 24, 2026, before any of these runs finished):

Lineup rating, against the trade fix alone, blend log loss. It ships if all three hold:
  1. better on average in the clean seasons, 2012 to 2022 (nobody had looked at them for this idea)
  2. better over all 15 test seasons, 2012 to 2026, with a 95 percent interval that excludes zero
  3. no worse on average in the last two seasons, 2025 and 2026
If it fails, one more version gets a try: tonight's lineup minus the lineups that earned the team its rating.

Trade fix, against today's model: it ships unless the 95 percent interval over all 15 seasons is entirely worse.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["HOOP2VEC_LEAGUE"] = "nba"

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from hoop2vec.model import backtest as BT  # noqa: E402

RES = ROOT / "research" / "results" / "nba"
WINDOWS = {"clean, 2012-2022": range(2012, 2023), "all, 2012-2026": range(2012, 2027), "last two, 2025-2026": (2025, 2026),
           "with injury reports, 2022-2026": range(2022, 2027)}


def load(names) -> pd.DataFrame:
    """The versions' predictions side by side, one row per game, with each team's games played so far that season."""
    out = None
    for n in names:
        d = pd.read_parquet(RES / f"{n}.parquet")
        d = d[["season", "date", "gid", "margin"] + [c for c in d.columns if c[:2] == "p_"]]
        d = d.rename(columns={c: f"{c}:{n}" for c in d.columns if c[:2] == "p_"})
        out = d if out is None else out.merge(d.drop(columns=["date", "margin"]), on=["season", "gid"], validate="1:1")
        assert len(out) == len(d), f"{n} covers different games"
    return out


def diff(d: pd.DataFrame, new: str, old: str, model: str = "blend") -> tuple:
    """Log loss of ``new`` minus ``old`` (negative is better) with its 95 percent interval, over paired games."""
    return BT.paired_ci(d["margin"], d[f"p_{model}:{new}"].to_numpy(), d[f"p_{model}:{old}"].to_numpy())


def table(d: pd.DataFrame, new: str, old: str):
    print(f"\n{new} minus {old} (log loss, negative is better)")
    for model in ("blend", "linear", "net"):
        for w, s in WINDOWS.items():
            q = d[d["season"].isin(s)]
            m, lo, hi = diff(q, new, old, model)
            print(f"  {model:7s} {w:32s} {len(q):6,d} games  {m:+.4f}  [{lo:+.4f}, {hi:+.4f}]")
    by = {s: round(diff(q, new, old)[0], 4) for s, q in d.groupby("season")}
    print("  blend by season:", by, f"better in {sum(v < 0 for v in by.values())} of {len(by)}")


def main(new: str = "lineup-lineup", mid: str = "lineup-trades", old: str = "lineup-base"):
    d = load([old, mid, new])
    y = d["margin"].to_numpy() > 0
    print({n: round(float(BT.log_loss(y, d[f"p_blend:{n}"])), 5) for n in (old, mid, new)}, f"{len(d):,} games")
    table(d, mid, old)
    table(d, new, mid)
    table(d, new, old)
    w = {k: diff(d[d["season"].isin(s)], new, mid) for k, s in WINDOWS.items()}
    c, a, h = (w[k] for k in ("clean, 2012-2022", "all, 2012-2026", "last two, 2025-2026"))
    checks = [c[0] < 0, a[2] < 0, h[0] <= 0]
    print("\nlineup rating: clean seasons better", checks[0], "| all seasons clear", checks[1], "| last two no worse", checks[2],
          "->", "SHIP" if all(checks) else "FAIL")
    print("trade fix:", "FAIL" if diff(d, mid, old)[1] > 0 else "SHIP")


if __name__ == "__main__":
    main(*sys.argv[1:])
