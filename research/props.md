# Prop bets: what our models could price, and an NBA test

Written 2026-12-12. Code: `research/props/`.

A prop is a bet on something inside a game: a player's points, a team's total, the first half. The question here is
whether the work behind our game forecasts can find props worth betting, with the same edge layer we use on spreads
(`design/market.md`). This note checks which props our models can forecast and whether free, legal line history
exists. Then it tests an NBA player projection against four seasons of prop lines.

## The short version

Our game models can't price props. The only league where they beat the line is men's college basketball, and no free
source carries college basketball props. In the NBA and NFL, where prop history exists, the game models have no edge
over the spread.

A new NBA player projection does know something the prop market misses. Its slope against the market is clearly above
zero in every season. But the edge is shrinking, and it doesn't clear the price in the last full season. Replayed bets
returned 3.1 percent per bet in 2023-24, 0.2 percent in 2024-25 (an interval from -2.1 to +2.6), -2.0 percent in
2025-26, and 0.5 percent so far this season. That trips the stop rule set before the test, so nothing gets built.

## Which props our models can forecast

There are two kinds of props.

The first kind is game props: team totals, halves, quarters, alternate spreads, and moneylines. Each one is a slice of
the same thing our game models forecast, the distribution of the margin and the total. So our edge on them can't be
bigger than our edge on the full-game line. Men's college is the only place with an edge, and no free source has
college basketball halves or team totals. Basketball has no totals model either; the site's game totals come from a
pace formula that has never been backtested. Football has one, and its slope is 0.02 in the NFL and 0.12 in college,
where the replayed bets lose 1.1 percent per bet. Moneylines carry the same signal as the spread, and the ledger
already locks the no-vig market chance (`market_p`) next to ours.

The second kind is player props: points, rebounds, assists, threes, and combinations in basketball; passing, rushing,
and receiving yards, receptions, and carries in football. These need a forecast of each player's stat line, which
neither repo made before this test. The parts exist in both. hoop2vec has per-game box scores for every NBA player
since 2008 and the league's injury reports since 2022. hike2vec has player box lines, targets and carries from the
play-by-play, and nflverse's weekly injury reports.

## What line history exists

ESPN's core API keeps the prop board for past games. It's the same free source as our game lines and futures:
`sports.core.api.espn.com/v2/sports/<sport>/leagues/<league>/events/<id>/competitions/<id>/odds/<book>/propBets`.
`research/props/coverage.py` sampled up to 18 games per league and season.

| League | Seasons with player props | Books | Notes |
|---|---|---|---|
| NBA | 2022-23, 2023-24, 2024-25, 2026-27 | DraftKings, Caesars, MGM, SugarHouse; then ESPN BET; then DraftKings | 2025-26 has boards for October and November only (ESPN BET), plus a few DraftKings games; nothing before 2022-23 |
| NFL | 2024, 2025, 2026 | ESPN BET, then DraftKings | 2022 and 2023 have touchdown-scorer and interception props only; 2025 thins out after November |
| WNBA | 2025, 2026 | ESPN BET, then DraftKings | 2026 is mostly milestone ladders ("20+ points") |
| College football | 2024 (11 of 18 games), 2025 (4 of 18) | ESPN BET | too thin to test |
| Men's and women's college basketball | none, 2022 to 2027 | | no player props, team totals, or halves |

The records need care, for three reasons. The first is timing. Each prop has an open number and a "current" one. For
DraftKings in 2022-23, the current number is an in-game line: when it moved, it moved toward the player's final stat
84 percent of the time. One points line opened at 19.5 and shows 38.5, for a player who scored 43. MGM's 2022-23
numbers and every board from 2023-24 on act like pregame closes. ESPN BET's openers in 2024-25 are posted early and
miss a lot of news, so they aren't a fair benchmark.

The second is sides and prices. ESPN BET and MGM label each price over or under. DraftKings' boards from late 2025 on
don't. Its milestone markets fill the gap: a "20+ points" milestone is the over at 19.5, so the main line's price
that matches it is the over. `dk_sides.py` labels 76 percent of DraftKings' main lines this way. The matched price is
within 0.002 of the milestone's chance in the typical case, and the labelled over chances line up with how often overs
won. DraftKings' NFL boards have no prices at all. The third is gaps. ESPN BET's feed ends
in December 2025, and DraftKings' replacement was patchy until this season.

I found no other free source with prop history. The Odds API has props from May 2023 in 5-minute snapshots across
many books, but history is on paid plans only.

## The NBA test

There are four parts. The first is the lines. `backfill.py` saved every NBA prop board ESPN has from 2022-23 to now:
6,795 game-and-book boards, in S3 under `hoop2vec/nba/raw/espn/props/`. `parse_props.py` keeps each player's main
line per stat, the pair whose two prices are closest to even. That's 378,000 lines. The priced test uses MGM in
2022-23, ESPN BET (with MGM where it's missing) in 2023-24 and 2024-25, and ESPN BET then DraftKings since.
The 2023-24 and 2024-25 game spreads and totals weren't in our tables, so `fetch_game_odds.py` saved those odds lists
to S3 too.

The second is the projection. `features.py` builds, for every player-game, the player's recent minutes and per-game
lines, last season's line, rest, games missed, and the game's spread and total. It also counts the minutes and points of
rotation teammates listed out on the last injury report before tip-off. `model.py` fits one gradient-boosted model per
stat, and each season's projections come from a model trained only on earlier seasons. The projection is a little
worse than the line on its own: on points it misses by 5.0 points, the line by 4.9.

The third is the comparison. Props are priced as well as lined. A threes line of 1.5 with the under at -190 means the
book expects about 1.2 threes, so "final minus line" mostly measures the juice. `edge_prob.py` compares chances
instead. The market's chance of the over comes from the two prices with the hold removed. Ours comes from a negative
binomial around the projection, a count distribution whose spread is fit on earlier seasons. The edge model is the
same idea as the spread version, in log-odds:

    logit P(over) = logit(market) + b * (logit(ours) - logit(market))

The fourth is the replay. b comes from earlier seasons only, and a pick is a bet when its expected return at its own
posted price is above zero.

### Results

| Season | b (that season) | Bets | Win rate | Return per bet | 95 percent interval |
|---|---|---|---|---|---|
| 2022-23 | 0.27 ± 0.02 | (fit only) | | | |
| 2023-24 | 0.24 ± 0.02 | 15,740 | 53.9% | +3.1% | +1.5 to +4.7 |
| 2024-25 | 0.18 ± 0.02 | 8,066 | 52.3% | +0.2% | -2.1 to +2.6 |
| 2025-26 | 0.10 ± 0.03 | 2,405 | 51.4% | -2.0% | -5.8 to +1.9 |
| 2026-27 (to Dec 5) | 0.05 ± 0.04 | 1,407 | 52.9% | +0.5% | -5.1 to +6.0 |

The b column pools points, rebounds, assists, and threes. Combined points, rebounds, and assists has no edge (b 0.03).
In 2024-25, points has the smallest b (0.09) and threes the largest (0.29). Intervals are clustered by game, since a
game's props move together.

The edge doesn't look like a leak or stale lines. It's the same with or without a teammate listed out (0.20 either
way), so it isn't late injury news the line missed. It also survives a term for the market's general lean toward
overs. In 2023-24 and 2024-25, overs won 48.1 percent of the time, while the prices said about 49.5. That lean alone doesn't pay: betting every under
lost 3.3 to 5.8 percent per bet in each season.

Through 2024-25, nearly all of the profit was on unders: 3.9 percent in 2023-24 and 3.1 percent in 2024-25, while
over bets lost money. That split was found after looking, so the next two seasons are its test. It fails both: under
bets lost 1.5 percent in 2025-26 and 1.3 percent so far this season.

The filter matters. Betting our side of every line, with no filter, loses in every season: 2.1, 3.2, 4.4, and 5.5
percent per bet from 2023-24 on.

This season's projections are weaker than the rest, because the injury reports we keep cover only its last two
weeks.

### Verdict

The stop rule said to quit if b's interval on 2024-25 included zero or the replayed bets didn't beat the posted prices.
b passes, at 0.18 ± 0.02. The bets don't, at +0.2 percent with an interval from -2.1 to +2.6. So the test stops here.

One caveat cuts toward the market. The test bets at the last pregame line with the last injury report before
tip-off. Our ledger locks basketball picks 12 hours early, when the projection would know less.

## Files

`research/props/` has every script: `coverage.py`, `pull.py`, and `analyze.py` (the first coverage check and pilot),
`backfill.py`, `tipoffs.py`, `fetch_game_odds.py`, `game_lines.py`, `parse_props.py`, `features.py`, `model.py`,
`edge_test.py` (the slope on final minus line, kept for comparison), `dk_sides.py`, and `edge_prob.py` (the test
above). The box
scores come from the pipeline's play-by-play tables (`data/nba/processed/pbp/`), which a temporary workflow copied
out of the Actions cache.
