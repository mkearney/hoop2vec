#!/usr/bin/env bash
# Asks the database behind signing in for one small thing (awake() in supabase/setup.sql). A free project pauses after a
# week with little use, and that's most weeks outside March. The daily refresh runs this once for each league.
set -euo pipefail
cd "$(dirname "$0")/.."
get() { sed -n "s/.*\\b$1 = \"\\([^\"]*\\)\".*/\\1/p" docs/assets/js/account.js | head -1; }   # the address and the public key are in account.js
curl -fsS --retry 3 --max-time 30 -X POST "$(get HOST)/rest/v1/rpc/awake" -H "apikey: $(get KEY)" -H "content-type: application/json" -d '{}'
echo " (the database is awake)"
