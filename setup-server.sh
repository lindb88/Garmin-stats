#!/usr/bin/env bash
# Set up the Garmin stats site on a Debian server, with Apache and HTTPS.
#
# Run it on the server, as root. It downloads everything else itself:
#
#   apt install -y curl
#   curl -fsSLO https://raw.githubusercontent.com/lindb88/Garmin-stats/main/setup-server.sh
#   bash setup-server.sh
#
# Before you start, point the domain's DNS (an A record, and AAAA if you use
# IPv6) at the new server, and make sure ports 80 and 443 reach it. The
# certificate can only be issued once the domain leads here.
#
# It will:
#   1. install Apache, Python, cron and certbot
#   2. ask for your API key (or, when moving from another server, copy the key
#      and downloaded history from it over SSH)
#   3. download the site from GitHub (a plain archive, no git) and install it
#      (script in /opt/garmin-stats, page in /var/www/garmin, updates every 4
#      hours; later versions are installed with /opt/garmin-stats/upgrade.sh)
#   4. set up an Apache site for the domain and get a free Let's Encrypt
#      certificate, with http:// sent on to https://
#   5. check that the site answers
#
# Safe to run again: each step checks what is already in place.
# Answers can be given ahead of time:
#   DOMAIN=stats.example.com OLD_SERVER=root@oldserver EMAIL=you@example.com bash setup-server.sh

# Re-run with bash if started with sh (e.g. "sh setup-server.sh").
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi
set -euo pipefail

SRC_DIR="$(cd "$(dirname "$0")" && pwd)"
ARCHIVE_URL="${GARMIN_STATS_ARCHIVE:-https://github.com/lindb88/Garmin-stats/archive/refs/heads/main.tar.gz}"
INSTALL_DIR="/opt/garmin-stats"
WEB_DIR="/var/www/garmin"
OLD_INSTALL_DIR="/opt/garmin-stats"   # where the files are on the old server

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
warn() { printf '  \033[33mWarning:\033[0m %s\n' "$*"; }
fail() { printf '\033[31mError:\033[0m %s\n' "$*" >&2; exit 1; }

ask() { # ask VAR "Question" default
  local var="$1" question="$2" default="$3" answer=""
  if [[ -n "${!var:-}" ]]; then return; fi
  if [[ -t 0 ]]; then read -r -p "$question${default:+ [$default]}: " answer; fi
  printf -v "$var" '%s' "${answer:-$default}"
}

yes_no() { # yes_no "Question" default(y/n) -> exit status
  local answer=""
  if [[ -t 0 ]]; then read -r -p "$1 [$([[ $2 == y ]] && echo Y/n || echo y/N)]: " answer; fi
  answer="${answer:-$2}"
  [[ "$answer" =~ ^[Yy] ]]
}

bold "Garmin stats: set up on $(hostname)"

# ------------------------------------------------------------ checks
[[ $EUID -eq 0 ]] || fail "Run this as root (for example: sudo bash setup-server.sh)."
[[ -f /etc/debian_version ]] || warn "This doesn't look like Debian; the package steps may not work."

ask DOMAIN "Address for the site (for example stats.example.com)" ""
ask OLD_SERVER "Old server to copy your key and history from (user@host, or none)" "none"
[[ "$OLD_SERVER" == none ]] && OLD_SERVER=""
ask EMAIL "Email for Let's Encrypt expiry notices (blank for none)" ""
ask TZ_NAME "Time zone" "Europe/Stockholm"
[[ -n "$DOMAIN" ]] || fail "The address for the site is needed."
[[ "$DOMAIN" =~ ^[A-Za-z0-9.-]+$ ]] || fail "\"$DOMAIN\" doesn't look like a domain name."

# ------------------------------------------------------------ 1. packages
bold "1/5 Installing packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq apache2 python3 python3-venv cron curl ca-certificates \
  certbot python3-certbot-apache openssh-client >/dev/null
systemctl enable --now apache2 cron >/dev/null 2>&1 || true
info "Apache, Python, cron and certbot are installed."

if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q "Status: active"; then
  ufw allow "WWW Full" >/dev/null && info "Opened ports 80 and 443 in the ufw firewall."
fi

# The site's files: next to this script if they're there (an unpacked copy),
# otherwise downloaded from GitHub into a temporary folder.
if [[ ! -f "$SRC_DIR/install.sh" || ! -f "$SRC_DIR/web/index.html" ]]; then
  SRC_DIR="$(mktemp -d)"
  trap 'rm -rf "$SRC_DIR"' EXIT
  curl -fsSL --retry 3 "$ARCHIVE_URL" | tar -xz -C "$SRC_DIR" --strip-components=1 \
    || fail "Couldn't download the site from $ARCHIVE_URL"
  [[ -f "$SRC_DIR/install.sh" ]] || fail "The download doesn't look like the Garmin stats site."
  info "Downloaded the newest version of the site."
fi

# ------------------------------------------------------------ 2. settings from old server
bold "2/5 Settings and history"
mkdir -p "$INSTALL_DIR"
chmod 755 "$INSTALL_DIR"
if [[ -f "$INSTALL_DIR/garmin.env" ]]; then
  info "Settings already exist in $INSTALL_DIR/garmin.env; keeping them."
elif [[ -n "$OLD_SERVER" ]]; then
  info "Copying from $OLD_SERVER (you may be asked for its password)..."
  if scp -q -o ConnectTimeout=15 "$OLD_SERVER:$OLD_INSTALL_DIR/garmin.env" "$INSTALL_DIR/garmin.env"; then
    chmod 600 "$INSTALL_DIR/garmin.env"
    # The login isn't set up on this server yet, so the private data stays off
    # until setup-login.sh has protected it here.
    sed -i 's/^PRIVATE_SECTION=.*/PRIVATE_SECTION=off/' "$INSTALL_DIR/garmin.env"
    info "Copied your settings and API key."
    if scp -q -o ConnectTimeout=15 "$OLD_SERVER:$OLD_INSTALL_DIR/cache.json" "$INSTALL_DIR/cache.json"; then
      chmod 600 "$INSTALL_DIR/cache.json"
      info "Copied your downloaded history, so the first update is quick."
    else
      warn "No history copied; the first update downloads it all (a few minutes)."
    fi
  else
    warn "Couldn't copy from $OLD_SERVER. You'll be asked for your API key instead."
  fi
fi

KEY="$(awk 'index($0, "GARMIN_PERSONAL_API_KEY=") == 1 { print substr($0, 25) }' "$INSTALL_DIR/garmin.env" 2>/dev/null | tail -1 || true)"
if [[ -z "$KEY" ]]; then
  KEY="${GARMIN_PERSONAL_API_KEY:-}"
  if [[ -z "$KEY" ]]; then
    [[ -t 0 ]] || fail "No API key found. Set GARMIN_PERSONAL_API_KEY or name an OLD_SERVER."
    echo "  Create a key in Garmin Connect on the web: Settings > Personal API Key > Create Key."
    read -r -s -p "  Paste your Garmin Personal API key (hidden): " KEY
    echo
  fi
  [[ -n "$KEY" ]] || fail "No key entered."
fi

# ------------------------------------------------------------ 3. install the site
bold "3/5 Installing the site"
# install.sh keeps the existing settings, only changing what differs (the web
# folder and time zone are set for this server), fetches fresh data and adds
# the cron job that updates every 4 hours.
INSTALL_DIR="$INSTALL_DIR" WEB_DIR="$WEB_DIR" TZ_NAME="$TZ_NAME" \
  GARMIN_PERSONAL_API_KEY="$KEY" bash "$SRC_DIR/install.sh" </dev/null \
  | sed '/^Next step/,$d'   # the installer's own web server tips don't apply here
unset KEY
[[ -f "$WEB_DIR/index.html" ]] || fail "The page wasn't installed in $WEB_DIR."
[[ -f "$WEB_DIR/stats.json" ]] || warn "No data yet. Check $INSTALL_DIR/update.log, then run $INSTALL_DIR/update.sh."

# ------------------------------------------------------------ 4. Apache and HTTPS
bold "4/5 Apache site for $DOMAIN"
SITE_CONF="/etc/apache2/sites-available/$DOMAIN.conf"
cat > "$SITE_CONF" <<EOF
# Garmin stats site. Written by setup-server.sh; certbot adds the HTTPS version
# in $DOMAIN-le-ssl.conf and sends http:// visitors on to https://.
<VirtualHost *:80>
    ServerName $DOMAIN
    DocumentRoot $WEB_DIR

    <Directory $WEB_DIR>
        Options -Indexes
        AllowOverride None
        Require all granted
        DirectoryIndex index.html
    </Directory>

    # Always fetch fresh numbers.
    <Files "stats.json">
        Header set Cache-Control "no-cache"
    </Files>
    # Never serve half-written files.
    <FilesMatch "\\.tmp\$">
        Require all denied
    </FilesMatch>

    Header always set X-Content-Type-Options "nosniff"
    Header always set Referrer-Policy "strict-origin-when-cross-origin"

    ErrorLog \${APACHE_LOG_DIR}/$DOMAIN-error.log
    CustomLog \${APACHE_LOG_DIR}/$DOMAIN-access.log combined
</VirtualHost>
EOF
a2enmod -q headers >/dev/null
a2ensite -q "$DOMAIN" >/dev/null
if ! apache2ctl configtest >/dev/null 2>&1; then
  apache2ctl configtest || true
  fail "Apache's configuration has an error (shown above). Nothing was reloaded."
fi
systemctl reload apache2
info "Apache serves $WEB_DIR at http://$DOMAIN"

# Does the domain lead to this server? Let's Encrypt checks it over the internet.
PUBLIC_IP="$(curl -4 -s --max-time 10 https://api.ipify.org || true)"
DNS_IPS="$(getent ahostsv4 "$DOMAIN" 2>/dev/null | awk '{ print $1 }' | sort -u | xargs || true)"
DNS_OK=yes
if [[ -z "$DNS_IPS" ]]; then
  warn "$DOMAIN doesn't resolve yet. Add an A record pointing at ${PUBLIC_IP:-this server}."
  DNS_OK=no
elif [[ -n "$PUBLIC_IP" && " $DNS_IPS " != *" $PUBLIC_IP "* ]]; then
  warn "$DOMAIN points at $DNS_IPS, but this server's public address is $PUBLIC_IP."
  DNS_OK=no
else
  info "$DOMAIN points at this server ($DNS_IPS)."
fi

if certbot certificates 2>/dev/null | grep -q "Domains: .*\b$DOMAIN\b"; then
  info "A certificate for $DOMAIN already exists; making sure Apache uses it."
  certbot --apache -d "$DOMAIN" --reinstall --redirect --non-interactive >/dev/null 2>&1 || true
  HTTPS=yes
elif [[ $DNS_OK == yes ]] || yes_no "Try to get the certificate anyway?" n; then
  if [[ -n "$EMAIL" ]]; then EMAIL_ARGS=(-m "$EMAIL"); else EMAIL_ARGS=(--register-unsafely-without-email); fi
  if certbot --apache -d "$DOMAIN" --redirect --agree-tos --non-interactive "${EMAIL_ARGS[@]}"; then
    info "HTTPS is on. The certificate renews automatically (certbot's timer)."
    HTTPS=yes
  else
    warn "Getting the certificate failed. Fix the DNS or ports 80/443, then run this script again."
    HTTPS=no
  fi
else
  HTTPS=no
fi

# ------------------------------------------------------------ 5. check
bold "5/5 Checking"
SCHEME=$([[ $HTTPS == yes ]] && echo https || echo http)
check() { # check URL PORT -> HTTP status, asking this server directly (000 = no answer)
  curl -s -o /dev/null -w '%{http_code}' --max-time 15 --resolve "$DOMAIN:$2:127.0.0.1" "$1" || true
}
PORT=$([[ $HTTPS == yes ]] && echo 443 || echo 80)
PAGE_STATUS="$(check "$SCHEME://$DOMAIN/" "$PORT")"
DATA_STATUS="$(check "$SCHEME://$DOMAIN/stats.json" "$PORT")"
info "Page:  $SCHEME://$DOMAIN/  ->  $PAGE_STATUS"
info "Data:  $SCHEME://$DOMAIN/stats.json  ->  $DATA_STATUS"
if [[ $HTTPS == yes ]]; then
  info "http://$DOMAIN/  ->  $(check "http://$DOMAIN/" 80) (301 means it's sent on to https)"
fi

bold "Done"
if [[ $PAGE_STATUS == 200 && $DATA_STATUS == 200 && $HTTPS == yes ]]; then
  echo "  Your site is live at https://$DOMAIN/"
else
  echo "  Not everything is in place yet; see the warnings above. Running this script again is safe."
fi
cat <<EOF

  Data updates:  every 4 hours (root's crontab), log in $INSTALL_DIR/update.log
  Update data now:  $INSTALL_DIR/update.sh
  Install a newer version of the site:  $INSTALL_DIR/upgrade.sh
  Logged-in section (health details):  $INSTALL_DIR/setup-login.sh

  Moving from another server? Stop the updates there once this one works:
    crontab -l | grep -v '# garmin-stats\$' | crontab -
EOF
