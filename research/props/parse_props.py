"""Prop-bet study (research/props.md): turn the saved ESPN prop boards into one row per player, stat, game, and book:
the main line (the over/under pair whose two prices are closest to even), its opener, and both sides' prices.

Most books label each item over or under (current.over / current.under). DraftKings in 2026-27 (book 100) doesn't,
so its two items are kept as side a and side b, in the order ESPN lists them, and ``labelled`` is False.

    python research/props/parse_props.py <out.parquet>
"""
import gzip
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
PROPS = ROOT / "data" / "nba" / "raw" / "espn" / "props"
STAT = {"Total Points": "pts", "Total Rebounds": "reb", "Total Assists": "ast", "Total 3-Point Field Goals": "tpm",
        "Total Points, Rebounds, and Assists": "pra"}


def amer(v):
    try:
        return float(str(v).replace("+", ""))
    except (TypeError, ValueError):
        return np.nan if str(v).upper() != "EVEN" else 100.0


def implied(a):
    a = np.asarray(a, float)
    return np.where(a < 0, -a / (-a + 100), 100 / (a + 100))


def items(f: Path) -> list[dict]:
    season, (eid, book) = int(f.parent.name), f.name.split(".")[0].split("_")
    rows = []
    for i, x in enumerate(json.load(gzip.open(f)).get("items", [])):
        st = STAT.get((x.get("type") or {}).get("name"))
        m = re.search(r"athletes/(\d+)", (x.get("athlete") or {}).get("$ref", ""))
        if not st or not m:
            continue
        cur, op, od = x.get("current") or {}, x.get("open") or {}, (x.get("odds") or {}).get("american") or {}
        side = "over" if "over" in cur else "under" if "under" in cur else None
        rows.append({"season": season, "event": eid, "book": book, "stat": st, "athlete": m.group(1), "i": i,
                     "side": side, "line": (cur.get("target") or {}).get("value"),
                     "open_line": (op.get("target") or {}).get("value"), "price": amer(od.get("value")),
                     "open_price": amer(od.get("open")), "updated": x.get("lastUpdated")})
    return rows


def pairs(d: pd.DataFrame) -> pd.DataFrame:
    key = ["season", "event", "book", "stat", "athlete", "line"]
    lab = d[d["side"].notna()]
    o = lab[lab["side"] == "over"].drop_duplicates(key)
    u = lab[lab["side"] == "under"].drop_duplicates(key)
    a = o.merge(u[key + ["price", "open_price", "open_line"]], on=key, suffixes=("_a", "_b"))
    a["open_line"] = a["open_line_a"]
    a["labelled"] = True
    unl = d[d["side"].isna()].sort_values("i")
    unl = unl.assign(k=unl.groupby(key + ["open_line"], dropna=False).cumcount())
    n = unl.groupby(key + ["open_line"], dropna=False)["i"].transform("size")
    unl = unl[n == 2]
    b = unl[unl["k"] == 0].merge(unl[unl["k"] == 1][key + ["open_line", "price", "open_price"]], on=key + ["open_line"],
                                 suffixes=("_a", "_b"))
    b["labelled"] = False
    cols = key + ["open_line", "price_a", "price_b", "open_price_a", "open_price_b", "labelled", "updated"]
    p = pd.concat([a[cols], b[cols]], ignore_index=True)
    p["balance"] = np.abs(implied(p["price_a"]) - implied(p["price_b"]))
    p = p.sort_values("balance").drop_duplicates(["season", "event", "book", "stat", "athlete"])
    return p.rename(columns={"price_a": "over_price", "price_b": "under_price", "open_price_a": "over_open_price",
                             "open_price_b": "under_open_price"})


if __name__ == "__main__":
    rows = []
    for f in sorted(PROPS.glob("*/*.json.gz")):
        rows += items(f)
    d = pd.DataFrame(rows)
    p = pairs(d)
    p.to_parquet(sys.argv[1], index=False)
    print(len(d), "items,", len(p), "main lines")
    print(p.groupby(["season", "book", "stat"]).size().unstack())
