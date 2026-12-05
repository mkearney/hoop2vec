# Do some players rise in big games?

Written 2026-12-05. The code is `research/big_games.py`, plus `research/big_games_ingest.py` for the NBA's late-game
shooting. The NFL half is in hike2vec's `research/big_games.md`.

The idea under test: certain players try harder in certain games, and it shows. It should show in division,
conference, and rivalry games, in rematches and close games, and most of all in the postseason. If it's real, the
game forecasts should be able to use it.

The short version: players and teams do play a little differently in big games, but no player does it the same way
twice. A player's big-game bump in one season tells you almost nothing about the next. That leaves nothing for the
model to learn, and every version of it failed the season-ahead test. Two things did turn up along the way that
look like effort and aren't: fatigue from playing on consecutive days, and a home edge the models set too high.

## The theory, sharpened

Two claims hide in the idea. The first is a situation effect: everyone plays differently in the NCAA tournament. The
second is a player effect: some players rise in those games and others don't, and it's the same players each time.
The theory is the second claim. The first can't help a forecast much anyway. When both teams are in the same
situation, a shared effect cancels out of the margin.

Trying harder can show up in two ways. A player can play better per minute, or a coach can play the best players
more minutes. Both are measured here.

A player effect has to pass four tests to belong in the model. It has to be real, meaning players' big-game bumps
spread out more than chance allows. It has to repeat: a player who rises this March should rise next March. It has
to be big once you add it up over a roster. And the model can't already have it.

Several things look like effort and aren't. Postseason opponents are better. Players improve or fade over a season,
so late games differ from early ones for reasons that have nothing to do with stakes. A team that lost the last
meeting is often better than that result suggested, which makes "revenge" partly regression to the mean.
Tournaments put teams on the floor on consecutive days. Blowouts send starters to the bench. Each test below is set
up to strip one of these out.

The NIT gives a useful contrast. It's postseason basketball with lower stakes, and the better teams in it just missed
the NCAA field. If effort drives big-game play, the NIT should look different from the NCAA tournament.

## How it was tested

Every player gets a number for every game: box plus/minus, in points per 100 possessions above an average player,
already adjusted for the opponent. A team's five players, weighted by minutes, add up to its margin per 100
possessions. Men's college has 1.81 million player-games from 2008 to 2026, and the NBA has 458,537.

You start by comparing each player with themselves. Every game is measured against the same player's average for
that season (a fixed effect, in statistics terms). The comparison also controls for home and away, opponent
strength, and time of season. What's left over for a situation is that situation's effect on every player.

Next you measure how much players differ, with a split-half test. Split one player's tournament games into two
random halves, and their comparison games too. Compute a bump from each half. Noise in the two halves is
independent, so any agreement between the halves across thousands of players is real. That gives the true spread
of bumps within a season without needing a model of the noise.

Then the persistence test: correlate a player's bump in one season with the same player's bump in their next
season. This is the test the theory lives or dies on.

For postseason games, the comparison is the team's last 10 regular-season games (15 in the NBA). Late-season games
are a fair match in time, so players who improved over the season don't look like big-game risers.

At the team level, the test uses the season-ahead backtest, where every season is predicted by models trained only
on earlier seasons. The rebuild scores 0.5160 log loss in men's college, the same as published, and 0.6097 in the
NBA, against a published 0.6092. If a situation matters and the model misses it, the forecasts should miss in a
consistent direction in that situation.

Last comes the test that decides whether anything goes in the model. Each candidate feature is built from earlier
seasons only, its weight is fit on earlier seasons only, and the change in log loss is scored on 2014 to 2026.
Log loss scores each win probability, and lower is better.

## Men's college players

Every player plays a little differently in big games. These are changes from the same player's usual level, in
points per 100 possessions:

| Situation | Change | 95% interval |
|---|---|---|
| NCAA tournament | -0.26 | -0.37 to -0.15 |
| Conference tournament | -0.14 | -0.20 to -0.08 |
| NIT and other postseason | -0.07 | -0.17 to +0.03 |
| Conference game | -0.08 | -0.11 to -0.05 |
| Rematch | -0.11 | -0.14 to -0.08 |
| Rematch after a loss, compared with after a win | +0.23 | +0.20 to +0.26 |
| Against a ranked team | +0.12 | +0.08 to +0.15 |
| Non-conference rivalry | -0.06 | -0.11 to -0.02 |
| Expected close game | -0.05 | -0.08 to -0.03 |

These are small. A player who's usually 3 points per 100 possessions better than average is about 2.75 in the NCAA
tournament. The tournament drop is all offense (-0.37) with defense slightly better (+0.11), so games get lower
scoring. Both teams share most of these situations, so they cancel in the margin. The one-sided ones, revenge and
ranked opponents, come up again in the team tests.

The player effect, the core of the theory, isn't there. Here's how well a player's bump predicts the same player's
bump the next season:

| Bump in | Player-seasons | Next-season correlation | 95% interval |
|---|---|---|---|
| Postseason, against the last 10 regular-season games | 40,301 | +0.006 | -0.006 to +0.019 |
| NCAA tournament | 7,676 | -0.019 | -0.063 to +0.024 |
| Conference tournament | 38,173 | +0.003 | -0.011 to +0.018 |
| Conference games, against non-conference games | 56,227 | -0.001 | -0.013 to +0.009 |
| Rivalry games, against other games of the same type | 22,038 | -0.008 | -0.027 to +0.014 |
| Rematches, against first conference meetings | 52,678 | +0.005 | -0.006 to +0.014 |
| Revenge, against rematches after a win | 34,809 | -0.019 | -0.036 to -0.002 |
| Ranked opponents | 20,237 | +0.014 | -0.010 to +0.035 |
| Expected close games, against 60 to 80 percent favorites | 34,718 | -0.005 | -0.020 to +0.010 |

With 21,561 pairs of seasons, the postseason interval rules out anything above 0.02. It doesn't hold within one
March either. A player's conference-tournament bump has a correlation of +0.003 (-0.022 to +0.026) with the same
player's NCAA tournament bump, across 7,073 player-seasons.

The split-half test finds no real spread within a season for any postseason situation; the estimates sit near zero
with intervals about a point wide. The one clear spread is conference against non-conference games (0.72 points per
100 possessions, 0.56 to 0.86). It doesn't repeat next season, and conference games come later in the year, so it's
players getting better or worse over a season.

Traits don't pick out risers either. In the postseason, freshmen and sophomores do about 0.1 better than seniors
relative to their own level, within noise. A team's top two players by minutes do 0.15 worse than bench players
relative to their own level, and the next three do 0.20 worse. Taller players do 0.12 better per 3 inches. Top
players also do worse against good opponents in general, so part of that isn't about the postseason at all.

Coaches do shorten the bench. In NCAA tournament games, each of a team's five most-used players gets 0.4 to 1.1
more minutes than in its last 10 regular-season games. That's about 4 minutes a game moving from the bench to the
starters. If the starters are 4 points per 100 possessions better than the bench, it's worth about 0.3 points a
game, and both teams do it.

## Men's college teams

A slope of actual margin on forecast margin shows whether forecasts are too timid or too bold. A slope of 1 is
right. Above 1, favorites win by more than forecast.

| Games | Number | Slope | Log loss |
|---|---|---|---|
| All | 81,758 | 1.002 (0.004) | 0.5160 |
| Non-conference | 29,221 | 1.011 (0.005) | 0.4480 |
| Conference | 46,482 | 0.986 (0.006) | 0.5525 |
| Conference tournaments | 4,231 | 1.039 (0.023) | 0.5586 |
| NCAA tournament | 936 | 1.025 (0.039) | 0.5466 |
| NIT and other postseason | 888 | 0.845 (0.052) | 0.6069 |
| Rivalry | 5,390 | 0.954 (0.018) | 0.5583 |

The NCAA tournament plays to form. The NIT doesn't: its favorites win by 15 percent less than forecast. It's the
one result here that fits a motivation story, since the better NIT teams just missed the field they wanted. Rivalry
games lean the same way, more weakly (underdogs beat the forecast by 0.33 points, standard error 0.15).

Conference tournament favorites beat the forecast, but effort isn't why. When the underdog played the day before
and the favorite didn't, the underdog did 1.66 points worse than forecast (standard error 0.33, 1,028 games). When
both teams played the day before, the gap was 0.20 (0.35). The favorites are usually the teams with byes. It's
fatigue, and the model's rest term (days since the last game, capped at 7) doesn't catch it.

Revenge barely shows at the team level. Teams that lost the last meeting beat the forecast by 0.12 points (standard
error 0.07). The player-level bump of +0.23 shrinks once the forecast already knows both teams' ratings.

Ranked teams beat the forecast by 0.30 points against unranked opponents (standard error 0.13). That runs against an
underdog-rises story. More likely the poll knows something the ratings don't yet.

There are no "March programs." A program's mean miss in one NCAA tournament has a correlation of +0.03 (-0.05 to
+0.10) with its mean miss over its previous three tournaments, across 705 team-tournaments. Conference tournaments
plus the NCAA, over 4,395 team-seasons: +0.002 (-0.029 to +0.031).

## NBA

The NBA tells the same story with longer careers, which makes it the stronger test of persistence.

Every player is 0.49 points per 100 possessions below their usual level in the playoffs (0.30 to 0.68). After a
loss in a series, players are 0.53 better in the next game (0.33 to 0.73). Facing elimination, they're 0.47 worse
(0.19 to 0.74), and with a chance to close out a series, 0.30 better. Rematches after a regular-season loss: +0.22.

Players' playoff bumps don't repeat. The next-season correlation is +0.029 (-0.022 to +0.089) over 1,696 pairs.
Division games: +0.007 (-0.018 to +0.036). Revenge games: +0.002 (-0.022 to +0.032). Unlike in college, the
split-half test does find real spread within one postseason (0.65 points, 0.17 to 0.90). Playoff games come in a few
weeks, so a player's health and form show up the same way in both halves, then go away by the next spring. No trait
predicts playoff risers: stars, starters, veterans, and young players are all within 0.2 of bench players.

Rotations tighten much more than in college. A team's top player gets 3.3 more minutes a game in the playoffs than in
the last 15 regular-season games. The next four get 1.0 to 2.6 more, and the sixth through ninth lose 1.0 to 2.0.

Late in close games (the last 5 minutes of the 4th quarter or overtime, within 5 points), shooting gets worse for
everyone. Points per shot attempt drop from 1.04 to 0.97, and field-goal percentage from 46.1 to 42.1. Free-throw
percentage rises from 76.5 to 77.5, because teams foul whoever is on the floor and good shooters get the ball.

Clutch free-throw shooting isn't a trait: a player's late-game free-throw percentage, against their usual, has a
next-season correlation of +0.012 (-0.031 to +0.050). Playoff free-throw percentage against the regular season:
-0.020 (-0.100 to +0.062). These are the cleanest pressure tests in the data, since a free throw is the same shot
every time.

Late-game points per shot do repeat a little (+0.079). Most of it is role. Who takes the late shots repeats strongly
(+0.47), and so does who gets fouled (+0.19). Net of shot mix and role, the correlation is +0.059 (+0.015 to +0.101).
That's worth about 0.05 points per shot for a player one standard deviation above average. For a player who takes
three of the team's late shots, it's about 0.15 points, and only in the games that are close at the end.

At the team level, nothing is off. Slopes are 1.04 (0.03) in division games and 1.05 (0.07) in the playoffs. Teams
that lost the previous game of a series beat the forecast by 0.94 points (0.44). Teams facing elimination fall short
by 1.40 (0.88), the opposite of rising to the occasion.

## Does any of it add to the model?

No. Each row below is built and weighted from earlier seasons only, then scored on 2014 to 2026. The change is in log
loss on the games the feature touches (negative is better).

| Men's college | Weight | Games | Change | 95% interval |
|---|---|---|---|---|
| Players' past postseason bumps, shrunk | +0.56 (1.50) | 5,215 | +0.00006 | -0.00001 to +0.00014 |
| Experience x postseason | -0.33 (0.25) | 5,215 | +0.00016 | -0.00021 to +0.00053 |
| Star value x postseason | -0.04 (0.07) | 5,215 | +0.00027 | -0.00004 to +0.00057 |
| Height x postseason | -0.16 (0.13) | 5,215 | -0.00003 | -0.00028 to +0.00024 |
| Revenge | +0.12 (0.07) | 20,795 | +0.00011 | -0.00005 to +0.00028 |
| Ranked opponent | -0.30 (0.13) | 6,597 | -0.00014 | -0.00043 to +0.00014 |
| Program's past NCAA misses x NCAA | -0.00 (0.05) | 595 | +0.00071 | -0.00074 to +0.00224 |
| Favorite's edge, rivalry | -0.05 (0.02) | 4,644 | +0.00074 | -0.00010 to +0.00162 |
| Favorite's edge, NIT and other postseason | -0.16 (0.05) | 730 | -0.00116 | -0.00563 to +0.00316 |
| Favorite's edge, conference tournaments | +0.04 (0.02) | 3,683 | -0.00114 | -0.00175 to -0.00051 |
| Played the day before (fatigue) | -1.62 (0.26) | 1,483 | -0.00666 | -0.01171 to -0.00191 |
| Home edge, conference games | -0.42 (0.05) | 40,644 | -0.00018 | -0.00038 to +0.00002 |

| NBA | Weight | Games | Change | 95% interval |
|---|---|---|---|---|
| Players' past playoff bumps | +0.21 (0.13) | 1,053 | -0.00058 | -0.00298 to +0.00199 |
| Playoff minutes shift x player value | +2.70 (1.52) | 1,053 | -0.00012 | -0.00332 to +0.00312 |
| Revenge | +0.21 (0.12) | 10,059 | +0.00030 | -0.00006 to +0.00062 |
| Lost the previous game of the series | +0.94 (0.44) | 894 | +0.00064 | -0.00259 to +0.00378 |
| Facing elimination | -1.40 (0.89) | 247 | -0.00360 | -0.01310 to +0.00620 |
| Home edge correction, all games | -0.47 (0.09) | 16,798 | -0.00046 | -0.00077 to -0.00012 |

The shrink weight says it plainly. Fit on earlier seasons, the best weight on a player's past postseason bump is
about 0.01. A player who was 10 points per 100 possessions better than usual in last March's games is expected to be
0.1 better this March. Every season from 2012 to 2026 lands between 0.008 and 0.027.

The rows that help aren't about effort. Fatigue is the first: a team that played the day before, against one that
didn't, does 1.6 points worse than forecast. Nearly three in four of those games are conference tournaments, so it
matters most in the week before Selection Sunday. It's worth 0.00014 overall in men's college. The conference
tournament favorites' edge is the same effect seen from the other side.

Home court is the second. Every NBA model in the backtest overestimates it by about half a point. It happens in every
stretch of seasons, from 0.26 points in 2017 to 2019 to 1.10 in 2020 and 2021, which fits home edges shrinking while
the models learn from older seasons. Men's college conference games show the same thing: home teams fall 0.42 points
short, and the gap has grown since 2021.

## What to do

Don't add player big-game terms. The theory fails the second test: whatever players do in big games doesn't repeat,
so it can't be estimated ahead of time. In men's college, the minutes shift is also too small to matter.

Two follow-ups belong in `research/experiment.py`, each with its own run. The first is a "played the day before"
term in the linear game model, for every league; the NBA's rest term may already cover it, so check first. The
second is a home edge that tracks recent seasons, or one split by conference game in college. The season-ahead
estimates above are -0.00014 for fatigue in men's college and -0.00046 for home court in the NBA.

## Reproducing

Men's college needs `data/mens/processed/games.parquet` (any normal run builds it, for example
`python -m hoop2vec offline`) and season-ahead predictions from `python research/experiment.py baseline`. Then:

```bash
python research/big_games.py players     # player tests (about 5 minutes)
python research/big_games.py teams       # team tests on the backtest predictions
python research/big_games.py additive    # season-ahead feature tests (builds features once, about 4 minutes)
```

The NBA needs the play-by-play ingest for 2008 to 2026 with the late-game tables, then the ESPN data build and the
NBA backtest:

```bash
python research/big_games_ingest.py 2008 2026   # about 20 minutes of ESPN fetches
python -m hoop2vec offline --nba                 # builds games and player values; the publish step fails without
                                                 # the current season's ingest, which doesn't matter here
python research/experiment.py baseline --nba
python research/big_games.py nba
```

Results go to `research/results/big_games/` (not committed). Restore `artifacts/` and `history/` with
`git checkout` afterward, since the offline runs rewrite them.
