"""Win probability added (hoop2vec/floor.py and hoop2vec/wpa.py): who was on the floor, who gets credit for a play,
and the season's totals."""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import floor as FL
from hoop2vec import wpa as W

HOME, AWAY = "1", "2"
STARTERS = {HOME: {"11", "12", "13", "14", "15"}, AWAY: {"21", "22", "23", "24", "25"}}
BOX = {**{str(i): (HOME, 40.0) for i in range(11, 17)}, **{str(i): (AWAY, 40.0) for i in range(21, 27)}}


def play(q, clock, typ, text, team=None, who=(), score=(0, 0), shot=False, made=False):
    return {"period": {"number": q}, "clock": {"displayValue": clock}, "type": {"text": typ}, "text": text,
            "team": {"id": team} if team else {}, "participants": [{"athlete": {"id": w}} for w in who],
            "homeScore": score[0], "awayScore": score[1], "shootingPlay": shot, "scoringPlay": made}


NBA = [
    play(1, "12:00", "Jumpball", "A vs. B"),
    play(1, "11:40", "Jump Shot", "A makes jumper (B assists)", HOME, ("11", "12"), (2, 0), True, True),
    play(1, "11:20", "Bad Pass Turnover", "C bad pass (D steals)", AWAY, ("21", "13"), (2, 0)),
    play(1, "11:00", "Substitution", "F enters the game for A", HOME, ("16", "11"), (2, 0)),
    play(1, "10:50", "Jump Shot", "F misses jumper (G blocks)", HOME, ("16", "22"), (2, 0), True),
    play(1, "10:48", "Defensive Rebound", "H defensive rebound", AWAY, ("23",), (2, 0)),
    play(1, "0:00", "End Period", "End of the 1st Quarter"),
    # F never came back out, but A plays before anyone subs in: A started the second quarter, F didn't
    play(2, "11:30", "Shooting Foul", "I shooting foul", AWAY, ("24",), (2, 0)),
    play(2, "11:30", "Free Throw - 1 of 2", "A makes free throw 1 of 2", HOME, ("11",), (3, 0), True, True),
    play(2, "11:30", "Free Throw - 2 of 2", "A misses free throw 2 of 2", HOME, ("11",), (3, 0), True),
    play(2, "11:00", "Substitution", "F enters the game for A", HOME, ("16", "11"), (3, 0)),
    play(2, "10:00", "Jump Shot", "B makes jumper", HOME, ("12",), (5, 0), True, True),
]


def rows(raw=NBA, league="nba"):
    return pd.DataFrame(FL.plays(raw, HOME, AWAY, STARTERS, BOX, league))


def home_five(r):
    return {r[f"h{i}"] for i in range(1, 6)}


def test_the_player_who_leaves_is_off_the_floor():
    d = rows()
    assert home_five(d[d.kind == FL.MAKE].iloc[0]) == {11, 12, 13, 14, 15}
    assert home_five(d[d.kind == FL.MISS].iloc[0]) == {16, 12, 13, 14, 15}


def test_changes_between_periods_come_from_who_plays_next():
    d = rows()
    q2 = d[d.q == 2]
    assert q2.iloc[0].kind == FL.START and q2.iloc[0].clock == 720
    assert home_five(q2.iloc[0]) == {11, 12, 13, 14, 15}
    assert home_five(q2.iloc[-1]) == {16, 12, 13, 14, 15}


def test_seconds_on_the_floor_add_up():
    r = FL.plays(NBA, HOME, AWAY, STARTERS, BOX, "nba")
    s = FL.seconds(r, "nba")
    assert sum(s[i] for i in range(11, 17)) == pytest.approx(5 * 1440)
    assert s[12] == pytest.approx(1440)


def test_games_without_substitutions_get_caught():
    horn = [play(q, "0:00", "Jump Shot", "B misses jumper", HOME, ("12",), (2, 0), True) for q in (1, 2)]
    raw = NBA[:6] + horn[:1] + NBA[6:] + horn[1:]                # something happens at the end of each period
    off = lambda game: W.minutes_off(FL.table(FL.plays(game, HOME, AWAY, STARTERS, BOX, "nba"), 7), box)[7]  # noqa: E731
    box = pd.DataFrame({"pid": [11, 12, 13, 14, 15, 16, 21, 22, 23, 24, 25], "game_id": 7,
                        "min": [2, 24, 24, 24, 24, 22, 24, 24, 24, 24, 24]})
    assert off(raw) < 0.2                                      # a change counts from the play before it
    assert off([p for p in raw if p["type"]["text"] != "Substitution"]) > W.MAX_OFF


def test_plays_name_the_passer_the_thief_and_the_blocker():
    d = rows()
    assert d[d.kind == FL.MAKE].iloc[0][["p1", "p2", "side"]].tolist() == [11, 12, 1]
    assert d[d.kind == FL.TOV].iloc[0][["p1", "p2", "side"]].tolist() == [21, 13, -1]
    assert d[d.kind == FL.MISS].iloc[0][["p1", "p2", "side"]].tolist() == [16, 22, 1]


def test_the_score_moves_on_the_basket():
    foul = play(1, "5:00", "Shooting Foul", "I shooting foul", AWAY, ("24",), (2, 0))           # both points already here
    ft = [play(1, "5:00", f"Free Throw - {n} of 2", f"A makes free throw {n} of 2", HOME, ("11",), (n, 0), True, True) for n in (1, 2)]
    three = play(1, "4:40", "Jump Shot", "B makes 25-foot step back jumpshot", HOME, ("12",), (5, 0), True, True) | {"scoreValue": 3}
    assert rows([foul, *ft, three])["hs"].tolist() == [0, 0, 1, 2, 5]
    assert rows([foul, ft[1], three])["hs"].tolist() == [0, 2, 2, 5]        # a free throw is missing: the feed's score


def test_games_read_the_old_way_are_read_again(tmp_path, monkeypatch):
    from hoop2vec import ingest as I
    monkeypatch.setattr(I, "PROC", tmp_path)
    monkeypatch.setattr(I, "season_dir", lambda s: tmp_path / str(s))
    monkeypatch.setattr(I, "READING", 2)
    monkeypatch.setattr(I, "load_schedule", lambda *a: pd.DataFrame({"game_id": ["1", "2"], "completed": True, "season_type": 2}))
    asked = []
    row = lambda g, hs: pd.DataFrame({"game_id": [g], "hs": [hs]})  # noqa: E731
    monkeypatch.setattr(I, "_fetch", lambda g, s: asked.append(g) or ({"game_id": g}, [], [], [], [], [], row(int(g), 9)))
    (tmp_path / "2027").mkdir()
    (tmp_path / "wpa").mkdir()
    save = lambda **t: [d.to_parquet(tmp_path / "2027" / f"{k}.parquet") for k, d in t.items()]  # noqa: E731
    save(games=pd.DataFrame({"game_id": ["1", "2"]}), floor=pd.concat([row(1, 0), row(2, 0)]),
         floor_games=pd.DataFrame({"game_id": ["1", "2"], "reading": [np.nan, 2]}))      # nothing noted: the first way
    scores = tmp_path / "wpa" / "2027.abc.pkl"
    scores.touch()
    I.ingest_season(2027, shots=False, states=False, floor=True)
    assert asked == ["1"] and not scores.exists()
    assert pd.read_parquet(tmp_path / "2027" / "floor.parquet").set_index("game_id")["hs"].to_dict() == {1: 9, 2: 0}
    I.ingest_season(2027, shots=False, states=False, floor=True)
    assert asked == ["1"]


def test_charges_and_blocks_are_fouls():
    kind = lambda typ, text: FL._kind({"type": {"text": typ}, "text": text})  # noqa: E731
    fouls = ("Offensive Charge", "offensive charge"), ("Shooting Block", "shooting block foul"), ("PersonalTake", "take foul")
    assert {kind(*f) for f in fouls} == {FL.FOUL}
    assert kind("Offensive Foul Turnover", "offensive foul turnover") == FL.TOV
    assert kind("Technical Foul", "technical foul") == FL.OTHER


def test_college_steals_join_the_turnover():
    raw = [play(1, "19:40", "Lost Ball Turnover", "C Turnover.", AWAY, ("21",)),
           play(1, "19:40", "Steal", "D Steal.", HOME, ("13",)),
           play(1, "19:20", "Substitution", "F subbing in for Home", HOME, ("16",)),
           play(1, "19:20", "Substitution", "A subbing out for Home", HOME, ("11",)),
           play(1, "19:00", "JumpShot", "F missed Jumper.", HOME, ("16",), shot=True)]
    d = rows(raw, "mens")
    t = d[d.kind == FL.TOV]
    assert len(t) == 1 and t.iloc[0][["p1", "p2"]].tolist() == [21, 13]
    assert home_five(d.iloc[-1]) == {16, 12, 13, 14, 15}


# ---------------------------------------------------------------- win probability and credit
def scored():
    F = FL.table(FL.plays(NBA, HOME, AWAY, STARTERS, BOX, "nba"), 7)
    G = pd.DataFrame({"game_id": [7], "home_id": [HOME], "away_id": [AWAY], "home_score": [5], "away_score": [0],
                      "neutral": [False]})
    model, temp = W._model()
    return W.score_plays(F, G, model, temp), G


def test_even_teams_start_at_fifty_percent():
    model, temp = W._model()
    d = np.array([0, 0, 3, -3, 10, 20.0])
    p = W.even(model, temp, d, np.full(6, 1), np.full(6, 600.0))
    assert p[:2] == pytest.approx([0.5, 0.5])
    assert p[2] + p[3] == pytest.approx(1)
    assert 0.5 < p[2] < p[4] < p[5] < 1


def test_every_change_goes_to_a_play():
    X, _ = scored()
    assert X["dw"].iloc[-1] > 0                               # the last play runs to the final result
    breaks = (X["kind"] == FL.START).to_numpy()
    assert (X["dw"].to_numpy()[breaks] == 0).all()
    assert X["dt"].sum() == pytest.approx(720 - 648 + 120)     # up to each quarter's last listed play


def season_of(*games):
    """Floor rows and games for copies of the same game: {game_id: (final score, how its rows differ)}."""
    good = FL.table(FL.plays(NBA, HOME, AWAY, STARTERS, BOX, "nba"), 0)
    F = pd.concat([change(good.assign(game_id=g)) for g, _, change in games], ignore_index=True)
    G = pd.DataFrame([{"game_id": g, "home_id": HOME, "away_id": AWAY, "home_score": h, "away_score": a, "neutral": False}
                      for g, (h, a), _ in games])
    return F, G


def test_a_game_that_ends_on_the_wrong_score_is_added_up_again():
    same = lambda d: d  # noqa: E731
    stuck = lambda d: d.assign(hs=d["hs"] + 2 * (d["kind"].eq(FL.FOUL).cumsum() > 0))  # noqa: E731  goes up on a foul
    F, G = season_of((1, (5, 0), same), (2, (5, 0), stuck), (3, (5, 0), lambda d: d.iloc[:-1]),      # no last basket
                     (4, (0, 1), same), (5, (9, 0), same))                 # the wrong winner, and too far off
    d = W._mend(F, G)
    assert d["game_id"].unique().tolist() == [1, 2, 3]
    hs = d[d["kind"] != FL.START].groupby("game_id")["hs"].agg(list)
    assert hs[1] == hs[2] and hs[3] == hs[1][:-1]


def test_all_star_games_dont_count(tmp_path, monkeypatch):
    from hoop2vec import ingest
    F, G = season_of((1, (5, 0), lambda d: d), (2, (5, 0), lambda d: d))
    G.loc[1, ["home_id", "away_id"]] = "31", "32"
    F.to_parquet(tmp_path / "floor.parquet")
    G.to_parquet(tmp_path / "games.parquet")
    pd.DataFrame({"game_id": [1], "athlete_id": ["11"], "min": [0.0]}).to_parquet(tmp_path / "player_games.parquet")
    pd.DataFrame({"team": ["Home", "Away"], "espn_id": [HOME, AWAY]}).to_csv(tmp_path / "team_meta.csv", index=False)
    monkeypatch.setattr(ingest, "season_dir", lambda s: tmp_path)
    for k, v in {"ARTIFACTS": tmp_path, "COLLEGE": False, "tag": lambda ids, s: "reg"}.items():
        monkeypatch.setattr(W, k, v)
    F, G = W._games(2008)
    assert set(F["game_id"]) == set(G["game_id"]) == {1}


def test_shares():
    X, _ = scored()
    c = W.named(X).groupby("pid")["credit"].sum()
    make, tov, miss = (X[X.kind == k].iloc[0].dw for k in (FL.MAKE, FL.TOV, FL.MISS))
    ft = X[X.kind.isin((FL.FT_MAKE, FL.FT_MISS))].dw
    assert c[13] == pytest.approx(tov)                         # a steal, in full
    assert c[21] == pytest.approx(-tov / 2)                    # the turnover, half
    assert c[22] == pytest.approx(-miss)                       # a block, in full
    assert c[24] == pytest.approx(-ft.sum() / 2)               # half of the free throws his foul gave away
    assert c[11] == pytest.approx(make / 3 + ft.sum())         # an assisted basket, then his free throws
    assert c[12] == pytest.approx(make / 3 + X.iloc[-1].dw / 2)


def test_points_follow_the_score_and_the_ball():
    X, _ = scored()
    first = lambda k: X[X.kind == k].iloc[0].pts  # noqa: E731
    assert first(FL.MAKE) == pytest.approx(2 - W.BALL)         # two points, and the other team gets the ball
    assert first(FL.TOV) == pytest.approx(2 * W.BALL)          # the ball changes hands
    missed = 3 + W.BALL * (2 * W.KEEP[FL.FT_MISS] - 1)         # up 3, and a missed free throw usually gives up the ball
    assert X["pts"].iloc[-1] == pytest.approx(5 - missed)      # the last play ends on the score
    assert (X.loc[X.kind == FL.START, "pts"] == 0).all()


def test_play_points_split_by_end_of_the_floor_and_skip_garbage_time():
    X, _ = scored()
    c = W.play_points(X).set_index("pid")
    ft = X[X.kind.isin((FL.FT_MAKE, FL.FT_MISS))].pts.sum()
    assert c.loc[13].tolist() == pytest.approx([7, 0, 2 * W.BALL])                   # a steal is all defense
    assert c.loc[11, ["off", "def"]].tolist() == pytest.approx([(2 - W.BALL) / 3 + ft, 0])
    assert c.at[24, "def"] == pytest.approx(-ft / 2) and c.at[24, "off"] == 0        # so is a foul
    for wrong in ({"lev": W.GARBAGE / 2}, {"pts": 20.0}):                            # or a typo in the running score
        assert (W.play_points(X.assign(**wrong))[["off", "def"]] == 0).all(axis=None)


def test_box_credit_agrees_with_the_plays():
    away3 = play(1, "10:20", "Jump Shot", "C makes three (E assists)", AWAY, ("21", "22"), (2, 3), True, True)
    raw = NBA[:3] + NBA[4:6] + [
        away3, play(1, "10:00", "Jump Shot", "L makes jumper", HOME, ("15",), (4, 3), True, True),
        play(1, "9:40", "Jump Shot", "I misses jumper", AWAY, ("24",), (4, 3), True),
        play(1, "9:38", "Offensive Rebound", "J offensive rebound", AWAY, ("25",), (4, 3)),
        play(1, "9:30", "Bad Pass Turnover", "J bad pass (D steals)", AWAY, ("25", "13"), (4, 3)),
        play(1, "9:10", "Jump Shot", "K misses jumper", HOME, ("14",), (4, 3), True)]
    F = FL.table(FL.plays(raw, HOME, AWAY, STARTERS, BOX, "nba"), 7)
    G = pd.DataFrame({"game_id": [7], "home_score": [4], "away_score": [3]})
    plays = W.play_points(W.score_plays(F, G, *W._model())).set_index("pid")
    counts = {15: {"fgm": 1, "fga": 1, "p_smid_unast": 1}, 13: {"stl": 2}, 16: {"fga": 1}, 23: {"drb": 1}, 24: {"fga": 1},
              21: {"fgm": 1, "fga": 1, "tpm": 1, "tpa": 1, "p_ab3_ast": 1, "tov": 1}, 25: {"orb": 1, "tov": 1},
              22: {"blk": 1, "ast": 1, "p_ast_given_ab3": 1}}
    box = pd.DataFrame(counts).T.reindex(columns=[*set().union(*counts.values()), "ftm", "fta", "pf", "p_fga"])
    box = box.assign(game_id="7", p_fga=box["fga"])
    c = W.box_credit(box)
    assert c.loc[:, ["off", "def"]].to_numpy() == pytest.approx(plays.loc[c.index, ["off", "def"]].to_numpy())
    assert W.box_credit(box.assign(p_fga=np.nan)).isna().all(axis=None)              # no play-by-play that night


def test_play_credit_history_round_trip(tmp_path, monkeypatch):
    from hoop2vec import ingest
    monkeypatch.setattr(W, "CREDIT", tmp_path / "play_credit.parquet")
    monkeypatch.setattr(W, "current_season", lambda: 2027)
    monkeypatch.setattr(W, "FIRST_SEASON", 2025)
    monkeypatch.setattr(ingest, "season_dir", lambda s: tmp_path / str(s))
    P = pd.DataFrame({"game_id": [7, 7], "pid": [11, 21], "off": [1.234, -0.5], "def": [0.0, 2.0]})
    monkeypatch.setattr(W, "scored", lambda s: (P.assign(off=P["off"] + s - 2025), None, None))
    for s in (2025, 2026, 2027):
        (tmp_path / str(s)).mkdir()
        (tmp_path / str(s) / "floor.parquet").touch()
    W.save_credit()
    assert sorted(set(pd.read_parquet(W.CREDIT)["season"])) == [2025, 2026]          # completed seasons only
    c = W.play_credit([2025, 2026, 2027])                                            # this one comes from its plays
    assert c.loc[c.athlete_id == 11, "off"].tolist() == pytest.approx([1.23, 2.23, 3.234])
    assert W.play_credit([]).empty


# ---------------------------------------------------------------- a season
def league(seed=0, n_teams=6, games=120, lift=0.0):
    """A made-up season. Player 0 of team 0 helps his team every second but no play ever names him; player 0 of team 1
    has the same help named. ``lift``: how much worse team 5 is, player for player."""
    rng = np.random.default_rng(seed)
    pid = lambda t, k: 100 * (t + 1) + k  # noqa: E731
    val = {pid(t, k): (-lift if t == 5 else 0.0) for t in range(n_teams) for k in range(8)}
    val[pid(0, 0)] = val[pid(1, 0)] = 6e-5
    S, P, G = [], [], []
    for g in range(games):
        h, a = rng.choice(n_teams, 2, replace=False)
        G.append({"game_id": g, "home_id": str(h), "away_id": str(a), "neutral": False})
        on, credit = {}, {}
        for _ in range(12):
            five = [[pid(t, k) for k in rng.choice(8, 5, replace=False)] for t in (h, a)]
            dw = 200 * (sum(val[x] for x in five[0]) - sum(val[x] for x in five[1])) + rng.normal(0, 0.004)
            S.append([g, *sorted(five[0]), *sorted(five[1]), dw, 200.0])
            for side, f in ((1, five[0]), (-1, five[1])):
                for x in f:
                    on[x, side] = on.get((x, side), 0) + 200.0
                    credit[x] = credit.get(x, 0) + (200 * val[x] if x != pid(0, 0) else 0)
        P += [{"game_id": g, "pid": x, "side": s, "sec": v, "lsec": v, "credit": credit[x]} for (x, s), v in on.items()]
    return pd.DataFrame(P), pd.DataFrame(S, columns=["game_id"] + W.SLOTS + ["dw", "lsec"]), pd.DataFrame(G)


def test_a_player_no_play_names_still_shows_up():
    P, S, G = league()
    v, _ = W.values(P, S, G, pull=300)
    assert v["wpa"].sum() == pytest.approx(0, abs=1e-9)
    assert set(v.index[:2]) == {100, 200}
    assert v.at[100, "floor"] > 0.3 and v.at[100, "plays"] < 0.05
    assert v.at[200, "plays"] > 0.3 and abs(v.at[200, "floor"]) < v.at[100, "floor"] / 2


def test_weak_opponents_count_for_less():
    P, S, G = league(lift=6e-5)
    on, off = W.values(P, S, G)[0], W.values(P, S, G, schedule=0)[0]
    assert off["sched"].abs().max() == 0
    T = W.teams(S, G)
    assert T.idxmin() == "5"
    own = lambda x: (x["sched"] / x["lmin"]).groupby(x.index // 100 - 1).mean()  # noqa: E731
    assert own(on).idxmax() == 5                               # everyone else got to play the weak team


def test_a_traded_player_splits_by_team():
    P, S, G = league()
    v, split = W.values(P, S, G)
    assert split.groupby("pid")["wpa"].sum().sort_index().to_numpy() == pytest.approx(v["wpa"].sort_index().to_numpy())
    G.loc[G.game_id >= 60, ["home_id", "away_id"]] = G.loc[G.game_id >= 60, ["home_id", "away_id"]].replace("0", "9")
    v, split = W.values(P, S, G)                               # team 0's players all move to team 9 halfway through
    mine = split[split.pid == 100].set_index("team_id")
    assert set(mine.index) == {"0", "9"} and mine["wpa"].sum() == pytest.approx(v.at[100, "wpa"])
    assert mine["games"].sum() == v.at[100, "games"]


def test_career_lines_match_by_team(tmp_path, monkeypatch):
    from hoop2vec.careers import _wpa
    monkeypatch.setattr(W, "HISTORY", tmp_path / "wpa.parquet")
    pd.DataFrame({"season": [2025, 2025, 2026], "athlete_id": [7, 7, 7], "team_id": [1, 2, 3], "games": 1,
                  "min": 10.0, "wpa": [1.0, -0.5, 2.0]}).to_parquet(tmp_path / "wpa.parquet")
    now = (None, pd.DataFrame({"pid": [7], "team_id": ["1"], "wpa": [0.25]}))
    won = W.by_season(2027, now)
    assert won["season"].tolist() == [2025, 2025, 2026, 2027]
    lines = pd.DataFrame({"season": [2025, 2025, 2026, 2027, 2027], "pid": [7, 7, 7, 7, 8],
                          "team": ["Aces", "Lynx", "Renamed", "Aces", "Aces"]})
    w = _wpa(lines, won, {"1": "Aces", "2": "Lynx", "3": "Old name"}, int)
    assert w.tolist()[:4] == [1.0, -0.5, 2.0, 0.25] and np.isnan(w[4])
