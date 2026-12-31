"""The bracket once games have been played (hoop2vec/bracket.py): results settle the odds and the picks."""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import bracket as BR

IDS = {"1": "A", "2": "B", "3": "C", "4": "D"}
NOTE = "NCAA Men's Basketball Championship - South Region - "


def tree():
    leaf = lambda t, s: BR.Node(0, None, team=t, seed=s, region="South")  # noqa: E731
    left = BR.Node(1, None, leaf("A", 1), leaf("B", 16), slot="L", region="South")
    right = BR.Node(1, None, leaf("C", 8), leaf("D", 9), slot="R", region="South")
    return BR.Node(2, None, left, right, slot="T", region="South")


def game(rnd, home, away, winner=None):
    return {"season": 2026, "notes": NOTE + rnd, "home_id": home, "away_id": away, "completed": winner is not None,
            "home_winner": winner == home, "away_winner": winner == away}


def solved(monkeypatch, games):
    """The tree with these games in the feed. The better seed wins 80 percent of the time."""
    monkeypatch.setattr(BR, "predict_pairs", lambda b, s, df: pd.DataFrame(
        {"p_a": np.where(df["team_a"] < df["team_b"], 0.8, 0.2)}))
    t = tree()
    res = BR.enter_results(t, BR.rounds_won(pd.DataFrame(games), IDS))
    return BR.solve(t, None, pd.DataFrame(), 2026), res


def test_no_results_before_tipoff(monkeypatch):
    t, res = solved(monkeypatch, [game("1st Round", "1", "2"), game("1st Round", "3", "4")])
    assert res == {} and t.left.dist == pytest.approx({"A": 0.8, "B": 0.2})


def test_results_settle_the_odds(monkeypatch):
    t, res = solved(monkeypatch, [game("1st Round", "1", "2", "2"), game("1st Round", "3", "4")])
    assert res == {"L": "B"} and t.left.dist == {"A": 0.0, "B": 1.0}
    assert t.dist["A"] == 0 and sum(t.dist.values()) == pytest.approx(1)
    adv = BR.advancement(t)
    assert set(adv.index) == {"A", "B", "C", "D"} and adv.at["A", "r32"] == 0 and adv.at["B", "r32"] == 1
    assert BR.pair_probs(t)["L"] == [8000]   # what the model gave the matchup is kept
    for mode in ("likely", "pool"):
        BR.picks(t, mode)
        assert t.left.pick == "B" and t.left.pick_prob == 1 and t.pick != "A"
    assert all(p > 0 for _, p in BR.tree_json(t)["top"])


def test_a_later_game_fills_in_a_missing_result(monkeypatch):
    # B's first game has no result in the feed, but B is in the next round
    t, res = solved(monkeypatch, [game("1st Round", "1", "2"), game("2nd Round", "2", "3")])
    assert res == {"L": "B", "R": "C"} and t.dist == pytest.approx({"A": 0, "B": 0.8, "C": 0.2, "D": 0})


def test_final_total_waits_for_the_title_game():
    title = "NCAA Men's Basketball Championship - National Championship"
    g = lambda **k: pd.DataFrame([{**game("1st Round", "1", "2", "1"), "home_score": 80, "away_score": 60},  # noqa: E731
                                  {**game("", "1", "3", "1"), "notes": title, "home_score": 71.0, "away_score": 68.0, **k}])
    assert BR.final_total(g()) == 139 and BR.final_total(g(completed=False)) is None and BR.final_total(None) is None


def test_our_entry_is_saved_as_a_readers_is(monkeypatch):
    t, _ = solved(monkeypatch, [])
    BR.picks(t, "pool")
    assert BR.entry(t) == {"L": "South|1", "R": "South|8", "T": "South|1"}


def test_our_entry_locks_at_the_first_tipoff():
    g = pd.DataFrame([{**game("Opening Round", "3", "4"), "start": "2026-03-17T22:40Z"}, {**game("1st Round", "1", "2"), "start": "2026-03-19T16:15Z"}])
    at = lambda s: BR.tipped_off(g, pd.Timestamp(s))  # noqa: E731
    assert not at("2026-03-19T16:00Z") and at("2026-03-19T16:15Z") and not BR.tipped_off(None)
