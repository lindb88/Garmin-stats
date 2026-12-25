# Garmin training stats

A website, in Swedish and English, showing your training from Garmin Connect:
running, cycling, walking and strength training this week, this month, this
year and all time, compared with the same point in the previous period. Other
activities (hiking, yoga, swimming and so on) are in the pie chart. It also
shows steps against your daily goal, and sleep and Body Battery per day, per
week and per month.

A logged-in section adds the health details: HRV, resting heart rate, sleep
stages, stress, workouts with heart rate zones and training load, intensity
minutes, calories, floors, SpO2, breathing, weight and fitness age. From your
home network it opens without logging in.

The data comes from the Garmin Connect Personal API and is refreshed every
4 hours.

**[Try the demo](https://lindb88.github.io/Garmin-stats/)**, with made-up
numbers. "Logga in" there opens the logged-in section without a password.

![The public page, showing this year's training](docs/screenshots/public.png)

| Logged-in section | On a phone |
|---|---|
| ![HRV, resting heart rate and sleep stages](docs/screenshots/private.png) | ![The public page on a phone in dark mode](docs/screenshots/mobile.png) |

## What you need

- **A Debian or Ubuntu server** that can be reached from the internet, with
  root access.
- **An address for the site**, such as `stats.example.com`, pointing at the
  server: an A record with the server's public IP address (or a CNAME to the
  server's own name).
- **Ports 80 and 443 open** to the server, in any router or firewall in front
  of it. They're needed for the free HTTPS certificate from Let's Encrypt.
- **A Garmin Personal API key.** Sign in to Garmin Connect on the web, open
  Settings, then Personal API Key, and click Create Key. Choose how long it
  lasts (up to a year) and copy it straight away: it's shown only once.

## Install

On the server, as root:

```
apt install -y curl
curl -fsSLO https://raw.githubusercontent.com/lindb88/Garmin-stats/main/setup-server.sh
bash setup-server.sh
```

It asks for the site's address, your API key (hidden as you type), an email
for certificate expiry notices (optional) and your time zone. Press Enter at
the question about an old server, unless you're moving the site from another
server and want to copy its key and history. Then it:

1. installs Apache, Python, cron and certbot
2. downloads the site from GitHub (a plain archive, no git needed)
3. installs the scripts in `/opt/garmin-stats` and the page in `/var/www/garmin`
4. fetches your data for the first time
5. adds a cron job that updates the data every 4 hours
6. sets up Apache for the address and gets an HTTPS certificate (renewed
   automatically), sending `http://` visitors on to `https://`
7. checks that the site answers

The first update downloads your whole Garmin history, for the "All time"
tab, so it can take a few minutes. Running the script again is safe; it only
fills in what's missing.

Your site is now at `https://<your address>/`.

### Optional: the logged-in section

```
sudo /opt/garmin-stats/setup-login.sh
```

It asks for a username, a password (at least 12 characters) and which
networks count as home (it suggests the server's own local network). Then it
sets up Apache's login and checks, on the server, that strangers are sent to
the login page, that a wrong password is refused, that your password works,
that logging out works and that home access works. Only when every check
passes does it start fetching the health data.

The public page then gets a "Logga in" button. From home it opens the
logged-in section straight away; from anywhere else you log in, and stay
logged in for 30 days or until you press "Logga ut".

**Check once from outside your home:** on your phone, with wifi off, open
`https://<your address>/private/`. You must see the login page. If it opens
straight away, your router makes every visitor look like they're at home:
run `setup-login.sh` again and answer `none` for home networks.

## Upgrade

To install the newest version from GitHub:

```
sudo /opt/garmin-stats/upgrade.sh
```

It keeps your settings, API key, downloaded history, login and update
schedule, and fetches fresh data when it's done. If GitHub can't be reached,
nothing changes and the site keeps running the version it has.

An upgrade replaces the scripts and the page with the versions on GitHub. If
you change them yourself, for example by adding a feature from
`FEATURES.md`, put the change in the GitHub repository too, or the next
upgrade undoes it.

## Everyday use

The data updates every 4 hours (at 00, 04, 08, 12, 16 and 20). The site can
only show what has reached Garmin Connect, so if a number looks behind, open
the Garmin Connect app to sync your watch first.

```
sudo /opt/garmin-stats/update.sh            # update now
sudo /opt/garmin-stats/update.sh --full     # download the whole history again
sudo /opt/garmin-stats/update.sh --debug    # also save sample Garmin responses
sudo tail -n 20 /opt/garmin-stats/update.log
```

Use `--full` after editing or deleting workouts older than 60 days; normal
updates only re-check the last 60 days. `--debug` saves what Garmin returned
to `/opt/garmin-stats/debug_responses.json`, which helps if a number looks
wrong. If an update fails, the site keeps showing the last good data.

**New API key.** Garmin emails you about a week before your key expires.
Create a new key, then put it in the settings file and update:

```
sudo nano /opt/garmin-stats/garmin.env      # replace the GARMIN_PERSONAL_API_KEY= line
sudo /opt/garmin-stats/update.sh
```

**Change the login password or home networks:** run
`sudo /opt/garmin-stats/setup-login.sh` again.

## How it works

- **Public page and data:** `/var/www/garmin/index.html` reads
  `stats.json`, which `fetch_stats.py` writes on each update.
- **Logged-in section:** `/private/` is the same page, which there also reads
  `private/private.json` with the health details. Apache's own form login
  protects the folder, so its files can't be fetched without the password;
  the login is kept in an encrypted cookie that's only sent over HTTPS. The
  health data is only ever written to the private folder, never to the
  public `stats.json`, and only while the login is in place.
- **Settings:** `/opt/garmin-stats/garmin.env` holds your API key, the web
  folder and time zone. It's readable only by root, and kept out of the web
  folder.
- **History:** `/opt/garmin-stats/cache.json` keeps your downloaded history, so
  each update only fetches what's new.
- **Other activities:** running, cycling, walking and strength have their own
  cards. Your three most-trained other activities get their own colour in the
  pie chart, and the rest share one grey "Övrigt" slice. To give another
  activity its own card, add its Garmin type to `CATEGORY_TYPES` near the top
  of `fetch_stats.py`.
- **Activities over 24 hours** are skipped (and listed in the update log):
  they're almost always a watch that was never stopped. Change
  `MAX_ACTIVITY_HOURS` in `fetch_stats.py` if you do longer events.
- **Language:** Swedish by default; the SV/EN switch changes it and the
  browser remembers the choice. All texts are in the `TEXT` table at the top
  of the script in `web/index.html`.
- **Garmin attribution:** the line "Data från Garmin-enheter" under the
  heading is required by [Garmin's API brand
  guidelines](https://developer.garmin.com/brand-guidelines/api-brand-guidelines/),
  which ask for the data source to be named next to the heading. Keep it if
  you change the layout.

## Adding more features

Most of the extra data is built into the logged-in section already.
[FEATURES.md](FEATURES.md) has ready-to-paste code for strength training (best
lifts, weekly volume, latest workouts) and explains how to write features of
your own.

To see what else your Garmin account can provide, `explore.py` tries every
Personal API endpoint once and saves a short sample of each:

```
cd /opt/garmin-stats
sudo .venv/bin/python explore.py                # samples, personal details hidden
sudo .venv/bin/python explore.py --shape-only   # field names and types only
```

Names, email, birth date, IDs and GPS positions are hidden automatically, but
the file still holds health data, so look through it before sharing it.

## Using another web server

`setup-server.sh` sets up Apache. To serve the site with something else, such
as nginx, install just the site and point your web server at `/var/www/garmin`:

```
curl -fsSL https://github.com/lindb88/Garmin-stats/archive/refs/heads/main.tar.gz | tar xz
cd Garmin-stats-main
./install.sh
```

It needs Python 3.9 or newer with venv, and cron
(`sudo apt install python3 python3-venv cron`). The logged-in section needs
Apache, since it uses Apache's own login.

## Demo

`docs/` holds the demo, served by GitHub Pages: the real page with invented
numbers, built by `make_demo.py` using the site's own calculations. No Garmin
account is involved and no real data ends up in it. Rebuild it after
changing the page:

```
python3 make_demo.py
```

To publish it, open the repository's Settings on GitHub, then Pages, choose
"Deploy from a branch", pick `main` and `/docs`, and save.

## Files

```
├── setup-server.sh      sets up a server with Apache and HTTPS (start here)
├── setup-login.sh       sets up the logged-in section
├── upgrade.sh           installs the newest version, keeping your settings
├── install.sh           installs or reinstalls the site (setup-server.sh and upgrade.sh use it)
├── update.sh            fetches new data with your settings (cron runs it)
├── fetch_stats.py       talks to Garmin and writes stats.json and private.json
├── explore.py           shows what data your Garmin account has
├── make_demo.py         builds the demo in docs/
├── garmin.env.example   settings template
├── FEATURES.md          more features to add
├── web/
│   ├── index.html       the website
│   └── login.html       the login page
└── docs/                the demo (GitHub Pages)
```

## Uninstall

As root, replacing `stats.example.com` with your address:

```
crontab -l | grep -v '# garmin-stats$' | crontab -
a2dissite stats.example.com stats.example.com-le-ssl
a2disconf garmin-login          # only if you set up the logged-in section
systemctl reload apache2
certbot delete --cert-name stats.example.com
rm -rf /opt/garmin-stats /var/www/garmin
rm -f /etc/apache2/sites-available/stats.example.com*.conf \
      /etc/apache2/conf-available/garmin-login.conf \
      /etc/apache2/garmin.htpasswd /etc/apache2/garmin-session.key
```
