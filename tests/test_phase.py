"""Regular season and postseason in the pros (hoop2vec/phase.py): which games count where, and the players' split."""
import json

import pandas as pd
import pytest

from hoop2vec import phase as PH
from hoop2vec import players as PL
from hoop2vec import wpa as W


def test_play_in_and_cup_finals_count_for_neither(monkeypatch):
    g = pd.DataFrame({"game_id": ["1", "2", "3", "4", "5", "6", "401353913"], "season_type": [2, 3, 5, 2, 2, 2, 2],
                      "note": [None, "East 1st Round - Game 1", "Play-In", "NBA Cup Championship", "NBA Cup - Group A",
                               "WNBA Commissioner's Cup Championship Presented by X", None]})
    assert set(PH.label(g)) == {"reg"}                         # college: one line a season
    monkeypatch.setattr(PH, "PRO_LEAGUE", True)
    assert PH.label(g).tolist() == ["reg", "post", "other", "other", "reg", "other", "other"]
    assert PH.label(g.drop(columns="note")).tolist() == ["reg", "post", "other", "reg", "reg", "reg", "other"]


def test_rows_are_tagged_from_the_schedule(tmp_path, monkeypatch):
    monkeypatch.setattr(PH, "PRO_LEAGUE", True)
    monkeypatch.setattr(PH, "RAW", tmp_path)
    (tmp_path / "pbp_schedule").mkdir()
    pd.DataFrame({"game_id": ["1", "2", None], "season_type": [2, 3, None], "note": [None, "Finals", None]}).to_parquet(
        tmp_path / "pbp_schedule" / "2026.parquet")
    assert PH.tag(pd.Series([2, 1, 9]), 2026).tolist() == ["post", "reg", "reg"]
    fetched = []

    def load_schedule(season, refresh_recent):
        fetched.append(season)
        pd.DataFrame({"game_id": ["7"], "season_type": [3], "note": [None]}).to_parquet(tmp_path / "pbp_schedule" / f"{season}.parquet")
    monkeypatch.setattr("hoop2vec.ingest.load_schedule", load_schedule)
    assert PH.tag(pd.Series(["7"]), 2025).tolist() == ["post"] and fetched == [2025]   # a missing schedule is fetched


def _season():
    """Five games for team A: three in the regular season, a play-in, and a playoff game. Player 1 plays 40 minutes in
    each, player 2 only in the regular season, and player 3 came over from B after the second game."""
    games = pd.DataFrame({"gid": [f"E{i}" for i in range(1, 6)], "date": pd.date_range("2027-04-01", periods=5),
                          "team_a": "A", "team_b": "B", "minutes": 240.0, "played": True})
    rows = [(i, d, t, p, m, b) for i, d in zip(games["gid"], games["date"])
            for t, p, m, b in (("A", 1, 40.0, 10.0 if i == "E5" else 2.0), ("A", 2, 20.0, -1.0), ("A" if i > "E2" else "B", 3, 30.0, 0.0))
            if not (p == 2 and i > "E3")]
    pg = pd.DataFrame(rows, columns=["muid", "date", "team", "pid", "min", "bpm"]).assign(obpm=0.0, dbpm=lambda d: d["bpm"])
    phase = pd.Series(["reg", "reg", "reg", "other", "post"], index=games["gid"])

    def live(team, pids):
        d = pg[pg["pid"].isin(pids)].assign(box=lambda x: x["min"] * x["bpm"], box_d=lambda x: x["min"] * x["dbpm"])
        d = d.groupby("pid").agg(games=("min", "size"), minutes=("min", "sum"), box=("box", "sum"), box_d=("box_d", "sum")).reset_index()
        d = d.assign(box_o=0.0, k=PL.K_MIN, prior=1.0, prior_o=0.0, prior_d=1.0, share=d["minutes"] / (5 * 48))
        d = d.assign(stint_slot=d["games"] * 48, since_slot=d["games"] * 48, stint_games=d["games"], since_games=d["games"],
                     share_play=d["minutes"] / d["games"] / 48, participation=1.0, avail=1.0, inches=78.0, experience=2.0,
                     returning=0.0)
        return d.assign(**{v: (d[p] * d["k"] + d[b]) / (d["k"] + d["minutes"]) for v, p, b in
                           (("value", "prior", "box"), ("o_value", "prior_o", "box_o"), ("d_value", "prior_d", "box_d"))})
    return games, pg, phase, {"A": live("A", [1, 2, 3])}


def test_a_season_splits_into_regular_season_and_playoffs():
    games, pg, phase, live = _season()
    t = PL.by_phase(live, pg, games, phase)
    reg, post = t["reg"].droplevel("team"), t["post"].droplevel("team")
    assert reg["games"].tolist() == [3, 3, 3] and reg.at[1, "minutes"] == 120
    assert reg.at[1, "share"] == pytest.approx(120 / (3 * 48))                  # over the regular season's team minutes
    assert reg.at[1, "value"] == pytest.approx((300 * 1 + 120 * 2) / (300 + 120))    # as if the other two never happened
    assert post.index.tolist() == [1, 3] and post.at[1, "games"] == 1 and post.at[1, "share"] == pytest.approx(40 / 48)
    assert post.at[1, "value"] == pytest.approx((300 * reg.at[1, "value"] + 40 * 10) / 340)      # starts from it


def test_a_traded_player_goes_under_the_team_he_finished_with():
    _, pg, _, live = _season()
    third = live["A"][live["A"]["pid"] == 3]
    both = {**live, "B": pd.concat([third, third.assign(pid=4)], ignore_index=True)}       # still on his old team too
    one = PL.one_team(both, pd.concat([pg, pg.assign(pid=4, team="B")]))
    assert set(one["A"]["pid"]) == {1, 2, 3} and set(one["B"]["pid"]) == {4}
    assert PL.one_team(live, pg) is live


def test_wins_added_split_by_phase():
    from test_wpa import league
    P, S, G = league()
    v, _ = W.values(P, S, G)
    G["phase"] = ["reg" if g < 90 else "other" if g < 95 else "post" for g in G["game_id"]]
    w, split = W.values(P, S, G)
    assert w["wpa"].to_numpy() == pytest.approx(v["wpa"].to_numpy())            # the season's total doesn't move
    by = split.pivot_table(index="pid", columns="phase", values="wpa", aggfunc="sum").loc[w.index]
    assert by.sum(axis=1).to_numpy() == pytest.approx(w["wpa"].to_numpy())
    assert by["reg"].to_numpy() == pytest.approx(w["reg_wpa"].to_numpy()) and by["post"].to_numpy() == pytest.approx(w["post_wpa"].to_numpy())
    one = W.values(P, S, G.assign(phase="reg"))[0]
    assert one["reg_rate"].to_numpy() == pytest.approx(one["rate"].to_numpy())  # nothing but regular season: the same rate


def test_player_files_keep_the_playoffs_apart(tmp_path, monkeypatch):
    from hoop2vec import careers
    pg = pd.DataFrame({"season": 2026, "pid": 101, "team": "Aces", "cls": "3", "player": "A", "inches": 76.0, "pos": "F", "muid": ["E1", "E2", "E3"], "date": pd.date_range("2026-08-01", periods=3),
                       **{c: 0.0 for c in ("fgm", "fga", "tpm", "tpa", "ftm", "fta", "orb", "drb", "reb", "ast", "stl", "blk", "tov", "pf", "obpm", "dbpm", "usg")},
                       "min": 30.0, "pts": [10.0, 20.0, 40.0], "bpm": [1.0, 3.0, 9.0]})
    monkeypatch.setattr(PL, "load_player_games", lambda seasons, refresh_current=True: pg)
    monkeypatch.setattr(careers, "PRO_LEAGUE", True)
    monkeypatch.setattr(careers, "of_games", lambda s: pd.Series({"1": "reg", "2": "reg", "3": "post"}))
    reg, post = (careers.career_rows(careers._career_espn({101}, [2026], k).assign(wpa=None))[101] for k in ("reg", "post"))
    assert [(r["g"], r["ppg"]) for r in reg] == [(2, 15.0)] and [(r["g"], r["ppg"]) for r in post] == [(1, 40.0)]
    z = careers.zone_counts(pd.DataFrame({"athlete_id": "1", "team_id": "9", "phase": ["reg", "post"], "p_rim_a": [3, 2], "p_rim_m": [2, 1]}))
    assert z.set_index("phase")["rim_a"].to_dict() == {"reg": 3, "post": 2}
    assert json.dumps(reg)
