#!/usr/bin/env bash
# start_after.sh HH:MM command...   wait until the next HH:MM (local time) and then run the command (used to start the long measurement campaign at night)
set -uo pipefail
target="$1"; shift
now=$(date +%s); t=$(date -d "today $target" +%s); [ "$t" -le "$now" ] && t=$(date -d "tomorrow $target" +%s)
echo "waiting until $(date -d @$t) ($(( (t - now) / 60 )) min)"
while [ "$(date +%s)" -lt "$t" ]; do sleep 30; done
echo "starting at $(date)"
exec "$@"
