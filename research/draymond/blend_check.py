"""Season values with and without the lineup blend (rapm.LINEUP_BLEND), for Draymond Green and the biggest movers.

    HOOP2VEC_LEAGUE=nba python research/draymond/blend_check.py OUT_DIR
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from hoop2vec import espn_data as E  # noqa: E402
from hoop2vec import rapm as RP  # noqa: E402


def seasons_table() -> pd.DataFrame:
    t0 = time.time()
    _, _, _, ps, _ = E.build(refresh=False)
    print(f"  build with LINEUP_BLEND={RP.LINEUP_BLEND}: {time.time() - t0:.0f}s", flush=True)
    return ps[["season", "pid", "player", "team", "mins", "bpm", "obpm", "dbpm"]]


def main(out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    RP.LINEUP_BLEND = False
    a = seasons_table()
    RP.LINEUP_BLEND = True
    b = seasons_table()
    m = a.merge(b, on=["season", "pid", "team"], suffixes=("_box", "_blend"))
    m = m.drop(columns=["player_blend", "mins_blend"]).rename(columns={"player_box": "player", "mins_box": "mins"})
    reg = m[m["mins"] >= 1000].copy()
    for v in ("box", "blend"):
        reg[f"rank_{v}"] = reg.groupby("season")[f"bpm_{v}"].rank(ascending=False).astype(int)
        reg[f"pct_{v}"] = (100 * reg.groupby("season")[f"bpm_{v}"].rank(pct=True)).round()
    reg["move"] = (reg["bpm_blend"] - reg["bpm_box"]).round(2)
    m.to_csv(out_dir / "blend_seasons.csv", index=False)
    cols = ["season", "player", "team", "mins", "bpm_box", "bpm_blend", "dbpm_box", "dbpm_blend", "pct_box", "pct_blend"]
    lines = ["# Season values with and without the lineup blend", "", "## Draymond Green (1000+ minute regulars' percentile)"]
    dg = m[m["pid"] == 6589].merge(reg[["season", "pid", "team", "pct_box", "pct_blend"]], how="left")
    lines.append(dg[cols].round(2).to_markdown(index=False))
    for s in sorted(reg["season"].unique())[-2:]:
        r = reg[reg["season"] == s].sort_values("move")
        lines += ["", f"## {s}: biggest moves", pd.concat([r.tail(12)[::-1], r.head(12)])[cols + ["move"]].round(2).to_markdown(index=False)]
        lines += ["", f"## {s}: top 15 with the blend",
                  r.sort_values("bpm_blend", ascending=False).head(15)[cols + ["rank_box"]].round(2).to_markdown(index=False)]
    sd = reg.groupby("season")[["bpm_box", "bpm_blend"]].std().round(2)
    lines += ["", "## Spread of regulars' values by season (standard deviation)", sd.to_markdown()]
    (out_dir / "blend_report.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "out"))
