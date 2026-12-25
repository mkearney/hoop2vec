# Rating NBA teams by tonight's lineup

Written 2026-12-24. Code: `research/lineup_rating.py`, and `FOLLOW_TRADES` and `LINEUP` in `hoop2vec/players.py`. Both
passed the test below, and both are on.

The idea comes from bayesratings-models, another open source set of game models. Its NBA forecast rates a team by the
players expected to play tonight. Ours used each player's share of the team's minutes over the whole season. We borrowed
the idea and none of the code, which has a license (AGPL) that ours doesn't.

## What changed

There are two changes. The first is trades. In past seasons, a traded player used to start over with the new team, and
the old team kept counting the minutes. The live site already moves players with today's rosters. Now past games follow
the same rules. A player is on the team in their latest box score, including games they sat out, or in a newer injury
report. On five dates in 2023-24, the past version and the live version gave the same numbers for every team.

The second is the lineup rating. Each player has expected minutes: 70 percent of the old number plus 30 percent of the
latest box score, where sitting out counts as zero. The number halves for every 21 days since that box score. Then it's
multiplied by the chance of playing, from injury reports or recent missed games. The rating is the average of our
player values, weighted by those minutes, times five.

In the network, it takes the place of the season's roster strength. The linear model had no roster input, so it gets
two: the gap between the teams' ratings, and that gap times how far along the season is.

## The test

Every season is forecast by models trained on earlier ones. The rule was written down before the runs. The lineup rating
had to beat the trade fix alone on average in 2011-12 to 2021-22, seasons nobody had looked at for this idea. It had to
beat it over all 15 seasons with a 95 percent range that excludes zero. And it couldn't be worse in the last two. The
trade fix only had to not clearly hurt.

Log loss grades win chances, and lower is better. These are changes in the final forecast's log loss, with 95 percent
ranges.

| Seasons | Games | Trade fix, against today's model | Lineup rating, against the trade fix | Both, against today's model |
|---|---|---|---|---|
| 2011-12 to 2021-22 | 13,904 | -0.0004 (-0.0007 to -0.0001) | -0.0008 (-0.0013 to -0.0002) | -0.0012 (-0.0018 to -0.0005) |
| All 15 | 19,186 | -0.0003 (-0.0007 to 0.0000) | -0.0011 (-0.0016 to -0.0005) | -0.0014 (-0.0021 to -0.0008) |
| 2024-25 and 2025-26 | 2,643 | 0.0000 (-0.0011 to 0.0011) | -0.0016 (-0.0035 to 0.0005) | -0.0016 (-0.0037 to 0.0007) |

Both pass. Together they take the log loss from 0.6045 to 0.6031, and they help in 12 of 15 seasons. The networks start
from random numbers, so we ran everything again from a different start. Both passed again, with 0.0012 for the two
together. The linear model, which has no randomness, improved by 0.0024 (0.0015 to 0.0033).

A first run used an older copy of the box scores, with about 20 percent of the 2012-13 to 2017-18 games missing
possession counts. Today's model scored 0.6048 on that copy instead of its published 0.6043, which gave it away. Both
changes passed on that copy too. The numbers here are from the repaired data, where today's model scores 0.6045.

## Where it helps

The gain comes after the first 30 games.

| Both changes, all 15 seasons | Games | Change in log loss |
|---|---|---|
| Either team has played fewer than 30 | 5,848 | -0.0004 (-0.0012 to 0.0003) |
| Both have played 30 or more | 13,338 | -0.0018 (-0.0027 to -0.0010) |
| Both have played 60 or more | 6,597 | -0.0031 (-0.0046 to -0.0017) |

It also helps more where we have real injury reports, which start in 2021-22. The gain there is 0.0023 (0.0010 to
0.0038). Before that, the chance of playing is a guess from missed games.

We used to fall behind the betting market late in the season. On the 3,073 games from 2022-23 to 2025-26 where both teams
had played 40, we trailed the closing line by 0.0142. With both changes, it's 0.0106.

An absence now counts twice, once in the injury input and once in the lineup. The models sorted that out: the linear
model's weight on the injury input fell from 0.60 to 0.21. Forecasts don't overreact to big absences. In the 1,068 games
since 2021-22 with a big gap in missing players, the healthier team still beat the forecast by 0.5 points, plus or minus
0.8.

## Turning it on

We tried both changes on the live data of December 24 before switching. Forecasts for the next 40 games moved by half a
point on average and 1.4 at most, and no pick flipped. The site's in-browser model matched Python on all 435 matchups.

The NBA models are retrained with the new inputs, and the network's share of the forecast went from 0.7 to 0.6. The
betting edge was refit and is still zero, so the NBA still flags no bets. The in-game win probability model gets refit
with the monthly retrain.

Setting `HOOP2VEC_FOLLOW_TRADES` or `HOOP2VEC_LINEUP` to 0 turns one off for a test. The networks have to match: if
`LINEUP` changes and the models aren't retrained, the pipeline stops with an error.

The season simulation uses today's injury list for every remaining game, as it did before. The lineup rating leans on that
list a little more, so a short absence can move the season odds more than it should.
