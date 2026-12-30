"""How people fill out brackets: the picks a pool's other entries are drawn from.

ESPN's bracket contest publishes how often each team is picked to win each round, across all of its brackets (about 20
million for the men, 2 million for the women). Once the official bracket is out, those numbers go into bracket.json as
they are. Before that, and whenever they can't be read, a small model guesses them from the seeds and adjusted
efficiency. It's fit to every contest the API still has, both leagues together: four men's and four women's.

docs/assets/js/poolmodel.js draws whole brackets from these numbers and plays them against the reader's.

    python -m hoop2vec public-picks    refresh history/<league>/public_picks.csv and artifacts/<league>/public_picks.json
"""
from __future__ import annotations

import json
from collections import Counter

import numpy as np
import pandas as pd
from scipy.optimize import minimize

from .config import ARTIFACTS, ROOT, WOMENS, current_season
from .http import get

API = "https://gambit-api.fantasy.espn.com/apis/v1"
FIRST = 2023             # the oldest contest the API has
MIN_BRACKETS = 10_000    # below this the contest has just opened, so the model is the better guess
LEAGUES = ("mens", "womens")
PATH = ARTIFACTS / "public_picks.json"
ORDER = [1, 16, 8, 9, 5, 12, 4, 13, 6, 11, 3, 14, 7, 10, 2, 15]   # a region's seeds from top to bottom
START = [0.8, 0.8, 0.3, 0, 0, 0, 0, 0, 0]


# ------------------------------------------------------------------ the contest
def contest(season: int, womens: bool = WOMENS) -> pd.DataFrame:
    """One row per team and round (1 to 6): the share of brackets that have it winning that round's game."""
    c = get(f"{API}/challenges/tournament-challenge-bracket-{'women-' if womens else ''}{season}").json()
    rows = []
    for q in get(f"{API}/propositions?challengeId={c['id']}").json():
        for o in q.get("possibleOutcomes") or []:
            ids = {m["type"]: m["value"] for m in o.get("mappings") or []}
            n = (o.get("choiceCounters") or [{}])[0]
            rows.append({"season": season, "round": q["scoringPeriodId"], "game": q["id"], "region": o.get("regionId"), "seed": o.get("regionSeed"),
                         "espn_id": str(ids.get("COMPETITOR_ID") or ""), "name": o.get("name"), "count": n.get("count") or 0, "share": n.get("percentage") or 0.0})
    return pd.DataFrame(rows)


def by_line(picks: pd.DataFrame, lines: dict) -> dict | None:
    """{(region, seed): [share for rounds 1 to 6]} with our region names. lines: {ESPN team id: (region, seed)}. The
    contest numbers its regions, so the teams both sides know say which is which, and a line that still has two teams
    before the opening round needs no team at all. None when it isn't the whole bracket."""
    if picks.empty or picks.loc[picks["round"] == 6, "count"].sum() < MIN_BRACKETS:
        return None
    votes: dict = {}
    for r in picks[picks["round"] == 1].itertuples():
        if r.espn_id in lines and lines[r.espn_id][1] == r.seed:
            votes.setdefault(r.region, Counter())[lines[r.espn_id][0]] += 1
    names = {k: v.most_common(1)[0][0] for k, v in votes.items()}
    if len(set(names.values())) != 4:
        return None
    t = picks[picks["region"].isin(names)].groupby(["region", "seed", "round"])["share"].sum().unstack()
    if t.shape != (64, 6) or t.isna().any().any() or (abs(t.sum() - 64 / 2 ** np.arange(1, 7)) > 0.05).any():
        return None
    return {(names[g], int(s)): t.loc[(g, s)].tolist() for g, s in t.index}


# ------------------------------------------------------------------ the model
def standard(em: pd.Series) -> pd.Series:
    """Efficiency in standard deviations across Division I. The season files and the daily ratings are on different scales,
    and so are the two leagues."""
    return (em - em.mean()) / em.std()


def spread_picks(p, seed: np.ndarray, em: np.ndarray) -> np.ndarray:
    """The share of brackets with each of 64 teams, in bracket order, winning each round: 64 rows, 6 columns. A team's
    pull comes from its seed and its adjusted efficiency (as standard() puts it) next to the best eight in the field, with
    more for a standout. A pick between two teams is a logistic in their difference, and later rounds spread out more than
    the first."""
    z = em - np.sort(em)[-8:].mean()
    v = p[0] * z + p[8] * np.maximum(z, 0) - p[1] * np.log(seed) - p[2] * (seed - 1) / 10
    k, reach, out = np.exp([0, *p[3:8]]), np.ones(64), []
    for r in range(6):
        n, win = 2 ** r, np.zeros(64)
        for s in range(0, 64, 2 * n):
            a, b = slice(s, s + n), slice(s + n, s + 2 * n)
            q = 1 / (1 + np.exp(-k[r] * (v[a][:, None] - v[b][None])))
            win[a], win[b] = reach[a] * (q @ reach[b]), reach[b] * ((1 - q).T @ reach[a])
        reach = win
        out.append(win)
    return np.array(out).T


def _loss(p, years) -> float:
    """How far the guess is from the real picks (Kullback-Leibler divergence, averaged over the rounds), and a light pull
    toward zero."""
    t = 0.0
    for y in years:
        q = np.clip(spread_picks(p, y["seed"], y["em"]), 1e-6, 1)
        t += (y["share"] * np.log(np.clip(y["share"], 1e-9, 1) / q)).sum() / 6
    return t / len(years) + 1e-3 * float(np.square(p).sum())


def _years() -> dict:
    out = {}
    for lg in LEAGUES:
        for season, g in pd.read_csv(ROOT / "history" / lg / "public_picks.csv").groupby("season"):
            g = g.sort_values("slot")
            out[lg, int(season)] = {"seed": g["seed"].to_numpy(), "em": g["em"].to_numpy(), "share": g[[f"r{r}" for r in range(1, 7)]].to_numpy()}
    return out


def fit() -> dict:
    years = _years()
    go = lambda keys: minimize(_loss, START, args=([years[k] for k in keys],), method="L-BFGS-B").x  # noqa: E731
    miss = {}
    for k in years:   # each contest from a fit to the others
        y = years[k]
        miss[k] = abs(spread_picks(go([j for j in years if j != k]), y["seed"], y["em"]) - y["share"])
    test = {lg: {f"r{r}": round(float(np.mean([miss[k][:, r - 1].mean() for k in years if k[0] == lg])), 4) for r in range(1, 7)}
            | {"top": round(float(np.mean([miss[k][years[k]["share"][:, 5].argsort()[-4:], 5].mean() for k in years if k[0] == lg])), 4)} for lg in LEAGUES}
    return {"params": [round(float(x), 4) for x in go(list(years))], "seasons": {lg: sorted(s for g, s in years if g == lg) for lg in LEAGUES}, "test": test}


def collect(lg: str) -> pd.DataFrame:
    """Every past contest, a row per team in bracket order: seed, adjusted efficiency, and its share in each round. The
    efficiency is the season's last one, from the published season files, so it includes the tournament itself."""
    out = []
    for season in range(FIRST, current_season()):
        c = contest(season, lg == "womens")
        teams = json.loads((ROOT / "docs" / lg / "data" / f"season_{season}.json").read_text())["teams"]
        em = standard(pd.Series({t["id"]: t["adj_em"] for t in teams})).round(3)
        semis = [sorted(set(g["region"])) for _, g in c[c["round"] == 5].groupby("game")]
        slot = {(r, s): i for i, (r, s) in enumerate((r, s) for half in sorted(semis) for r in half for s in ORDER)}
        t = c.pivot_table(index=["region", "seed"], columns="round", values="share").rename(columns=lambda r: f"r{r}").round(5)
        who = c[c["round"] == 1].set_index(["region", "seed"])
        t["espn_id"], t["name"] = who["espn_id"], who["name"]
        t["em"] = t["espn_id"].map(em)
        t["slot"], t["season"] = [slot[k] for k in t.index], season
        out.append(t.reset_index().sort_values("slot"))
    return pd.concat(out)[["season", "slot", "region", "seed", "espn_id", "name", "em", *(f"r{r}" for r in range(1, 7))]]


def build() -> dict:
    from .model_cards import stamp
    for lg in LEAGUES:
        collect(lg).to_csv(ROOT / "history" / lg / "public_picks.csv", index=False)
    out = fit()
    for lg in LEAGUES:
        (ROOT / "artifacts" / lg / "public_picks.json").write_text(json.dumps(out, indent=1) + "\n")
        stamp("public_picks", league=lg)
    return out


# ------------------------------------------------------------------ this season's bracket
def for_bracket(tree, state: pd.DataFrame, season: int, projected: bool) -> dict | None:
    """What bracket.json holds: {"real": whether these are the contest's numbers, "shares": {"South|12": [share for
    rounds 1 to 6]}}. tree: bracket.Node, with its odds solved."""
    if not PATH.exists():
        return None
    from .bracket import leaf_teams
    lines = []   # (region, seed, teams) from top to bottom

    def rec(n):
        if n.left is None or n.round == 0:
            lines.append((n.region, n.seed, leaf_teams(n)))
        else:
            rec(n.left)
            rec(n.right)
    rec(tree)
    if len(lines) != 64 or any(not ts for _, _, ts in lines):
        return None
    got = None
    if not projected:
        try:
            got = by_line(contest(season), {str(state.at[t, "espn_id"]): (g, s) for g, s, ts in lines for t in ts if t in state.index})
        except Exception as e:   # the contest isn't up yet, or its feed changed
            print("public picks lookup failed:", e)
    if got:
        shares = {f"{g}|{s}": got[g, s] for g, s, _ in lines}
    else:
        z = standard(state["adjem"])
        em = np.array([max(float(z[t]) for t in ts) for _, _, ts in lines])
        guess = spread_picks(json.loads(PATH.read_text())["params"], np.array([s for _, s, _ in lines], float), em)
        shares = {f"{g}|{s}": row.tolist() for (g, s, _), row in zip(lines, guess)}
    return {"real": bool(got), "shares": {k: [round(float(x), 5) for x in v] for k, v in shares.items()}}
