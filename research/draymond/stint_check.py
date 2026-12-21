"""Per-season sanity check of NBA lineup stints (why do 2018-2021 swing in value_gap.py's out-of-sample test?).

    HOOP2VEC_LEAGUE=nba python research/draymond/stint_check.py OUT_DIR
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hoop2vec import espn_data as E  # noqa: E402
from hoop2vec.config import PROC  # noqa: E402
from hoop2vec.ingest import season_dir  # noqa: E402


def main(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    games = pd.read_parquet(PROC / "games.parquet")
    d = E.team_directory()
    id2team = dict(zip(d["espn_id"].astype(str), d["team"]))
    rows = []
    for s in sorted(games["season"].unique()):
        f = season_dir(s) / "lineups.parquet"
        if not f.exists():
            continue
        L = pd.read_parquet(f)
        n = L["lineup"].str.count(r"\|") + 1
        L["game_id"] = L["game_id"].astype(str)
        g = games[(games["season"] == s) & games["played"]]
        tg = []
        for me, op in (("a", "b"), ("b", "a")):
            tg.append(pd.DataFrame({"game_id": g["event_id"].astype(str), "team": g[f"team_{me}"],
                                    "pts": g[f"pts_{me}"], "opp_pts": g[f"pts_{op}"], "poss": g["poss"]}))
        tg = pd.concat(tg)
        L["team"] = L["team_id"].astype(str).map(id2team)
        agg = L.groupby(["game_id", "team"]).agg(l_pts=("pts_for", "sum"), l_opp=("pts_against", "sum"),
                                                 l_off=("off_poss", "sum"), l_def=("def_poss", "sum"),
                                                 stints=("lineup", "size")).reset_index()
        m = agg.merge(tg, on=["game_id", "team"], how="inner")
        ppp = 100 * L["pts_for"].sum() / max(L["off_poss"].sum(), 1)
        rows.append({
            "season": s, "games_box": len(g), "games_lineups": L["game_id"].nunique(), "stints": len(L),
            "stints_per_team_game": round(len(L) / max(agg.shape[0], 1), 1),
            "share_not5": round(float((n != 5).mean()), 4),
            "pts_match": round(float((m["l_pts"] == m["pts"]).mean()), 3),
            "opp_match": round(float((m["l_opp"] == m["opp_pts"]).mean()), 3),
            "pts_gap_mean": round(float((m["l_pts"] - m["pts"]).mean()), 2),
            "poss_ratio": round(float(m["l_off"].sum() / m["poss"].sum()), 3),
            "lineup_pts_per100": round(ppp, 1),
            "poss_per_stint": round(float(L["off_poss"].mean()), 2),
            "zero_poss_share": round(float(((L["off_poss"] + L["def_poss"]) == 0).mean()), 3),
        })
        print(rows[-1], flush=True)
    R = pd.DataFrame(rows)
    R.to_csv(out_dir / "stint_check.csv", index=False)
    print(R.to_string(index=False))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "out"))
