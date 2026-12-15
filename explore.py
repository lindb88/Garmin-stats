#!/usr/bin/env python3
"""
Try every Garmin Connect Personal API endpoint once and save what comes back,
so you can see which data your account has (and send it to someone helping
you build the site).

Run it from the install folder, where your key is saved:

    cd /opt/garmin-stats
    .venv/bin/python explore.py                # samples, with personal details hidden
    .venv/bin/python explore.py --shape-only   # field names and types only, no values

It writes explore_results.json next to this script and prints a summary.
It only reads data; it changes nothing in your Garmin account.

Personal details are hidden automatically (names, email, birth date, IDs,
GPS positions), and long lists are cut to a few items. The file still holds
health data such as sleep times and heart rate, so look through it before
you share it.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_stats import BASE_URL, get_access_token  # noqa: E402

HERE = Path(__file__).resolve().parent
OUTPUT = HERE / "explore_results.json"
SHAPE_ONLY = "--shape-only" in sys.argv[1:]

MAX_LIST_ITEMS = 3      # keep this many items of each list
MAX_STRING = 120        # cut long strings
MAX_DEPTH = 8

# Keys whose values are hidden: they identify you or where you were.
PRIVATE_KEY = re.compile(
    r"(name|email|e_mail|phone|address|birth|profile(image|pk|id|url)|userid|ownerid|activityid|"
    r"userprofile|displayname|fullname|deviceid|unitid|serial|uuid|"
    r"latitude|longitude|^lat$|^lon$|^lng$|polyline|geopoint|location|city|country|"
    r"token|password|cookie)",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- endpoints

def endpoints(today: date, activity_id: str | None) -> list[tuple[str, str, dict | None]]:
    """(label, path, query params). Dates are recent so responses stay small."""
    d = lambda n: (today - timedelta(days=n)).isoformat()  # noqa: E731
    yday, week_ago = d(1), d(7)
    eps = [
        ("user_profile_settings", "/userprofile-service/userprofile/settings", None),
        ("heart_rate_zones", "/biometric-service/heartRateZones/v2", None),
        ("daily_summaries", "/usersummary-service/v2/dailysummaries", {"startDate": week_ago, "endDate": yday}),
        ("daily_steps", f"/usersummary-service/stats/steps/daily/{week_ago}/{yday}", None),
        ("daily_stress", f"/usersummary-service/stats/stress/daily/{week_ago}/{yday}", None),
        ("daily_hydration", f"/usersummary-service/stats/hydration/daily/{week_ago}/{yday}", None),
        ("daily_sleep", "/sleep-service/sleep/dailySleep", {"date": yday}),
        ("daily_sleep_summaries", "/sleep-service/sleep/dailySleepSummariesByDate", {"startDate": week_ago, "endDate": yday}),
        ("daily_body_battery", "/wellness-service/wellness/bodyBattery/reports/daily", {"startDate": week_ago, "endDate": yday}),
        ("daily_heart_rate", "/wellness-service/wellness/dailyHeartRate", {"date": yday}),
        ("daily_spo2", f"/wellness-service/wellness/daily/spo2acclimation/{yday}", None),
        ("daily_hrv", f"/hrv-service/hrv/{yday}", None),
        ("daily_hrv_summaries", f"/hrv-service/hrv/daily/{week_ago}/{yday}", None),
        ("fitness_age", f"/fitnessage-service/fitnessage/v2/{yday}", None),
        ("weight_measurements", f"/weight-service/weight/range/{d(90)}/{yday}", {"includeAll": "true"}),
        ("weight_goals", f"/goal-service/goal/user/effective/weightgoal/{d(90)}/{yday}", None),
        ("food_logs", f"/nutrition-service/food/logs/{yday}", None),
        ("menstrual_cycle_summary", f"/periodichealth-service/menstrualcycle/summary/{yday}", None),
        ("menstrual_cycle_day_view", f"/periodichealth-service/menstrualcycle/dayview/{yday}", {"todayDate": today.isoformat()}),
        ("wellness_activity_summaries", f"/wellnessactivity-service/activity/summary/range/{week_ago}/{yday}", None),
        ("activities_search", "/activitylist-service/activities/search/activities", {"start": 0, "limit": 3}),
    ]
    if activity_id:
        eps += [
            ("activity_details", f"/activity-service/activity/{activity_id}", None),
            ("activity_workouts", f"/activity-service/activity/{activity_id}/workouts", None),
            ("activity_download", f"/download-service/files/activity/{activity_id}", None),
        ]
    return eps


# ---------------------------------------------------------------- trimming

def type_name(value) -> str:
    if value is None:
        return "null"
    return {bool: "bool", int: "int", float: "float", str: "string"}.get(type(value), type(value).__name__)


def shape(value, depth=0):
    """Field names and types only."""
    if depth > MAX_DEPTH:
        return "…"
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        if not value:
            return "list (empty)"
        return {f"list of {len(value)}": shape(value[0], depth + 1)}
    return type_name(value)


def trim(value, depth=0, key=""):
    """A short, privacy-filtered sample of the response."""
    if key and PRIVATE_KEY.search(key) and value is not None and not isinstance(value, (dict, list)):
        return f"<hidden {type_name(value)}>"
    if depth > MAX_DEPTH:
        return "…"
    if isinstance(value, dict):
        return {k: trim(v, depth + 1, k) for k, v in value.items()}
    if isinstance(value, list):
        items = [trim(v, depth + 1, key) for v in value[:MAX_LIST_ITEMS]]
        if len(value) > MAX_LIST_ITEMS:
            items.append(f"… {len(value) - MAX_LIST_ITEMS} more items")
        return items
    if isinstance(value, str) and len(value) > MAX_STRING:
        return value[:MAX_STRING] + "…"
    return value


# ---------------------------------------------------------------- main

def load_key() -> str | None:
    key = os.environ.get("GARMIN_PERSONAL_API_KEY")
    env_file = HERE / "garmin.env"
    if not key and env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("GARMIN_PERSONAL_API_KEY="):
                key = line.split("=", 1)[1].strip()
    return key or None


def call(session: requests.Session, path: str, params: dict | None) -> dict:
    started = time.monotonic()
    try:
        resp = session.get(BASE_URL + path, params=params, timeout=60)
    except requests.RequestException as err:
        return {"ok": False, "error": str(err)}
    result = {
        "status": resp.status_code,
        "ok": resp.ok,
        "ms": round((time.monotonic() - started) * 1000),
        "content_type": resp.headers.get("Content-Type", ""),
        "bytes": len(resp.content),
    }
    if not resp.ok:
        result["error"] = resp.text[:300]
        return result
    if "json" not in result["content_type"]:
        result["note"] = "Not JSON (for example a ZIP or FIT file), so no sample is saved."
        return result
    try:
        body = resp.json() if resp.content else None
    except ValueError:
        result["note"] = "Response said JSON but could not be parsed."
        return result
    result["shape"] = shape(body)
    if not SHAPE_ONLY:
        result["sample"] = trim(body)
    result["_body"] = body
    return result


def main() -> int:
    key = load_key()
    if not key:
        print("No API key found. Run this from the install folder (where garmin.env is),\n"
              "or set GARMIN_PERSONAL_API_KEY.", file=sys.stderr)
        return 1

    today = date.today()
    print("Getting an access token...")
    token = get_access_token(key)

    results: dict[str, dict] = {}
    with requests.Session() as session:
        session.headers.update({"Authorization": f"Bearer {token}", "Accept": "application/json"})

        # Find your latest activity first, so the per-activity endpoints can be tried too.
        first = call(session, "/activitylist-service/activities/search/activities", {"start": 0, "limit": 1})
        latest = first.get("_body")
        activity_id = None
        if isinstance(latest, list) and latest:
            activity_id = latest[0].get("activityId")

        for label, path, params in endpoints(today, activity_id):
            print(f"  {label:<30}", end="", flush=True)
            result = call(session, path, params)
            result.pop("_body", None)
            result["endpoint"] = path.replace(str(activity_id), "{activity_id}") if activity_id else path
            results[label] = result
            status = result.get("status", "error")
            print(f"{'OK ' if result.get('ok') else 'no '} {status}  {result.get('bytes', 0):>8} bytes")
            time.sleep(0.3)

    report = {
        "generated": today.isoformat(),
        "mode": "shape only" if SHAPE_ONLY else "samples (personal details hidden)",
        "working": sorted(k for k, v in results.items() if v.get("ok")),
        "not_working": sorted(k for k, v in results.items() if not v.get("ok")),
        "results": results,
    }
    OUTPUT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str))
    OUTPUT.chmod(0o600)

    print(f"\n{len(report['working'])} of {len(results)} endpoints returned data.")
    if report["not_working"]:
        print("No data from: " + ", ".join(report["not_working"]))
    print(f"\nSaved to {OUTPUT}")
    print("Look through it before sharing: it contains your health data, though names, IDs and GPS positions are hidden.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
