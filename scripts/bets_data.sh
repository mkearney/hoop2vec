#!/usr/bin/env bash
# The simulated-bet record lives on its own branch, `bets`, with its full history.
#
# hoop2vec/bets.py writes data/bets/ledger.jsonl (every pick), data/bets/bets.json (the simulated-bets page), and
# data/bets/track.json (the Track record page on both sites).
# This script keeps them on the `bets` branch, at the top level. Unlike site-data, every push is a normal commit on
# top of the last one. The commit times are the public proof that a pick was made before its game started, so the
# history is never rewritten.
#
#   scripts/bets_data.sh pull             put the branch's files into data/bets/ (nothing happens if there's no branch)
#   scripts/bets_data.sh push "message"   commit data/bets/ on top of the branch and push it
#
# A push builds on the commit the last pull saw (kept in data/bets/.base). If the branch moved since then, the push
# is refused, so one run can't erase another's picks. The caller starts over from a fresh pull; the live workflow's
# next run does that by itself.
set -euo pipefail

BRANCH=bets
REMOTE=${BETS_DATA_REMOTE:-origin}
FILES="ledger.jsonl bets.json track.json"
cd "$(git rev-parse --show-toplevel)"

fetch() {
  # prints the branch's commit, or nothing if it doesn't exist yet
  if git fetch -q "$REMOTE" "+refs/heads/$BRANCH:refs/remotes/$REMOTE/$BRANCH" 2>/dev/null; then
    git rev-parse "refs/remotes/$REMOTE/$BRANCH"
  fi
}

case "${1:-}" in
  pull)
    sha=$(fetch)
    mkdir -p data/bets
    echo "$sha" > data/bets/.base
    if [ -z "$sha" ]; then
      echo "bets_data: no $BRANCH branch yet; starting an empty record" >&2
      exit 0
    fi
    for f in $FILES; do
      if git cat-file -e "$sha:$f" 2>/dev/null; then git show "$sha:$f" > "data/bets/$f"; fi
    done
    echo "bets_data: pulled $BRANCH ${sha:0:7}"
    ;;
  push)
    msg=${2:?usage: bets_data.sh push MESSAGE}
    [ -f data/bets/ledger.jsonl ] || { echo "bets_data: data/bets/ledger.jsonl doesn't exist; nothing to push" >&2; exit 1; }
    index=$(mktemp)
    trap 'rm -f "$index"' EXIT
    [ -f data/bets/.base ] || { echo "bets_data: pull before you push" >&2; exit 1; }
    old=$(cat data/bets/.base)
    rm -f "$index"
    if [ -n "$old" ]; then GIT_INDEX_FILE=$index git read-tree "$old"; else GIT_INDEX_FILE=$index git read-tree --empty; fi
    for f in $FILES; do
      [ -f "data/bets/$f" ] || continue
      blob=$(git hash-object -w "data/bets/$f")
      GIT_INDEX_FILE=$index git update-index --add --cacheinfo "100644,$blob,$f"
    done
    tree=$(GIT_INDEX_FILE=$index git write-tree)
    if [ -n "$old" ] && [ "$tree" = "$(git rev-parse "$old^{tree}")" ]; then
      echo "bets_data: no changes"
      exit 0
    fi
    if [ -n "$old" ]; then commit=$(git commit-tree "$tree" -p "$old" -m "$msg"); else commit=$(git commit-tree "$tree" -m "$msg"); fi
    # a plain push: it's refused if the branch moved, and it can never drop a commit
    git push -q "$REMOTE" "$commit:refs/heads/$BRANCH"
    echo "$commit" > data/bets/.base
    echo "bets_data: pushed ${commit:0:7}"
    ;;
  *)
    sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
    ;;
esac
