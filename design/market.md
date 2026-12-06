# Tracking the betting market

Starting December 2026, the live workflow saves a snapshot of the betting lines every 10 minutes, for all five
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

Today and tomorrow's scoreboards are read every run. NFL and college football lines post about a week ahead, so their
next 8 days are read once an hour. Final scores are saved once an hour too, so the record grades itself.

Every 6 hours a run also saves each league's futures prices (title, conference, and award markets) to
`data/market/raw/futures/<league>/`. They can be checked against our title and playoff odds later.

ESPN shows one sportsbook (DraftKings in 2026). Snapshots run about 2 KB to 10 KB each, so a year is a few hundred
megabytes.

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

There are three steps, in order. The first is closing line value by league, which `report` prints. If our forecasts
don't move the line our way, there's no edge to find, and we stop there. The second is a model of line moves: given
the opener, our forecast, and the time to tip-off, where does the line close? The third is a model of the residual
between the result and the close, using our forecast's gap from the line as an input. The 2014 to 2026 closing lines
are enough to start that one now; the snapshots add the timing.

## Limits

Our forecast only changes when the site publishes, which is overnight and as games finish. Injury news between
publishes moves the line but not our number, so some line moves will look like they went against us when we just
hadn't updated yet. The live chain also stops if no basketball league is in season, which leaves a short gap in early
October if the WNBA finals end before the NBA starts.
