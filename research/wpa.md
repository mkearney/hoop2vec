# Which players change their team's chance to win?

Written 2026-12-22. Code: `hoop2vec/floor.py`, `hoop2vec/wpa.py`, and `research/wpa/`.

hike2vec credits quarterbacks and receivers with the change in win probability on their plays. Basketball gives a
player two ways to move it. He makes plays, and he's on the floor while other things happen. A screen, a closeout, or
a drive that pulls two defenders never shows up in a box score, but the win probability moves anyway.

## The raw number is mostly the team

The simplest version adds up the change in win probability while a player is on the floor and splits it five ways.
In the 2025-26 NBA season, Julian Champagnie ranks third in it, right behind Shai Gilgeous-Alexander and Victor
Wembanyama. He spent 59 percent of his minutes next to Wembanyama. In 2015-16, Harrison Barnes ranks seventh. He
started for a team that won 73 games.

Two tests show the problem. About 74 percent of the spread between players is spread between teams. And the number
doesn't follow a player to a new team. For players who stayed put, one season's rate correlates 0.59 with the next
season's. For the 664 who changed teams, it's 0.19.

Good teams bend it the other way too. If a team starts the night with a 90 percent chance, its players have 10 points
left to gain and 90 to lose. Scoring plays against the pregame forecast cut the team share to 43 percent, but it also
threw out real skill. It predicted lineups in held-out games worse than the raw number did.

## What we do instead

There are four steps.

The first is an even start. Every game is scored as if the teams were even at tip-off on a neutral floor, using the
live game page's win probability model. A favorite's basket counts as much as an underdog's. A blowout still shrinks
what later plays are worth, so garbage time counts for almost nothing. The model understates loose balls, so having
the ball is worth 0.53 points here, which is what it's worth in results.

The second is credit for plays. The change on each play goes to the players it names. A shot, turnover, rebound, or
foul is worth half to the player who made it. A free throw, steal, or block counts in full. On an assisted basket, the
shooter and the passer get a third each. Each total is compared with an average player's in the same minutes.

The third is schedule. A basket against a weak team is easier, so each player's plays move by 1.5 times a fifth of the
opponents' strength. This barely matters in the NBA. In college it raises the variation we explain in held-out games by
more than a third.

The fourth is the floor. A ridge regression (ordinary least squares with a penalty that shrinks every coefficient)
looks at every stretch of a game with the same ten players. It starts each player at the rate his plays earned, then
moves him toward what his lineups did, after accounting for the other nine. The penalty is strong, 8,000 average
minutes, so it takes a lot of evidence to move someone. This is what keeps a player from getting credit for his
teammates.

The total is in wins. +1.00 is one win more than an average player would have added in the same minutes. A pro team's
players add up to about 80 percent of its wins above .500, with a correlation of 0.98.

## How it tests

Each season's games are split at random. We fit on one half and predict every lineup stretch's scoring margin in the
other half. The number is the percent of the variation in those margins that a method explains. It's small for every
method, because a stretch lasts about a minute and mostly comes down to whose shots drop.

| | NBA, 2011-12 on | WNBA, 2013 on | Men's, 2025-26 on | Women's, 2025-26 on |
|---|---|---|---|---|
| Games | 19,252 | 3,267 | 7,775 | 7,685 |
| Raw, split five ways | 0.42 | 0.57 | 0.70 | 1.77 |
| On the floor minus off it | 0.16 | 0.45 | 0.21 | 0.57 |
| Named plays alone | 0.50 | 0.69 | 0.60 | 1.67 |
| Ours without the schedule step | 0.59 | 0.80 | 0.75 | 2.00 |
| Ours | 0.60 | 0.84 | 1.04 | 2.66 |

Predicting the next season's lineups gives the same order. In the NBA, ours explains 0.44 percent, plays alone 0.39, and
the raw number 0.25. Women's college games are the most lopsided, so every method explains more there.

The second test is year to year. It's the correlation between a player's rate and his next season's, with at least 600
minutes in both.

| | NBA, same team | NBA, new team | WNBA, same team | WNBA, new team |
|---|---|---|---|---|
| Players | 2,283 | 664 | 406 | 87 |
| Raw, split five ways | 0.59 | 0.19 | 0.48 | 0.24 |
| On the floor minus off it | 0.29 | 0.12 | 0.21 | 0.09 |
| Named plays alone | 0.83 | 0.72 | 0.72 | 0.65 |
| Ours without the schedule step | 0.77 | 0.63 | 0.69 | 0.71 |
| Ours | 0.77 | 0.64 | 0.68 | 0.70 |

This is the main result. The raw number falls apart when a player changes teams, and ours mostly holds. Named plays alone
repeat a bit better in the NBA, because they carry a player's role with them. But they explain less of what happens in
held-out games, and they miss defenders. We take the better forecast of results.

Our spread between teams is 23 percent in the NBA and 28 percent in the WNBA, down from about 75. It's 64 percent in
men's college and 71 percent in women's, where the best teams really do have most of the best players. There's no
year-to-year test in college yet, since only one full season has lineups. As a check, the 1,551 men who changed teams
after 2025-26 were scored on that season alone. Their numbers explained 0.67 percent of their new lineups' margins this
season with the schedule step, and 0.38 without it.

## Choices, and what didn't help

The credit shares and the penalty were picked on the 2013 to 2018 NBA seasons and checked on 2019 to 2025. Full credit
for every play explained 0.64 percent of held-out margins in the later seasons, half credit for everything 0.58, and the
shares above 0.66. Shares fitted freely by regression reached 0.67 there but did worse at predicting the next season
(0.41 against 0.44), so we kept the round numbers. Penalties from 5,000 to 12,000 minutes did about the same.

A bonus for the whole team, on top of the ridge, made every NBA test worse. In men's college it changed almost nothing
(1.06 to 1.08 percent in the same season, and 0.67 to 0.68 for players who transferred), so it's left out.

Scoring in points instead of win probability explains about 8 percent more. Win probability gives that up to say when
the points mattered.

## Who moves

In 2025-26, Champagnie goes from third to 45th and Duncan Robinson from 12th to 482nd. James Harden goes from 78th to
seventh. OG Anunoby stays 12th, mostly on what his lineups did (+2.7 of his +4.7 wins). In 2015-16, Draymond Green ranks
third at +11.5 wins. Nearly half of that comes from the floor, not from plays with his name on them.

## Who's on the floor

The play-by-play lists substitutions during a period but not the changes made between periods. So each period's
starting five is worked out from who does something, or is taken out, before being put in. The minutes this gives come
within 0.3 of the box score per player in the pros and 0.4 in college. Box scores round to whole minutes, so about 0.25
is as close as it can get.

College games didn't list substitutions at all until partway through 2024-25. Without them, every player looks like he
played the whole half. So college numbers start in 2025-26, and any game whose lineups miss the box score by more than
two minutes a player is dropped. That's about half a percent of college games now. College games against teams outside Division I don't count
either.

The WNBA has no win probability model of its own. It uses the women's college one, which has the same clock. On 2,700
WNBA games since 2015, its even-start chances have a calibration slope between 0.95 and 1.06 in every quarter. A slope
of 1 means they're as spread out as they should be.

## Limits

Players who almost always share the floor are hard to tell apart. A half season of close games can move a total by a
win. The shares are the same for every shot, whether it was a layup off a teammate's drive or a contested jumper.
Career lines go back to 2007-08 in the NBA, 2013 in the WNBA, and 2025-26 in college.
