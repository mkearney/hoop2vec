#!/usr/bin/env bash
# Delete older Actions cache entries that start with PREFIX, keeping the newest KEEP (default 2) on this branch.
#
# Each run saves its data under a new key (PREFIX + run id), and the next run restores the newest one, so older
# entries are never read again. They still count toward the repository's 10 GB cache limit until GitHub evicts them,
# and GitHub evicts whatever was used least recently, which can be an idle league's only copy. The second entry kept
# is a spare for a run that is restoring it right now.
#
#   scripts/prune_cache.sh PREFIX [KEEP]
#
# Needs GH_TOKEN with actions: write. It never fails the job: problems are reported as warnings.
set -uo pipefail

prefix=${1:-}
keep=${2:-2}
if ! [[ "$prefix" =~ ^[a-z0-9-]+-$ ]] || ! [[ "$keep" =~ ^[1-9][0-9]*$ ]]; then
  echo "usage: prune_cache.sh PREFIX [KEEP]   (PREFIX like hoop2vec-data-mens-, KEEP at least 1)" >&2
  exit 2
fi
repo=${GITHUB_REPOSITORY:?prune_cache: GITHUB_REPOSITORY is not set}
ref=${GITHUB_REF:?prune_cache: GITHUB_REF is not set}

# newest first; the API matches key as a prefix, and the startswith check keeps it that way
if ! old=$(gh api -X GET "repos/$repo/actions/caches" -f key="$prefix" -f ref="$ref" \
             -f sort=created_at -f direction=desc -F per_page=100 \
             --jq "[.actions_caches[] | select(.key | startswith(\"$prefix\"))][$keep:][] | \"\(.id) \(.size_in_bytes)\""); then
  echo "::warning::prune_cache: could not list caches for $prefix"
  exit 0
fi

deleted=0
freed=0
while read -r id size; do
  [ -n "$id" ] || continue
  if gh api -X DELETE "repos/$repo/actions/caches/$id" >/dev/null 2>&1; then
    deleted=$((deleted + 1))
    freed=$((freed + size))
  else
    echo "::warning::prune_cache: could not delete cache $id ($prefix)"
  fi
done <<< "$old"
echo "prune_cache: deleted $deleted older $prefix entries ($((freed / 1048576)) MB), kept the newest $keep"
