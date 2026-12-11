"""Line moves as the target: does our forecast's gap from the opening line predict where the line closes? And is the
bet filter's one real signal, our models disagreeing, also visible in the moves? (research/bet_filter.md)

ESPN's odds lists keep an "Opening" line (and each book's initial spread) only for 2014 to 2017: men's college
2015-2017, the NBA 2014-2017, the NFL 2014-2016, college football 2014-2016. Download them from S3 first:

    for x in hoop2vec/mens hoop2vec/nba hike2vec/nfl hike2vec/cfb; do for s in 2014 2015 2016 2017; do
      aws s3 sync s3://$S3_BUCKET/$x/raw/espn/odds/$s/ ODDS/$x/$s/; done; done
    python research/bet_filter/clv.py --odds ODDS --hoop2vec .

The backtest's forecasts use everything known at tip-off, so part of any move toward them is news that came out
after the open, which the forecast also saw. Read the numbers as an upper bound on what a forecast made at the open
would show.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

import run as R

NOT_BOOKS = ("live", "consensus", "numberfire", "teamrankings", "accuscore", "opening")
SEASONS = {"mens": (2015, 2017), "nba": (2014, 2017), "nfl": (2014, 2016), "cfb": (2014, 2016)}
REPO = {"mens": "hoop2vec", "nba": "hoop2vec", "nfl": "hike2vec", "cfb": "hike2vec"}
COMP = {"mens": ["elo", "efficiency", "kalman", "linear", "net"], "nba": ["elo", "efficiency", "kalman", "linear", "net"],
        "nfl": ["elo", "points", "kalman", "linear", "net"], "cfb": ["elo", "points", "kalman", "linear", "net"]}


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return np.nan


def read_odds(root: Path) -> pd.DataFrame:
    rows = []
    for lg, (a, b) in SEASONS.items():
        for s in range(a, b + 1):
            for f in sorted((root / REPO[lg] / lg / str(s)).glob("*.json")):
                items = (json.loads(f.read_text() or "{}").get("items")) or []
                opening, inits, closes = np.nan, [], []
                for it in items:
                    name = ((it.get("provider") or {}).get("name") or "").lower()
                    if name == "opening":
                        opening = num(it.get("spread"))
                    elif not any(k in name for k in NOT_BOOKS):
                        closes.append(num(it.get("spread")))
                        inits.append(num(it.get("initialSpread")))
                inits, closes = [v for v in inits if v == v], [v for v in closes if v == v]
                op = opening if opening == opening else (float(np.median(inits)) if inits else np.nan)
                rows.append({"league": lg, "season": s, "event_id": f.stem, "open_home": op,
                             "close_home": float(np.median(closes)) if closes else np.nan, "books": len(closes)})
    return pd.DataFrame(rows)


def mens_event_ids(D: pd.DataFrame, hoop: Path) -> pd.Series:
    """Men's backtest games are keyed by another source's ids: match them to ESPN events by date and teams."""
    cw = pd.read_csv(hoop / "artifacts" / "mens" / "crosswalk.csv", dtype={"espn_id": str})
    cw = dict(zip(cw["team"], cw["espn_id"]))
    E = pd.concat([pd.read_parquet(hoop / "history" / "mens" / f"espn_games_{s}.parquet") for s in range(2015, 2018)])
    key = {}
    for r in E.itertuples():
        key[(pd.Timestamp(r.date).normalize(), frozenset((str(r.home_id), str(r.away_id))))] = str(r.event_id)
    out = {}
    m = D[D["league"] == "mens"]
    for i, r in m.iterrows():
        a, b = cw.get(r["team_a"]), cw.get(r["team_b"])
        if a is None or b is None:
            continue
        pair = frozenset((a, b))
        for dd in (0, -1, 1):
            ev = key.get((r["date"].normalize() + pd.Timedelta(days=dd), pair))
            if ev:
                out[i] = ev
                break
    return pd.Series(out)


def build(odds_root: Path, hoop: Path) -> pd.DataFrame:
    D = pd.read_parquet(R.ROOT / "results" / "bet_filter_games.parquet")
    D = D[D["line_a"].notna()].copy()
    D = D[D.apply(lambda r: SEASONS[r["league"]][0] <= r["season"] <= SEASONS[r["league"]][1], axis=1)]
    D["event_id"] = np.where(D["league"] == "nba", D["gid"].str[1:], D["gid"])
    D.loc[D["league"] == "mens", "event_id"] = mens_event_ids(D, hoop)
    O = read_odds(odds_root)
    D = D.merge(O, on=["league", "season", "event_id"], how="inner")
    D = D[D["open_home"].notna() & D["close_home"].notna()]
    # orient the home line to team_a's side by matching the backtest's closing line (team_a's expected margin)
    away = (D["line_a"] - D["close_home"]).abs() <= (D["line_a"] + D["close_home"]).abs()
    tie = D["close_home"].abs() < 0.5
    away = away.where(~tie, D["loc_a"] <= 0)
    o = np.where(away, 1.0, -1.0)
    D["open_a"], D["close_a"] = o * D["open_home"], o * D["close_home"]
    # keep games where the odds list's close is the backtest's close (to half a point)
    D = D[(D["close_a"] - D["line_a"]).abs() <= 0.5].copy()
    D["move_a"] = D["close_a"] - D["open_a"]
    D["gap_open"] = D["forecast_a"] - D["open_a"]
    return D


def slope(g, y):
    g, y = np.asarray(g, float), np.asarray(y, float)
    sxx = float(g @ g)
    b = float(g @ y / sxx)
    se = float(np.sqrt(((g * (y - b * g)) ** 2).sum()) / sxx)
    return b, se


def report(D: pd.DataFrame) -> dict:
    out = {}
    for lg, x in D.groupby("league"):
        s = np.sign(x["gap_open"])
        clv = s * x["move_a"]                      # points the line moved toward our side after the open
        moved = clv != 0
        b, se = slope(x["gap_open"], x["move_a"])
        y_open = s * (x["margin_a"] - x["open_a"])  # our side's result against the opener
        C = np.vstack(x["comps"].to_numpy()) - x["open_a"].to_numpy()[:, None]
        comp = {n: slope(C[:, i], x["move_a"])[0] for i, n in enumerate(COMP[lg])}
        joint = np.linalg.lstsq(C, x["move_a"].to_numpy(), rcond=None)[0]
        agree = (np.sign(C) == s.to_numpy()[:, None]).mean(axis=1)
        sp = {}
        for lab, m in (("all agree", agree == 1), ("split", agree < 1)):
            g, mv = x["gap_open"].to_numpy()[m], x["move_a"].to_numpy()[m]
            sp[lab] = {"n": int(m.sum()), "b_move": float(g @ mv / (g @ g)), "mean_abs_gap": float(np.abs(g).mean())}
        big = moved & (x["gap_open"].abs() >= 3)
        out[lg] = {
            "games": int(len(x)), "seasons": [int(x["season"].min()), int(x["season"].max())],
            "line_moved": float(moved.mean()), "mean_abs_move": float(x["move_a"].abs().mean()),
            "moved_our_way": float((clv[moved] > 0).mean()),
            "moved_our_way_gap3": float((clv[big] > 0).mean()) if big.any() else None, "n_gap3": int(big.sum()),
            "b_move": b, "b_move_se": se,
            "mean_clv": float(clv.mean()),
            "win_vs_open": float((y_open > 0).sum() / (y_open != 0).sum()),
            "win_vs_close": float((s * (x["margin_a"] - x["close_a"]) > 0).sum() / (s * (x["margin_a"] - x["close_a"]) != 0).sum()),
            "component_b_move": comp, "component_joint": dict(zip(COMP[lg], map(float, joint))), "agree_split": sp,
        }
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--odds", required=True)
    ap.add_argument("--hoop2vec", default=str(R.ROOT.parent))
    a = ap.parse_args()
    D = build(Path(a.odds), Path(a.hoop2vec))
    print(D.groupby(["league", "season"]).size().unstack(0))
    res = report(D)
    out = R.ROOT / "results" / "bet_filter"
    out.mkdir(parents=True, exist_ok=True)
    D.drop(columns=["comps"]).to_parquet(out / "clv_games.parquet", index=False)
    (out / "clv.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
