# A bet filter: a second model that decides when to trust the gap

Written 2026-12-11. Code: `research/bet_filter/`.

The edge model turns the gap between our forecast and the line into a bet with one number per league, the slope b
(`design/market.md`). The idea tested here is a second model on top of it. It would learn when the gap means more
or less: by league, team, spread size, home or away, time of season, and so on. Then it would bet only in those
conditions.

## The test

The data is every season-ahead backtest game with a sportsbook's closing spread, in four leagues. Men's college has
45,773 games (2015 to 2023 and 2026). The NBA has 13,815 (2014 to 2023 and 2026), the NFL 3,829 (2012 to 2025), and
college football 11,439 (2014 to 2025). Where ESPN's odds lists miss NFL games, nflverse's closing spread fills
in; the two agree to the half point in 98 percent of games. Each game has one pick: our side of the line. The
question is which picks to bet.

Every filter is scored walk-forward. A season's games are predicted by models fit only on earlier seasons, pooled
across leagues, with at least three earlier seasons of lines in that league. Tuning uses the last training season.
That leaves 55,928 out-of-sample picks. Our side won 51.0 percent of them.

The baseline is the edge model as it runs now: P(win) = Phi(b × gap / sd), and a bet when the expected return at
-110 is positive. The filters could use the gap and the league; the spread's size and whether we're on the favorite;
home, away, or neutral; games played and postseason; how much our five component models disagree and how many sit on
our side of the line; each team's recent misses against our forecast and against the line; rest days; and the teams
themselves.

There are five filters. "Component slopes" fits one slope per component model's gap instead of the blend's. "Ridge"
is a linear model of the result against the line using every situational feature and its product with the gap. A
ridge regression is ordinary least squares with a penalty that shrinks every coefficient toward zero. "Boosted trees"
is LightGBM, a stack of small decision trees, predicting the cover. The last two add team effects.

## What it found

No filter clearly beats the single slope. The best ones rank picks a little better, by margins chance could produce.

| Filter | Bets | Win rate | Return per bet | Log loss change (thousandths) | Same bets as baseline: win rate | Return change (points) |
|---|---|---|---|---|---|---|
| Baseline, one slope | 11,396 | 52.7% | +0.7% | | | |
| Component slopes | 17,062 | 53.3% | +1.7% | -0.43 (-0.77 to -0.04) | 53.5% | +1.5 (-0.1 to +2.9) |
| Ridge | 13,990 | 52.9% | +0.9% | -0.17 (-0.44 to +0.12) | 53.7% | +1.8 (0.0 to +3.4) |
| Ridge, with teams | 14,738 | 52.9% | +1.0% | -0.17 (-0.46 to +0.12) | 53.4% | +1.3 (-0.5 to +3.0) |
| Boosted trees | 10,952 | 53.3% | +1.8% | -0.09 (-0.36 to +0.22) | 52.9% | +0.3 (-1.7 to +2.2) |
| Boosted trees, with teams | 5,600 | 52.5% | +0.2% | +0.15 (-0.11 to +0.41) | 52.0% | -1.4 (-3.4 to +0.5) |

Ranges are 95 percent intervals from a bootstrap that resamples whole game days. Log loss scores the predicted
chance of a cover, and lower is better. The baseline's is 0.6929, so the best filter improves it by about 0.06
percent. "Same bets as baseline" takes the same number of bets as the baseline in each league and season, in the
order each filter likes them. It compares how well they rank games, apart from how many they bet.

At the baseline's volume, the best filters win about one more bet in a hundred. That's worth 1.5 to 1.8 points of
return per bet. The intervals reach zero, five filters were tried, and the newest seasons don't repeat it.

The cleanest test is the seasons with a single sportsbook's close: men's college and the NBA in 2026, and football
in 2025. That's 6,048 picks, 4,764 of them men's. The game models' settings were tuned on earlier seasons, and these
lines come from one book, like the live record's. The baseline's bets went 724-587 there (55.2 percent). No filter
did better at the same volume. Ridge was +1.7 points (-3.3 to +6.9), component slopes -3.8 (-8.1 to +0.5), and trees
with teams -6.3 (-12.9 to -0.2).

Boosted trees did no better than the linear filters, and adding team effects never helped.

## Where the small gain comes from

Refitting the ridge with one group of features at a time finds one group that matters: how our component models
line up against the line. On its own it improves log loss by 0.26 thousandths (0.05 to 0.44). Every other group,
alone, does nothing or hurts. All the others together, without it, keep almost none of the gain.

Splitting the gap by component shows what that means. Each number is the slope of the result against the line on
that model's gap alone, over every game with a line.

| | Elo | Efficiency or points | Kalman | Linear | Network | Blend |
|---|---|---|---|---|---|---|
| Men's college | 0.00 | 0.05 | 0.17 | 0.20 | 0.33 | 0.34 |
| NBA | 0.00 | 0.04 | 0.03 | 0.04 | 0.11 | 0.10 |
| NFL | 0.04 | -0.02 | 0.02 | 0.17 | 0.08 | 0.16 |
| College football | -0.02 | -0.03 | 0.00 | 0.13 | 0.06 | 0.12 |

Elo's gap tells us nothing the line doesn't, in any league. The edge sits in the models that see players: the network
in basketball (roster, availability, and star inputs) and the linear model in football (quarterback and roster
value). The other team ratings add little once those are counted. So the filter's one condition is "trust the gap
when the player models are the ones disagreeing with the line."

Those are also the inputs with known leaks. Men's player game values come from a source built with end-of-season
team ratings, and the edge there is much smaller in each team's first three games. NBA rosters in the backtest include
players who joined midseason. A backtest can't separate an edge from a leak, because both look like information
the line didn't have. The live record can.

## Teams and slices

Team effects don't carry over. For each team and season, take how many points our picks beat the line by in its
games, signed toward the team. The correlation from one season to the next is -0.03 to 0.00 in every league.

Slicing by hand fails the same way. We cut the picks by league, venue, favorite or underdog, stage of season, spread
size, model agreement, and gap size, up to three at a time. That gives 750 slices with at least 150 picks in the
early seasons (through 2019, or 2018 in the NFL). The 39 slices that won 55 percent or more early won 50.7 percent
later. Only 7 of them cleared break-even. The best one, neutral-site favorites early in the season, went from 62.6
percent to 50.8.

## Line moves as the target

A cover is close to a coin flip, so a better target would be how far the line moves toward our forecast. ESPN kept
opening lines from 2014 to 2017, and they're in our S3 copy. On those games, our gap from the opener predicts the
move to the close.

| | Seasons | Games | Moved toward us | With a gap of 3+ | Slope of move on gap | Average move toward us |
|---|---|---|---|---|---|---|
| Men's college | 2015-2017 | 11,625 | 68% | 85% | 0.36 ± 0.01 | 0.56 points |
| NBA | 2014-2017 | 5,170 | 59% | 65% | 0.15 ± 0.01 | 0.36 points |
| NFL | 2014-2016 | 801 | 66% | 87% | 0.42 ± 0.03 | 0.70 points |
| College football | 2014-2016 | 2,596 | 65% | 73% | 0.34 ± 0.03 | 0.97 points |

"Moved toward us" counts games where the line moved at all, and ± is one standard error. The move slopes sit 10 to
33 standard errors from zero. The cover slopes, on roughly three to five times as many games, sit 1 to 11. That's the reason
to prefer this target.

Moves follow the same pattern as covers, with one difference. In football, the Kalman and points models' gaps predict
the move (slopes of 0.20 to 0.27) but not the cover (-0.03 to 0.02). The market moves toward our team ratings between
open and close, and has priced them in by kickoff.

These numbers are an upper bound. The backtest's forecasts use what was known at tip-off, so some of each move is
news the forecast also saw. Every forecast in the market snapshots carries the time it was published, so a season
of them settles this.

## What to do with it

Nothing ships, and the single slope stays. Two cheap steps would let the live record test the one lead. The first
is to save each component model's forecast in the market snapshots, beside the blend. Then the live bets can show
whether the player models' gap beats the blend's. The second is to fit the move toward our forecast on the snapshots
once they hold a season, with the forecast as it stood at lock time.

## Rerunning it

The basketball backtest games aren't committed. These came from the backtest workflow's uploads in December 2026:
men's from the edge-research run on December 11, the NBA from the injury-report run on December 9. Football's
backtests are in the hike2vec repository.

```bash
python research/bet_filter/build.py --mens MENS.parquet --nba NBA.parquet --hike2vec ../hike2vec
python research/bet_filter/run.py            # walk-forward, bootstrap, slices, team carryover
python research/bet_filter/ablation.py       # ridge with one feature group at a time
python research/bet_filter/clv.py --odds ODDS  # line moves; the docstring has the S3 download
```

Results land in `research/results/bet_filter/`, which git ignores.
