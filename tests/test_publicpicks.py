"""How people pick (hoop2vec/publicpicks.py): the shares the pool odds draw other brackets from."""
import json

import numpy as np
import pandas as pd
import pytest

from hoop2vec import bracket as BR
from hoop2vec import publicpicks as PP

REGIONS = ["East", "South", "Midwest", "West"]
SEEDS = [(g, s) for g in REGIONS for s in PP.ORDER]
SUMS = [32, 16, 8, 4, 2, 1]
PLAY_IN = ("South", 16)   # two teams on this line until the opening round


def teams(line):
    g, s = line
    return [f"{g} {s}", f"{g} {s} b"] if line == PLAY_IN else [f"{g} {s}"]


NAMES = [t for x in SEEDS for t in teams(x)]
IDS = {t: str(i + 1) for i, t in enumerate(NAMES)}


@pytest.fixture
def state():
    em = {t: 30 - 2 * int(t.split()[1]) + REGIONS.index(t.split()[0]) for t in NAMES}
    return pd.DataFrame({"espn_id": pd.Series(IDS), "adjem": pd.Series(em, dtype=float)})


@pytest.fixture
def tree():
    def leaf(line):
        ts = [BR.Node(0, None, team=t, seed=line[1], region=line[0]) for t in teams(line)]
        return ts[0] if len(ts) == 1 else BR.Node(0, None, *ts, seed=line[1], slot="opening", region=line[0])
    nodes, rnd = [leaf(x) for x in SEEDS], 0
    while len(nodes) > 1:
        rnd += 1
        nodes = [BR.Node(rnd, None, a, b, slot=f"{rnd}-{i}") for i, (a, b) in enumerate(zip(nodes[::2], nodes[1::2]))]
    return nodes[0]


def feed(brackets=1_000_000):
    """A contest where the better seed's picks are even across regions. Its regions are numbers, and the line with two
    teams has a name of its own."""
    share = PP.spread_picks(json.loads(PP.PATH.read_text())["params"], np.array([s for _, s in SEEDS], float), np.zeros(64))
    return pd.DataFrame([{"region": REGIONS.index(g) + 1, "seed": s, "round": r + 1, "share": share[i, r], "count": int(share[i, r] * brackets),
                          "espn_id": "9999" if (g, s) == PLAY_IN else IDS[teams((g, s))[0]]} for i, (g, s) in enumerate(SEEDS) for r in range(6)])


def test_every_round_adds_up():
    p = json.loads(PP.PATH.read_text())["params"]
    s = PP.spread_picks(p, np.array([s for _, s in SEEDS], float), np.linspace(2, -1, 64))
    assert s.sum(0) == pytest.approx(SUMS) and (np.diff(s, axis=1) <= 0).all()


def test_the_scale_of_the_ratings_does_not_matter(state, tree):
    a = PP.for_bracket(tree, state, 2027, True)
    state["adjem"] = 3 * state["adjem"] + 5
    assert PP.for_bracket(tree, state, 2027, True) == a


def test_a_projected_field_never_asks_the_contest(monkeypatch, state, tree):
    monkeypatch.setattr(PP, "contest", lambda *a: pytest.fail("asked the contest"))
    out = PP.for_bracket(tree, state, 2027, True)
    assert out["real"] is False and len(out["shares"]) == 64
    assert np.sum(list(out["shares"].values()), axis=0) == pytest.approx(SUMS, abs=0.01)


def test_the_official_field_uses_the_real_picks(monkeypatch, state, tree):
    real = feed()
    monkeypatch.setattr(PP, "contest", lambda *a: real)
    out = PP.for_bracket(tree, state, 2027, False)
    assert out["real"] is True
    for line in [("East", 1), PLAY_IN]:   # the line with two teams counts too
        want = real[(real["region"] == REGIONS.index(line[0]) + 1) & (real["seed"] == line[1])].sort_values("round")["share"]
        assert out["shares"][f"{line[0]}|{line[1]}"] == pytest.approx(list(want), abs=1e-4)


def down(*a):
    raise RuntimeError("no contest")


@pytest.mark.parametrize("contest", [down, lambda *a: pd.DataFrame(), lambda *a: feed(brackets=500), lambda *a: feed().iloc[6:]],
                         ids=["down", "empty", "just opened", "a team missing"])
def test_it_guesses_when_the_contest_is_no_help(monkeypatch, state, tree, contest):
    monkeypatch.setattr(PP, "contest", contest)
    out = PP.for_bracket(tree, state, 2027, False)
    assert out["real"] is False and len(out["shares"]) == 64
