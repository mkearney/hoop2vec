"""The daily power history keeps each team's Power value next to its rank, and the team page gets it by date."""
import datetime as dt
import json

import pandas as pd

from hoop2vec import pipeline as PL


def _run(monkeypatch, tmp_path, day, rank, power=None):
    monkeypatch.setattr(PL, "SITE_DATA", tmp_path)
    monkeypatch.setattr(PL, "today", lambda: day)
    return PL.update_power_history(pd.Series(rank), None if power is None else pd.Series(power))


def test_old_file_gains_power_values(monkeypatch, tmp_path):
    # a file written before values were kept: ranks only
    (tmp_path / "power_history.json").write_text(json.dumps({"dates": ["2026-12-12"], "ranks": {"A": [1], "B": [2]}}))
    h = _run(monkeypatch, tmp_path, dt.date(2026, 12, 13), {"A": 2, "B": 1}, {"A": 30.0, "B": 31.5})
    assert h["dates"] == ["2026-12-12", "2026-12-13"]
    assert h["ranks"] == {"A": [1, 2], "B": [2, 1]}
    assert h["power"] == {"A": [None, 30.0], "B": [None, 31.5]}
    # a second run the same day replaces that day's column in both tables
    h = _run(monkeypatch, tmp_path, dt.date(2026, 12, 13), {"A": 1, "B": 2}, {"A": 32.0, "B": 31.0})
    assert h["ranks"]["A"] == [1, 1] and h["power"]["A"] == [None, 32.0]
    assert json.loads((tmp_path / "power_history.json").read_text())["power"]["B"] == [None, 31.0]


def test_power_points_use_snapshot_dates():
    # a day's last run comes after its games, so its Power lines up with the next day's AdjEM snapshot
    h = {"dates": ["2026-12-12", "2026-12-13"], "ranks": {"A": [3, 2]}, "power": {"A": [None, 35.96]}}
    assert PL.power_points(h, "A") == {"2026-12-14": (35.96, 2)}
    assert PL.power_points(h, "B") == {}
    assert PL.power_points({}, "A") == {}
