#!/usr/bin/env bash
# Re-run with bash if started with sh (e.g. "sh install.sh").
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi
# Fetch new Garmin stats and write them into the web folder.
# Run by cron every 4 hours (see README.md). Settings live in garmin.env.
set -euo pipefail

cd "$(dirname "$0")"

if [[ ! -f garmin.env ]]; then
  echo "Missing garmin.env: copy garmin.env.example to garmin.env and fill it in." >&2
  exit 1
fi
# Read KEY=value lines as plain text (not run as shell code), so any
# characters in the key are safe. Blank lines and # comments are skipped.
while IFS= read -r line || [[ -n "$line" ]]; do
  [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
  [[ "$line" == *=* ]] || continue
  export "${line%%=*}=${line#*=}"
done < garmin.env

PYTHON="${PYTHON:-python3}"
[[ -x .venv/bin/python ]] && PYTHON=.venv/bin/python

echo "$(date '+%F %T') updating"
"$PYTHON" fetch_stats.py "$@" "${WEB_DIR:?Set WEB_DIR in garmin.env}/stats.json"
