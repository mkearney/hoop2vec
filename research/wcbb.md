# Women's college: where the model missed, and what fixed it

Written 2026-12-13. Every number comes from the season-ahead backtest, 2022 to 2026 (26,762 games). Each season is
predicted by models trained only on earlier seasons. `research/wcbb.py` prints the diagnostics from a stored backtest.

## Where it stood

The blend scored 0.4591 log loss. On the 811 games with a sportsbook's closing line it scored 0.3880, against the
line's 0.3956. So the women's model already beat the market, which the men's model doesn't. The question was where it
still left points on the table.

## What was wrong

The predicted margins were close to right. The win chances built from them weren't. Favorites the model gave 85
percent won 87.9 percent of the time. Those given 92.5 percent won 94.6 percent. Every band from 75 to 99 percent
was too cautious, by about 1 to 3 percentage points.

The reason is the spread of final margins. Women's college games are lopsided, and blowouts run long in both
directions. A 15-point favorite might win by 40 or by 2. That widens the spread the model learns (about 12 points),
but it doesn't make favorites lose more often. The spread that matches how often favorites actually won is about
11 points. A win probability of Φ(margin ÷ σ) with the margin's own σ will always be too timid here.

The second miss was early in the season. In November and December, the blend's log loss was 0.4089. Teams start
each season from a preseason prior built on last season's rating and the roster, and that prior was too thin for
programs that stay good for years.

## What helped

There are five changes, each tested on its own and then together.

The first is the win-probability scale. The win chance now uses 0.9 times the margin's spread. The factor is fit on
earlier backtest seasons only, the same way the blend weight is. It ranged from 0.89 to 0.95 by season. It cut the
blend's log loss by 0.0008 on 2023 to 2026. It doesn't change predicted margins.

The second is program history. The preseason prior now uses ratings from the last three seasons, as the men's
prior does. Every model improved: the blend by 0.0003 (95 percent interval 0.0001 to 0.0005), and the Kalman rating
by twice as much in November and December.

The third is a lighter preseason prior in the efficiency ratings: 3 games instead of 5. On top of the second change
it cut the efficiency model's log loss by 0.0013 and the network's by 0.0006. Lighter still (0 to 2 games) helped the
network more, but it made the efficiency ratings worse, and the site shows those.

The fourth is longer network training: 20 passes over the data instead of 14. The women's game has fewer seasons, so
each pass is shorter. It helped by about 0.0003 on two different seeds. Thirty passes did no better, and 40 overfit.

The fifth is a margin correction for lopsided games, covered in the next section.

## Margins

The predicted margin was already close to calibrated. Across all 26,762 games the average miss was 9.5 points
(root mean square 12.0), and the median miss was 7.9 points. A third of games landed within 5 points of the forecast
and 61 percent within 10. Regressing the final margin on the forecast gives a slope of 1.016, so margins were 1.6
percent too small, and favorites did 0.2 points better than forecast on average. On the 811 games with a closing
line, the model missed by 9.83 points and the line by 9.82. The model was closer in 48 percent of them.

The one clear pattern was in lopsided games, and it ran opposite ways by game type. Favorites by 30 or more beat the
forecast by 1.9 points in non-conference games and fell 1.3 points short in conference games. Favorites by 20 to 30
in non-conference games beat it by 0.9. These are mostly November and December buy games, where a top program hosts
a much weaker team.

The fix is a small correction fit on the backtest, with earlier seasons only in each test:
margin' = 1.015 × margin + 0.011 × q in non-conference games, or minus 0.026 × q in conference games, plus 0.13 points
of home edge, where q = margin × |margin| ÷ 30. At a 10-point margin q is 3.3, so the correction is a tenth or two. At
40 it's 53, which moves a non-conference favorite up about 1.2 points and a conference favorite down about 0.8.

| 2023 to 2026, favorite's margin minus forecast | Up to 10 | 10 to 20 | 20 to 30 | 30 and up |
|---|---|---|---|---|
| Conference, before | -0.08 | 0.08 | 0.24 | -1.29 |
| Conference, after | -0.12 | 0.17 | 0.27 | -0.32 |
| Non-conference, before | -0.06 | 0.38 | 0.85 | 1.91 |
| Non-conference, after | 0.04 | -0.02 | 0.17 | 0.25 |

The overall bias went from -0.19 points to 0.00. The average miss barely moved (root mean square 11.987 to 11.984 on
2023 to 2026, which is inside the noise). It cost 0.0001 of log loss, also inside the noise. Most of the remaining
miss is game-to-game noise that no rating can see in advance.

Other margin fixes did nothing. Fitting the network's margins with squared error instead of the normal likelihood
moved the root mean square by 0.003 to 0.005 points. The blend weight that's best for log loss (60 percent network)
is also best for the margin. Separate terms for early season, conference tournaments, and the postseason added nothing.

## Result

| Model | Before | After | Change (95 percent interval) |
|---|---|---|---|
| Blend, all games | 0.4591 | 0.4576 | -0.0015 (-0.0022 to -0.0008) |
| Blend, 2022 to 2024 | 0.4685 | 0.4670 | -0.0015 (-0.0024 to -0.0005) |
| Blend, 2025 and 2026 | 0.4459 | 0.4443 | -0.0016 (-0.0027 to -0.0004) |
| Blend, November and December | 0.4089 | 0.4062 | -0.0027 (-0.0040 to -0.0014) |
| Blend, NCAA tournament (332 games) | 0.3939 | 0.3875 | -0.0064 (-0.0102 to -0.0024) |
| Network | 0.4603 | 0.4591 | -0.0012 |
| Linear | 0.4614 | 0.4611 | -0.0002 |
| Efficiency | 0.4702 | 0.4682 | -0.0020 |
| Kalman | 0.4625 | 0.4622 | -0.0004 |

The blend improved in all five seasons. On the 811 lined games it's now 0.3871, against the line's 0.3956. For
scale, the men's changes that shipped in November were worth 0.0002 to 0.0003 each.

The win chances now match what happened. Favorites given 85 percent won 85.2 percent of the time, and those given
92.5 percent won 93.0 percent. The margin's root mean square miss went from 12.03 to 12.00 points over all games.

## What didn't help

A σ that grows with the size of the spread, or that's larger early in the season, fit the margins better and the
win chances worse (0.0002 to 0.0003 worse for the linear model). A heavier-tailed curve (a t distribution) settled on
the normal one. A logistic curve was worse. Separate scales for early season, or for conference and non-conference
games, did no better than one number.

Capping each training margin at 20 to 40 points helped the win chances a little but made the margins worse (the
linear model's average miss grew from 12.1 points to as much as 13.0), so it isn't used.

Extra linear terms for very large gaps, non-conference games, and the first weeks of the season moved the linear
model by up to 0.0004 but the blend by less than 0.0002. The efficiency ratings' half-life (30 or 90 days instead of
45) made no difference. In the network, more dropout was worse and giving early-season games full weight changed
nothing.

## The edge model

The edge model (`edge.py`, `artifacts/womens/edge.json`) was left as it was. The margin correction moves forecasts on lined games by 0.47 points on average (4 at most),
so it changes which games show a gap from the line, mostly lopsided ones. With the margin correction, the women's own
slope (how much of our gap from the line shows up in results) is 0.431, against 0.461 before. Its standard error is
about 0.15 on these 811 games, so that's noise-sized, but it's the number to watch. One thing to know: the women's file
borrows its slope from the men's file, which was refit in December. The next backtest run (the monthly retrain on
January 1) will refit it and the borrowed slope will drop from 0.34 to about 0.25, with or without these changes.
