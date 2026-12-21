# Lineup credit in pro player values

Written 2026-12-21, after a question about Draymond Green's low Value. Code: `value_gap.py` (box vs lineup values and
the out-of-sample test), `stint_check.py` (lineup data by season), `blend_check.py` (season values with and without
the blend), and the blend itself in `hoop2vec/rapm.py`.

Pro Value is a box-score model fit to lineup RAPM, plus each game's team result split by minutes. The box score sees
steals, blocks, and rebounds, and it explains 14 percent of defensive RAPM. So a defender's lineup impact gets spread
over the rest of the lineup. From 2021-22 to 2024-25, Green ranked between the 29th and 40th percentile of regulars by box
value and between the 63rd and 86th by single-season RAPM. In 2025-26 and so far in 2026-27, both rank him near the
bottom.

The blend refits RAPM with the ridge pulling toward each player's box value instead of zero, with a separate
intercept, and adds the difference to his game values. We tested it by building values from three seasons and
predicting the next season's lineups. Scored within each team-game (the blend only moves credit between teammates),
a pull of 25,000 possessions beat the box model in 14 of 16 seasons (mean squared error 0.9 lower, standard error
0.2). A pull of 12,000 won 12 of 16. Plain RAPM lost at every penalty.

The raw scores swing in 2018 to 2021 because the lineup data's level shifts by season. Lineup possessions run 1.13
times the box-score estimate in 2017-18 and 0.85 times in most other seasons, and stints under 30 seconds or with a
missing player are dropped. Scoring within each team-game removes the level.

Game backtest (NBA, seasons 2022 on, 6,605 games): blend log loss -0.0002 (95 percent interval -0.0006 to +0.0001),
RMSE -0.002 points. The blend is on for the NBA only; the WNBA hasn't been tested. Green's season percentile moves from 36 to 55 in 2022-23, 61 to 73 in 2023-24, and 44 to 55 in
2024-25. It stays at 10 in 2025-26.
