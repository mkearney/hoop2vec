# Which players change their team's chance to win?

Written 2026-12-22. The pros' results were updated 2026-12-24, after the holes in their play-by-play were filled
("Filling in the play-by-play", below). Code: `hoop2vec/floor.py`, `hoop2vec/wpa.py`, and `research/wpa/`. Play credit
reaches the forecasts through `hoop2vec/rapm.py` (pros) and `hoop2vec/espn_data.py` (women's college).

hike2vec credits quarterbacks and receivers with the change in win probability on their plays. Basketball gives a
player two ways to move it. He makes plays, and he's on the floor while other things happen. A screen, a closeout, or
a drive that pulls two defenders never shows up in a box score, but the win probability moves anyway.

## The raw number is mostly the team

The simplest version adds up the change in win probability while a player is on the floor and splits it five ways.
In the 2025-26 NBA season, Julian Champagnie ranks second in it, right behind Shai Gilgeous-Alexander and ahead of
Victor Wembanyama. He spent 59 percent of his minutes next to Wembanyama. In 2015-16, Harrison Barnes ranks seventh. He
started for a team that won 73 games.

Two tests show the problem. About 74 percent of the spread between players is spread between teams. And the number
doesn't follow a player to a new team. For players who stayed put, one season's rate correlates 0.60 with the next
season's. For the 669 who changed teams, it's 0.18.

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
25 to 38 percent.

The fourth is the floor. A ridge regression (ordinary least squares with a penalty that shrinks every coefficient)
looks at every stretch of a game with the same ten players. It starts each player at the rate his plays earned, then
moves him toward what his lineups did, after accounting for the other nine. The penalty is strong, 8,000 average
minutes, so it takes a lot of evidence to move someone. This is what keeps a player from getting credit for his
teammates.

The total is in wins. +1.00 is one win more than an average player would have added in the same minutes. Counting the
playoffs, an NBA team's players add up to about 83 percent of its wins above .500, with a correlation of 0.97 over 19
seasons. In the WNBA, it's about 70 percent with a correlation of 0.93. The penalty in the fourth step holds the rest
back. For the NBA's regular season alone, it's about 73 percent. The playoffs raise it because the schedule step adds
credit for tougher opponents.

## How it tests

Each season's games are split at random. We fit on one half and predict every lineup stretch's scoring margin in the
other half. The number is the percent of the variation in those margins that a method explains. It's small for every
method, because a stretch lasts about a minute and mostly comes down to whose shots drop.

| | NBA, 2011-12 on | WNBA, 2013 on | Men's, 2025-26 on | Women's, 2025-26 on |
|---|---|---|---|---|
| Games | 19,621 | 3,290 | 7,775 | 7,713 |
| Raw, split five ways | 0.44 | 0.55 | 0.70 | 1.93 |
| On the floor minus off it | 0.18 | 0.44 | 0.21 | 0.64 |
| Named plays alone | 0.51 | 0.68 | 0.60 | 1.79 |
| Ours without the schedule step | 0.62 | 0.79 | 0.75 | 2.15 |
| Ours | 0.63 | 0.85 | 1.04 | 2.68 |

Predicting the next season's lineups gives the same order. In the NBA, ours explains 0.45 percent, plays alone 0.39, and
the raw number 0.26. Women's college games are the most lopsided, so every method explains more there.

The second test is year to year. It's the correlation between a player's rate and his next season's, with at least 600
minutes in both.

| | NBA, same team | NBA, new team | WNBA, same team | WNBA, new team |
|---|---|---|---|---|
| Players | 2,291 | 669 | 440 | 92 |
| Raw, split five ways | 0.60 | 0.18 | 0.49 | 0.30 |
| On the floor minus off it | 0.30 | 0.10 | 0.23 | 0.19 |
| Named plays alone | 0.83 | 0.73 | 0.74 | 0.71 |
| Ours without the schedule step | 0.77 | 0.64 | 0.72 | 0.76 |
| Ours | 0.78 | 0.64 | 0.71 | 0.76 |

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

In 2025-26, Champagnie goes from second to 42nd and Duncan Robinson from 11th to 445th. James Harden goes from 76th to
sixth. OG Anunoby is 15th, mostly on what his lineups did (+2.7 of his +4.7 wins). In 2015-16, Draymond Green ranks third
at +11.5 wins. Nearly half of that comes from the floor, not from plays with his name on them.

## In the game forecasts

Added 2026-12-22. WPA could help predict games in two ways. It could say which points to ignore when rating a team, and
it could say more about a player than the box score does. Both were tested season-ahead, so every season was forecast by
models that saw only earlier ones. The score is log loss, where lower is better.

The first idea didn't pay. In college, a basket says as much about a team after the game is decided as before, so
counting it less only throws out information. In the NBA, points scored once a team is past 99.5 percent to win say
about 40 percent as much. Counting them less cut log loss by 0.0002, and by 0.0001 on top of the change below. That's
too little to be worth another moving part.

The second idea works in three leagues. The site's Value drives roster strength and the cost of a missing player. It
started from box-score weights, and a box score doesn't say which baskets were assisted or which plays came in garbage
time. Now Value also gets play credit: what a player's plays were worth, per 100 possessions, by the shares above.

Play credit is counted in points. Win probability weighs a play by the moment it came in, which says little about who's
good, and it predicted the next season's lineups a little worse. In the pros, a play doesn't count when a point is worth
less than 0.2 percent of a win. That leaves out garbage time, and it helped a little too. In women's college we keep only
box scores and who assisted whom for past seasons, so every play counts there. The pros add the credit in full. Women's
college values are half the old value plus the credit, since box weights fit to team results say less about who earned
what.

| | NBA | WNBA | Women's |
|---|---|---|---|
| Test seasons | 2011-12 to 2025-26 | 2012 to 2025 | 2021-22 to 2025-26 |
| Games | 19,186 | 3,203 | 26,762 |
| Log loss before | 0.6066 | 0.6140 | 0.4577 |
| Log loss after | 0.6061 | 0.6126 | 0.4573 |
| Change | -0.0006 | -0.0014 | -0.0004 |
| Its 95 percent interval | -0.0009 to -0.0002 | -0.0022 to -0.0006 | -0.0006 to -0.0002 |
| Change in the last two seasons | -0.0006 | -0.0033 | -0.0002 |
| Seasons that got better | 12 of 15 | 12 of 14 | 4 of 5 |
| Winners picked before | 66.5 percent | 65.8 percent | 77.3 percent |
| Winners picked after | 66.6 percent | 65.4 percent | 77.3 percent |

Nothing above was chosen by forecasting each league's newest season, so those games are a second check. Over the first
435 games of the 2026-27 NBA season, log loss fell from 0.6205 to 0.6149 (interval -0.0092 to -0.0022). The WNBA's 2026
season went from 0.5933 to 0.5944, and the first 2,206 women's college games of 2026-27 went from 0.3763 to 0.3766. Both
are within the noise.

The new values also say more about lineups. One NBA season's values explain 0.52 percent of the variation in the next
season's lineup margins, up from 0.45, and they were better in all 19 seasons. In the WNBA it's 0.69, up from 0.59, and
better in 17 of 18 (`research/wpa/values.py`). The old values were also too close together. An NBA lineup one point
better on paper was 1.4 points better the next season, and now it's 1.1. So the gaps between players grew. Shai
Gilgeous-Alexander's 2025-26 season went from +8.2 to +13.0. Among players with 1,200 minutes, James Harden went from
50th to 15th, and Duncan Robinson from 96th to 192nd.

Three other versions weren't as good. Adding a player's full WPA, lineups included, gained about half as much in the
lineup test, probably because Value already learns from lineups. Fitting a weight for each kind of play barely beat the
shares above. And in men's college, adding half the credit to T-Rank's box plus/minus cut log loss by 0.0002 (0.5153 to
0.5151, interval -0.0003 to -0.0001), while adding all of it did worse. The half version would need another set of
player files for 12 seasons and another name match every day, so it's left out for now.

## Who's on the floor

The play-by-play lists substitutions during a period but not the changes made between periods. So each period's
starting five is worked out from who does something, or is taken out, before being put in. The minutes this gives come
within 0.3 of the box score per player in the pros and 0.4 in college. Box scores round to whole minutes, so about 0.25
is as close as it can get.

College games didn't list substitutions at all until partway through 2024-25. Without them, every player looks like he
played the whole half. So college numbers start in 2025-26, and any game whose lineups miss the box score by more than
two minutes a player is dropped. That's about half a percent of college games now. College games against teams outside
Division I don't count either.

The WNBA has no win probability model of its own. It uses the women's college one, which has the same clock. On 2,700
WNBA games since 2015, its even-start chances have a calibration slope between 0.95 and 1.06 in every quarter. A slope
of 1 means they're as spread out as they should be.

## Filling in the play-by-play

Added 2026-12-24. ESPN's feed has holes in past NBA seasons. In 442 of the 24,440 games since 2007-08, the score or the
lineups came out wrong, so those games didn't count. Completed seasons now use the league's own play-by-play
(`hoop2vec/sources/nba_pbp.py`), and every game counts. Two games still use ESPN's plays because the league's don't add
up to the final score. So do the games its archive doesn't have, like the play-in.

ESPN's box scores were blank for every Bulls and Pelicans game from 2012-13 to 2017-18. Those are added up from the same
plays. They match a copy someone saved before the originals went blank: every stat agrees on 99.9 percent of 20,887
player lines, and the minutes are within one on nearly all of them. The same plays fix team rebounds in 2007-08 and team
turnovers in 2017-18, which were wrong in every game.

ESPN's running score has a problem of its own. It often changes on the wrong play. The points from a trip to the line
show up on the foul before it, so the free throws earn too little. That happened about seven times an NBA game from
2012-13 to 2016-17. James Harden made 715 free throws in 2014-15, and his season moved the most, from +9.5 wins to +11.5
before the playoffs. The WNBA's feed did it almost as often in those years, and both still do now and then. In one
double-overtime game this November, the score bounced back and forth and gave Cade Cunningham 1.5 wins too many. So the
score is now added up from the baskets.

With all of that, the numbers predict lineups a little better. In the NBA, the held-out half of a season went from 0.60
to 0.63, and the next season from 0.44 to 0.45. In the WNBA, they went from 0.84 to 0.85 and from 0.55 to 0.58.

The game forecasts got better too. Over the same 15 NBA test seasons as above, log loss fell from 0.6058 to 0.6043 (the
interval on the change is -0.0024 to -0.0005). Nearly all of that comes from 2012-13 to 2017-18, where the box scores
were blank. From 2018-19 on, it's about even.

## Limits

Players who almost always share the floor are hard to tell apart. A half season of close games can move a total by a
win. The shares are the same for every shot, whether it was a layup off a teammate's drive or a contested jumper.
Career lines go back to 2007-08 in the NBA, 2013 in the WNBA, and 2025-26 in college.
