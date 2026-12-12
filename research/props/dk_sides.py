"""Prop-bet study (research/props.md): label DraftKings' over and under prices (book 100, which ESPN leaves unlabelled)
from the same board's milestone markets. A "20+ points" milestone is the over at 19.5, so when a board has the
milestone at line + 0.5, the main line's item whose price is closer to the milestone's price is the over.

    python research/props/dk_sides.py <lines.parquet> <out.parquet>
"""
import gzip, json, re, sys
from pathlib import Path
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
MILE = {"Points Milestones": "pts", "Rebounds Milestones": "reb", "Assists Milestones": "ast",
        "3-Point Field Goals Milestones": "tpm", "Points + Assists + Rebounds Milestones": "pra"}


def amer(v):
    try:
        return float(str(v).replace("+", ""))
    except (TypeError, ValueError):
        return np.nan


def implied(a):
    a = np.asarray(a, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        return np.where(a < 0, -a / (-a + 100), 100 / (a + 100))


def milestones():
    rows = []
    for f in sorted((ROOT / "data/nba/raw/espn/props").glob("*/*_100.json.gz")):
        eid = f.name.split("_")[0]
        for x in json.load(gzip.open(f)).get("items", []):
            st = MILE.get((x.get("type") or {}).get("name"))
            m = re.search(r"athletes/(\d+)", (x.get("athlete") or {}).get("$ref", ""))
            if st and m:
                rows.append({"event": eid, "athlete": m.group(1), "stat": st,
                             "target": (x.get("current") or {}).get("target", {}).get("value"),
                             "m_price": amer(((x.get("odds") or {}).get("american") or {}).get("value"))})
    return pd.DataFrame(rows).drop_duplicates(["event", "athlete", "stat", "target"])


if __name__ == "__main__":
    lines = pd.read_parquet(sys.argv[1])
    dk = lines[(lines["book"] == "100") & ~lines["labelled"]].copy()
    ms = milestones()
    dk["target"] = dk["line"] + 0.5
    dk = dk.merge(ms, on=["event", "athlete", "stat", "target"], how="left")
    pa, pb, pm = implied(dk["over_price"]), implied(dk["under_price"]), implied(dk["m_price"])
    a_is_over = np.abs(pa - pm) <= np.abs(pb - pm)
    dk["match_err"] = np.minimum(np.abs(pa - pm), np.abs(pb - pm))
    dk["margin"] = np.abs(np.abs(pa - pm) - np.abs(pb - pm))
    o, u = dk["over_price"].copy(), dk["under_price"].copy()
    dk["over_price"], dk["under_price"] = np.where(a_is_over, o, u), np.where(a_is_over, u, o)
    dk["labelled"] = dk["m_price"].notna()
    print("DraftKings main lines", len(dk), "with milestone at line + 0.5:", int(dk["labelled"].sum()),
          f"({dk['labelled'].mean():.0%})")
    x = dk[dk["labelled"]]
    print("median gap between milestone and matched price (prob):", round(float(x["match_err"].median()), 4),
          " share where the two sides are within 0.01:", round(float((x["margin"] < 0.01).mean()), 3))
    print(x.groupby(["season", "stat"]).size().unstack())
    dk.drop(columns=["target", "m_price"]).to_parquet(sys.argv[2], index=False)
