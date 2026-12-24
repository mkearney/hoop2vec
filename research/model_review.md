# Checking the data and the methods

December 24, 2026. This checks all four leagues' game models for missing data, overlapping inputs, unstable scales,
outliers, leaks, and overfitting. It covers what was wrong, what changed, and what we tried and left out.

Log loss is from season-ahead backtests, where each season is predicted by models trained only on earlier ones. Lower is
better. The same games are scored both times, and the ranges are 95 percent.

| | Games | Before | After | Change |
|---|---|---|---|---|
| Men's, 2012 to 2026 | 81,758 | 0.5153 | 0.5150 | -0.0003 ± 0.0002 |
| Women's, 2022 to 2026 | 26,722 | 0.4571 | 0.4566 | -0.0005 ± 0.0007 |
| NBA, 2012 to 2026 | 19,186 | 0.6058 | 0.6045 | -0.0013 ± 0.0010 |
| WNBA, 2012 to 2025 | 3,202 | 0.6124 | 0.6100 | -0.0024 ± 0.0018 |

The women's change is within the noise. Nearly all of the NBA's gain comes from filling in its missing box scores. Its
other fixes came out even, since some of them took away inputs that knew too much.

## Missing data

The gaps weren't random, and most of them shouldn't have been there.

The NBA lacked 1,031 box scores: every Bulls and Pelicans game from 2012-13 to 2017-18, plus six play-in games in 2021.
Its 2017-18 team totals sat in the wrong columns, so possessions came out about 13 a game low. PR 104 fills both in from
the league's own play-by-play.

Women's college was missing 1,511 games. The standings feed lists some conferences by division, one level down, and our
code read only the top level. Teams in those conferences looked like they weren't in Division I, so their games were
skipped. Dayton was missing from the 2023-24 standings altogether, so `espn_data.LEFT_OUT` puts it back.

The ratings were blank on opening day. The efficiency rating waits for 10 games before it says anything, which left out
1,498 men's games, 493 women's, 199 in the NBA, and 82 in the WNBA. Now it starts from the preseason prior, set around
last season's league averages. In the season's first week, all the fixes together improved the men's forecasts by
0.0021 ± 0.0022 and the NBA's by 0.0075 ± 0.0065.

A game with no box score used to get today's rating in place of the one from that day, which was off by 6 to 12 points
per 100 possessions. It also counted every player as absent. Now it's rated on its final score and the number of
possessions we'd expect, and it says nothing about who played. This season's blank games are asked for again on every
update.

Old women's box scores still have holes. The source lists only some of the players in 1,158 team box scores from 2018-19
and 306 from 2019-20. One that covers less than 90 percent of a team's minutes no longer marks anyone absent.

## Numbers that can't be right

`hoop2vec/boxes.py` checks every box score three ways: the team's line, its players' lines, and the final score have to
agree. It fixed 132 lines in women's college, 21 in the WNBA, and 1 in the NBA. One women's game had 1,063 shots.

Forty women's forfeits and one in the WNBA counted as real 2-0 games. They still count in the standings, but the ratings
skip them. Postponed games counted as games when we worked out rest, so 1,575 women's team games had the wrong number of
days, mostly in 2020-21 and 2021-22. The 2020 bubble games were listed as home games. All 319 are at neutral sites now,
with no travel. And 284 games had no travel distance because we didn't know where the city was. One is left.

## Overlapping inputs, scales, and outliers

The inputs overlap a lot, and it doesn't hurt the forecasts. The two main ratings correlate at 0.93 to 0.98. How the
linear model splits the weight between them changes from season to season, but the total barely moves. Dropping
duplicates didn't help in any league, so they stay. It does mean one weight can't be read as how much that input
matters.

The scales are steady apart from the 2017-18 NBA totals. NBA margins have widened, though. The typical miss was 11.9
points in 2012 and 14.2 in 2026, and the home edge has shrunk. Correcting for either one season by season gave no clear
gain. Blowouts are already capped in the ratings.

## Leaks

The test is to pick a morning, take out everything that happened after it, rebuild every input, and compare. Games
already played should get the same inputs. So should the next day's.

The old code failed in three places. One was the games with no box score, above. Another was the preseason inputs, which
counted players who joined a team later, such as one traded for in February. That made the NBA's backtest look about
0.0005 better than it was. The third was a team whose opener was called off. Its preseason rating came from its
end-of-season roster.

Fixing the preseason inputs had a side effect. A season's start now goes by who played in a team's first game, so a good
player who missed the opener didn't count, and some college teams sat a couple of points too low for weeks. In men's and
women's college, a player who shows up later now counts from the next day on. The forecasts moved the right way when
that happened. For each point one moved, the final margin moved 0.7 ± 0.3 points in the men's game and 1.6 ± 0.8 in the
women's. The NBA's moved the wrong way, and the WNBA's made no difference, so the pros go by the first game alone.

The new code passes. The cut was January 20, 2026, for the men's game, the women's, and the NBA, and July 10 for the
WNBA. Every input matched exactly for the 38,679 women's games and 4,314 WNBA games played by then. Across 100,551 men's
games and 23,767 NBA games, a few inputs moved, by 0.04 standard deviations at most. Men's player values arrive with
each team's end-of-season strength mixed in, and the amount to take out is estimated from the whole season. The NBA's
odds of playing for each injury label are measured on every season we have.

The next day's games matched just as closely. The league's running averages for scoring and pace moved a little more, by
up to 0.5 points and 0.1 possessions, because they update as the day's games finish.

`tests/test_leakage.py` runs the same test on a small made-up league every time the tests run, and it fails on the old
code. `research/leak_rebuild.py` runs it on a real league for any date.

## Overfitting

The splits are right for this problem: a season is never predicted by a model that has seen it. Settings were tuned on
older seasons and checked on the last two. The trouble is that we've now checked those two seasons 141 times, so they
aren't a clean test anymore. The season in progress is, and it scores in line with the others.

The network's log loss is 0.004 to 0.010 better on games it trained on than on new ones, and the linear model's is about
0.001 better. Teams we gave a 75 to 80 percent chance won 78.6 percent of the time in the men's game, 76.5 in the
women's, 78.0 in the NBA, and 79.7 in the WNBA.

## What didn't make it

Tuning the NBA's dynamic rating looked good and wasn't. With every box score in place, settings found on seasons through
2018-19 made the rating itself better on the seven seasons after that, by 0.0043 ± 0.0021. The full forecast didn't
follow: -0.0002 ± 0.0006 on the same seasons. Settings found on seasons through 2023-24 did a little worse in the next
two, by 0.0008 ± 0.0013. The other inputs already covered for the rating. The gain over all seasons was 0.0006, and it
came from the seasons the search had seen.

Re-tuning the women's rating on its repaired data changed the forecast by -0.0001 ± 0.0002, and the WNBA's settings held
up as they are. Giving injury reports their own weight in the NBA, now that there are five seasons of them, did nothing
clear on 2022-23 and later (-0.0002 to -0.0004 ± 0.0006, depending on the network's seed).
