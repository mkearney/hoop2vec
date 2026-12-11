#!/usr/bin/env bash
# Sends the bets that the last `python3 -m hoop2vec.bets run` added, if any. The live workflow calls it right after a
# successful push to the `bets` branch, so a pick that loses the push race isn't announced twice.
#
#   scripts/bet_alert.sh OLD_LEDGER
#
# With SMTP_USER and SMTP_PASS set (repository secrets; for Gmail, an app password), it emails ALERT_TO, or the sender
# when that's blank. Without them, it comments on the open "Bet alerts" issue (made on first use) and mentions
# ALERT_MENTION, so GitHub emails that account. That needs GH_TOKEN with issues: write.
set -euo pipefail
old=${1:?usage: bet_alert.sh OLD_LEDGER}
cd "$(git rev-parse --show-toplevel)"

if [ -n "${SMTP_USER:-}" ] && [ -n "${SMTP_PASS:-}" ]; then
  python3 -m hoop2vec.bets alert "$old" --email
  exit 0
fi

msg=$(python3 -m hoop2vec.bets alert "$old")
[ -n "$msg" ] || exit 0
[ -n "${ALERT_MENTION:-}" ] || { echo "bet_alert: no SMTP secrets or ALERT_MENTION; not sent" >&2; exit 0; }
repo=${GITHUB_REPOSITORY:?}
title="Bet alerts"
num=$(gh api "repos/$repo/issues?state=open&per_page=100" --jq ".[] | select(.title == \"$title\" and .pull_request == null) | .number" | head -n1)
if [ -z "$num" ]; then
  num=$(gh api "repos/$repo/issues" -f title="$title" \
    -f body="New simulated bets are posted here as they're picked. Each comment mentions the account that asked for alerts, so GitHub emails it." --jq .number)
fi
gh api "repos/$repo/issues/$num/comments" -f body="@$ALERT_MENTION $msg" --jq .html_url
