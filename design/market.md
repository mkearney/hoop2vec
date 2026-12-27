# Tracking the betting market

Starting December 2026, the live workflow saves a snapshot of the betting lines every 10 minutes, for all six
leagues: men's and women's college basketball, the NBA, the WNBA, the NFL, and college football. Each snapshot also
holds the forecast our site was showing for that game at that moment. The code is `hoop2vec/market.py`.

## Why record this now

We already have years of closing lines. `history/<league>/lines.parquet` and `lines_close.parquet` go back to 2014, so
a model of our residuals against the close can be fit today. Two things can't be backfilled, though.

The first is how a line moves. ESPN keeps a game's opening and closing line and nothing in between. It has no opener at all
for 2018 to 2025.

The second is what we actually forecast before each game. The "recent" games on the site are re-predicted after the
fact by today's model. The site data branch keeps only its latest commit. So nothing records the forecast a reader
saw, or when it changed.

Closing line value needs both. It asks whether the line moved toward our forecast after we saw the line. A bet that
gets a better number than the close tends to win over time, and the close is the sharpest free price there is. Wins
against the spread are a much noisier test. A bettor who truly wins 54 percent of the time at the usual -110 price needs about 4,000
graded bets to show, at two standard errors, that they beat the 52.4 percent break-even. Line moves show an edge
after a few hundred games.

There's a hint already. When the model and ESPN's opener differed by 3 or more points in past men's games, the line
moved toward the model 76 percent of the time. Part of that is timing: the model uses injury news that arrives after
the opener. Timed snapshots let us separate the two, because each forecast carries the time it was published.

## What a snapshot holds

Each run writes one gzipped JSON-lines file, `data/market/raw/ticks/YYYY/MM/DD/HHMMSSZ.jsonl.gz`, with one row per game
per sportsbook. A row has the capture time, the league, the ESPN event id, the start time, and both teams' ESPN ids.
For the line it has the spread, total, and moneyline, each at the open and now, with the price on both sides. Spreads
are from the home team's side, so -5 means the home team is favored by 5.

Our forecast sits beside it: `model_p_home`, `model_margin_home`, `model_total`, and `model_at`, the time the site's
data was published. The forecast comes from the public site files (`games.json` and `meta.json` on hoop2vec.net and
hike2vec.com), so it's exactly what a reader saw. Basketball's site data carries `eid` and `a_espn` on each upcoming
game so the two can be matched. Football's already does.

Each row also holds `model_parts_home`: every component model's margin from the home side, and `model_parts_at`, when
they were published. Basketball saves the blend's two halves, the matchup network and the linear model. Football
saves all five game models: Elo, adjusted points, Kalman, linear, and the network. They come from `parts.json`, which
each site publishes beside `games.json` and never loads itself. The bet-filter study (`research/bet_filter.md`) found
that in the backtest, the edge over the line sits in the models that see players. These let the live record test it.

Today and tomorrow's scoreboards are read every run. NFL and college football lines post about a week ahead, so their
next 8 days are read once an hour. Final scores are saved once an hour too, so the record grades itself.

Every 6 hours a run also saves each league's futures prices (title, conference, and award markets) to
`data/market/raw/futures/<league>/`. They can be checked against our title and playoff odds later.

ESPN shows one sportsbook (DraftKings in 2026). Snapshots run about 2 KB to 10 KB each, so a year is a few hundred
megabytes.

### The injury news log

A snapshot shows when a line moved, but not why. So the same check also logs injury news (`hoop2vec/news.py`). It reads
ESPN's NBA, WNBA, and NFL injury lists and compares each with the last one it saw. Every change gets a row: the league,
the team, the player, the old and new status, ESPN's own time and note, and the time we first saw it. A blank old status
means the player just joined the list, and a blank new one means they dropped off.

The rows go to `data/market/raw/news/changes/YYYY/MM/DD/HHMMSSZ.jsonl.gz`. A run with no changes writes no file. The
last list seen is kept in `news/state/<league>.json`.

No model reads the log yet. With enough of it, we can measure how far a line moves on a piece of news and how fast. The
live check does use it for timing: a change on a team's list in the 3 hours before its game starts a refresh. College
lists aren't logged, because ESPN's college football list is dead and its college basketball lists are empty. The NBA's
official reports and the college conferences' aren't either, because past ones stay online.

## Where it goes

The workflow pushes each run's files to `s3://$S3_BUCKET/hoop2vec/market/raw/` with `scripts/s3_data.sh push market`.
That needs four repository secrets, the same values `design/s3_data.md` uses: `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION`, and `S3_BUCKET`. Until they're set, each run keeps its files as a run
artifact for 90 days instead, so nothing is lost while they're missing.

To work with the data, you pull it and build the per-game table.

```bash
scripts/s3_data.sh pull market
python -m hoop2vec.market report
```

`market.games()` returns one row per game: the opener, the first and last line we saw before the start (the last is
the close), our forecast at each of those times, the no-vig closing moneyline probability, and the final score.

## The plan

There are three steps. The first is closing line value by league, which `report` prints. If our forecasts don't move
the line our way, there's little to find. The second is a model of line moves: given the opener, our forecast, and
the time to tip-off, where does the line close? That one waits for a season of snapshots. The third is a model of the
residual between the result and the line, using our forecast's gap from the line as an input. It's built, and it
drives the simulated bets below.

## The edge model

The game models never see a line. The edge model is a separate layer on top of them, so the forecasts stay
comparable to the market. It fits one number per league and market:

    result - line = b * (our forecast - line)

If b were 1, our forecast would be right and the line would add nothing. If b were 0, the line would already hold
everything our forecast knows. `hoop2vec/edge.py` fits b on the season-ahead backtest against sportsbook closing
spreads and writes `artifacts/<league>/edge.json`. Football's version is `hike2vec/edge.py` in the hike2vec
repository, which also fits totals. Both refit whenever the backtest reruns.

The chance that our side of a line wins is Phi(b * |gap| / sd), where sd is the spread of results around the line.
At -110 a bet breaks even at 52.4 percent. So a bet needs a gap of about 0.06 * sd / b points: with b at 0.2 and sd
at 12, that's 3.6 points. The gap is capped at its 99th percentile from the backtest. A bigger gap usually means
news our forecast hasn't seen yet.

### What the backtest says

Fit on 2026-12-07 from a scratch rerun of the season-ahead backtest (three networks). The replay walks forward one
season at a time with b fit on earlier seasons only. "Bets" are the picks with a positive expected return at -110.

| | b | Games | Replay bets | Win rate | Return per bet | Every pick |
|---|---|---|---|---|---|---|
| Men's college | 0.34 ± 0.03 | 45,773 | 5,215-4,560 | 53.4% | +1.9% | 51.4% |
| NBA | 0.09 ± 0.04 | 13,817 | 483-478 | 50.3% | −4.1% | 50.1% |

The NBA has nothing: a bet needs a gap of almost 9 points, and those don't win either. Women's college and the WNBA
have too few sportsbook lines of their own, so they borrow b from men's college and the NBA until their backtests
have 2,000 games with one. Their files start with the sibling's sd and cap too, and get their own at the next
backtest.

Men's college is the open question. The lines are sound: T-Rank's frozen pre-game forecast, on the same games,
goes 22,512-22,513 against them. Our edge holds in every season and every month. But it isn't there in each team's
first three games (b 0.16, 50.8 percent on every pick), and it appears from the fourth game on (b 0.35 to 0.46).
That's when this season's player game values start to count. Those values come from a source that builds them with
end-of-season team ratings. `players.deleak_bpm` takes that out at the team level, and a leftover would look exactly
like this. So would real information in the box scores. The backtest can't tell the two apart. The live record
can, because a published forecast can't know the future. hike2vec found a leak this way: its NFL slope fell from
0.28 to 0.12 when the backtest stopped using a quarterback fact that's only known after the game.

## Simulated bets

`hoop2vec/bets.py` turns each snapshot into a public record. No money is involved. It runs in the same check job,
right after the snapshot, with the standard library only.

There are three steps for each game. The first is the pick. Once a game is inside its window (12 hours before a
basketball game, 48 before a football game) and the snapshot has both a line and our forecast, one pick is saved per
market: our side of the line, at the line and price posted then. A pick is never changed. It's flagged as a bet when
the edge model's expected return at that price is above zero. The second is the close. In the last 25 minutes before
the start, the line is saved again, so each pick has its closing line value. The third is the grade, when a snapshot
has the final score. A bet risks 1 unit. A game with no final after 5 days is void.

ESPN sometimes trades the home and away teams of a neutral-site game in the hours before it starts. The close and the
grade follow the teams, so a traded game is read the right way around (`swapped`). While ESPN is making the trade, a
row's spread can contradict its own label for a few minutes. Those rows are skipped (`crossed`).

The first version didn't check for this. Through 2026-12-25 it had read 17 spread picks backward, and 12 of them got the
wrong result. One of the 12 was a bet: Wisconsin plus 3.5 against Villanova on December 12, a loss that was graded as a
win. We replayed every saved snapshot through the fixed code to get the right closes, scores, and results. They're in
`hoop2vec/bets_corrections.json`, and the first run with the fix applies them. Each fixed record gets a `corrected`
date, and the old version stays in the branch's history. The picks themselves don't change.

The record is also kept with sized stakes: the same bets, with more on the bigger edges. Each stake is the Kelly
share, the expected return divided by the payout, of a bankroll fixed at 25 units (`BANKROLL`). At -110, a 54 percent
chance risks 0.85 units and a 57 percent chance risks 2.43. The stake comes from the chance and price saved with each
pick, so it covers every bet since the first one, though it was added on 2026-12-25. Changing `BANKROLL` would rewrite
past stakes, so leave it alone.

The reason is a season-forward replay from 2026-12-25. Stakes were scaled to the same total each season. The four
football markets were the planned test, and men's was added afterward. Ranges are 95 percent, from resampling game days
or weeks.

| | Bets | Flat | Sized | Difference in points |
|---|---|---|---|---|
| Football, spreads and totals | 10,450 | +3.8% | +6.6% | +2.7 (+1.3 to +4.2) |
| Men's college spreads | 13,672 | +2.5% | +5.0% | +2.6 (+1.0 to +4.1) |

A big gap can come from news the backtest had and the live site wouldn't, so the replay may flatter big bets. The live
record is the test.

Every pick is kept, flagged or not. The unflagged ones are the control: they show what betting our side of every
line would have done.

The record lives on the `bets` branch: `ledger.jsonl` (one pick per line) and `bets.json` (the summary the site's
page reads). `scripts/bets_data.sh` pulls and pushes it. Each change is a normal commit on top of the last, so every
pick has a public commit time before its game started. The page is `docs/bets/`, built by `hoop2vec/site.py` and
drawn by `docs/assets/js/bets.js`.

### Alerts

When a run adds new bets and its push to the `bets` branch goes through, `scripts/bet_alert.sh` sends them. Each bet
is one line: the side and line, the game and start time (Eastern), the price, our chance, and what a $5 bet would win.
With the `SMTP_USER` and `SMTP_PASS` repository secrets set (for Gmail, an app password), it's an email to `ALERT_TO`,
or to the sender when that's blank. Without them, it's a comment on the open "Bet alerts" issue that mentions the
repository owner, so GitHub sends the email instead.

### The track record

`track.json`, on the same branch, is the record of our forecasts themselves, bets or not. For each league it compares
the spread pick's locked forecast (`model`) with the line it was locked next to (`line`). It counts how often each
was closer to the final margin and averages each one's miss in points. It also has our side's record against the
spread, the share of picks where the line moved our way, a running average miss by day, the locked games still to
play, and the graded games. Each league's Track record page (`/mens/record/` and so on) draws it, on hoop2vec and on hike2vec.
Since it's rebuilt from picks that never change, retraining a model can't move a past result.

Spread picks also lock our win chance (`model_p`), the no-vig moneyline chance (`market_p`), and both teams' ESPN ids,
for picks made from this version on.

To see the record locally:

```bash
scripts/bets_data.sh pull
python -m hoop2vec.bets summary
```

The backtest slopes are a starting point. They come from forecasts made with hindsight-free inputs against closing
lines, and the live forecasts are bet hours earlier, against lines that are still moving. Once the snapshots hold a
few thousand graded games per league, b should be refit on them: what we published, the line at that moment, and
the result.

## Limits

Our forecast only changes when the site publishes, which is overnight and as games finish. NBA and WNBA forecasts also
refresh shortly before tip-off and on injury news close to a game, and college games with conference availability
reports refresh once the last report is out. News at any other time moves the line but not our
number, so some line moves will look like they went against us when we just hadn't updated yet. Those pregame
refreshes started in late December 2026. Until then, the typical NBA forecast was about 13 hours old at tip-off. The
live chain also stops if no basketball league is in season, which leaves a short gap in early October if the WNBA
finals end before the NBA starts.
