"""Scoreboard fetching: how much of the schedule is kept and how often it is fetched again."""


def test_scoreboards_cover_the_rest_of_the_season(tmp_path, monkeypatch):
    """Every remaining date is fetched (team pages list the whole schedule). A date weeks out is fetched again only
    once its cached copy is most of a day old; the coming week is fetched on every run."""
    import datetime as dt
    import os
    import time

    from hoop2vec.sources import espn

    t = dt.date(2026, 12, 15)
    monkeypatch.setattr(espn, "OUT", tmp_path)
    monkeypatch.setattr(espn, "today", lambda: t)
    monkeypatch.setattr(espn, "season_dates", lambda s: (dt.date(2026, 12, 1), dt.date(2027, 3, 1)))
    calls = []

    def board(d, groups=50):
        calls.append(d)
        return [{"event_id": d.isoformat(), "date": d.isoformat()}]

    monkeypatch.setattr(espn, "scoreboard", board)
    df = espn.fetch_season(2027)
    assert df["date"].max() == "2027-03-01" and len(calls) == len(df) == 91

    calls.clear()
    espn.fetch_season(2027)
    assert min(calls) == t - dt.timedelta(days=3) and max(calls) == t + dt.timedelta(days=7)

    far = espn._date_path(2027, dt.date(2027, 2, 1), 50)
    old = time.time() - 21 * 3600
    os.utime(far, (old, old))
    calls.clear()
    espn.fetch_season(2027)
    assert dt.date(2027, 2, 1) in calls and max(calls) == dt.date(2027, 2, 1)
