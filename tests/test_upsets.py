"""Upset rates by seed line (hoop2vec/upsets.py) and the matchup table the bracket's upset mode reads."""
import json

import numpy as np
import pandas as pd

from hoop2vec import bracket as BR
from hoop2vec import upsets as UP
from hoop2vec.config import ROOT


def test_fit_recovers_seed_curve():
    rng = np.random.default_rng(0)
    true = np.linspace(0, 3, 16)
    rows = []
    for s in range(2008, 2020):
        for _ in range(60):
            hi, lo = sorted(rng.choice(np.arange(1, 17), 2, replace=False))
            up = rng.random() < 1 / (1 + np.exp(true[lo - 1] - true[hi - 1]))
            rows.append({"season": s, "round": 1 + int(rng.integers(0, 4)), "w_seed": lo if up else hi,
                         "l_seed": hi if up else lo, "winner": "a", "loser": "b", "from_opening": False})
    out = UP.fit(pd.DataFrame(rows))
    v = np.array(out["strength"])
    assert len(v) == 16 and v[0] == 0 and np.all(np.diff(v) >= 0)
    assert abs(v[-1] - true[-1]) < 0.8
    assert out["tournaments"] == 12 and set(out["rounds"]) == {"1", "2", "3", "4", "5", "6"}


def test_committed_rates_are_sane():
    for lg in ("mens", "womens"):
        r = json.loads((ROOT / "artifacts" / lg / "upset_rates.json").read_text())
        v = np.array(r["strength"])
        assert len(v) == 16 and np.all(np.diff(v) >= 0)
        assert r["tournaments"] >= 15 and 1 <= r["rounds"]["1"]["mean"] <= 12
        # 1 vs 16 is rarer than 8 vs 9 is
        assert UP.p_upset(v, 1, 16) < 0.1 < UP.p_upset(v, 8, 9) < 0.6


def test_pair_probs_order():
    leaf = lambda t, s: BR.Node(0, None, team=t, seed=s)  # noqa: E731
    left = BR.Node(1, None, leaf("A", 1), leaf("B", 16), slot="L")
    right = BR.Node(1, None, leaf("C", 8), leaf("D", 9), slot="R")
    top = BR.Node(2, None, left, right, slot="T")
    left.game_probs = {("A", "B"): 0.9}
    right.game_probs = {("C", "D"): 0.5}
    top.game_probs = {("A", "C"): 0.7, ("A", "D"): 0.75, ("B", "C"): 0.1, ("B", "D"): 0.00001}
    out = BR.pair_probs(top)
    assert out == {"L": [9000], "R": [5000], "T": [7000, 7500, 1000, 1]}
    assert BR.leaf_teams(top) == ["A", "B", "C", "D"]
