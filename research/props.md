# Prop bets: what our models could price, and what lines exist

Written 2026-12-12. Code: `research/props/`.

A prop is a bet on something inside a game: a player's points, a team's total, the first half. The question here is
whether the work behind our game forecasts can find props worth betting, with the same edge layer we use on spreads
(`design/market.md`). This note checks three things: which props our models can forecast, whether free and legal
line history exists to test against, and what a real test would cost.

## The short version

Not with the models we have now. The only league where our forecasts beat the line is men's college basketball
(slope b of 0.25, one season of single-book closes). No free source carries any props for college basketball. Where
prop history does exist, in the NBA from 2022-23 and the NFL from 2024, our game forecasts have no edge over the
spread: b is 0.00 in the NBA and 0.12 in the NFL, with a standard error of 0.11. Player props would need a model we
haven't built, one that projects each player's minutes and stat line.

A test is possible, though. ESPN keeps prop lines for past NBA and NFL games, and both pipelines already have the
box scores to grade them.

## Which props our models can forecast

There are two kinds of props.

The first kind is game props: team totals, halves, quarters, alternate spreads, and moneylines. Each one is a slice of
the same thing our game models forecast, the distribution of the margin and the total. So our edge on them can't be
bigger than our edge on the full-game line. Men's college is the only place with an edge, and no free source has
college basketball halves or team totals. Basketball has no totals model either; the site's game totals come from a
pace formula that has never been backtested. Football has one, and its slope is 0.02 in the NFL and 0.12 in college,
where the replayed bets lose 1.1 percent per bet. Moneylines carry the same signal as the spread, and the ledger
already locks the no-vig market chance (`market_p`) next to ours. So game props add nothing new.

The second kind is player props: points, rebounds, assists, threes, and combinations in basketball; passing, rushing,
and receiving yards, receptions, and carries in football. These need a forecast of each player's stat line, and
neither repo makes one. Most of the parts exist. hoop2vec has per-game box scores for every NBA, WNBA, and women's
player, a minutes-share model, and an availability model with NBA injury reports saved since 2022
(`history/nba/injuries_*.parquet`). hike2vec has player box lines, targets and carries from the play-by-play, EPA by
role, the starting quarterback model, and nflverse's weekly injury reports.

A projection would be expected minutes (or targets and carries) times a per-minute rate shrunk toward the player's
role, adjusted for the opponent and the game's pace and expected margin. Pace and margin can come from the market's
own spread and total. Our game forecasts add nothing to those in the NBA or NFL, and the market's numbers are known
before the game, so using them isn't a leak. Any edge would have to come from the player side: minutes, injuries, and
who picks up the shots when a starter sits.

## What line history exists

ESPN's core API keeps the prop board for past games. It's the same free source as our game lines and futures:
`sports.core.api.espn.com/v2/sports/<sport>/leagues/<league>/events/<id>/competitions/<id>/odds/<book>/propBets`. I
sampled up to 18 games per league and season (three games on each of six dates) with `research/props/coverage.py`.

| League | Seasons with player props | Books | Notes |
|---|---|---|---|
| NBA | 2022-23, 2023-24, 2024-25, 2026-27 | DraftKings, Caesars, MGM, SugarHouse; then ESPN BET; then DraftKings | 2025-26 had props in 3 of 17 sampled games; nothing before 2022-23 |
| NFL | 2024, 2025, 2026 | ESPN BET, then DraftKings | 2022 and 2023 have touchdown-scorer and interception props only; 2025 thins out after November |
| WNBA | 2025, 2026 | ESPN BET, then DraftKings | 2026 is mostly milestone ladders ("20+ points") |
| College football | 2024 (11 of 18 games), 2025 (4 of 18) | ESPN BET | too thin to test |
| Men's and women's college basketball | none, 2022 to 2027 | | no player props, team totals, or halves |

An NBA game carries about 50 to 60 over/under pairs on single stats, and an NFL game about 20 to 35 on yards,
receptions, and carries. NBA games also carry team totals, halves, and quarters.

The records need care, for four reasons. The first is timing. Each prop has an open number and a "current" one. For
DraftKings in 2022-23, the current number is an in-game line: when it moved, it moved toward the player's final stat
84 percent of the time. One points line opened at 19.5 and shows 38.5, for a player who scored 43. Those seasons can
only be tested against openers. From 2023-24 on, the current number acts like a pregame close. It moves toward the final 55
to 65 percent of the time, which is about what injury news does.

The second is sides. Over and under are separate items, and most seasons don't say which is which. Item order doesn't
settle it: in 2022-23, where they're labelled, the first item was the over 78 percent of the time. The third is
prices. NFL props from DraftKings in 2026 have lines but no prices, and some books list several alternate lines per
player. The fourth is gaps. ESPN BET's feed ends in late 2025, and DraftKings' replacement was patchy until this
season, so ESPN's history can't be counted on to stay complete.

I found no other free source with prop history. The Odds API has props from May 2023 in 5-minute snapshots across
many books, but history is on paid plans only. It's the fallback if ESPN's records prove too messy.

## A small pilot

`research/props/pull.py` pulled 172 of the sampled games (112 NBA, 60 NFL) and matched 8,251 over/under pairs to
the players' box scores. There are three findings.

The first is that the lines are good. An NBA points line misses the player's final by 4.9 points on average, for a
typical line of 13.4. An NFL receiving-yards line misses by 22 yards, for a typical line of 35.

The second is that props cost more than spreads. The two sides' implied chances add up to 1.067 on average, against
1.048 for a spread at -110 on both sides. A prop bet needs to win about 53.4 percent of the time to break even, not
52.4.

The third is that there's no easy pattern to bet. Betting every under is the usual folk edge. On the 2022-23 openers,
the one stretch with labelled sides and prices, unders won 51.7 percent and lost 5.4 percent per bet; overs lost 7.1
percent. At 2023-24 and 2026-27 closes, unders won 52.8 percent of 3,589 pairs, short of break-even once the extra
juice on unders counts.

## What a real test would take

There are three steps. The first is a backfill. It's one request per game: about 4,500 NBA games from 2022-23 to now
and about 800 NFL games from 2024 to now. The raw files would go under `data/<league>/raw/espn/props/<season>/` and up
to S3 with `scripts/s3_data.sh push`.

The second is an NBA projection for points, rebounds, and assists. The NBA goes first because it has the most lines:
two seasons of clean closes (2023-24 and 2024-25), the 2022-23 openers, and this season, roughly 200,000 pairs (many from the same games). The
projection must use only what's known when a pick locks, 12 hours before tip-off: that day's injury report and recent
minutes, never who actually played or for how long. That's the same trap as the NBA midseason-roster leak, and it
would look the same: a slope that holds in the backtest and disappears live.

The third is the edge layer, unchanged in form: result minus line equals b times (projection minus line), one b per
stat, fit walk-forward by season. A bet is flagged when its expected return at the posted price is above zero. The
stop rule is simple. If b's 95 percent interval on 2024-25 includes zero, or the replayed bets don't beat the posted
prices, the work ends there.

NBA spreads came out at b = 0, so I'd expect this to land near zero too. It's a cheap way to find out, not a plan to
build a props product.

Saving prop boards in the 10-minute market snapshot is a small side step either way. One save at pick lock and one in
the last 25 minutes would match the game-line ledger and cover any future gaps in ESPN's history.
