# Keeping a copy of downloaded data in S3

Starting December 2026, any big data pull for hoop2vec gets saved to our own S3 bucket. The next time we need the same
files, we read them from S3 instead of asking the source again. Most of our data comes from ESPN's public API, plus barttorvik.com for men's college games.
Backfills can mean tens of thousands of requests, and we'd rather make those once.

## What gets stored

Every download already lands in `data/<league>/raw/` on the machine that fetched it. That folder is the only thing we
mirror. The bucket keeps the same layout under the repo's name: `s3://$S3_BUCKET/hoop2vec/<league>/raw/`. So a file
at `data/nba/raw/espn/summary/2024/401585601.json` lives at `hoop2vec/nba/raw/espn/summary/2024/401585601.json` in the bucket.

We don't mirror `data/<league>/processed/` or anything else built from the raw files. The pipeline rebuilds those in
a few minutes, and they change whenever the code does.

Game summaries come in two forms. `espn/summary/<season>/<game>.json` is the full file. `<game>.json.gz` is trimmed
to the play-by-play, box score, and header, about 16 KB instead of 200 KB. The ingest reads the trimmed one when it's on
disk, so a backfill like `python -m hoop2vec floor 2012-2026 --nba` doesn't ask the source again.
`research/wpa/fetch.py` saves them. S3 has every NBA game since 2007-08, every WNBA game since 2008, and college
games since 2022-23.

`nba_pbp/` holds the NBA's own play-by-play for completed seasons, two files a season. The `floor` command reads them
too. `hoop2vec/sources/nba_pbp.py` says where they come from.

`injuries/conference/archive/` holds the college conferences' availability reports, one file per season and conference.
The source only keeps last season and this one, so S3 has the only copy of anything older.

## How to use it

`scripts/s3_data.sh` does the copying. It needs the AWS CLI and four environment variables: `AWS_ACCESS_KEY_ID`,
`AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION`, and `S3_BUCKET`.

Before a large pull, you copy what the bucket has into your local folder. You can limit it to one subfolder.

```bash
scripts/s3_data.sh pull nba espn/summary/2024
```

Then you run the pipeline as usual. The fetch code already skips any file that's on disk, so it only asks the source
for what's missing. When it's done, you push the new files back up.

```bash
scripts/s3_data.sh push nba espn/summary/2024
```

`scripts/s3_data.sh ls nba` shows how many files and bytes the bucket holds for a league.

## Rules

There are three rules. The first is to pull from S3 before any backfill or other pull of more than a few hundred
files, and push after it. The second is that neither direction deletes anything. A push only adds files or updates
ones whose size or time changed, and a pull does the same locally. The third is that the bucket is a copy, not the
truth. If something in it looks wrong, delete that file locally and fetch it from the source again.

Sources sometimes revise past records, like a corrected box score. A copy in S3 won't see that unless we refresh the
file on purpose. We accept that. Current-season data still comes straight from the source, because the daily and live
jobs refresh it on their own schedule.

## What this doesn't cover

The GitHub Actions jobs keep using the Actions cache, not S3. Moving them would mean storing AWS keys as repository
secrets. We can do that later if the Actions cache keeps getting evicted.
