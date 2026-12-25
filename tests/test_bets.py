"""Simulated bets: picks from market snapshots, closing lines, grading, and the branch that keeps the record."""
import datetime as dt
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from hoop2vec import bets as B

PRM = {"spread": {"b": 0.25, "sd": 12.0, "cap": 8.0}, "total": {"b": 0.2, "sd": 14.0, "cap": 10.0}}
START = dt.datetime(2026, 12, 6, 23, 0, tzinfo=dt.timezone.utc)


def row(ts, **kw):
    base = {"ts": B._iso(ts), "league": "nba", "event_id": "7", "start": "2026-12-06T23:00Z", "state": "pre",
            "season": 2027, "home": "HOU", "away": "PHX", "book_rank": 0, "home_spread_cur": -4.5,
            "home_spread_odds_cur": -110, "away_spread_odds_cur": -110, "total_cur": 220.5, "over_odds_cur": -105,
            "under_odds_cur": -115, "model_margin_home": 9.5, "model_total": 220.0, "model_at": "2026-12-06 09:00 UTC"}
    return {**base, **kw}


def final(ts, hs, as_):
    return {"ts": B._iso(ts), "league": "nba", "event_id": "7", "start": "2026-12-06T23:00Z", "state": "post",
            "home_score": hs, "away_score": as_}


def apply(led, r, now=None):
    return B.update(led, [r], now or B._time(r["ts"]), get_params=lambda lg: PRM)


def test_payout_and_win_probability():
    assert B.payout(-110) == pytest.approx(0.9091, abs=1e-4) and B.payout(120) == 1.2
    assert B.win_prob(0.001, PRM["spread"]) == pytest.approx(0.5, abs=1e-3)
    assert B.win_prob(4, PRM["spread"]) == pytest.approx(0.5332, abs=1e-3)        # Phi(0.25 * 4 / 12)
    assert B.win_prob(30, PRM["spread"]) == B.win_prob(8, PRM["spread"])           # capped


def test_sized_stake_is_the_kelly_share_of_a_fixed_bankroll():
    ev = lambda p, odds: p * B.payout(odds) - (1 - p)  # noqa: E731
    assert B.stake({"ev": ev(0.54, -110), "odds": -110}) == pytest.approx(0.85)       # 3.4 percent of 25 units
    assert B.stake({"ev": ev(0.57, -110), "odds": -110}) == pytest.approx(2.425)      # a bigger edge, a bigger bet
    assert B.stake({"ev": ev(0.54, 120), "odds": 120}) == pytest.approx(25 * 0.188 / 1.2, abs=1e-3)
    assert B.stake({"ev": -0.02, "odds": -110}) == 0.0


def test_sized_record_makes_the_same_bets_with_different_stakes():
    bet = lambda ev, units: {"ev": ev, "odds": -110.0, "units": units}  # noqa: E731
    s = B._sized([bet(0.0909, 0.9091), bet(0.0091, -1.0)])       # won the big one, lost the small one
    assert s["risked"] == pytest.approx(2.75, abs=0.01) and s["units"] == pytest.approx(2.02, abs=0.01)
    assert s["roi"] == pytest.approx(0.7355, abs=1e-3)           # flat, the same two bets return -4.5 percent
    assert B._sized([]) == {"risked": 0, "units": 0, "roi": None}


def test_pick_takes_our_side_of_the_line_at_the_posted_price():
    p = B.make_pick(row(START - dt.timedelta(hours=3)), "spread", PRM)
    assert p["side"] == "home" and p["gap"] == 5.0 and p["line"] == -4.5 and p["odds"] == -110
    assert p["bet"] and p["ev"] > 0                                               # 5 points is past break-even
    t = B.make_pick(row(START - dt.timedelta(hours=3)), "total", PRM)
    assert t["side"] == "under" and t["odds"] == -115 and not t["bet"]             # half a point: a pick, not a bet
    assert B.make_pick(row(START, model_margin_home=None), "spread", PRM) is None  # no forecast, no pick
    assert B.make_pick(row(START), "spread", None) is None                          # no edge model, no pick
    far = B.make_pick(row(START, model_margin_home=30.0), "spread", PRM)
    assert not far["bet"] and far["note"]                                           # a 25-point gap is a data problem
    no_price = B.make_pick(row(START, home_spread_odds_cur=None), "spread", PRM)
    assert no_price["odds"] == B.DEFAULT_ODDS and no_price["odds_assumed"]


def test_one_pick_per_game_inside_the_window_then_close_then_grade():
    led = {}
    assert apply(led, row(START - dt.timedelta(hours=20))) == 0                    # basketball waits until 12 hours out
    assert apply(led, row(START - dt.timedelta(hours=11))) == 2                    # spread and total
    moved = row(START - dt.timedelta(hours=5), home_spread_cur=-6.5, model_margin_home=0.0)
    assert apply(led, moved) == 0 and led["nba:7:spread"]["line"] == -4.5          # a pick never changes
    assert apply(led, row(START - dt.timedelta(minutes=15), home_spread_cur=-6.0)) == 2
    s = led["nba:7:spread"]
    assert s["close"] == -6.0 and B.clv(s) == 1.5                                  # we hold -4.5; it closed -6
    assert B.clv(led["nba:7:total"]) == 0.0
    assert apply(led, row(START + dt.timedelta(minutes=5))) == 0                   # past the start: nothing to take
    assert apply(led, final(START + dt.timedelta(hours=3), 110, 104)) == 2
    assert s["result"] == "win" and s["units"] == pytest.approx(0.9091, abs=1e-4)  # won by 6, laying 4.5
    assert led["nba:7:total"]["result"] == "win" and led["nba:7:total"]["units"] == pytest.approx(100 / 115, abs=1e-4)
    assert apply(led, final(START + dt.timedelta(hours=4), 110, 104)) == 0         # graded once


def test_push_stale_snapshot_and_void():
    led = {}
    apply(led, row(START - dt.timedelta(hours=2), home_spread_cur=-6.0))
    apply(led, final(START + dt.timedelta(hours=3), 110, 104))
    assert led["nba:7:spread"]["result"] == "push" and led["nba:7:spread"]["units"] == 0.0
    led = {}
    old = row(START - dt.timedelta(hours=2))
    assert B.update(led, [old], START - dt.timedelta(hours=1), get_params=lambda lg: PRM) == 0   # an hour-old price
    apply(led, row(START - dt.timedelta(hours=2)))
    assert B.update(led, [], START + dt.timedelta(days=6), get_params=lambda lg: PRM) == 2
    assert led["nba:7:spread"]["result"] == "void" and led["nba:7:spread"]["units"] == 0.0


def test_a_neutral_game_whose_home_and_away_teams_are_traded_is_graded_by_team():
    ids = {"home_id": "10", "away_id": "21"}
    led = {}
    apply(led, row(START - dt.timedelta(hours=5), **ids))                          # HOU -4.5, our side is HOU
    turned = dict(home="PHX", away="HOU", home_id="21", away_id="10", home_spread_cur=6.0,
                  home_spread_odds_cur=-102, away_spread_odds_cur=-118)
    apply(led, row(START - dt.timedelta(minutes=15), **turned))
    s = led["nba:7:spread"]
    assert s["close"] == -6.0 and s["close_odds"] == -118 and B.clv(s) == 1.5       # still HOU's line and price
    assert led["nba:7:total"]["close"] == 220.5 and led["nba:7:total"]["close_odds"] == -115
    apply(led, {**final(START + dt.timedelta(hours=3), 100, 110), "home": "PHX", "away": "HOU", "home_id": "21",
                "away_id": "10"})
    assert s["result"] == "win" and (s["home_score"], s["away_score"]) == (110, 100)  # HOU by 10
    assert led["nba:7:total"]["result"] == "win"                                     # 210 points, under 220.5
    old = {k: v for k, v in s.items() if k not in ("home_id", "away_id")}
    assert B.swapped(old, turned) and not B.swapped(old, row(START)) and not B.swapped(old, final(START, 1, 0))


def test_a_line_that_contradicts_its_own_label_is_skipped():
    r = row(START - dt.timedelta(hours=3), details="HOU -4.5")
    assert not B.crossed(r) and B.crossed({**r, "home_spread_cur": 4.5})
    assert not B.crossed({**r, "details": "PHX 4.5"}) and B.crossed({**r, "details": "PHX -4.5"})
    assert not B.crossed({**r, "details": "EVEN", "home_spread_cur": 0.0}) and not B.crossed(row(START))
    led = {}
    assert apply(led, {**r, "home_spread_cur": 4.5}) == 0 and not led


def test_past_grades_are_corrected_once_and_picks_stay_put(tmp_path):
    rec = {"id": "x:1:spread", "league": "mens", "market": "spread", "start": "2026-12-12T17:00Z", "side": "home",
           "line": 3.5, "odds": -110.0, "bet": True, "close": -3.5, "home_score": 60.0, "away_score": 52.0,
           "result": "win", "units": 0.9091}
    fixes = {"date": "2026-12-25", "picks": {"x:1:spread": {"close": 3.5, "home_score": 52.0, "away_score": 60.0,
                                                            "result": "loss", "units": -1.0}, "x:2:spread": {}}}
    led = {rec["id"]: dict(rec)}
    assert B.correct(led, fixes) == 1 and B.correct(led, fixes) == 0
    got = led["x:1:spread"]
    assert got["result"] == "loss" and got["corrected"] == "2026-12-25" and (got["side"], got["line"]) == ("home", 3.5)
    assert B.correct({"x:1:spread": {k: v for k, v in rec.items() if k != "result"}}, fixes) == 0   # not graded yet


def test_the_committed_corrections_agree_with_themselves():
    fixes = json.loads(B.CORRECTIONS.read_text())
    assert len(fixes["picks"]) == 17
    for rid, new in fixes["picks"].items():
        assert rid.endswith(":spread") and set(new) == {"close", "close_at", "close_odds", "home_score", "away_score",
                                                        "result", "units"}
        assert (new["units"] > 0) == (new["result"] == "win")


def test_football_window_is_longer():
    led = {}
    r = row(START - dt.timedelta(hours=40), league="nfl")
    assert apply(led, r) == 2 and "nfl:7:spread" in led
    assert apply({}, row(START - dt.timedelta(hours=60), league="nfl")) == 0


def test_page_summary_and_round_trip(tmp_path):
    led = {}
    apply(led, row(START - dt.timedelta(hours=2)))
    apply(led, row(START - dt.timedelta(hours=2), event_id="8", model_margin_home=-2.0))
    apply(led, final(START + dt.timedelta(hours=3), 110, 104))
    B.save(led, START + dt.timedelta(hours=4), tmp_path)
    assert B.load(tmp_path) == led
    pg = json.loads((tmp_path / B.PAGE).read_text())
    top = pg["summary"][0]
    assert (top["league"], top["market"]) == ("all", "all")
    assert top["bets"]["w"] == 1 and top["bets"]["n"] == 1 and top["picks"]["n"] == 2
    assert top["bets"]["units"] == pytest.approx(0.91, abs=0.01) and top["bets"]["roi"] == pytest.approx(0.909, abs=1e-3)
    z = B.stake(led["nba:7:spread"])
    assert top["bets"]["sized"] == {"risked": round(z, 2), "units": round(z * led["nba:7:spread"]["units"], 2),
                                    "roi": pytest.approx(0.909, abs=1e-3)}
    day = ["2026-12-06", 0.91, 1, top["bets"]["sized"]["units"]]
    assert pg["curves"] == {"all": [day], "nba": [day]}
    assert pg["settled"][0]["stake"] == z and "sized" not in top["picks"]
    assert [b["away"] for b in pg["open"]] == ["PHX"] and pg["open"][0]["side"] == "away"   # game 8, still to play
    assert pg["settled"][0]["result"] == "win" and pg["picks"] == 4


# ------------------------------------------------------------------------------------------------ the bets branch
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "bets_data.sh"
ENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
       "GIT_COMMITTER_EMAIL": "t@t", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, env=ENV, check=True, capture_output=True, text=True).stdout.strip()


def sh(cwd, *args, check=True):
    return subprocess.run(["bash", "scripts/bets_data.sh", *args], cwd=cwd, env=ENV, check=check, capture_output=True,
                          text=True)


@pytest.mark.skipif(not shutil.which("git") or not shutil.which("bash"), reason="needs git and bash")
def test_bets_branch_keeps_its_history(tmp_path):
    remote = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(remote))
    git(tmp_path, "init", "-q", "-b", "main", "seed")
    (tmp_path / "seed" / ".gitignore").write_text("/data/\n")
    git(tmp_path / "seed", "add", ".")
    git(tmp_path / "seed", "commit", "-qm", "init")
    git(tmp_path / "seed", "push", "-q", str(remote), "main")
    clones = []
    for name in ("a", "b"):
        git(tmp_path, "clone", "-q", "-b", "main", str(remote), name)
        (tmp_path / name / "scripts").mkdir()
        shutil.copy(SCRIPT, tmp_path / name / "scripts" / "bets_data.sh")
        clones.append(tmp_path / name)
    a, b = clones
    sh(a, "pull")                                                   # no branch yet: an empty record, not an error
    (a / "data" / "bets" / "ledger.jsonl").write_text('{"id":"1"}\n')
    (a / "data" / "bets" / "bets.json").write_text("{}")
    sh(a, "push", "first pick")
    assert "no changes" in sh(a, "push", "again").stdout
    sh(b, "pull")
    assert (b / "data" / "bets" / "ledger.jsonl").read_text() == '{"id":"1"}\n'
    (b / "data" / "bets" / "ledger.jsonl").write_text('{"id":"1"}\n{"id":"2"}\n')
    sh(b, "push", "second pick")
    assert git(remote, "rev-list", "--count", "bets") == "2"         # commits stack; nothing is replaced
    assert git(remote, "ls-tree", "--name-only", "bets").split() == ["bets.json", "ledger.jsonl"]
    (a / "data" / "bets" / "ledger.jsonl").write_text('{"id":"1"}\n{"id":"3"}\n')
    assert sh(a, "push", "from an old copy", check=False).returncode != 0   # the branch moved: refused, nothing lost
    assert git(remote, "rev-list", "--count", "bets") == "2"
    sh(a, "pull")                                                   # a pull brings the newer record back
    assert '"2"' in (a / "data" / "bets" / "ledger.jsonl").read_text()


def test_track_record_compares_the_locked_forecast_with_the_locked_line(tmp_path):
    led = {}
    apply(led, row(START - dt.timedelta(hours=2), home_ml_cur=-200, away_ml_cur=170, home_id="1", away_id="2",
                   model_p_home=0.8))
    apply(led, row(START - dt.timedelta(hours=2), event_id="8", model_margin_home=-2.0))
    apply(led, row(START - dt.timedelta(hours=2), event_id="9", league="mens"))
    s = led["nba:7:spread"]
    assert s["model_p"] == 0.8 and s["market_p"] == pytest.approx(0.6429, abs=1e-3) and s["home_id"] == "1"
    # Later forecasts and lines can't touch a locked pick, so they can't touch the record either.
    apply(led, row(START - dt.timedelta(hours=1), model_margin_home=-20.0, home_spread_cur=-12.0))
    apply(led, final(START + dt.timedelta(hours=3), 110, 104))                    # home by 6: we said 9.5, line 4.5
    B.save(led, START + dt.timedelta(hours=4), tmp_path)
    t = json.loads((tmp_path / B.TRACK).read_text())
    nba = t["leagues"]["nba"]
    sm = nba["summary"]
    assert sm["n"] == 1 and sm["closer_n"] == 0 and sm["line_closer_n"] == 1 and sm["closer"] == 0.0
    assert sm["miss_model"] == 3.5 and sm["miss_line"] == 1.5
    assert sm["ats"] == {"w": 1, "l": 0, "push": 0, "win": 1.0} and sm["total"]["w"] == 1
    assert nba["series"] == [["2026-12-06", 3.5, 1.5, 1]]
    g = nba["graded"][0]
    assert g["closer"] == "line" and g["model"] == 9.5 and g["line"] == -4.5 and g["result"] == "win"
    assert [r["away"] for r in nba["open"]] == ["PHX"] and "closer" not in nba["open"][0]
    assert t["leagues"]["mens"]["summary"]["n"] == 0 and "total" not in t["leagues"]["mens"]["summary"]
    assert "wnba" not in t["leagues"]


def test_alert_lists_only_new_bets_in_plain_words(tmp_path):
    led = {}
    apply(led, row(START - dt.timedelta(hours=2)))
    spread = led["nba:7:spread"]
    assert spread["bet"] and spread["side"] == "home"
    assert B.new_bets(led, led) == []
    assert B.alert_text([]) is None
    subject, body = B.alert_text(B.new_bets({}, led))
    assert subject.startswith("hoop2vec: ") and "new bet" in subject
    assert "NBA: HOU -4.5. PHX at HOU, Sun Dec 6, 6:00 PM ET. Price -110" in body
    assert "a $5 bet wins $4.55" in body
    away = {**spread, "side": "away"}
    assert B.bet_line(away).startswith("NBA: PHX +4.5.")
    # the command compares an old copy of the ledger with the current one
    old = tmp_path / "old.jsonl"
    old.write_text("")
    B.save(led, START, tmp_path / "bets")
    assert "HOU -4.5" in B.alert(old, out=tmp_path / "bets")
    assert B.alert(tmp_path / "bets" / "ledger.jsonl", out=tmp_path / "bets") == ""
