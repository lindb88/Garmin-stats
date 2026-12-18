#!/usr/bin/env bash
# Re-run with bash if started with sh (e.g. "sh install.sh").
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi
# Install the Garmin stats site on this server.
#
#   ./install.sh
#
# Run it from the unzipped garmin-stats folder, as the user that should own
# the cron job (it uses sudo only to create folders it can't write to).
# Safe to run again: it updates the program files, and keeps your existing
# garmin.env, changing only the settings you change (old copy kept as .bak).
#
# Answers can be given ahead of time, for a non-interactive install:
#   INSTALL_DIR=/opt/garmin-stats WEB_DIR=/var/www/garmin \
#   GARMIN_PERSONAL_API_KEY=... TZ_NAME=Europe/Stockholm ./install.sh
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
RUN_USER="$(id -un)"
RUN_GROUP="$(id -gn)"
CRON_SCHEDULE="0 */4 * * *"
OS="$(uname -s)"
# The site's name in OpenBSD's /etc/httpd.conf (OpenBSD only).
SITE_NAME="${SITE_NAME:-garmin.home.arpa}"

bold() { printf '\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
fail() { printf '\033[31mError:\033[0m %s\n' "$*" >&2; exit 1; }

ask() { # ask VAR "Question" default
  local var="$1" question="$2" default="$3" answer
  if [[ -n "${!var:-}" ]]; then return; fi
  if [[ -t 0 ]]; then
    read -r -p "$question [$default]: " answer
  fi
  printf -v "$var" '%s' "${answer:-$default}"
}

env_get() { # env_get KEY FILE -> prints the value, or nothing
  [[ -f "$2" ]] || return 0
  awk -v k="$1" 'index($0, k "=") == 1 { v = substr($0, length(k) + 2) } END { if (v != "") print v }' "$2"
}

env_set() { # env_set KEY VALUE FILE: change only that line, keep everything else
  local tmp="$3.tmp"
  KEY="$1" VAL="$2" awk '
    BEGIN { k = ENVIRON["KEY"]; v = ENVIRON["VAL"] }
    index($0, k "=") == 1 { if (!done) print k "=" v; done = 1; next }
    { print }
    END { if (!done) print k "=" v }
  ' "$3" > "$tmp"
  chmod 600 "$tmp"
  mv "$tmp" "$3"
}

as_root() {
  if [[ $EUID -eq 0 ]]; then "$@"
  elif command -v sudo >/dev/null; then sudo "$@"
  elif command -v doas >/dev/null; then doas "$@"
  else fail "Need root for: $* (install sudo, or set up doas)"; fi
}

abs_path() { # absolute path that need not exist yet (BSD realpath has no -m)
  local p="$1" out="" part
  [[ $p == /* ]] || p="$PWD/$p"
  local IFS=/
  for part in $p; do
    case "$part" in
      ""|.) ;;
      ..) out="${out%/*}" ;;
      *) out="$out/$part" ;;
    esac
  done
  printf '%s\n' "${out:-/}"
}

make_dir() { # create a folder owned by the run user
  local dir="$1"
  if [[ -d "$dir" && -w "$dir" ]]; then return; fi
  if mkdir -p "$dir" 2>/dev/null && [[ -w "$dir" ]]; then return; fi
  info "Creating $dir (needs sudo)"
  as_root mkdir -p "$dir"
  as_root chown "$RUN_USER:$RUN_GROUP" "$dir"
}

bold "Garmin stats installer"
echo

# ------------------------------------------------------------ checks
[[ -f "$SRC_DIR/fetch_stats.py" && -f "$SRC_DIR/web/index.html" ]] \
  || fail "Run this from the unzipped garmin-stats folder."

if [[ $OS == OpenBSD ]]; then
  # Python and requests come from packages (no venv), so pkg_add -u updates them.
  if ! command -v python3 >/dev/null || ! python3 -c 'import requests' 2>/dev/null; then
    info "Installing python3 and py3-requests (needs root)"
    as_root pkg_add -I python3 py3-requests
  fi
fi
command -v python3 >/dev/null || fail "python3 is not installed. On Debian/Ubuntu: sudo apt install python3 python3-venv"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' \
  || fail "Python 3.9 or newer is needed (found $(python3 -V 2>&1))."
if [[ $OS != OpenBSD ]]; then
  python3 -c 'import venv, ensurepip' 2>/dev/null \
    || fail "Python's venv module is missing. On Debian/Ubuntu: sudo apt install python3-venv"
fi
command -v crontab >/dev/null || fail "crontab is not installed. On Debian/Ubuntu: sudo apt install cron"

# ------------------------------------------------------------ questions
ask INSTALL_DIR "Folder for the script and your key (private)" "/opt/garmin-stats"
INSTALL_DIR="$(abs_path "$INSTALL_DIR")"
ENV_FILE="$INSTALL_DIR/garmin.env"

# An existing config supplies the defaults, so pressing Enter keeps it as it is.
OLD_KEY="$(env_get GARMIN_PERSONAL_API_KEY "$ENV_FILE")"
OLD_WEB_DIR="$(env_get WEB_DIR "$ENV_FILE")"
OLD_TZ="$(env_get TZ "$ENV_FILE")"
if [[ -f "$ENV_FILE" ]]; then
  info "Found existing settings in $ENV_FILE. Press Enter to keep each one."
fi

ask WEB_DIR "Folder your web server serves for this site (public)" "${OLD_WEB_DIR:-/var/www/garmin}"
ask TZ_NAME "Your time zone" "${OLD_TZ:-Europe/Stockholm}"

WEB_DIR="$(abs_path "$WEB_DIR")"
case "$WEB_DIR/" in
  "$INSTALL_DIR/"*) fail "The web folder can't be inside the install folder, or your key would be public." ;;
esac
case "$INSTALL_DIR/" in
  "$WEB_DIR/"*) fail "The install folder can't be inside the web folder, or your key would be public." ;;
esac

if [[ -z "${GARMIN_PERSONAL_API_KEY:-}" && -n "$OLD_KEY" ]]; then
  answer=n
  [[ -t 0 ]] && read -r -p "A key is already saved. Replace it? [y/N]: " answer
  [[ "$answer" =~ ^[Yy] ]] || GARMIN_PERSONAL_API_KEY="$OLD_KEY"
fi
if [[ -z "${GARMIN_PERSONAL_API_KEY:-}" ]]; then
  [[ -t 0 ]] || fail "Set GARMIN_PERSONAL_API_KEY when running without a terminal."
  echo "Create a key in Garmin Connect on the web: Settings > Personal API Key > Create Key."
  read -r -s -p "Paste your Garmin Personal API key (hidden): " GARMIN_PERSONAL_API_KEY
  echo
  [[ -n "$GARMIN_PERSONAL_API_KEY" ]] || fail "No key entered."
fi
echo

# ------------------------------------------------------------ install files
bold "Installing to $INSTALL_DIR"
make_dir "$INSTALL_DIR"
install -m 755 "$SRC_DIR/fetch_stats.py" "$INSTALL_DIR/fetch_stats.py"
install -m 755 "$SRC_DIR/update.sh" "$INSTALL_DIR/update.sh"
[[ -f "$SRC_DIR/explore.py" ]] && install -m 755 "$SRC_DIR/explore.py" "$INSTALL_DIR/explore.py"
install -m 644 "$SRC_DIR/garmin.env.example" "$INSTALL_DIR/garmin.env.example"
[[ -f "$SRC_DIR/README.md" ]] && install -m 644 "$SRC_DIR/README.md" "$INSTALL_DIR/README.md"

if [[ $OS == OpenBSD ]]; then
  info "Using the system python3 with py3-requests"
else
  info "Setting up Python environment"
  [[ -x "$INSTALL_DIR/.venv/bin/python" ]] || python3 -m venv "$INSTALL_DIR/.venv"
  "$INSTALL_DIR/.venv/bin/pip" install --quiet --upgrade requests
fi

if [[ ! -f "$ENV_FILE" ]]; then
  info "Saving settings to $ENV_FILE"
  ( umask 077
    { echo "# Garmin stats settings. Keep this file private."
      echo "GARMIN_PERSONAL_API_KEY=$GARMIN_PERSONAL_API_KEY"
      echo "WEB_DIR=$WEB_DIR"
      echo "TZ=$TZ_NAME"
    } > "$ENV_FILE" )
else
  CHANGED=()
  [[ "$GARMIN_PERSONAL_API_KEY" != "$OLD_KEY" ]] && CHANGED+=("GARMIN_PERSONAL_API_KEY")
  [[ "$WEB_DIR" != "$OLD_WEB_DIR" ]] && CHANGED+=("WEB_DIR")
  [[ "$TZ_NAME" != "$OLD_TZ" ]] && CHANGED+=("TZ")

  if (( ${#CHANGED[@]} == 0 )); then
    info "Settings unchanged, keeping $ENV_FILE as it is"
  else
    cp -p "$ENV_FILE" "$ENV_FILE.bak"
    for key in "${CHANGED[@]}"; do
      case "$key" in
        GARMIN_PERSONAL_API_KEY) env_set "$key" "$GARMIN_PERSONAL_API_KEY" "$ENV_FILE"; info "Updated the API key" ;;
        WEB_DIR) env_set "$key" "$WEB_DIR" "$ENV_FILE"; info "Updated WEB_DIR: ${OLD_WEB_DIR:-(not set)} -> $WEB_DIR" ;;
        TZ)      env_set "$key" "$TZ_NAME" "$ENV_FILE"; info "Updated TZ: ${OLD_TZ:-(not set)} -> $TZ_NAME" ;;
      esac
    done
    info "Previous settings backed up to $ENV_FILE.bak"
  fi
fi
chmod 600 "$ENV_FILE"

bold "Installing the page to $WEB_DIR"
make_dir "$WEB_DIR"
install -m 644 "$SRC_DIR/web/index.html" "$WEB_DIR/index.html"

# ------------------------------------------------------------ first run
bold "Fetching your stats for the first time"
if "$INSTALL_DIR/update.sh"; then
  FIRST_RUN=ok
else
  FIRST_RUN=failed
  echo
  info "The first fetch failed. Check the key, then try: $INSTALL_DIR/update.sh"
fi

# ------------------------------------------------------------ cron
bold "Scheduling updates every 4 hours"
# OpenBSD's cron PATH lacks /usr/local/bin, where bash and python3 live.
CRON_PATH=""
[[ $OS == OpenBSD ]] && CRON_PATH="PATH=/usr/local/bin:/usr/bin:/bin "
CRON_LINE="$CRON_SCHEDULE $CRON_PATH$INSTALL_DIR/update.sh >> $INSTALL_DIR/update.log 2>&1 # garmin-stats"
{ crontab -l 2>/dev/null | grep -v '# garmin-stats$' || true; echo "$CRON_LINE"; } | crontab -
info "Added to $RUN_USER's crontab: $CRON_LINE"

# ------------------------------------------------------------ httpd (OpenBSD)
HTTPD_DONE=""
if [[ $OS == OpenBSD ]]; then
  bold "Setting up httpd"
  case "$WEB_DIR/" in
    /var/www/*)
      # httpd is chrooted to /var/www, so its root is the path below that.
      HTTPD_ROOT="${WEB_DIR#/var/www}"
      if grep -q "^server \"$SITE_NAME\"" /etc/httpd.conf 2>/dev/null; then
        info "Keeping your server \"$SITE_NAME\" block in /etc/httpd.conf"
      else
        {
          grep -q '^types' /etc/httpd.conf 2>/dev/null \
            || printf 'types {\n\tinclude "/usr/share/misc/mime.types"\n}\n\n'
          printf '\nserver "%s" {\n\tlisten on * port 80\n\troot "%s"\n\tdirectory index "index.html"\n}\n' \
            "$SITE_NAME" "$HTTPD_ROOT"
        } | as_root tee -a /etc/httpd.conf >/dev/null
        info "Added server \"$SITE_NAME\" to /etc/httpd.conf"
      fi
      as_root httpd -n >/dev/null || fail "/etc/httpd.conf has an error; check it with: doas httpd -n"
      as_root rcctl enable httpd >/dev/null
      if as_root rcctl check httpd >/dev/null; then as_root rcctl reload httpd >/dev/null
      else as_root rcctl start httpd >/dev/null; fi
      HTTPD_DONE=yes
      ;;
    *) info "$WEB_DIR is outside /var/www, where httpd is chrooted; set up the web server yourself." ;;
  esac
fi

# ------------------------------------------------------------ done
echo
if [[ $FIRST_RUN == ok ]]; then
  bold "Done. Your site files are in $WEB_DIR"
else
  bold "Installed, but the first fetch failed. See the message above."
fi
if [[ -n $HTTPD_DONE ]]; then
  cat <<EOF

The site is at http://$SITE_NAME/ (add the name to your DNS or /etc/hosts).

Logs:     $INSTALL_DIR/update.log
Run now:  $INSTALL_DIR/update.sh
EOF
  exit 0
fi
cat <<EOF

Next step: point your web server at $WEB_DIR. For example, with nginx:

  server {
      listen 80;
      server_name stats.example.com;
      root $WEB_DIR;
      index index.html;
      location = /stats.json { add_header Cache-Control "no-cache"; }
  }

Logs:     $INSTALL_DIR/update.log
Run now:  $INSTALL_DIR/update.sh
EOF
