# Garmin training stats

A small website, in Swedish and English, showing my running, cycling, walking and strength training
(this week, this month, this year and all time, compared with the previous
period), plus step counts. It also shows sleep duration, sleep score and the
day's highest Body Battery: per day this week, as weekly averages this month,
and as monthly averages this year. This week also shows steps per day
against your daily step goal. The data comes from the Garmin Connect Personal API and is
refreshed every 4 hours by a cron job.

A logged-in section (`/private/`) adds the health details: HRV, resting heart
rate, sleep stages, stress, workouts with heart rate zones and training load,
intensity minutes, calories, floors, SpO2, breathing, weight and fitness age.
From your home network it opens without logging in.

**[Try the demo](https://lindb88.github.io/Garmin-stats/)**, with made-up
numbers. "Logga in" there opens the logged-in section without a password.

![The public page, showing this year's training](docs/screenshots/public.png)

| Logged-in section | On a phone |
|---|---|
| ![HRV, resting heart rate and sleep stages](docs/screenshots/private.png) | ![The public page on a phone in dark mode](docs/screenshots/mobile.png) |

## Files

```
garmin-stats/
├── install.sh           sets everything up (start here)
├── migrate.sh           sets up a server with Apache and HTTPS (see below)
├── upgrade.sh           installs the newest version from GitHub, keeping your settings
├── setup-login.sh       sets up the login for the private section (see below)
├── make_demo.py         builds the demo in docs/ with made-up data
├── fetch_stats.py       fetches data from Garmin and writes stats.json
├── update.sh            runs fetch_stats.py with your settings (cron calls this)
├── garmin.env.example   settings template: API key, web folder, time zone
└── web/
    ├── index.html       the website; reads stats.json (and private.json in /private/)
    └── login.html       the login page for the private section
```

## Install

First create a key in Garmin Connect on the web, under Settings, then
Personal API Key, then Create Key. It is shown only once.

Then, on your server:

```
unzip garmin-stats.zip
cd garmin-stats
./install.sh
```

The installer asks where to put things (the defaults are fine) and for your
key. Then it:

1. Copies the script to `/opt/garmin-stats` and sets up a Python environment.
2. Saves your key in `/opt/garmin-stats/garmin.env`, readable only by you.
3. Copies the page to `/var/www/garmin`.
4. Fetches your stats once.
5. Adds a cron job that updates the stats every 4 hours.

It uses sudo only to create folders you can't write to. Run it as the user
that should own the cron job. Running it again updates the files, and you can
replace the key or keep the saved one.

Needs Python 3.9+ with venv, and cron. On Debian/Ubuntu:
`sudo apt install python3 python3-venv cron`

The only step left is to point your web server at the web folder. An nginx
example:

```
server {
    listen 80;
    server_name stats.example.com;
    root /var/www/garmin;
    index index.html;

    location = /stats.json {
        add_header Cache-Control "no-cache";
    }
}
```

The page also checks for new data every 30 minutes, so a tab left open
stays up to date.

## Other activities

Running, cycling, walking and strength have their own cards. Everything else
you log (hiking, yoga, swimming and so on) is included in the pie chart: your
three most-trained other activities each get their own colour, and the rest
share one grey "Övrigt" slice, with a list of what it contains under the
chart. To give an activity its own card instead, add its Garmin type to
`CATEGORY_TYPES` near the top of `fetch_stats.py`.

## Setting up on a server with Apache and HTTPS

`migrate.sh` sets the site up on a Debian server with Apache and HTTPS (a free
Let's Encrypt certificate that renews by itself).

**Before you start**

- Point the address at the server: an A record for, say, `garmin.lindb.net`
  with the server's public IP address.
- Make sure ports 80 and 443 reach the server (open them in any router or
  firewall in front of it). Let's Encrypt checks the address over port 80.

**On the server, as root:**

```
apt install -y curl
curl -fsSLO https://raw.githubusercontent.com/lindb88/Garmin-stats/main/migrate.sh
bash migrate.sh
```

No git is needed: the script downloads the rest of the site from GitHub as a
plain archive.

It asks for the address (default `garmin.lindb.net`), your API key, an email
for certificate expiry notices (optional) and your time zone. Then it installs
everything, gets the certificate, sends `http://` on to `https://`, and checks
that the site answers. Running it again is safe.

To install a newer version of the site later:

```
/opt/garmin-stats/upgrade.sh
```

It downloads the newest version from GitHub and installs it, keeping your
settings, history and update schedule. It replaces `fetch_stats.py` and
`index.html`, so features you add from `FEATURES.md` need to be in the
GitHub repository too, or they are lost on the next upgrade.

## Garmin attribution

The line "Data från Garmin-enheter" ("Data from Garmin devices") under the
heading is there because Garmin's API brand guidelines require the data
source to be named next to the heading of a page that shows Garmin data, not
hidden in a footnote. Keep it if you change the layout. See
https://developer.garmin.com/brand-guidelines/api-brand-guidelines/

## Language

The page is in Swedish by default. The SV/EN switch next to the heading
changes it, and the browser remembers the choice. Dates and numbers follow
the language too. All texts are in the `TEXT` table at the top of the script
in `web/index.html`.

## Updating and history

The first run downloads your whole Garmin history for the "All time" tab, plus
sleep and Body Battery for every day this year. That can take a few minutes.
It's kept in `cache.json` in the install folder. After that, each run only
re-fetches the last 60 days of workouts and steps, and the last 3 days of sleep
and Body Battery, so updates are quick. If the first run is interrupted, the
next run carries on where it stopped.

- `/opt/garmin-stats/update.sh` forces an update now.
- `/opt/garmin-stats/update.sh --full` downloads the whole history again. Use
  it if you edited or deleted workouts older than 60 days.
- `/opt/garmin-stats/update.sh --debug` also saves sample Garmin responses
  to `debug_responses.json`. That's useful if a number looks wrong, for example
  a missing sleep score.

## Logged-in section

The public page shows what it always has. A "Logga in" button leads to
`/private/`, the same page with the health details added. That folder and its
data (`private/private.json`) are protected by Apache's own form login, so they
can't be fetched without your password. From your home network you get
straight in, without logging in.

Set it up once, as root, on the web server:

```
sudo /opt/garmin-stats/setup-login.sh
```

It asks for a username and password (at least 12 characters, stored hashed
with bcrypt) and which networks count as home (it suggests the server's own
local network). Then it turns on Apache's form login, with the login kept in
an encrypted cookie that is only sent over HTTPS, and checks on the server
that strangers are sent to the login page, that a wrong password is refused,
that your password works, that logging out works and that home access works.
Only when every check passes does it start fetching the private data. You stay
logged in for 30 days, or until you press "Logga ut". Run it again to change
the password or the home networks.

**Check from outside once.** On your phone, with wifi off, open
`https://garmin.lindb.net/private/`. You must see the login page. If it opens
straight away, your router makes every visitor look like they're at home:
run `setup-login.sh` again and answer `none` for home networks.

The private data is only fetched while the login is in place: if Apache's
login configuration is switched off, or the site is set up on another server, the update
stops writing it until `setup-login.sh` has been run there.

To switch the logged-in section off again:

```
sudo a2disconf garmin-login && sudo systemctl reload apache2
sudo sed -i 's/^PRIVATE_SECTION=.*/PRIVATE_SECTION=off/' /opt/garmin-stats/garmin.env
sudo rm -f /var/www/garmin/private/private.json
```

## Demo

`docs/` holds a demo of the site with invented numbers, served by GitHub
Pages. `make_demo.py` builds it, using the site's own calculations, so it
shows exactly what the real site would. No Garmin account is involved and
none of your own data ends up in it. Rebuild it after changing the page:

```
python3 make_demo.py
```

To publish it: on GitHub, open Settings, then Pages. Under "Build and
deployment", choose "Deploy from a branch", pick `main` and `/docs`, and
save. It appears at `https://<user>.github.io/<repository>/` a minute later.

## Adding more features

The logged-in section has most of the extra data built in. `FEATURES.md` has
ready-to-paste code for strength training (best lifts, weekly volume, latest
workouts) and explains how to write features of your own. Added features show
in the logged-in section.

## Exploring what data you have

`explore.py` tries every Personal API endpoint once and saves a short sample
of each response to `explore_results.json`. It only reads data.

```
cd /opt/garmin-stats
.venv/bin/python explore.py                # samples, with personal details hidden
.venv/bin/python explore.py --shape-only   # field names and types only
```

Names, email, birth date, IDs and GPS positions are hidden automatically. The
file still contains health data, so look through it before you share it.

## Good to know

- **Keep the key private:** Only `/var/www/garmin` should be public. The
  installer won't let the two folders overlap.
- **Key expiry:** Garmin keys last 30 days to 1 year, depending on what you
  choose, and Garmin emails you about a week before the key expires. Create a
  new key and run `./install.sh` again, or paste it into
  `/opt/garmin-stats/garmin.env`.
- **Errors:** Check `update.log`. If a run fails, the old `stats.json` stays
  in place, so the site keeps working with the last good data.
- **Hikes:** These are not counted as walks. To include them, add `"hiking"`
  to the `walk` set near the top of `fetch_stats.py`.
- **Walking distance:** This only counts recorded walking activities, not
  the distance from everyday steps.

## Uninstall

```
crontab -l | grep -v '# garmin-stats$' | crontab -
sudo rm -rf /opt/garmin-stats /var/www/garmin
```
