#!/usr/bin/env bash
# Set up the login for the site's private section (/private/), with Apache's
# own form login. From your home network you get straight in; from anywhere
# else you log in on a login page. Run it as root on the web server:
#
#   sudo /opt/garmin-stats/setup-login.sh
#
# It will:
#   1. install the password tool and turn on Apache's form login modules
#   2. save your username and password (hashed with bcrypt, never in plain text)
#   3. ask which networks count as "home" (no login needed there)
#   4. write /etc/apache2/conf-available/garmin-login.conf and reload Apache
#   5. check, on this server, that strangers are sent to the login page, that
#      your password works, that logging out works and that home access works
#   6. only then start fetching the private data (PRIVATE_SECTION=on)
#
# Run it again to change the password or the home networks.
# The session cookie that keeps you logged in holds your login, so it's always
# encrypted (mod_session_crypto) and only sent over HTTPS.

# Re-run with bash if started with sh.
if [ -z "${BASH_VERSION:-}" ]; then exec bash "$0" "$@"; fi
set -euo pipefail

HTPASSWD_FILE="/etc/apache2/garmin.htpasswd"
SESSION_KEY_FILE="/etc/apache2/garmin-session.key"
CONF_NAME="garmin-login"
CONF_FILE="/etc/apache2/conf-available/$CONF_NAME.conf"
SESSION_DAYS=30

bold() { printf '\n\033[1m%s\033[0m\n' "$*"; }
info() { printf '  %s\n' "$*"; }
ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33mWarning:\033[0m %s\n' "$*"; }
fail() { printf '\033[31mError:\033[0m %s\n' "$*" >&2; exit 1; }

ask() { # ask VAR "Question" default
  local var="$1" question="$2" default="$3" answer=""
  if [[ -n "${!var:-}" ]]; then return; fi
  if [[ -t 0 ]]; then read -r -p "  $question${default:+ [$default]}: " answer; fi
  printf -v "$var" '%s' "${answer:-$default}"
}

env_get() { awk -v k="$1" 'index($0, k "=") == 1 { v = substr($0, length(k) + 2) } END { print v }' "$ENV_FILE"; }
env_set() { # change one setting in garmin.env, keeping every other line
  local tmp="$ENV_FILE.tmp"
  KEY="$1" VAL="$2" awk '
    BEGIN { k = ENVIRON["KEY"]; v = ENVIRON["VAL"] }
    index($0, k "=") == 1 { if (!done) print k "=" v; done = 1; next }
    { print }
    END { if (!done) print k "=" v }' "$ENV_FILE" > "$tmp"
  chmod 600 "$tmp"; mv "$tmp" "$ENV_FILE"
}

# ------------------------------------------------------------ checks
[[ $EUID -eq 0 ]] || fail "Run this as root (for example: sudo $0)."
HERE="$(cd "$(dirname "$0")" && pwd)"
INSTALL_DIR="${INSTALL_DIR:-$([[ -f "$HERE/garmin.env" ]] && echo "$HERE" || echo /opt/garmin-stats)}"
ENV_FILE="$INSTALL_DIR/garmin.env"
[[ -f "$ENV_FILE" ]] || fail "No settings in $ENV_FILE. Install the site first (setup-server.sh or install.sh)."
WEB_DIR="$(env_get WEB_DIR)"
[[ -n "$WEB_DIR" && -f "$WEB_DIR/index.html" ]] || fail "The site isn't in $WEB_DIR. Install the site first."
[[ -f "$WEB_DIR/private/index.html" && -f "$WEB_DIR/login.html" ]] \
  || fail "$WEB_DIR has no login page yet. Install the newest version first: $INSTALL_DIR/upgrade.sh"
command -v apache2ctl >/dev/null || fail "Apache isn't installed."

bold "Login for the Garmin stats site"

# The address, for the checks at the end (they ask this server directly).
DEFAULT_DOMAIN="$(grep -rhs -B2 -A6 "DocumentRoot $WEB_DIR\$" /etc/apache2/sites-enabled/ | awk '/ServerName/ { print $2; exit }' || true)"
ask DOMAIN "Address of the site" "${DEFAULT_DOMAIN:-}"
[[ -n "$DOMAIN" ]] || fail "The address of the site is needed."

# ------------------------------------------------------------ 1. modules
bold "1/6 Apache modules"
export DEBIAN_FRONTEND=noninteractive
command -v htpasswd >/dev/null || { apt-get update -qq; apt-get install -y -qq apache2-utils >/dev/null; }
for mod in auth_form session session_cookie session_crypto request authn_file authz_user authz_host headers ssl; do
  a2enmod -q "$mod" >/dev/null 2>&1 || fail "Couldn't turn on the Apache module $mod."
done
ok "Form login, encrypted sessions and headers are on."

# ------------------------------------------------------------ 2. username and password
bold "2/6 Username and password"
OLD_USER="$(cut -d: -f1 "$HTPASSWD_FILE" 2>/dev/null | head -1 || true)"
ask LOGIN_USER "Username" "${OLD_USER:-${SUDO_USER:-garmin}}"
[[ "$LOGIN_USER" =~ ^[A-Za-z0-9._@-]+$ ]] || fail "Use only letters, digits and . _ @ - in the username."

PASSWORD="${LOGIN_PASSWORD:-}"
if [[ -z "$PASSWORD" && -n "$OLD_USER" && "$OLD_USER" == "$LOGIN_USER" ]]; then
  answer=y
  [[ -t 0 ]] && read -r -p "  Keep the current password? [Y/n]: " answer
  [[ "${answer:-y}" =~ ^[Yy] ]] && KEEP_PASSWORD=yes
fi
if [[ "${KEEP_PASSWORD:-no}" != yes && -z "$PASSWORD" ]]; then
  [[ -t 0 ]] || fail "Set LOGIN_PASSWORD when running without a terminal."
  while :; do
    read -r -s -p "  New password (at least 12 characters, hidden): " PASSWORD; echo
    if (( ${#PASSWORD} < 12 )); then info "Too short; the login page faces the internet, so use at least 12 characters."; continue; fi
    read -r -s -p "  Same password again: " again; echo
    [[ "$PASSWORD" == "$again" ]] && break
    info "They didn't match. Try again."
  done
  unset again
fi
if [[ -n "$PASSWORD" ]]; then
  (( ${#PASSWORD} >= 12 )) || fail "The password must be at least 12 characters."
  printf '%s\n' "$PASSWORD" | htpasswd -iBc -C 12 "$HTPASSWD_FILE" "$LOGIN_USER" >/dev/null
  ok "Saved the login for $LOGIN_USER (hashed with bcrypt)."
else
  ok "Keeping the current password for $LOGIN_USER."
fi
# Apache's worker processes read the file for each login.
chown root:www-data "$HTPASSWD_FILE"
chmod 640 "$HTPASSWD_FILE"

if [[ ! -s "$SESSION_KEY_FILE" ]]; then
  ( umask 077; head -c 48 /dev/urandom | base64 -w0 > "$SESSION_KEY_FILE"; echo >> "$SESSION_KEY_FILE" )
  ok "Created the key that encrypts the login cookie."
fi
chmod 600 "$SESSION_KEY_FILE"

# ------------------------------------------------------------ 3. home networks
bold "3/6 Home networks (no login needed)"
LAN_IFACE="$(ip -4 route show default 2>/dev/null | awk '{ for (i = 1; i < NF; i++) if ($i == "dev") { print $(i + 1); exit } }' || true)"
LAN_ADDR="$(ip -4 -o addr show dev "${LAN_IFACE:-none}" scope global 2>/dev/null | awk '{ print $4; exit }' || true)"
LAN_NET="$([[ -n "$LAN_ADDR" ]] && python3 -c 'import ipaddress, sys; print(ipaddress.ip_interface(sys.argv[1]).network)' "$LAN_ADDR" || true)"
SAVED_NETS="$(env_get HOME_NETWORKS)"
info "Visitors from these networks get straight in. Use IP ranges (192.168.1.0/24),"
info "single addresses, or a hostname that follows a changing home address (DDNS)."
ask HOME_NETWORKS "Home networks, separated by commas, or none" "${SAVED_NETS:-${LAN_NET:-none}}"

REQUIRE_HOME=""
CHECKED_NETS=()
if [[ "$HOME_NETWORKS" != none ]]; then
  IFS=',' read -ra entries <<< "$HOME_NETWORKS"
  for entry in "${entries[@]}"; do
    entry="$(echo "$entry" | xargs)"
    [[ -z "$entry" ]] && continue
    if net="$(python3 -c 'import ipaddress, sys; n = ipaddress.ip_network(sys.argv[1], strict=False); print(n, n.prefixlen, n.max_prefixlen)' "$entry" 2>/dev/null)"; then
      read -r net prefix max <<< "$net"
      # A huge range would let half the internet in without a login.
      if (( max == 32 && prefix < 8 )) || (( max == 128 && prefix < 32 )); then
        fail "$entry is far too large to count as a home network."
      fi
      REQUIRE_HOME+="        Require ip $net"$'\n'
      CHECKED_NETS+=("$net")
    elif [[ "$entry" =~ ^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$ ]]; then
      # Apache looks the name up and lets in the address it currently points at.
      REQUIRE_HOME+="        Require forward-dns $entry"$'\n'
      CHECKED_NETS+=("$entry")
    else
      fail "\"$entry\" isn't an IP range, an address or a hostname."
    fi
  done
fi
if (( ${#CHECKED_NETS[@]} )); then
  ok "No login needed from: ${CHECKED_NETS[*]}"
  env_set HOME_NETWORKS "$(IFS=,; echo "${CHECKED_NETS[*]}")"
else
  ok "Login needed from everywhere."
  env_set HOME_NETWORKS none
fi

# ------------------------------------------------------------ 4. Apache config
bold "4/6 Apache configuration"
if [[ -n "$REQUIRE_HOME" ]]; then
  ACCESS="    <RequireAny>
${REQUIRE_HOME}        Require valid-user
    </RequireAny>"
else
  ACCESS="    Require valid-user"
fi
cat > "$CONF_FILE.new" <<EOF
# Login for the Garmin stats site's private section. Written by setup-login.sh;
# run it again to change the password or the home networks.

<Directory $WEB_DIR>
    # The login session lives in a cookie, encrypted with the key file, sent
    # only over HTTPS and hidden from scripts on the page.
    Session On
    SessionCookieName garmin_session path=/;HttpOnly;Secure;SameSite=Lax
    SessionCryptoPassphraseFile $SESSION_KEY_FILE
    SessionMaxAge $((SESSION_DAYS * 86400))

    # The login page (login.html) sends the form here.
    <Files "dologin">
        SetHandler form-login-handler
        AuthType form
        AuthName "garmin"
        AuthFormProvider file
        AuthUserFile $HTPASSWD_FILE
        AuthFormLoginRequiredLocation "/login.html?failed=1"
        AuthFormLoginSuccessLocation "/private/"
    </Files>

    # "Logga ut" ends the session and goes back to the public page.
    <Files "logout">
        SetHandler form-logout-handler
        AuthName "garmin"
        AuthFormLogoutLocation "/"
        SessionMaxAge 1
    </Files>
</Directory>

<Directory $WEB_DIR/private>
    AuthType form
    AuthName "garmin"
    AuthFormProvider file
    AuthUserFile $HTPASSWD_FILE
    AuthFormLoginRequiredLocation "/login.html"
    # Home networks get straight in; everyone else needs the login.
$ACCESS
    # Never keep private pages or data in a browser or proxy cache.
    Header always set Cache-Control "no-store"
</Directory>
EOF
OLD_CONF=""
[[ -f "$CONF_FILE" ]] && OLD_CONF="$(cat "$CONF_FILE")"
mv "$CONF_FILE.new" "$CONF_FILE"
a2enconf -q "$CONF_NAME" >/dev/null
if ! apache2ctl configtest >/dev/null 2>&1; then
  apache2ctl configtest || true
  if [[ -n "$OLD_CONF" ]]; then printf '%s\n' "$OLD_CONF" > "$CONF_FILE"; else a2disconf -q "$CONF_NAME" >/dev/null; rm -f "$CONF_FILE"; fi
  fail "Apache didn't accept the configuration (shown above), so it was put back as it was."
fi
systemctl restart apache2   # a restart, so the new modules and the key file are loaded
ok "Apache restarted with the login."

# ------------------------------------------------------------ 5. checks
bold "5/6 Checking the login"
JAR="$(mktemp)"; BODY="$(mktemp)"
trap 'rm -f "$JAR" "$BODY"' EXIT
CHECK_IP=127.0.0.1   # asks this server directly; 127.0.0.1 isn't a home network
req() { # req PATH [curl options...] -> "status redirect-target"
  local path="$1"; shift
  curl -s -o "$BODY" -w '%{http_code} %{redirect_url}' --max-time 15 \
    --resolve "$DOMAIN:443:$CHECK_IP" "$@" "https://$DOMAIN$path" || true
}
PROBLEMS=0
expect() { # expect "description" actual pattern
  if [[ "$2" =~ $3 ]]; then ok "$1"; else warn "$1 — got: ${2:-no answer}"; PROBLEMS=$((PROBLEMS + 1)); fi
}

expect "A stranger opening /private/ is sent to the login page" "$(req /private/)" '^30[0-9] .*/login\.html'
expect "A stranger can't fetch the private data" "$(req /private/private.json)" '^30[0-9] .*/login\.html'
expect "A wrong password is refused" \
  "$(req /dologin -c "$JAR" --data-urlencode "httpd_username=$LOGIN_USER" --data-urlencode "httpd_password=wrong-$RANDOM-password")" \
  '^30[0-9] .*/login\.html\?failed=1'
: > "$JAR"
if [[ -n "$PASSWORD" ]]; then
  expect "Your password logs you in" \
    "$(printf '%s' "$PASSWORD" | req /dologin -c "$JAR" --data-urlencode "httpd_username=$LOGIN_USER" --data-urlencode "httpd_password@-")" \
    '^30[0-9] .*/private/$'
  expect "Logged in, /private/ opens" "$(req /private/ -b "$JAR")" '^200 '
  if grep -qF -- "$PASSWORD" "$JAR" || grep -qi "httpd_password" "$JAR"; then
    warn "The login cookie isn't encrypted. Not turning on the private data."
    PROBLEMS=$((PROBLEMS + 1))
  else
    ok "The login cookie is encrypted (your password can't be read from it)"
  fi
  expect "Logging out works" "$(req /logout -b "$JAR" -c "$JAR")" '^30[0-9] '
  expect "After logging out, /private/ asks for the login again" "$(req /private/ -b "$JAR")" '^30[0-9] .*/login\.html'
else
  info "(Kept the old password, so the login itself can't be tested here; try it in your browser.)"
fi

# Home access: ask the server through its own local address, which is inside
# its home network, so it should open without a login.
if [[ -n "$LAN_ADDR" && -n "$REQUIRE_HOME" ]]; then
  LAN_IP="${LAN_ADDR%/*}"
  if python3 -c 'import ipaddress, sys; ip = ipaddress.ip_address(sys.argv[1]); sys.exit(0 if any(ip in ipaddress.ip_network(n) for n in sys.argv[2:] if "/" in n or n[0].isdigit()) else 1)' "$LAN_IP" "${CHECKED_NETS[@]}" 2>/dev/null; then
    CHECK_IP="$LAN_IP"
    expect "From the home network ($LAN_IP), /private/ opens without a login" "$(req /private/)" '^200 '
    CHECK_IP=127.0.0.1
  fi
fi

if (( PROBLEMS > 0 )); then
  # Switch the private data off and remove what's there, in case the problem
  # is that the folder isn't protected. It's fetched again once this passes.
  env_set PRIVATE_SECTION off
  rm -f "$WEB_DIR/private/private.json"
  fail "$PROBLEMS check(s) failed (see above), so the private data is switched off. Fix them and run this again."
fi

# ------------------------------------------------------------ 6. private data
bold "6/6 Private data"
env_set PRIVATE_SECTION on
info "Fetching your private data now..."
{ "$INSTALL_DIR/update.sh" 2>&1 || true; } | tail -3 | sed 's/^/  /'
if [[ -f "$WEB_DIR/private/private.json" ]]; then
  expect "The private data is behind the login" "$(req /private/private.json)" '^30[0-9] .*/login\.html'
  (( PROBLEMS == 0 )) || { env_set PRIVATE_SECTION off; rm -f "$WEB_DIR/private/private.json"; fail "The private data could be fetched without a login, so it was removed and switched off."; }
else
  warn "No private data yet. It's fetched with the next update (every 4 hours)."
fi

bold "Done"
cat <<EOF
  Public page:     https://$DOMAIN/            (now with a "Logga in" button)
  Private section: https://$DOMAIN/private/
  Login page:      https://$DOMAIN/login.html

  You stay logged in for $SESSION_DAYS days, or until you press "Logga ut".

  Please check once from OUTSIDE your home network: open https://$DOMAIN/private/
  on your phone with wifi turned off. You must see the login page. If it opens
  straight away, your router makes every visitor look like a home visitor: run
  this again and answer "none" for home networks.

  Change the password or home networks: sudo $INSTALL_DIR/setup-login.sh
EOF
