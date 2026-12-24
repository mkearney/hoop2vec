"""Nothing that happened after a game may reach its forecast.

Builds every model input for a small made-up league twice: once with the whole season, and once the way it looked on one
morning, with everything after that day taken out. Games already played have to get the same inputs both times, and so
do the next day's games. The league has the things that have leaked before: midseason trades and call-ups, players who
miss games, forfeits, postponed games, and games with no box score.
"""
import numpy as np
import pandas as pd
import pytest

from hoop2vec import config, features, homecourt, memo

SEASONS = (2022, 2023, 2024, 2025)
TEAMS = [f"Team {x}" for x in "ABCDEFGHIJKL"]
CUT = 55            # days into the last season
BOX = ["fgm", "fga", "tpm", "tpa", "ftm", "fta", "orb", "drb", "trb", "ast", "stl", "blk", "tov", "pf", "pts"]


def day(season, k):
    return pd.Timestamp(config.season_start(season)) + pd.Timedelta(days=int(k))


def made_up_league(seed=1):
    """(games, player logs) for four seasons of a 12-team league."""
    rng = np.random.default_rng(seed)
    skill, home = {}, {t: (30 + 1.5 * i, -120 + 4.0 * i) for i, t in enumerate(TEAMS)}
    roster = {t: [100 * i + j for j in range(9)] for i, t in enumerate(TEAMS)}
    new_pid = 5000
    for p in sum(roster.values(), []):
        skill[p] = 8.0 if p % 100 == 0 else rng.normal(0, 2)        # each team has a star
    games, logs = [], []
    for s in SEASONS:
        if s > SEASONS[0]:      # over the summer, two players leave each team and one of them signs with the next one
            gone = {t: list(rng.choice([p for p in roster[t] if skill[p] < 8], 2, replace=False)) for t in TEAMS}
            for i, t in enumerate(TEAMS):
                skill[new_pid] = rng.normal(0, 2)
                roster[t] = [p for p in roster[t] if p not in gone[t]] + [gone[TEAMS[i - 1]][0], new_pid]
                new_pid += 1
        late = {t: [] for t in TEAMS}
        for k in range(0, 100, 4):
            if k == 72:         # after the cut: half the teams trade away their best player, and every team calls one up
                for a, b in zip(TEAMS[::2], TEAMS[1::2]):
                    a, b = (a, b) if s % 2 == 0 else (b, a)
                    star = max(roster[a], key=skill.get)
                    roster[a].remove(star)
                    roster[b].append(star)
                for t in TEAMS:
                    skill[new_pid] = 9.0
                    late[t].append(new_pid)
                    new_pid += 1
            order = rng.permutation(TEAMS)
            for n, (a, b) in enumerate(zip(order[::2], order[1::2])):
                loc = int(rng.choice([1, -1, 0], p=[.45, .45, .1]))
                gid = f"{s}-{k}-{n}"
                g = {"season": s, "date": day(s, k + rng.integers(0, 2)), "gid": gid, "team_a": a, "team_b": b, "loc": loc,
                     "neutral": loc == 0, "type": "conf", "played": True, "ot": 0, "poss": float(rng.integers(64, 74)),
                     "minutes": 5.0 * config.GAME_MINUTES}
                lost = {}
                for x, t in (("a", a), ("b", b)):
                    on = rng.permutation([p for p in roster[t] + late[t] if rng.random() > 0.12])[:9]
                    m = rng.dirichlet(np.full(len(on), 6.0)) * g["minutes"]
                    q = sum(mi * skill[p] for mi, p in zip(m, on)) / config.GAME_MINUTES
                    tpa, fga, fta = int(rng.integers(15, 28)), int(rng.integers(54, 66)), int(rng.integers(10, 24))
                    tpm, ftm = rng.binomial(tpa, .34), rng.binomial(fta, .72)
                    two = rng.binomial(fga - tpa, float(np.clip(.5 + q / 100 + .02 * (loc if x == "a" else -loc), .2, .8)))
                    line = {"fgm": two + tpm, "fga": fga, "tpm": tpm, "tpa": tpa, "ftm": ftm, "fta": fta,
                            "orb": rng.integers(5, 14), "drb": rng.integers(18, 30), "ast": rng.integers(8, 20),
                            "stl": rng.integers(3, 10), "blk": rng.integers(1, 7), "tov": rng.integers(8, 18),
                            "pf": rng.integers(10, 22), "pts": 2 * two + 3 * tpm + ftm}
                    line["trb"] = line["orb"] + line["drb"]
                    g |= {f"{x}_{c}": float(line[c]) for c in BOX} | {f"pts_{x}": float(line["pts"])}
                    lost[t] = [{"season": s, "muid": gid, "team": t, "pid": float(p), "min": float(mi),
                                "bpm": skill[p] + (v := rng.normal(0, 4)), "obpm": .6 * (skill[p] + v),
                                "dbpm": .4 * (skill[p] + v), "date": g["date"], "cls": "Jr", "inches": 78.0}
                               for p, mi in zip(on, m)]
                if g["pts_a"] == g["pts_b"]:
                    g["pts_a"] += 1
                odd = rng.random()
                if odd < .02:       # a forfeit
                    g |= {"pts_a": 2.0, "pts_b": 0.0, "poss": np.nan} | {f"{x}_{c}": np.nan for x in "ab" for c in BOX}
                elif odd < .06:     # no box score
                    g |= {"poss": np.nan} | {f"{x}_{c}": np.nan for x in "ab" for c in BOX}
                elif odd < .08 and k < 40 or k == n == 0:       # postponed, and never made up
                    g |= {"played": False, "pts_a": 0.0, "pts_b": 0.0}
                if odd >= .06 and g["played"]:
                    logs += lost[a] + lost[b]
                where = home[a if loc >= 0 else b]
                g |= {"v_lat": where[0], "v_lon": where[1]} | {
                    f"dist_{x}": float(np.hypot(home[t][0] - where[0], home[t][1] - where[1]) * 100)
                    for x, t in (("a", a), ("b", b))}
                games.append(g)
    G = pd.DataFrame(games).assign(is_ncaa=False, ncaa_round=np.nan, seed_a=np.nan, seed_b=np.nan, torvik_p_a=np.nan,
                                   a_id="", b_id="", city="", state="", region="")
    P = pd.DataFrame(logs).assign(ortg=np.nan)
    return G.sort_values(["date", "gid"]).reset_index(drop=True), P


def season_table(logs):
    """Each player's season so far, from his game logs."""
    q = logs.assign(w=logs["min"])
    for c in ("bpm", "obpm", "dbpm"):
        q[c] = q[c] * q["w"]
    t = q.groupby(["season", "pid"]).agg(team=("team", "last"), cls=("cls", "last"), gp=("min", "size"), w=("w", "sum"),
                                         bpm=("bpm", "sum"), obpm=("obpm", "sum"), dbpm=("dbpm", "sum")).reset_index()
    for c in ("bpm", "obpm", "dbpm"):
        t[c] /= t["w"]
    return t.assign(mpg=t["w"] / t["gp"], rec_rank=np.nan, player=t["pid"].astype(str)).drop(columns="w")


def build(folder, today, games, logs):
    folder.mkdir()
    conf = pd.DataFrame([(s, t, "Conf", np.nan, np.nan, np.nan) for s in SEASONS for t in TEAMS],
                        columns=["season", "team", "conf", "t_adjoe", "t_adjde", "t_barthag"])
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("HOOP2VEC_TODAY", str(today.date()))
        mp.setattr(features, "PROC", folder)
        mp.setattr(homecourt, "PROC", folder)
        mp.setattr(memo, "DIR", folder)
        mp.setattr(features, "COACHING", False)
        mp.setattr(features, "_enough", lambda sub: len(sub) > 20)      # let 12 teams' priors use their rosters
        return features.build(games, logs, season_table(logs), conf)[0].set_index("gid").sort_index()


@pytest.fixture(scope="module")
def tables(tmp_path_factory):
    """The inputs built a year later, with everything known, and the ones built the morning after the cut."""
    games, logs = made_up_league()
    cut = day(SEASONS[-1], CUT)
    late = games["date"] > cut
    then = games.copy()
    then.loc[late, "played"] = False
    then.loc[late, ["pts_a", "pts_b"]] = 0.0
    then.loc[late, ["poss"] + [f"{x}_{c}" for x in "ab" for c in BOX]] = np.nan
    tmp = tmp_path_factory.mktemp("leakage")
    whole = build(tmp / "whole", cut + pd.DateOffset(years=1), games, logs)
    return whole, build(tmp / "then", cut + pd.Timedelta(days=1), then, logs[logs["date"] <= cut]), cut


def differences(a, b, skip=()):
    """The inputs that aren't the same in both tables, with the biggest gap in each."""
    cols = [c for c in a.select_dtypes("number") if c not in {"pts_a", "pts_b", "margin", "poss", *skip}]
    assert len(cols) > 60
    x, y = a[cols].astype(float), b.loc[a.index, cols].astype(float)
    gap = (x - y).abs().max().where((x.isna() == y.isna()).all(), np.inf)
    return gap[gap > 1e-6].to_dict()


def test_inputs_never_use_later_games(tables):
    whole, then, cut = tables
    old = whole[whole["date"] <= cut]
    assert len(old) > 500 and old["played"].all()
    assert differences(old, then) == {}


def test_live_inputs_match_the_ones_the_models_train_on(tables):
    whole, then, cut = tables
    nxt = whole[whole["date"] == cut + pd.Timedelta(days=1)].copy()
    assert len(nxt) >= 2 and not then.loc[nxt.index, "played"].any()
    for x in "ab":      # training replaces who really played with the guess made that morning (backtest.pregame_view)
        nxt[f"{x}_avail_delta"] = nxt[f"{x}_avail_delta_pre"]
    # the league's average score and pace move a hair with each game, so a day's later games see its earlier ones
    assert differences(nxt, then, skip=("k_mu", "k_mut")) == {}
    assert (nxt["k_mut"] - then.loc[nxt.index, "k_mut"]).abs().max() < 0.1


def test_box_weights_never_use_later_lineups():
    """The pros' game values start from box weights fit to lineups. One set, fit to every season, used to go into them
    all."""
    from hoop2vec import rapm as RP
    rng = np.random.default_rng(0)

    def window(end):
        box = pd.DataFrame(rng.uniform(0, 20, (60, len(RP.BOX))), columns=[f"r_{c}" for c in RP.BOX])
        return end, pd.DataFrame(rng.normal(0, 2, (60, 2)), columns=["o", "d"]), box.assign(inches=rng.normal(78, 3, 60), poss=4000.0)

    windows = [window(end) for end in range(2017, 2024)]
    now = RP.fit_weights(windows, range(2015, 2024))
    then = RP.fit_weights([w for w in windows if w[0] < 2021], range(2015, 2021))     # what we'd have had in 2020-21
    assert now["past"].items() >= then["past"].items()
    assert RP.weights(now, 2021) == {k: v for k, v in then.items() if k != "past"} != RP.weights(now, 2022)
    assert RP.weights(now, 2024) is now             # the season in progress uses them all
    box = windows[0][2].iloc[:4]
    v = RP.box_values(box, pd.Series([2024, 2019, 2024, 2019]), now)
    for s, i in ((2024, [0, 2]), (2019, [1, 3])):
        pd.testing.assert_frame_equal(v.iloc[i], RP.predict_box(box.iloc[i], RP.weights(now, s)))
