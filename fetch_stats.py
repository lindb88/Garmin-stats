#!/usr/bin/env python3
"""
Fetch workout stats from the Garmin Connect Personal API and write stats.json
for the website (index.html) to display.

Setup:
    pip install requests
    export GARMIN_PERSONAL_API_KEY='your-key'   # from Garmin Connect web > Settings > Personal API Key
    python fetch_stats.py /var/www/garmin/stats.json

    python fetch_stats.py --full /var/www/garmin/stats.json
        Re-downloads your whole history instead of only the last 60 days.
    python fetch_stats.py --debug /var/www/garmin/stats.json
        Also saves sample Garmin responses to debug_responses.json.

The first run downloads your whole history (for the "All time" tab) and keeps
it in cache.json next to this script. Later runs only re-fetch the last 60
days, so they stay quick.

Normally you run it through update.sh, from cron. See README.md.
Keep the API key on the server: never put it in the web folder.
"""

from __future__ import annotations

import json
import os
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"
ACTIVITIES_PATH = "/activitylist-service/activities/search/activities"
STEPS_PATH = "/usersummary-service/stats/steps/daily/{start}/{end}"
SLEEP_PATH = "/sleep-service/sleep/dailySleep"
SLEEP_RANGE_PATH = "/sleep-service/sleep/dailySleepSummariesByDate"
BODY_BATTERY_PATH = "/wellness-service/wellness/bodyBattery/reports/daily"

ARGS = [a for a in sys.argv[1:] if not a.startswith("--")]
FULL_REFRESH = "--full" in sys.argv[1:]
# --debug saves a sample of each kind of Garmin response to debug_responses.json,
# handy if a number on the page looks wrong.
DEBUG = "--debug" in sys.argv[1:]
DEBUG_SAMPLES: dict[str, object] = {}

# Where to write stats.json: pass a path as an argument, or it goes next to this script.
OUTPUT_FILE = Path(ARGS[0]) if ARGS else Path(__file__).with_name("stats.json")
# Your downloaded history. Kept next to the script (private), not in the web folder.
CACHE_FILE = Path(os.environ.get("GARMIN_CACHE_FILE") or Path(__file__).with_name("cache.json"))
CACHE_VERSION = 1

REFRESH_DAYS = 60       # each run re-fetches this many recent days; older days come from the cache
RECOVERY_RECHECK_DAYS = 2  # sleep and Body Battery: also re-fetch today and the 2 days before
RANGE_DAYS = 7          # sleep and Body Battery are asked for a week at a time (tested to work)
RECOVERY_VERSION = 2    # days saved by older versions are fetched once more
# Apache's login for /private/ (written by setup-login.sh). Private data is only
# written while it's switched on.
LOGIN_CONF = os.environ.get("GARMIN_LOGIN_CONF") or "/etc/apache2/conf-enabled/garmin-login.conf"
STEPS_CHUNK_DAYS = 28   # ask for steps in small date ranges to stay under API range limits
EMPTY_CHUNKS_TO_STOP = 13  # history search stops after ~1 year with no step data
EARLIEST_DATE = date(2005, 1, 1)
PAGE_SIZE = 100
WEEK_STARTS_MONDAY = True

# Which Garmin activity types count as which category.
# Anything not listed is matched by keyword (see classify()).
CATEGORY_TYPES = {
    "run": {"running", "trail_running", "treadmill_running", "track_running",
            "indoor_running", "virtual_run", "ultra_run", "street_running"},
    "bike": {"cycling", "road_biking", "mountain_biking", "gravel_cycling",
             "indoor_cycling", "virtual_ride", "cyclocross", "track_cycling",
             "e_bike_fitness", "e_bike_mountain", "recumbent_cycling",
             "hand_cycling", "bmx"},
    "walk": {"walking", "casual_walking", "speed_walking"},
    # Add "hiking" to the walk set above if you want hikes counted as walks.
    "strength": {"strength_training"},
}
CATEGORIES = ["run", "bike", "walk", "strength"]
# Activity types left out of the "other activities" in the pie chart.
# A multisport activity (such as a triathlon) is skipped because Garmin also
# lists each of its parts as its own activity.
SKIP_OTHER_TYPES = {"multi_sport"}
# An activity longer than this is skipped everywhere: it's almost always one
# that was never stopped on the watch, or an import with broken times.
# The update log lists the skipped ones so you can fix them in Garmin Connect.
MAX_ACTIVITY_HOURS = 24


# ---------------------------------------------------------------- API calls

RETRY_STATUSES = (429, 500, 502, 503, 504)


def get_access_token(api_key: str) -> str:
    # Garmin's sign-in server sometimes times out; try a few times before giving up.
    for attempt in range(5):
        try:
            resp = requests.post(
                BASE_URL + TOKEN_PATH,
                headers={"Authorization": f"ApiKey {api_key}"},
                timeout=30,
            )
        except (requests.ConnectionError, requests.Timeout) as err:
            if attempt == 4:
                raise
            wait = 5 * 2 ** attempt
            print(f"  Couldn't reach Garmin ({type(err).__name__}), retrying in {wait} s")
            time.sleep(wait)
            continue
        if resp.status_code in RETRY_STATUSES and attempt < 4:
            wait = int(resp.headers.get("Retry-After") or 0) or 5 * 2 ** attempt
            print(f"  Garmin sign-in answered {resp.status_code}, retrying in {wait} s")
            time.sleep(wait)
            continue
        resp.raise_for_status()
        break
    # The token comes back as plain text; handle a JSON body too, just in case.
    text = resp.text.strip()
    if text.startswith("{"):
        body = resp.json()
        return body.get("access_token") or body.get("accessToken") or body["token"]
    return text.strip('"')


def api_get(session: requests.Session, path: str, params: dict | None = None):
    # Retry politely if Garmin says "too many requests" or has a hiccup.
    for attempt in range(5):
        resp = session.get(BASE_URL + path, params=params, timeout=60)
        if resp.status_code in RETRY_STATUSES and attempt < 4:
            wait = int(resp.headers.get("Retry-After") or 0) or 5 * 2 ** attempt
            print(f"  Garmin answered {resp.status_code}, retrying in {wait} s")
            time.sleep(wait)
            continue
        resp.raise_for_status()
        body = resp.json() if resp.content else None
        if DEBUG and path.split("?")[0] not in DEBUG_SAMPLES:
            DEBUG_SAMPLES[path] = body[:3] if isinstance(body, list) else body
        return body


def fetch_activities(session: requests.Session, start: date | None, end: date | None) -> list[dict]:
    """All activities between start and end, or your whole history if both are None."""
    activities, offset = [], 0
    while True:
        params = {"start": offset, "limit": PAGE_SIZE}
        if start and end:
            params.update(startDate=start.isoformat(), endDate=end.isoformat())
        page = api_get(session, ACTIVITIES_PATH, params) or []
        if isinstance(page, dict):  # tolerate a wrapped response
            page = page.get("activities") or page.get("activityList") or []
        activities.extend(page)
        if len(page) < PAGE_SIZE:
            return activities
        offset += PAGE_SIZE
        time.sleep(0.2)


def fetch_steps_chunk(session: requests.Session, start: date, end: date) -> dict[date, int]:
    rows = api_get(session, STEPS_PATH.format(start=start.isoformat(), end=end.isoformat())) or []
    if isinstance(rows, dict):
        rows = rows.get("values") or rows.get("dailySteps") or []
    steps = {}
    for row in rows:
        day = row.get("calendarDate")
        values = row.get("values", row)
        count = values.get("totalSteps", values.get("steps"))
        if day and count is not None:
            steps[date.fromisoformat(day[:10])] = int(count)
    return steps


def fetch_week_steps(session: requests.Session, week_start: date, today: date) -> list[dict]:
    """Steps and that day's step goal for each day this week, Monday to Sunday."""
    rows = api_get(session, STEPS_PATH.format(start=week_start.isoformat(), end=today.isoformat())) or []
    if isinstance(rows, dict):
        rows = rows.get("values") or rows.get("dailySteps") or []
    found = {}
    for row in rows:
        day = row.get("calendarDate")
        values = row.get("values", row)
        if day:
            found[day[:10]] = {
                "steps": number(values.get("totalSteps", values.get("steps"))),
                "goal": number(values.get("stepGoal", values.get("dailyStepGoal"))),
            }
    days = []
    for i in range(7):
        day = (week_start + timedelta(days=i)).isoformat()
        days.append({"date": day, **found.get(day, {"steps": None, "goal": None})})
    return days


def fetch_summary_steps(session: requests.Session, start: date, end: date) -> dict[date, tuple]:
    """Steps and step goal per day from Garmin's daily summaries, as (steps, goal).
    These can be more up to date for today than the step statistics."""
    result: dict[date, tuple] = {}
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(chunk_start + timedelta(days=RANGE_DAYS - 1), end)
        body = api_get(session, "/usersummary-service/v2/dailysummaries",
                       {"startDate": chunk_start.isoformat(), "endDate": chunk_end.isoformat()}) or {}
        for day in (body.get("data") or []) if isinstance(body, dict) else body:
            if isinstance(day, dict) and day.get("calendarDate"):
                steps = (day.get("movement") or {}).get("steps") or {}
                result[date.fromisoformat(day["calendarDate"][:10])] = (number(steps.get("value")),
                                                                        number(steps.get("goal")))
        chunk_start = chunk_end + timedelta(days=1)
    return result


def fetch_daily_steps(session: requests.Session, start: date, end: date) -> dict[date, int]:
    steps: dict[date, int] = {}
    chunk_start = start
    while chunk_start <= end:
        chunk_end = min(chunk_start + timedelta(days=STEPS_CHUNK_DAYS - 1), end)
        steps.update(fetch_steps_chunk(session, chunk_start, chunk_end))
        chunk_start = chunk_end + timedelta(days=1)
        time.sleep(0.2)
    return steps


def fetch_all_steps(session: requests.Session, end: date) -> dict[date, int]:
    """Walk backwards from today until a whole year has no step data."""
    steps: dict[date, int] = {}
    chunk_end, empty_in_a_row = end, 0
    while chunk_end >= EARLIEST_DATE and empty_in_a_row < EMPTY_CHUNKS_TO_STOP:
        chunk_start = max(chunk_end - timedelta(days=STEPS_CHUNK_DAYS - 1), EARLIEST_DATE)
        chunk = fetch_steps_chunk(session, chunk_start, chunk_end)
        if any(chunk.values()):
            empty_in_a_row = 0
        else:
            empty_in_a_row += 1
        steps.update(chunk)
        chunk_end = chunk_start - timedelta(days=1)
        time.sleep(0.2)
    return steps


def find_value(obj, *keys):
    """First value found under any of these keys, searching nested dicts and lists."""
    if isinstance(obj, dict):
        for k in keys:
            if obj.get(k) is not None:
                return obj[k]
        children = obj.values()
    elif isinstance(obj, list):
        children = obj
    else:
        return None
    for child in children:
        found = find_value(child, *keys)
        if found is not None:
            return found
    return None


def number(value):
    if isinstance(value, dict):  # e.g. {"value": 82, "qualifierKey": "GOOD"}
        value = value.get("value")
    return value if isinstance(value, (int, float)) else None


def fetch_sleep_range(session: requests.Session, start: date, end: date) -> dict[date, dict]:
    """Sleep for every night from start to end in one request."""
    try:
        nights = api_get(session, SLEEP_RANGE_PATH,
                         {"startDate": start.isoformat(), "endDate": end.isoformat()}) or []
    except requests.HTTPError as err:
        print(f"  Sleep for {start} to {end} not available as a range ({err.response.status_code}), asking per night")
        return {}
    result = {}
    for night in nights if isinstance(nights, list) else []:
        if isinstance(night, dict) and night.get("calendarDate"):
            score = (night.get("sleepScores") or {}).get("overall")
            seconds = number(night.get("sleepTimeSeconds"))
            result[date.fromisoformat(night["calendarDate"][:10])] = {
                "sleep_s": int(seconds) if seconds else None,
                "sleep_score": number(score),
            }
    return result


def fetch_sleep(session: requests.Session, day: date) -> dict:
    """Sleep for the night that ended on this day."""
    try:
        body = api_get(session, SLEEP_PATH, {"date": day.isoformat()})
    except requests.HTTPError as err:
        print(f"  No sleep data for {day} ({err.response.status_code})")
        return {}
    seconds = number(find_value(body, "sleepTimeSeconds", "totalSleepSeconds",
                                "sleepTimeInSeconds", "durationInSeconds"))
    score = find_value(body, "sleepScores", "sleepScore", "overallSleepScore")
    if isinstance(score, dict) and "overall" in score:
        score = score["overall"]
    return {"sleep_s": int(seconds) if seconds else None,
            "sleep_score": number(score)}


def body_battery_levels(day_report: dict) -> list[float]:
    levels = []
    for point in day_report.get("bodyBatteryValuesArray") or []:
        if isinstance(point, (list, tuple)) and len(point) >= 2:
            # Usually [timestamp, level]; some reports use [timestamp, status, level, version].
            level = point[1] if len(point) == 2 else point[2]
            if isinstance(level, (int, float)):
                levels.append(level)
    return levels


def fetch_body_battery(session: requests.Session, start: date, end: date) -> dict[date, dict] | None:
    """Body Battery per day, or None if Garmin refused the request."""
    try:
        reports = api_get(session, BODY_BATTERY_PATH,
                          {"startDate": start.isoformat(), "endDate": end.isoformat()}) or []
    except requests.HTTPError as err:
        print(f"  No Body Battery report for {start} to {end} ({err.response.status_code})")
        return None
    if isinstance(reports, dict):
        reports = reports.get("values") or reports.get("bodyBattery") or [reports]
    result = {}
    for report in reports:
        day = report.get("date") or report.get("calendarDate")
        if not day:
            continue
        levels = body_battery_levels(report)
        result[date.fromisoformat(day[:10])] = {
            "bb_high": max(levels) if levels else number(report.get("highestValue") or report.get("highBodyBattery") or report.get("bodyBatteryHighestValue")),
            "bb_low": min(levels) if levels else number(report.get("lowestValue") or report.get("lowBodyBattery") or report.get("bodyBatteryLowestValue")),
            "bb_charged": number(report.get("charged")),
            "bb_drained": number(report.get("drained")),
        }
    return result


def fetch_bb_from_summaries(session: requests.Session, start: date, end: date) -> dict[date, float] | None:
    """The day's highest Body Battery from Garmin's daily summaries (a second source),
    or None if Garmin refused the request."""
    try:
        body = api_get(session, "/usersummary-service/v2/dailysummaries",
                       {"startDate": start.isoformat(), "endDate": end.isoformat()}) or {}
    except requests.HTTPError as err:
        print(f"  No daily summaries for {start} to {end} ({err.response.status_code})")
        return None
    result = {}
    for day in (body.get("data") or []) if isinstance(body, dict) else body:
        if isinstance(day, dict) and day.get("calendarDate"):
            high = number((day.get("bodyBattery") or {}).get("maxValue"))
            if high is not None:
                result[date.fromisoformat(day["calendarDate"][:10])] = high
    return result


def sync_recovery(session: requests.Session, cached: dict[str, dict],
                  start: date, today: date) -> dict[str, dict]:
    """Sleep and Body Battery per day from start to today.

    Each day is fetched once and kept in the cache. The last few days are
    always fetched again, because the watch can sync sleep data late.
    """
    recheck_from = today - timedelta(days=RECOVERY_RECHECK_DAYS)
    needed = []
    day = start
    while day <= today:
        row = cached.get(day.isoformat())
        # Fetch days we don't have, recent days, and days saved by an older
        # version of this script or whose Body Battery request failed.
        if row is None or day >= recheck_from or row.get("v") != RECOVERY_VERSION:
            needed.append(day)
        day += timedelta(days=1)
    if not needed:
        return cached
    if len(needed) > 7:
        print(f"Fetching sleep and Body Battery for {len(needed)} days (only needed once)...")

    # Sleep and Body Battery come a week at a time. A night missing from the
    # weekly answer is asked for on its own, in case the range left it out.
    # Body Battery missing from Garmin's report is looked up in the daily summaries.
    needed_set = set(needed)
    battery: dict[date, float] = {}
    bb_failed: set[date] = set()
    sleep_by_day: dict[date, dict] = {}
    chunk_start = needed[0]
    try:
        while chunk_start <= today:
            chunk_end = min(chunk_start + timedelta(days=RANGE_DAYS - 1), today)
            chunk_days = [chunk_start + timedelta(days=i) for i in range((chunk_end - chunk_start).days + 1)]
            if any(d in needed_set for d in chunk_days):
                reports = fetch_body_battery(session, chunk_start, chunk_end)
                for d, values in (reports or {}).items():
                    if values.get("bb_high") is not None:
                        battery[d] = values["bb_high"]
                if any(d not in battery for d in chunk_days):
                    summaries = fetch_bb_from_summaries(session, chunk_start, chunk_end)
                    for d, high in (summaries or {}).items():
                        battery.setdefault(d, high)
                    if reports is None and summaries is None:
                        bb_failed.update(chunk_days)
                sleep_by_day.update(fetch_sleep_range(session, chunk_start, chunk_end))
                time.sleep(0.2)
            chunk_start = chunk_end + timedelta(days=1)
    except requests.RequestException as err:
        print(f"  Stopped fetching at {chunk_start}: {err}")
        needed = [d for d in needed if d < chunk_start]  # the rest is fetched next run

    result = dict(cached)
    for day in needed:
        sleep = sleep_by_day.get(day)
        if sleep is None:
            try:
                sleep = fetch_sleep(session, day)
                time.sleep(0.2)
            except requests.RequestException as err:
                # Keep what we have; the rest is fetched next run.
                print(f"  Stopped fetching sleep at {day}: {err}")
                break
        old = cached.get(day.isoformat()) or {}
        row = {
            "sleep_s": sleep.get("sleep_s"),
            "sleep_score": sleep.get("sleep_score"),
            "bb_high": battery.get(day, old.get("bb_high")),
        }
        if day in bb_failed:
            # Try again in later runs, but give up after 3 failed runs.
            row["tries"] = old.get("tries", 0) + 1
            if row["tries"] >= 3:
                row["v"] = RECOVERY_VERSION
        else:
            row["v"] = RECOVERY_VERSION
        result[day.isoformat()] = row

    found = sum(1 for d in needed if result.get(d.isoformat(), {}).get("bb_high") is not None)
    print(f"  Body Battery found for {found} of {len(needed)} days fetched")
    return result


# ---------------------------------------------------------------- cache

def slim(activity: dict) -> dict | None:
    """Keep just what the site needs from an activity."""
    day = activity_date(activity)
    if not day:
        return None
    return {
        "id": activity.get("activityId") or f"{activity.get('startTimeLocal')}-{activity.get('activityName')}",
        "date": day.isoformat(),
        "type": (activity.get("activityType") or {}).get("typeKey", ""),
        "distance_m": activity.get("distance") or 0,
        "duration_s": int(activity.get("duration") or 0),
    }


def load_cache() -> dict | None:
    try:
        cache = json.loads(CACHE_FILE.read_text())
        if cache.get("version") == CACHE_VERSION:
            return cache
    except (OSError, ValueError):
        pass
    return None


def save_cache(activities: list[dict], steps: dict[date, int], recovery: dict[str, dict]) -> None:
    data = {
        "version": CACHE_VERSION,
        "saved_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "activities": sorted(activities, key=lambda a: a["date"]),
        "steps": {d.isoformat(): n for d, n in sorted(steps.items())},
        "recovery": dict(sorted(recovery.items())),
    }
    tmp = CACHE_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")))
    tmp.chmod(0o600)
    tmp.replace(CACHE_FILE)


def sync(session: requests.Session, today: date, cache: dict | None) -> tuple[list[dict], dict[date, int]]:
    """Return your full history, downloading only what the cache doesn't already have."""
    if cache is None:
        print("Downloading your full history (first run, or --full). This can take a few minutes...")
        activities = [a for a in map(slim, fetch_activities(session, None, None)) if a]
        print(f"  {len(activities)} activities")
        steps = fetch_all_steps(session, today)
        print(f"  {len(steps)} days of steps")
        return activities, steps

    since = today - timedelta(days=REFRESH_DAYS)
    recent = [a for a in map(slim, fetch_activities(session, since, today)) if a]
    # Replace the cached recent window, so edits and deletions there are picked up.
    activities = [a for a in cache["activities"] if a["date"] < since.isoformat()] + recent
    steps = {date.fromisoformat(d): n for d, n in cache["steps"].items()}
    steps.update(fetch_daily_steps(session, since, today))
    return activities, steps


# ---------------------------------------------------------------- aggregation

def classify(type_key: str) -> str | None:
    type_key = (type_key or "").lower()
    for category, keys in CATEGORY_TYPES.items():
        if type_key in keys:
            return category
    if "run" in type_key:
        return "run"
    if "cycl" in type_key or "bik" in type_key or "ride" in type_key:
        return "bike"
    if "walk" in type_key:
        return "walk"
    if "strength" in type_key:
        return "strength"
    return None


def activity_date(activity: dict) -> date | None:
    stamp = activity.get("startTimeLocal") or activity.get("startTimeGMT")
    if not stamp:
        return None
    return date.fromisoformat(str(stamp)[:10])


def same_day_in(year: int, month: int, day: int) -> date:
    """The given day, moved back to the month's last day if it doesn't exist (e.g. 31 Feb)."""
    last = (date(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
    return date(year, month, min(day, last))


def periods(today: date) -> dict[str, tuple[date, date]]:
    week_start = today - timedelta(days=today.weekday() if WEEK_STARTS_MONDAY
                                   else (today.weekday() + 1) % 7)
    month_start = today.replace(day=1)
    prev_month_start = (month_start - timedelta(days=1)).replace(day=1)
    return {
        "week": (week_start, today),
        "month": (month_start, today),
        "year": (today.replace(month=1, day=1), today),
        # The previous periods cover the same stretch, up to the same point:
        # last week through the same weekday, last month through the same day,
        # last year through the same date. That keeps mid-period comparisons fair.
        "prev_week": (week_start - timedelta(days=7), today - timedelta(days=7)),
        "prev_month": (prev_month_start,
                       same_day_in(prev_month_start.year, prev_month_start.month, today.day)),
        "prev_year": (date(today.year - 1, 1, 1),
                      same_day_in(today.year - 1, today.month, today.day)),
        "last_year": (date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)),
    }


def empty_totals() -> dict:
    return {c: {"distance_km": 0.0, "duration_s": 0, "count": 0} for c in CATEGORIES}


def build_stats(activities: list[dict], daily_steps: dict[date, int], today: date) -> dict:
    """activities are slim records (see slim())."""
    ranges = periods(today)

    # "All time" starts at your first activity or first day with steps.
    first_days = [date.fromisoformat(a["date"]) for a in activities
                  if classify(a["type"]) or a["type"] not in SKIP_OTHER_TYPES]
    first_days += [d for d, n in daily_steps.items() if n]
    ranges["all"] = (min(first_days, default=today), today)

    activity_periods = ["week", "month", "year", "all", "prev_week", "prev_month", "prev_year"]
    totals = {p: empty_totals() for p in activity_periods}
    # Everything that isn't running, cycling, walking or strength, per activity type.
    other: dict[str, dict[str, dict]] = {p: {} for p in activity_periods}

    too_long = [a for a in activities if a["duration_s"] > MAX_ACTIVITY_HOURS * 3600]
    for a in too_long:
        print(f"  Skipped an activity longer than {MAX_ACTIVITY_HOURS} h: {a['date']}, "
              f"{a['type'] or 'unknown type'}, {a['duration_s'] / 3600:.0f} h, {a['distance_m'] / 1000:.0f} km")

    for act in activities:
        if act["duration_s"] > MAX_ACTIVITY_HOURS * 3600:
            continue
        day = date.fromisoformat(act["date"])
        category = classify(act["type"])
        if not category:
            kind = act["type"] or "other"
            if kind in SKIP_OTHER_TYPES:
                continue
            for p in activity_periods:
                start, end = ranges[p]
                if start <= day <= end:
                    o = other[p].setdefault(kind, {"distance_km": 0.0, "duration_s": 0, "count": 0})
                    o["distance_km"] += act["distance_m"] / 1000
                    o["duration_s"] += act["duration_s"]
                    o["count"] += 1
            continue
        for p in activity_periods:
            start, end = ranges[p]
            if start <= day <= end:
                t = totals[p][category]
                t["distance_km"] += act["distance_m"] / 1000
                t["duration_s"] += act["duration_s"]
                t["count"] += 1

    for p in activity_periods:
        for c in CATEGORIES:
            totals[p][c]["distance_km"] = round(totals[p][c]["distance_km"], 1)
        for o in other[p].values():
            o["distance_km"] = round(o["distance_km"], 1)
    # Most-trained other activities first (all time), so each keeps the same
    # colour in the pie chart on every tab.
    other_order = sorted(other["all"], key=lambda k: -other["all"][k]["duration_s"])

    steps = {}
    for p, (start, end) in ranges.items():
        steps[p] = sum(n for d, n in daily_steps.items() if start <= d <= end)

    return {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "periods": {p: {"start": s.isoformat(), "end": e.isoformat()}
                    for p, (s, e) in ranges.items()},
        "activities": totals,
        "other_activities": other,
        "other_order": other_order,
        "skipped_long": [{"date": a["date"], "type": a["type"], "hours": round(a["duration_s"] / 3600)}
                         for a in too_long],
        "steps": steps,
    }


# ---------------------------------------------------------------- private features
# Data for the logged-in section only: it's written to private/private.json in
# the web folder, never to the public stats.json, and only once the login has
# been set up with setup-login.sh (PRIVATE_SECTION=on in garmin.env).
# Each feature is a function that gets (session, today) and returns data. To add
# one (see FEATURES.md), paste its function just above the "<<<" line, then add
# it to EXTRA_FEATURES as ("name", function_name).

DAILY_SUMMARIES_PATH = "/usersummary-service/v2/dailysummaries"
_daily_summaries: dict[str, dict] | None = None


def recent_daily_summaries(session: requests.Session, today: date) -> dict[str, dict]:
    """Garmin's full daily summary for the last 35 days, keyed by date ("2026-12-14").
    Fetched once per run and shared by every feature that uses it."""
    global _daily_summaries
    if _daily_summaries is None:
        _daily_summaries = {}
        chunk_start = today - timedelta(days=34)
        while chunk_start <= today:
            chunk_end = min(chunk_start + timedelta(days=RANGE_DAYS - 1), today)
            body = api_get(session, DAILY_SUMMARIES_PATH,
                           {"startDate": chunk_start.isoformat(), "endDate": chunk_end.isoformat()}) or {}
            for day in (body.get("data") or []) if isinstance(body, dict) else body:
                if isinstance(day, dict) and day.get("calendarDate"):
                    _daily_summaries[day["calendarDate"]] = day
            chunk_start = chunk_end + timedelta(days=1)
            time.sleep(0.2)
    return _daily_summaries


def week_dates(today: date) -> list[str]:
    """This week's dates, Monday to Sunday, as "2026-12-14" strings."""
    start = periods(today)["week"][0]
    return [(start + timedelta(days=i)).isoformat() for i in range(7)]


HRV_RANGE_PATH = "/hrv-service/hrv/daily/{start}/{end}"


def fetch_hrv_week(session, today):
    """Overnight HRV for each day this week, with Garmin's status and your normal range."""
    days = week_dates(today)
    body = api_get(session, HRV_RANGE_PATH.format(start=days[0], end=today.isoformat())) or {}
    found = {}
    for s in body.get("hrvSummaries") or []:
        baseline = s.get("baseline") or {}
        found[s.get("calendarDate")] = {
            "last_night": s.get("lastNightAvg"),
            "weekly_avg": s.get("weeklyAvg"),
            "status": s.get("status"),
            "normal_low": baseline.get("balancedLow"),
            "normal_high": baseline.get("balancedUpper"),
        }
    return [{"date": d, **found.get(d, {})} for d in days]


def fetch_resting_hr(session, today):
    """Resting heart rate for each of the last 30 days."""
    summaries = recent_daily_summaries(session, today)
    start = (today - timedelta(days=29)).isoformat()
    return [
        {"date": day, "bpm": (summaries[day].get("heartRate") or {}).get("restingValue")}
        for day in sorted(summaries) if day >= start
    ]


def fetch_sleep_stages(session, today):
    """Deep, light, REM and awake time for each night this week, plus Garmin's sleep need."""
    days = week_dates(today)
    nights = api_get(session, SLEEP_RANGE_PATH, {"startDate": days[0], "endDate": today.isoformat()}) or []
    found = {}
    for n in nights if isinstance(nights, list) else []:
        found[n.get("calendarDate")] = {
            "deep_s": n.get("deepSleepSeconds"),
            "light_s": n.get("lightSleepSeconds"),
            "rem_s": n.get("remSleepSeconds"),
            "awake_s": n.get("awakeSleepSeconds"),
            "slept_s": n.get("sleepTimeSeconds"),
            "need_min": (n.get("sleepNeed") or {}).get("actual"),
        }
    return [{"date": d, **found.get(d, {})} for d in days]


def fetch_stress_week(session, today):
    """Average stress and how the day was split between rest and low, medium and high stress."""
    summaries = recent_daily_summaries(session, today)
    result = []
    for day in week_dates(today):
        stress = (summaries.get(day) or {}).get("stress") or {}
        result.append({
            "date": day,
            "avg": stress.get("avgLevel"),
            "rest": stress.get("restProportion"),
            "low": stress.get("lowStressProportion"),
            "medium": stress.get("mediumStressProportion"),
            "high": stress.get("highStressProportion"),
            "rating": stress.get("qualifier"),
        })
    return result


def fetch_intensity_week(session, today):
    """Intensity minutes per day this week and the weekly goal."""
    summaries = recent_daily_summaries(session, today)
    days, goal = [], None
    for day in week_dates(today):
        im = (summaries.get(day) or {}).get("intensityMinutes") or {}
        goal = im.get("goal") or goal
        days.append({"date": day, "moderate": im.get("moderate"), "vigorous": im.get("vigorous")})
    return {"goal": goal, "days": days}


def fetch_workouts_week(session, today):
    """Every workout this week with heart rate, training load, training effect and time in each heart rate zone."""
    start = week_dates(today)[0]
    activities = api_get(session, ACTIVITIES_PATH, {
        "start": 0, "limit": 100, "startDate": start, "endDate": today.isoformat()}) or []
    workouts = []
    for a in activities:
        workouts.append({
            "start": str(a.get("startTimeLocal") or "")[:16],
            "type": (a.get("activityType") or {}).get("typeKey", ""),
            "duration_s": int(a.get("duration") or 0),
            "distance_km": round((a.get("distance") or 0) / 1000, 2),
            "avg_hr": number(a.get("averageHR")),
            "max_hr": number(a.get("maxHR")),
            "calories": number(a.get("calories")),
            "training_load": number(a.get("activityTrainingLoad")),
            "aerobic_effect": number(a.get("aerobicTrainingEffect")),
            "anaerobic_effect": number(a.get("anaerobicTrainingEffect")),
            "effect_label": a.get("trainingEffectLabel"),
            "zones_s": [number(a.get(f"hrTimeInZone_{z}")) or 0 for z in range(1, 6)],
        })
    return sorted(workouts, key=lambda w: w["start"])


FITNESS_AGE_PATH = "/fitnessage-service/fitnessage/v2/{day}"


def fetch_fitness_age(session, today):
    """Garmin's fitness age, your actual age, and the fitness age Garmin says you could reach."""
    body = api_get(session, FITNESS_AGE_PATH.format(day=today.isoformat())) or {}
    one_decimal = lambda v: round(v, 1) if v is not None else None  # noqa: E731
    return {
        "fitness_age": one_decimal(number(body.get("fitnessAge"))),
        "age": number(body.get("chronologicalAge")),
        "achievable": one_decimal(number(body.get("achievableFitnessAge"))),
        "previous": one_decimal(number(body.get("previousFitnessAge"))),
    }


def fetch_daily_details(session, today):
    """Calories, floors, blood oxygen (SpO2) and breathing rate for each day this week."""
    summaries = recent_daily_summaries(session, today)
    result = []
    for day in week_dates(today):
        s = summaries.get(day) or {}
        movement = s.get("movement") or {}
        result.append({
            "date": day,
            "calories": (s.get("calories") or {}).get("burnedTotal"),
            "active_calories": (s.get("calories") or {}).get("burnedActive"),
            "floors": (movement.get("floorsAscended") or {}).get("value"),
            "spo2": (s.get("pulseOx") or {}).get("avgValue"),
            "breaths": (s.get("respiration") or {}).get("avgValue"),
        })
    return result


WEIGHT_PATH = "/weight-service/weight/range/{start}/{end}"
WEIGHT_GOAL_PATH = "/goal-service/goal/user/effective/weightgoal/{start}/{end}"


def fetch_weight(session, today):
    """Weigh-ins from the last 12 months and your weight goal. Garmin uses grams; converted to kg."""
    start = (today - timedelta(days=365)).isoformat()
    body = api_get(session, WEIGHT_PATH.format(start=start, end=today.isoformat()), {"includeAll": "true"}) or {}
    entries = []
    for day in body.get("dailyWeightSummaries") or []:
        latest = day.get("latestWeight") or {}
        if latest.get("weight"):
            entries.append({"date": day.get("summaryDate"), "kg": round(latest["weight"] / 1000, 1)})
    entries.sort(key=lambda e: e["date"])

    goal = None
    goals = api_get(session, WEIGHT_GOAL_PATH.format(start=start, end=today.isoformat())) or {}
    for g in goals.get("userGoals") or []:
        if g.get("userGoalType") == "WEIGHT_GRAMS" and g.get("goalValue"):
            goal = round(g["goalValue"] / 1000, 1)
    return {"entries": entries, "goal_kg": goal}


# <<< Paste feature functions above this line.


EXTRA_FEATURES = [
    ("hrv_week", fetch_hrv_week),
    ("resting_hr", fetch_resting_hr),
    ("sleep_stages", fetch_sleep_stages),
    ("stress_week", fetch_stress_week),
    ("intensity_week", fetch_intensity_week),
    ("workouts_week", fetch_workouts_week),
    ("fitness_age", fetch_fitness_age),
    ("daily_details", fetch_daily_details),
    ("weight", fetch_weight),
    # ("my_feature", fetch_my_feature),
]


def fetch_extras(session: requests.Session, today: date) -> dict:
    extras = {}
    for name, fetch in EXTRA_FEATURES:
        try:
            extras[name] = fetch(session, today)
        except Exception as err:  # one broken feature shouldn't stop the update
            print(f"  Feature {name} failed and was skipped: {err or type(err).__name__}")
    return extras


# ---------------------------------------------------------------- main

def main() -> int:
    api_key = os.environ.get("GARMIN_PERSONAL_API_KEY")
    if not api_key:
        print("Set GARMIN_PERSONAL_API_KEY first.", file=sys.stderr)
        return 1

    today = date.today()
    cache = None if FULL_REFRESH else load_cache()
    # Sleep and Body Battery are shown for this year (and this week, which can start in December).
    recovery_start = min(periods(today)["week"][0], date(today.year, 1, 1))
    recovery = {d: row for d, row in ((cache or {}).get("recovery") or {}).items()
                if d >= recovery_start.isoformat()}

    try:
        token = get_access_token(api_key)
    except requests.RequestException as err:
        print(f"Garmin didn't answer ({err}). The site keeps its current data; "
              "the next scheduled update will try again.", file=sys.stderr)
        return 1
    with requests.Session() as session:
        session.headers.update({"Authorization": f"Bearer {token}",
                                "Accept": "application/json"})
        activities, daily_steps = sync(session, today, cache)
        save_cache(activities, daily_steps, recovery)
        try:
            recovery = sync_recovery(session, recovery, recovery_start, today)
            save_cache(activities, daily_steps, recovery)
        except requests.RequestException as err:  # keep the training stats even if this fails
            print(f"  Couldn't fetch sleep and Body Battery: {err}")
        try:
            week_steps = fetch_week_steps(session, periods(today)["week"][0], today)
        except requests.RequestException as err:
            print(f"  Couldn't fetch this week's steps per day: {err}")
            week_steps = []

        # Garmin's step statistics can lag behind for today, while its daily
        # summary already has the latest synced count. Steps only go up during
        # a day, so for the last week the higher of the two is used.
        week_start = periods(today)["week"][0]
        try:
            fresh = fetch_summary_steps(session, min(week_start, today - timedelta(days=6)), today)
        except requests.RequestException as err:
            print(f"  Couldn't fetch the daily summaries for steps: {err}")
            fresh = {}
        stats_today = daily_steps.get(today)
        for day, (count, _goal) in fresh.items():
            if count is not None and count > (daily_steps.get(day) or 0):
                daily_steps[day] = int(count)
        for row in week_steps:
            count, goal = fresh.get(date.fromisoformat(row["date"]), (None, None))
            if count is not None and count > (row["steps"] or 0):
                row["steps"] = int(count)
            if row["goal"] is None and goal is not None:
                row["goal"] = int(goal)
        summary_today = fresh.get(today, (None, None))[0]
        if summary_today is not None and summary_today != stats_today:
            print(f"  Steps today: {stats_today} in Garmin's step statistics, "
                  f"{int(summary_today)} in its daily summary; using {daily_steps.get(today)}")
        save_cache(activities, daily_steps, recovery)
        # Health data is only fetched once the private section is protected:
        # setup-login.sh sets PRIVATE_SECTION=on after checking the login, and
        # Apache's login configuration must be switched on as well.
        private_on = os.environ.get("PRIVATE_SECTION") == "on"
        if private_on and not Path(LOGIN_CONF).exists():
            print(f"  The private section is switched on, but {LOGIN_CONF} isn't, so no private "
                  "data is written. Run setup-login.sh on this server.")
            private_on = False
        extras = fetch_extras(session, today) if private_on else {}

    stats = build_stats(activities, daily_steps, today)
    stats["steps_week_days"] = week_steps
    stats["login"] = private_on  # the public page shows a "Logga in" button
    stats["recovery_days"] = [
        {"date": d, "sleep_s": row.get("sleep_s"), "sleep_score": row.get("sleep_score"),
         "bb_high": row.get("bb_high")}
        for d, row in sorted(recovery.items())
        if recovery_start.isoformat() <= d <= today.isoformat()
    ]
    if DEBUG:
        debug_file = Path(__file__).with_name("debug_responses.json")
        debug_file.write_text(json.dumps(DEBUG_SAMPLES, indent=2, default=str))
        debug_file.chmod(0o600)
        print(f"Saved sample responses to {debug_file}")

    if private_on:
        private_file = OUTPUT_FILE.parent / "private" / "private.json"
        private_file.parent.mkdir(parents=True, exist_ok=True)
        extras["generated_at"] = stats["generated_at"]
        tmp = private_file.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(extras, indent=2))
        tmp.chmod(0o644)  # Apache reads it; the login protects it
        tmp.replace(private_file)

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUTPUT_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(stats, indent=2))
    tmp.chmod(0o644)
    tmp.replace(OUTPUT_FILE)  # swap in one step so visitors never see a half-written file
    print(f"Wrote {OUTPUT_FILE} ({len(activities)} activities, {len(daily_steps)} days of steps)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
