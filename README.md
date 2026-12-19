# Garmin training stats

A small website, in Swedish and English, showing my running, cycling, walking and strength training
(this week, this month, this year and all time, compared with the previous
period), plus step counts. It also shows sleep duration, sleep score and the
day's highest Body Battery: per day this week, as weekly averages this month,
and as monthly averages this year. This week also shows steps per day
against your daily step goal. The data comes from the Garmin Connect Personal API and is
refreshed every 4 hours by a cron job.

## Files

```
garmin-stats/
├── install.sh           sets everything up (start here)
├── migrate.sh           sets up a new server with Apache and HTTPS (see below)
├── upgrade.sh           installs the newest version from GitHub, keeping your settings
├── fetch_stats.py       fetches data from Garmin and writes stats.json
├── update.sh            runs fetch_stats.py with your settings (cron calls this)
├── garmin.env.example   settings template: API key, web folder, time zone
└── web/
    └── index.html       the website; reads stats.json from the same folder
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

## Moving to a new server

`migrate.sh` sets the site up on a new Debian server with Apache and HTTPS
(a free Let's Encrypt certificate that renews by itself), and brings your API
key and downloaded history over from the old server.

**Before you start**

- Point the new address at the new server: an A record for, say,
  `garmin.lindb.net` with the new server's public IP address.
- Make sure ports 80 and 443 reach the new server (open them in any router
  or firewall in front of it). Let's Encrypt checks the address over port 80.
- The new server needs to reach the old one over SSH, as a user that can
  read `/opt/garmin-stats` there (for example `root@ghost`). If it can't, the
  script asks for your API key instead and downloads the history again.

**On the new server, as root:**

```
apt install -y curl
curl -fsSLO https://raw.githubusercontent.com/lindb88/Garmin-stats/main/migrate.sh
bash migrate.sh
```

No git is needed: the script downloads the rest of the site from GitHub as a
plain archive.

It asks for the address (default `garmin.lindb.net`), the old server
(default `root@ghost`, or type `none`), an email for certificate expiry
notices (optional) and your time zone. Then it installs everything, gets the
certificate, sends `http://` on to `https://`, and checks that the site
answers. Running it again is safe.

To install a newer version of the site later:

```
/opt/garmin-stats/upgrade.sh
```

It downloads the newest version from GitHub and installs it, keeping your
settings, history and update schedule. It replaces `fetch_stats.py` and
`index.html`, so features you add from `FEATURES.md` need to be in the
GitHub repository too, or they are lost on the next upgrade.

**On the old server, once the new one works**

Stop its updates, so only one server talks to Garmin:

```
crontab -l | grep -v '# garmin-stats$' | crontab -
```

Send visitors from the old address on to the new one. If the old site was
set up as `/etc/apache2/conf-available/garmin.conf` (an `Alias /garmin ...`),
replace that file's contents with one redirect:

```
echo 'RedirectMatch permanent "^/garmin(/.*)?$" "https://garmin.lindb.net$1"' > /etc/apache2/conf-available/garmin.conf
apache2ctl configtest && systemctl reload apache2
```

Your API key and history stay in `/opt/garmin-stats` on the old server until
you delete them (`rm -rf /opt/garmin-stats /var/www/garmin`).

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

## Adding more features

`FEATURES.md` has step-by-step instructions, with ready-to-paste code, for:
HRV, resting heart rate, sleep stages, stress, intensity minutes, workouts
this week (heart rate zones, training load and effect), strength training,
fitness age, calories, floors, SpO2 and breathing, and weight. It also
explains how to password-protect the site.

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
