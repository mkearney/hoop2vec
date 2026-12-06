#!/usr/bin/env bash
# Keep a copy of downloaded source data in S3, so big pulls come from there instead of the source's servers.
#
# Each league's downloads live under data/<league>/raw/. This mirrors that folder to
# s3://$S3_BUCKET/hoop2vec/<league>/raw/. See design/s3_data.md for why and when to use it.
#
#   scripts/s3_data.sh pull LEAGUE [PATH]    copy S3 into data/LEAGUE/raw/ (PATH limits it to a subfolder)
#   scripts/s3_data.sh push LEAGUE [PATH]    copy data/LEAGUE/raw/ up to S3
#   scripts/s3_data.sh ls   LEAGUE [PATH]    list what S3 holds, with sizes
#
# Both directions only add or update files; neither deletes anything. A file is copied when its size or time differs,
# so a source's revised file replaces the old copy on the next push.
#
# Needs the AWS CLI and AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_DEFAULT_REGION, and S3_BUCKET in the environment.
set -euo pipefail

REPO=hoop2vec
LEAGUES="mens womens nba wnba market"   # market: betting-line snapshots for all leagues (hoop2vec/market.py)

usage() { echo "usage: s3_data.sh pull|push|ls LEAGUE [PATH]   (LEAGUE: $LEAGUES)" >&2; exit 2; }

cmd=${1:-}
league=${2:-}
sub=${3:-}
[[ "$cmd" =~ ^(pull|push|ls)$ ]] || usage
[[ " $LEAGUES " == *" $league "* ]] || usage
if [ -n "$sub" ] && ! [[ "$sub" =~ ^[A-Za-z0-9_./-]+$ && "$sub" != *..* ]]; then
  echo "s3_data: PATH must be a plain subfolder of raw/, like summaries/2024" >&2
  exit 2
fi
command -v aws >/dev/null || { echo "s3_data: needs the AWS CLI (pip install awscli)" >&2; exit 1; }
bucket=${S3_BUCKET:?s3_data: S3_BUCKET is not set}

cd "$(git rev-parse --show-toplevel)"
local_dir="data/$league/raw${sub:+/$sub}"
remote="s3://$bucket/$REPO/$league/raw${sub:+/$sub}"

case "$cmd" in
  pull)
    mkdir -p "$local_dir"
    aws s3 sync "$remote" "$local_dir" --only-show-errors
    echo "s3_data: pulled $remote -> $local_dir ($(find "$local_dir" -type f | wc -l | tr -d ' ') files here now)"
    ;;
  push)
    [ -d "$local_dir" ] || { echo "s3_data: $local_dir doesn't exist; nothing to push" >&2; exit 1; }
    aws s3 sync "$local_dir" "$remote" --only-show-errors
    echo "s3_data: pushed $local_dir -> $remote"
    ;;
  ls)
    aws s3 ls "$remote/" --recursive --summarize --human-readable | tail -n 2
    ;;
esac
