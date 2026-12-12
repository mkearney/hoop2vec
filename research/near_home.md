# Partial home court at neutral sites near home

Written 2026-12-12. Code: `research/near_home.py` and `hoop2vec/model/venue.py`.

On December 12, 2026, Wisconsin played Villanova at the 76ers' arena in Philadelphia. ESPN listed the game as
neutral, with Wisconsin as the home team. Villanova plays real home games in that building, and its season-ticket
holders got the presale. The model flagged Wisconsin +3.5 as a bet. The question is whether a game like this should
count as part of a home game.

## What the model does now

A neutral game gets no home-court input. Each team's distance from home to the arena still enters both game models.
The linear model's travel term is worth 0.38 points per unit of log distance, and the network sees each team's
distance as an input. For this game, those terms gave Villanova about 1.1 points over a game where both teams
traveled 800 km. Calling it a true Villanova home game in the same arena would add about 2.1 more.

## The test

`venue.py` moves a neutral game's site input (loc) from 0 toward +1 for a team whose home is within a radius of the
arena, as long as the other team's home isn't. The share is the fraction of a home game: 1 treats the game like a true
home game at that distance. I tried shares of 0.25, 0.5, 0.75, and 1 at radii of 30, 50, and 80 km.

Scoring uses the season-ahead backtest: each season from 2012 to 2026 is predicted by models fit on earlier seasons
(81,758 games). The script reproduces the published backtest exactly before any change. The linear model is refit for
every setting. The networks are trained once per season without the term and then predict under each setting, since
only about 1 percent of training games are affected. A full retrain at a share of 0.5 and 50 km matched that shortcut
(log loss on the affected games 0.5508 against 0.5510).

## Men's results

At 50 km, 784 neutral games had exactly one team within range. "Miss" is the final margin minus our forecast, from
the nearby team's side. Bets use the live rule: a gap of at least 2.7 points between our forecast and the closing
line, which breaks even at -110 with the men's edge slope of 0.25.

| Share | Nearby team's average miss | Log loss, those games | Bets against nearby team | Bets for nearby team | All bets |
|---|---|---|---|---|---|
| 0 (now) | +0.13 | 0.5489 | 12-25 | 31-24 | 3,503-3,073 |
| 0.25 | -0.36 | 0.5494 | 8-18 | 38-35 | 3,515-3,098 |
| 0.5 | -0.85 | 0.5510 | 3-14 | 54-55 | 3,524-3,111 |
| 1 | -1.79 | 0.5569 | 1-9 | 97-94 | 3,562-3,132 |

With no extra term, the nearby team beats our forecast by 0.13 points on average, with a standard error of 0.38.
Each quarter of a home game adds about half a point, so even the smallest share overshoots. The best fit is about 7
percent of a home game. The backtest rules out more than about 45 percent at 95 percent confidence. Log loss over all
games doesn't move at any setting (differences under 0.0001). The 30 km and 80 km radii show the same pattern.

The term does fix the bad record on bets against local teams. It also adds many more bets on them, and those are
close to a coin flip. The win rate over all bets drops from 53.3 percent to between 53.1 and 53.2.

## Women's results

Only 169 women's games from 2022 to 2026 fall within 50 km. The nearby team beat our forecast by 1.2 points, with a
standard error of 0.9. About 60 percent of a home game fits best, but that's 1.4 standard errors from zero, and
there's only one season of lines to check bets against. That's too few games to act on.

## What it means

The distance inputs already price local teams at neutral sites correctly on average. Where we bet against those teams,
the line was right more often than usual: across these games, our miss tracked the line's disagreement with us about
one for one, against about two-thirds in other games. The market seems to know which of these games are true road
games for the visitor, like a sold-out crowd of the local team's season-ticket holders. A flat distance rule can't
tell those apart from a local team playing to an empty arena.

The term stays off in every league (`venue.NEAR_HOME` is empty), and the code stays in so the test can be rerun. At
the best-fit share, the Villanova forecast moves by about 0.1 points, and the bet stands.

## Reproducing

The men's and women's edge-research Actions artifacts carry `features.parquet` and `backtest_games.parquet`.

    python research/near_home.py FEATURES BACKTEST_GAMES OUT_DIR --seasons 2012-2026
    python research/near_home.py FEATURES BACKTEST_GAMES OUT_DIR --seasons 2012-2026 --full 0.5,50
    python research/near_home.py --report OUT_DIR --seasons 2012-2026

For women's, set `HOOP2VEC_LEAGUE=womens` and use `--seasons 2022-2026`. Each grid run takes about 3 minutes on 4
cores.
