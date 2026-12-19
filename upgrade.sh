#!/usr/bin/env bash
# Download the newest version of the site from GitHub and install it.
# Your settings (API key, web folder, time zone), downloaded history and the
# update schedule are kept. No git needed: it downloads a plain archive.
#
#   /opt/garmin-stats/upgrade.sh
#
# Note: this replaces fetch_stats.py and index.html with the versions on
# GitHub, so any features you pasted in yourself need to be on GitHub too.

# Re-run with bash if started with sh (e.g. "sh upgrade.sh").
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi
set -euo pipefail

ARCHIVE_URL="${GARMIN_STATS_ARCHIVE:-https://github.com/lindb88/Garmin-stats/archive/refs/heads/main.tar.gz}"
INSTALL_DIR="$(cd "$(dirname "$0")" && pwd)"
ENV_FILE="$INSTALL_DIR/garmin.env"

fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }
setting() { awk -v k="$1" 'index($0, k "=") == 1 { v = substr($0, length(k) + 2) } END { print v }' "$ENV_FILE"; }

[[ -f "$ENV_FILE" ]] || fail "No settings in $ENV_FILE. Install the site first."
command -v curl >/dev/null || fail "curl is missing. Install it with: apt install -y curl"
[[ -w "$INSTALL_DIR" ]] || fail "Can't write to $INSTALL_DIR. Run this as the user that installed the site (or root)."

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

echo "Downloading the newest version..."
curl -fsSL --retry 3 "$ARCHIVE_URL" | tar -xz -C "$TMP" --strip-components=1 \
  || fail "Couldn't download $ARCHIVE_URL"
[[ -f "$TMP/install.sh" && -f "$TMP/web/index.html" ]] || fail "The download doesn't look like the Garmin stats site."

# Run the installer with the current settings, so it asks nothing and changes
# nothing in them. It also fetches fresh data at the end.
INSTALL_DIR="$INSTALL_DIR" \
WEB_DIR="$(setting WEB_DIR)" \
TZ_NAME="$(setting TZ)" \
GARMIN_PERSONAL_API_KEY="$(setting GARMIN_PERSONAL_API_KEY)" \
  bash "$TMP/install.sh" </dev/null | sed '/^Next step/,$d'
