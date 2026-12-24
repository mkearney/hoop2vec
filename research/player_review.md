# Checking the player and prospect models

December 24, 2026. This checks the player ratings behind Value, the draft model, the success model, and the pro comps.
It looks for missing data, overlapping inputs, unstable scales, outliers, leaks, and overfitting.
`research/model_review.md` covers the game models.

[[TABLES]]

## Missing data

Some gaps came from our own code, and those are filled in now. Players who sat out a season were the biggest one. A
player's Value starts from what they did last season, and the code looked only one season back. Anyone who missed a whole
year came back as a newcomer. Tyrese Haliburton was at +7.3 in 2024-25, sat out 2025-26, and started this season at -1.9.
JuJu Watkins went from +12.8 to -4.5. The start now comes from the last season a player played.

These players get 3 to 8 percent of the minutes in college, 2 to 12 in the WNBA, and 2 at most in the NBA. The typical miss
on where they start drops from 4.5 points to 3.1 in the men's game, 6.9 to 3.8 in the women's, 3.2 to 2.2 in the NBA, and 3.7
to 2.9 in the WNBA. The men's forecasts got better in 13 of 15 seasons. Their log loss fell by 0.0006 ± 0.0002 overall and
by 0.0027 ± 0.0010 in the first two weeks.

Men's recruits start from their recruiting rank, using a line fit to how past recruits did in their first season. Our data
starts in 2007-08, when everyone looks like they're in their first season. So 883 sophomores, juniors, and seniors were in
that fit. They made recruits look about a point better than they are in the early seasons, and 0.2 to 0.5 points better
now. Leaving that season out helped the men's forecasts in 12 of 15 seasons, by 0.0001 ± 0.0001.

College newcomers with no recruiting rank all started at -4.5. That's too low at most schools and too high at the weakest.
On December 24, their Values ran 1.8 points too low in the women's game and 1.4 in the men's, judged by the rest of the
season. They now start where past newcomers to teams like theirs did, which cuts both to 0.1. The typical miss drops from
4.5 points to 3.8 in the women's game and from 3.4 to 3.0 in the men's, and it's better in every season. Only the Value on
the site changes. The forecasts already know how good a team was last season. Counting it again through the newcomers
made the women's forecasts worse in all five seasons, so they keep the old start.

The men's source had 16 of 914 draft picks wrong. Eight were missing, and five were in the wrong year, such as Patrick
Beverley and De'Anthony Melton, who were drafted a year after their last college game. Picks now come from the drafts
themselves, matched on name and college.

The same source writes October 15 when it doesn't know a birthday. That was 13 percent of players in 2010-11, and it's 70
percent now. Almost all of them go undrafted, so a made-up birthday was a hint about the answer. It also made this
season's freshmen look a year younger than they are, which put Ethan Brown second on the success list. Those ages now
count as unknown. A player gets the usual age for the class, and the training rows get a mix of real ages so the model
can't spot them.

We were also missing one in ten NBA careers. Names didn't match, or a player had two ids. Matching on debut season,
birthday, and college as well adds 154 careers and 22 players who made it.

In the women's game, heights under 5'6" were thrown out as mistakes. That was 4 to 6 percent of players, including Crystal
Dangerfield and Dyaisha Fair, who were both drafted. They're back.

Some gaps are in the source. Women's box scores from 2018-19 and 2019-20 leave out players: the page has a starter's row
with no name, id, or stats, and there's no play-by-play to fill it from. About 45 player-seasons come up short. The men's
source has no shot locations or positions before 2009-10. The models use the usual value there.

## Numbers that can't be right

Most NBA and WNBA veterans were listed a year too far into their careers. The source calls a first season 0 and a second
one 2. Years are now counted from the seasons a player played.

A few women's players had more than 100 percent of their team's minutes, up to 182. Games against teams from outside
Division I counted for the player and not for the team.

A few women's position labels are so rare that having one put a player over 100 standard deviations from average. The pro
comps turned that into wild projections, and did worse than guessing the average for most stats. They leave position out
now. In every linear model, an input also stops counting past four standard deviations. About 1 in 500 do.

A few minutes of play can give a player a game value in the hundreds. It doesn't matter much, because each game counts by
its minutes and every player starts with 300 minutes of prior. Capping short games would move 2 of the NBA's 10,189
player-seasons by more than a quarter point.

## Overlapping inputs and scales

The prospect models' inputs overlap. Box plus/minus is the sum of its offense and defense, and it's in there twice, as a
season figure and as an average over games. Those two correlate at 0.95, and so do the two shooting percentages. The
logistic models shrink every weight, so the overlap doesn't hurt the forecasts. It did make the list of what drives a
player's chances hard to read, since each copy got a slice of the credit. The list adds them up now.

Value's scale is about right. A player rated a point higher adds 0.8 to 1.3 points to the results of the lineups they play
in, depending on the league, and the right answer is 1.

## Leaks

The pros' box weights knew the future. They turn box scores into points, and one set, fit to every season, went into all
of them. A backtest of 2014 was using weights that had seen 2025. Now each season's weights come from earlier seasons
only. The leak had made the WNBA's backtest look 0.0003 ± 0.0003 better than it was. It made no difference in the NBA's.

The pro comps' test had the same problem. It trained on pro seasons that hadn't been played by the time of the draft it
was scoring. Fixing that barely changed the men's result, from 0.509 to 0.507 of the variance explained.

`research/leak_prospects.py` checks the draft and success models. It rebuilds the prospect table the way it looked on one
draft night, trains both models on it, and compares them with the ones trained on today's table. Every input and every
chance matches for the men's drafts in 2016, 2019, and 2022, and the women's in 2024. `tests/test_leakage.py` and
`tests/test_prospects.py` check the box weights and the comps on made-up data every time the tests run.

## Overfitting

Each draft is scored by models trained only on earlier drafts, and each class of pros by models that knew only the
careers finished by then. That part was right. The draft model's training wasn't. It stopped adding trees when a random
tenth of the players stopped improving, and that tenth had about seven top-five picks in it. The number of trees swung
from 58 to 107. Its chances also came out low: it expected 38 top-five picks from 15 drafts that had 61.

The draft model now averages a fixed number of trees with a logistic regression, then scales the chances to the number of
college players who usually go in each tier. It expects 63 top-five picks from those 15 drafts. It scores better in all 15,
and it's half as overfit: adding up the four tiers, the old model's log loss was 0.023 on drafts it learned from and 0.049
on new ones. The new model's is 0.030 and 0.044.

The success model holds up. It scores 0.030 on the classes it learned from and 0.031 on new ones. Picking its shrinkage on
earlier classes alone gives the setting it already has in eight of nine classes. The women's version can't be judged yet:
only seven players in its test have made it.

## What didn't make it

Rookies could start from their draft pick instead of all from the same place. That cuts the typical miss from 2.86 points
to 2.66 in the WNBA and from 2.39 to 2.35 in the NBA. Our WNBA drafts only go back to 2019, so this one can wait for more of
them.

The code has a curve for recruits and an adjustment for transfers that never helped the forecasts. They don't help the
Value on the site much either. The typical December miss for men's transfers goes from 2.83 points to 2.82.

The draft board is less sure of itself early in the season. Its log loss, again added up over the four tiers, is 0.050 on
December 24 and 0.042 once the season is over. Training on past Decembers didn't help (0.051), and neither did leaning
harder on the average player (0.050). Letting the logistic half multiply inputs together gained 0.0004 ± 0.0002, too little
for the extra parts.
