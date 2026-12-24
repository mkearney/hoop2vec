"""Model cards (hoop2vec/model_cards.py): versions follow the change logs, every card has the five sections, numbers
come from the stored backtests, and the few settings the cards quote match the code."""
import json
import re

import pytest

from hoop2vec import model_cards as MC

SEMVER = re.compile(r"^\d+\.\d+\.\d+$")
FIELDS = ("name", "purpose", "method", "inputs", "limits")
CAPTIONS = {"Probability", "Classification", "Regression", "Ranking", "Betting", "Year to year"}


def tiles(card):
    return {t["k"]: t["v"] for g in card["perf"].get("groups") or [] for t in g["tiles"]}


def test_versions_follow_the_change_log():
    card = {"id": "x", "changes": [("new", "2026-01-01", ("mens", "nba"), "a"), ("minor", "2026-01-02", ("mens",), "b"),
                                   ("patch", "2026-01-03", ("mens", "nba"), "c"), ("major", "2026-01-04", ("nba",), "d"),
                                   ("patch", "2026-01-05", ("nba",), "e")]}
    assert [h["v"] for h in MC.history(card, "mens")] == ["1.0.0", "1.1.0", "1.1.1"]
    assert [h["v"] for h in MC.history(card, "nba")] == ["1.0.0", "1.0.1", "2.0.0", "2.0.1"]
    with pytest.raises(ValueError):
        MC.history({"id": "y", "changes": [("minor", "2026-01-01", ("mens",), "no first release")]}, "mens")


def test_change_logs_are_in_date_order_and_start_with_a_release():
    for card in MC.CARDS:
        for lg in card["leagues"]:
            h = MC.history(card, lg)
            assert h and h[0]["v"] == "1.0.0", (card["id"], lg)
            assert [x["date"] for x in h] == sorted(x["date"] for x in h), (card["id"], lg)


@pytest.mark.parametrize("lg", MC.LEAGUES)
def test_every_card_is_complete(lg):
    b = MC.build(lg)
    assert b["versioning"] and b["testing"] and b["groups"]
    assert len({m["id"] for m in b["models"]}) == len(b["models"])
    for m in b["models"]:
        for f in FIELDS:
            assert isinstance(m[f], str) and len(m[f]) >= (3 if f == "name" else 10), (lg, m["id"], f)
            assert "—" not in m[f], (lg, m["id"], f)   # no em dashes in site copy
        assert SEMVER.match(m["version"]) and m["changelog"][0]["v"] == m["version"]
        p = m["perf"]
        assert p["kind"] in ("oos", "partial", "insample", "none"), (lg, m["id"])
        for g in p.get("groups") or []:
            assert g["g"] in CAPTIONS and g["tiles"], (lg, m["id"], g["g"])
        if p["kind"] == "none":   # no results to show, so no tiles or test description
            assert not p.get("groups") and not p.get("eval"), (lg, m["id"])
        else:                     # results always say how, when, and on what they were tested
            assert p.get("groups") and p["eval"]["method"] and p["eval"]["period"], (lg, m["id"])
        if p["kind"] == "oos":
            assert p["eval"]["n"], (lg, m["id"])
        for r in (p.get("bench") or {}).get("rows") or []:
            assert r["k"] and r["v"], (lg, m["id"])
        assert m["trained"]["cadence"]


@pytest.mark.parametrize("lg", MC.LEAGUES)
def test_game_results_are_the_stored_backtest(lg):
    bt = json.loads((MC.ROOT / "artifacts" / lg / "backtest.json").read_text())["all"]
    cards = {m["id"]: m for m in MC.build(lg)["models"]}
    for cid, key in (("blend", "blend"), ("network", "net"), ("linear", "linear"), ("kalman", "kalman"),
                     ("efficiency", "efficiency"), ("elo", "elo")):
        assert tiles(cards[cid])["Log loss"] == f"{bt[key]['log_loss']:.4f}"
        assert cards[cid]["perf"]["eval"]["n"] == f"{bt[key]['n']:,} games"


@pytest.mark.parametrize("lg", MC.LEAGUES)
def test_the_full_tables_come_from_the_same_backtest_as_the_cards(lg):
    page = MC.backtest_page(lg)
    assert page["subsets"] == json.loads((MC.ROOT / "artifacts" / lg / "backtest.json").read_text())
    names = [m["key"] for m in page["models"]]
    assert page["final"] in names and set(names) == set(page["subsets"]["all"])
    first, last = page["seasons"]
    seasons = [s["season"] for s in page["per_season"]]
    assert seasons == sorted(seasons) and first <= seasons[0] and seasons[-1] == last
    # the by-season tournament results add up to the tournament results in the main tables, so both are from one run
    ncaa, n = page["subsets"]["ncaa"], sum(s["n"] for s in page["per_season"])
    for k in names:
        assert ncaa[k]["n"] == n and sum(s["n"] * s[k] for s in page["per_season"]) / n == pytest.approx(ncaa[k]["log_loss"])


def test_stale_results_name_the_newer_version(tmp_path):
    root = tmp_path
    (root / "artifacts" / "mens").mkdir(parents=True)
    (root / "artifacts" / "mens" / "backtest.json").write_text(json.dumps(
        {"all": {"kalman": {"n": 10, "log_loss": 0.5, "brier": 0.2, "accuracy": 0.7, "rmse": 11.0}}}))
    (root / "artifacts" / "mens" / "runs.json").write_text(json.dumps({"game_backtest": "2026-11-27"}))
    k = next(m for m in MC.build("mens", root)["models"] if m["id"] == "kalman")
    assert k["perf"]["stale"]["v"] == k["version"] and k["perf"]["stale"]["name"] is None   # Kalman itself changed after the run
    (root / "artifacts" / "mens" / "runs.json").write_text(json.dumps({"game_backtest": "2099-01-01"}))
    k = next(m for m in MC.build("mens", root)["models"] if m["id"] == "kalman")
    assert "stale" not in k["perf"]


def test_upstream_follows_inputs():
    up = MC.upstream("blend")
    assert {"network", "linear", "kalman", "team_prior"} <= set(up)


def test_stamp_writes_runs(tmp_path, monkeypatch):
    from hoop2vec import config
    monkeypatch.setattr(config, "ARTIFACTS", tmp_path)
    import datetime as dt
    MC.stamp("game_models", when=dt.date(2026, 12, 1))
    MC.stamp("game_backtest", when=dt.date(2026, 12, 2))
    assert json.loads((tmp_path / "runs.json").read_text()) == {"game_backtest": "2026-12-02", "game_models": "2026-12-01"}


def test_quoted_settings_match_the_code():
    from hoop2vec import players as PL
    from hoop2vec.ratings import elo
    for lg, (a1, a2, last) in MC.AFTER_MISSES.items():
        rates = PL.AVAIL_AFTER_MISSES[lg]
        assert (a1, a2, last) == (rates[0], rates[1], rates[-1])
    from hoop2vec import predict as PR
    assert PR.REF_GROUP == 100  # the Power card's "top 100 teams"
    c = MC.Ctx("nba")  # no elo_params.json: the code's defaults
    assert MC.elo(c) == {"k": elo.K, "hca": elo.HCA, "carry": elo.CARRY}


def test_site_build_writes_models_json(tmp_path):
    (tmp_path / "docs" / "nba" / "data").mkdir(parents=True)
    MC.write_all(tmp_path)
    d = json.loads((tmp_path / "docs" / "nba" / "data" / "models.json").read_text())
    assert d["league"] == "nba" and d["models"]
    assert not (tmp_path / "docs" / "mens" / "data" / "models.json").exists()  # only leagues with published data


def test_site_build_replaces_old_backtest_tables(tmp_path):
    """The daily refresh publishes on top of yesterday's site data. Its backtest tables have to follow artifacts/, or
    they'd stay on an old backtest after a retrain comes in through a pull request."""
    art, data = tmp_path / "artifacts" / "nba", tmp_path / "docs" / "nba" / "data"
    art.mkdir(parents=True), data.mkdir(parents=True)
    res = {"all": {"blend": {"n": 10, "log_loss": 0.5, "brier": 0.2, "accuracy": 0.7, "rmse": 11.0}}}
    (art / "backtest.json").write_text(json.dumps(res))
    (art / MC.TABLES).write_text(json.dumps({"seasons": [2012, 2026], "final": "blend", "models": [], "per_season": []}))
    (data / "backtest.json").write_text(json.dumps({"seasons": [2012, 2025], "subsets": {"all": {}}}))
    MC.write_all(tmp_path)
    page = json.loads((data / "backtest.json").read_text())
    assert page["subsets"] == res and page["seasons"] == [2012, 2026]
    blend = next(m for m in json.loads((data / "models.json").read_text())["models"] if m["id"] == "blend")
    assert blend["perf"]["eval"]["period"] == "seasons 2011–12 to 2025–26"


@pytest.mark.parametrize("lg", MC.LEAGUES)
def test_edge_card_reads_the_stored_fit(lg):
    e = json.loads((MC.ROOT / "artifacts" / lg / "edge.json").read_text())["spread"]
    card = next(m for m in MC.build(lg)["models"] if m["id"] == "edge")
    assert f"b is {e['b']:.2f}" in card["method"]
    if e.get("replay"):
        r = e["replay"]
        assert tiles(card)["Bets won"] == f"{100 * r['bets']['win']:.1f}%"
        assert card["perf"]["eval"]["n"] == f"{r['picks']['n']:,} games, {r['bets']['n']:,} bets"
    elif e.get("borrowed"):
        assert card["perf"]["kind"] == "none" and "another league's fit" in card["perf"]["text"]
    else:   # its own fit, but too few seasons with a sportsbook's close for the replay
        assert card["perf"]["kind"] == "none" and card["perf"]["text"].startswith("No replay yet")
        assert f"{e['n']:,} games" in card["inputs"]


def test_track_record_note_reads_track_json(tmp_path):
    (tmp_path / "artifacts" / "mens").mkdir(parents=True)
    (tmp_path / "artifacts" / "mens" / "backtest.json").write_text(json.dumps(
        {"all": {"blend": {"n": 10, "log_loss": 0.5, "brier": 0.2, "accuracy": 0.7, "rmse": 11.0}}}))
    (tmp_path / "docs" / "bets" / "data").mkdir(parents=True)
    (tmp_path / "docs" / "bets" / "data" / "track.json").write_text(json.dumps({"leagues": {"mens": {
        "since": "2026-12-07T12:00:00Z", "summary": {"n": 600, "closer": 0.51, "miss_model": 8.0, "miss_line": 8.2}}}}))
    blend = next(m for m in MC.build("mens", tmp_path)["models"] if m["id"] == "blend")
    live = blend["perf"]["live"][0]
    assert live.startswith("Since Dec 7, locked 12 hours before tip-off:") and "51%" in live and "(600 games)" in live


def test_stale_flag_names_the_nearest_change_on_a_tie(tmp_path, monkeypatch):
    """The in-game model's results predate a day when the game forecast and its inputs all changed: name the forecast."""
    when = max(h["date"] for h in MC.history(next(x for x in MC.CARDS if x["id"] == "blend"), "womens"))
    logs = [[c for c in k["changes"] if c[0] == "new" or c[1] <= when] for k in MC.CARDS]     # nothing after that day
    monkeypatch.setattr(MC, "CARDS", [{**k, "changes": c} for k, c in zip(MC.CARDS, logs)])
    up = MC.upstream("wp")
    assert up[:2] == ["wp", "blend"]
    root = tmp_path
    (root / "artifacts" / "womens").mkdir(parents=True)
    (root / "artifacts" / "womens" / "wp_backtest.json").write_text(json.dumps(
        {"full": {"log_loss": 0.4, "brier": 0.1}, "pre": {"log_loss": 0.5}, "bare": {"log_loss": 0.45}, "ece": 0.01,
         "seasons": [2022, 2025], "states": 100, "games": 10}))
    (root / "artifacts" / "womens" / "runs.json").write_text(json.dumps({"wp_backtest": "2026-12-01"}))
    wp = next(m for m in MC.build("womens", root)["models"] if m["id"] == "wp")
    assert wp["perf"]["stale"]["name"] == "Game forecast" and wp["perf"]["stale"]["date"] == when


def test_borrowed_edge_fit_says_when_the_source_moved(tmp_path):
    for lg, b in (("mens", 0.25), ("womens", 0.34)):
        (tmp_path / "artifacts" / lg).mkdir(parents=True)
        e = {"b": b, "b_se": 0.05, "sd": 11.0, "cap": 6.0, "n": 900, "seasons": [2026, 2026]}
        if lg == "womens":
            e.update(borrowed="mens", own_b=0.46)
        (tmp_path / "artifacts" / lg / "edge.json").write_text(json.dumps({"spread": e}))
    card = next(m for m in MC.build("womens", tmp_path)["models"] if m["id"] == "edge")
    assert card["method"].endswith("b is an earlier men's college fit; that league's is now 0.25.")
    assert card["inputs"].endswith("Its own 900 games give b = 0.46.")
    (tmp_path / "artifacts" / "mens" / "edge.json").write_text(json.dumps({"spread": {"b": 0.34}}))
    card = next(m for m in MC.build("womens", tmp_path)["models"] if m["id"] == "edge")
    assert card["method"].endswith("b is the men's college fit.")


@pytest.mark.parametrize("lg", MC.LEAGUES)
def test_every_league_has_a_power_card(lg):
    p = next(m for m in MC.build(lg)["models"] if m["id"] == "power")
    assert p["group"] == "Team ratings" and "per 100 possessions" in p["purpose"]
