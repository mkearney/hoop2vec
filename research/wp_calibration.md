# Is the NBA win probability too sure of itself?

Written 2026-12-05. The code is `research/wp_calibration.py`. It rebuilds the season-ahead backtest of
`hoop2vec/winprob.py` and keeps every moment's prediction. That's 4,474,612 moments in 14,041 games, 2016 to 2026.
Each season is predicted by trees trained only on earlier seasons. The rebuild scores 0.4623 log loss, against the
published 0.4626; the pregame forecasts were rebuilt from scratch, which accounts for the gap.

Every interval below is a 95 percent bootstrap over games, not moments. Moments in one game move together, so treating
them as independent would make every interval far too narrow.

## The forecasts were too extreme

Grouped by predicted chance, the moments missed in a steady pattern. Moments given 80 to 90 percent averaged 85.1
percent and were won 82.6 percent of the time. Moments given under 10 percent averaged 3.0 percent and were won 3.5
percent of the time. Six of the ten bins missed by more than their intervals allow.

A calibration slope puts one number on it. You regress the result on the forecast's log-odds (the forecast on the
scale the trees add up on). A slope of 1 means the forecasts are as spread out as they should be. Below 1, they're too
extreme. The NBA model's slope was 0.92 (0.89 to 0.94).

It was too extreme in every part of the game:

| Phase | Slope | 95% interval |
|---|---|---|
| First quarter | 0.90 | 0.87 to 0.94 |
| Second quarter | 0.91 | 0.89 to 0.95 |
| Third quarter | 0.92 | 0.89 to 0.95 |
| Fourth, over 5 minutes left | 0.94 | 0.91 to 0.97 |
| Last 5 minutes | 0.94 | 0.91 to 0.97 |
| Last minute | 0.81 | 0.78 to 0.84 |
| Overtime | 0.85 | 0.75 to 0.93 |

Every season from 2016 to 2026 had a slope below 1, from 0.87 to 0.99. There's no trend toward worse over time, so
the league's move to more threes isn't the cause.

Part of it is there before the ball goes up. At tip-off the live model's log-odds had a standard deviation of 0.95.
The game model it starts from had 0.80, and the two correlate at 0.98. The game model was the better calibrated of
the two at that moment (slope 1.07 against 0.92). So the live model starts each game about 19 percent too confident.

## The moves weren't jumpy

A calibrated win probability can't predict its own next move. If it could, you'd fold that into the forecast. So
the test is to sample every game once a minute and regress each minute's move on the one before. A negative slope
means it overreacts and gives some back.

The NBA model passes this test, more or less. Each minute's move gave back 2.5 percent of the one before in the first
half, and 1 to 1.5 percent after that. Over 5- and 12-minute blocks, the squared move was 98 and 97 percent of the
sum of the squared one-minute moves inside it. A perfect martingale gives 100 percent.

So the problem is the level of confidence. How it moves from moment to moment is fine.

## What fixed it

Each fix was fitted on earlier seasons only and graded on the next, against the raw trees. Lower log loss is better.

| Fix | Change in log loss | 95% interval |
|---|---|---|
| One temperature, no intercept | -0.00072 | -0.00122 to -0.00020 |
| One temperature with an intercept | -0.00064 | -0.00115 to -0.00013 |
| A temperature for each phase | -0.00065 | -0.00117 to -0.00012 |
| Damp each move toward a minute earlier, with a temperature | -0.00070 | -0.00119 to -0.00020 |
| Fewer rounds (100) | -0.00036 | -0.00099 to 0.00011 |
| Recent seasons weighted more (half-life 3 seasons) | -0.00025 | -0.00057 to 0.00011 |
| Stiffer trees (20,000 moments per leaf) | -0.00020 | -0.00081 to 0.00019 |
| Games weighted equally | +0.00020 | 0.00003 to 0.00037 |

A temperature is one number that multiplies the log-odds. Below 1, it pulls every forecast toward 50-50. The
temperature fitted on earlier seasons was 0.93 for 2018 and between 0.90 and 0.92 for every season since. A
temperature for each phase did no better than one for the whole game. The damping only helped through the
temperature fitted with it: the damping term itself went to zero.

The changes to the trees themselves left the slope below 1 (0.91 to 0.96) and did less.

## What changed

`winprob.backtest` now fits the temperature on its own season-ahead predictions. Each graded season is scored with
the temperature fitted on earlier graded seasons only. The live model uses the temperature fitted on all of them,
0.914. `export` multiplies the base and every leaf of the browser copy by it, which multiplies the log-odds by it,
so `app.js` didn't change.

The published backtest moves from 0.4623 to 0.4616 log loss. The average calibration gap falls from 1.1 to 0.5
percentage points, and the forecast improves in every quarter. After the change, nine of the ten bins land within
their intervals, against four before. The widest remaining miss is 45.1 percent predicted, 44.2 percent won.
