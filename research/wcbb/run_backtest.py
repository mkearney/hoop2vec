"""Women's college: the season-ahead backtest from the cached features, saved per game for research.

    HOOP2VEC_LEAGUE=womens python research/wcbb/run_backtest.py OUTDIR
"""
import shutil
import sys
from pathlib import Path

import pandas as pd

from hoop2vec import pipeline
from hoop2vec.config import ARTIFACTS, PROC

out = Path(sys.argv[1] if len(sys.argv) > 1 else "out")
out.mkdir(parents=True, exist_ok=True)
feat = pd.read_parquet(PROC / "features.parquet")
pipeline.stage_backtest(feat)
for name in ("backtest.json", "backtest_games.parquet", "blend.json", "edge.json"):
    if (ARTIFACTS / name).exists():
        shutil.copy(ARTIFACTS / name, out / name)
