#!/usr/bin/env python3
"""
Build the demo site in docs/ with made-up data, for GitHub Pages.

    python3 make_demo.py

Writes docs/index.html and docs/private/index.html (copies of web/index.html),
plus docs/stats.json and docs/private/private.json with invented but
realistic numbers in exactly the format the real site uses. No Garmin account
or API key is involved, and none of your own data ends up in the demo.

Run it again after changing web/index.html, so the demo shows the newest page.
"""

from __future__ import annotations

import json
import random
import shutil
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import fetch_stats as fs  # noqa: E402  (the site's own calculations)

DOCS = HERE / "docs"
SEED = 2026          # same seed, same demo
FIRST_DAY = date(2019, 3, 1)

# An invented athlete: mostly strength and running, some cycling and walks,
# and a few other sports now and then. (sessions per week, minutes, km/h)
SPORTS = {
    "strength_training": (3.0, (35, 70), None),
    "running":           (2.2, (25, 75), (9.5, 12.5)),
    "trail_running":     (0.3, (45, 100), (7.5, 10.0)),
    "road_biking":       (0.8, (60, 180), (24, 31)),
    "indoor_cycling":    (0.4, (30, 60), (26, 32)),
    "walking":           (1.8, (30, 90), (4.8, 6.0)),
    "hiking":            (0.25, (120, 300), (3.5, 4.8)),
    "yoga":              (0.4, (20, 50), None),
    "lap_swimming":      (0.2, (30, 50), (2.0, 2.8)),
    "cross_country_skiing_ws": (0.15, (45, 120), (8, 13)),
}


def season(day: date) -> float:
    """More outdoor activity in summer, less in winter."""
    return {12: 0.7, 1: 0.7, 2: 0.75, 3: 0.85, 4: 0.95, 5: 1.05, 6: 1.15,
            7: 1.1, 8: 1.1, 9: 1.0, 10: 0.9, 11: 0.8}[day.month]


def make_activities(rng: random.Random, today: date) -> list[dict]:
    acts, n = [], 0
    day = FIRST_DAY
    while day <= today:
        for kind, (per_week, minutes, speed) in SPORTS.items():
            chance = per_week / 7
            if kind in ("road_biking", "hiking", "walking", "trail_running"):
                chance *= season(day)
            if kind == "cross_country_skiing_ws" and day.month not in (12, 1, 2, 3):
                chance = 0
            if rng.random() < chance:
                n += 1
                seconds = rng.randint(*minutes) * 60
                km = seconds / 3600 * rng.uniform(*speed) if speed else 0
                hour = rng.choice([6, 7, 12, 17, 18, 19])
                acts.append({"id": n, "date": day.isoformat(), "type": kind,
                             "distance_m": round(km * 1000), "duration_s": seconds,
                             "_start": f"{day} {hour:02d}:{rng.randint(0, 59):02d}"})
        day += timedelta(days=1)
    return acts


def make_steps(rng: random.Random, today: date) -> dict[date, int]:
    steps, day = {}, FIRST_DAY
    while day <= today:
        base = 8500 * season(day) + (1500 if day.weekday() >= 5 else 0)
        steps[day] = max(1200, int(rng.gauss(base, 2600)))
        day += timedelta(days=1)
    # Today isn't over yet.
    steps[today] = int(steps[today] * 0.6)
    return steps


def make_recovery(rng: random.Random, start: date, today: date) -> list[dict]:
    rows, day = [], start
    while day <= today:
        sleep = max(4.5 * 3600, rng.gauss(7.2 * 3600, 2400))
        score = int(min(97, max(45, 40 + (sleep / 3600 - 4.5) * 12 + rng.gauss(0, 6))))
        rows.append({"date": day.isoformat(), "sleep_s": int(sleep // 60 * 60), "sleep_score": score,
                     "bb_high": int(min(100, max(35, score + rng.gauss(4, 7))))})
        day += timedelta(days=1)
    return rows


def week_rows(today: date, make) -> list[dict]:
    """One row per day this week; days after today stay empty."""
    rows = []
    for d in fs.week_dates(today):
        rows.append(make(date.fromisoformat(d)) if d <= today.isoformat() else {"date": d})
    return rows


def make_private(rng: random.Random, today: date, acts: list[dict]) -> dict:
    week = fs.week_dates(today)

    def hrv(d):
        night = int(rng.gauss(58, 6))
        return {"date": d.isoformat(), "last_night": night, "weekly_avg": int(rng.gauss(57, 2)),
                "status": "BALANCED" if night > 50 else "UNBALANCED", "normal_low": 49, "normal_high": 66}

    def stages(d):
        slept = int(max(5.2, rng.gauss(7.3, 0.6)) * 3600)
        deep, rem = int(slept * rng.uniform(0.15, 0.22)), int(slept * rng.uniform(0.18, 0.25))
        return {"date": d.isoformat(), "deep_s": deep, "rem_s": rem, "light_s": slept - deep - rem,
                "awake_s": rng.randint(5, 30) * 60, "slept_s": slept, "need_min": rng.choice([450, 465, 480, 495])}

    def stress(d):
        rest = rng.uniform(0.35, 0.5); low = rng.uniform(0.25, 0.35); med = rng.uniform(0.08, 0.15)
        high = max(0.02, 1 - rest - low - med); avg = int(18 + med * 120 + high * 160)
        return {"date": d.isoformat(), "avg": avg, "rest": round(rest, 3), "low": round(low, 3),
                "medium": round(med, 3), "high": round(high, 3),
                "rating": "calm" if avg < 26 else "balanced" if avg < 40 else "stressful"}

    def details(d):
        active = rng.randint(450, 1100)
        return {"date": d.isoformat(), "calories": 2050 + active, "active_calories": active,
                "floors": rng.randint(4, 22), "spo2": rng.randint(94, 98), "breaths": rng.randint(13, 16)}

    # This week's workouts, from the same invented activities as the public page.
    effects = ["AEROBIC_BASE", "TEMPO", "RECOVERY", "LACTATE_THRESHOLD", "VO2MAX"]
    workouts = []
    for a in acts:
        if a["date"] < week[0]:
            continue
        hard = a["type"] in ("running", "trail_running", "road_biking")
        zones = [rng.uniform(0.05, 0.15), rng.uniform(0.2, 0.4), rng.uniform(0.2, 0.4),
                 rng.uniform(0.05, 0.2) if hard else 0.03, rng.uniform(0, 0.08) if hard else 0]
        total = sum(zones)
        workouts.append({
            "start": a["_start"], "type": a["type"], "duration_s": a["duration_s"],
            "distance_km": round(a["distance_m"] / 1000, 2), "avg_hr": rng.randint(118, 158),
            "max_hr": rng.randint(160, 186), "calories": int(a["duration_s"] / 60 * rng.uniform(7, 12)),
            "training_load": rng.randint(30, 160) if hard else rng.randint(15, 60),
            "aerobic_effect": round(rng.uniform(2.0, 4.2) if hard else rng.uniform(1.0, 2.6), 1),
            "anaerobic_effect": round(rng.uniform(0, 2.5), 1),
            "effect_label": rng.choice(effects) if hard else "RECOVERY",
            "zones_s": [int(a["duration_s"] * z / total) for z in zones],
        })

    intensity_days = []
    for d in week:
        if d > today.isoformat():
            intensity_days.append({"date": d, "moderate": None, "vigorous": None})
        else:
            intensity_days.append({"date": d, "moderate": rng.randint(5, 45), "vigorous": rng.randint(0, 25)})

    weights, kg, day = [], 84.5, today - timedelta(days=360)
    while day <= today:
        if rng.random() < 0.35:
            kg += rng.gauss(-0.03, 0.35)
            weights.append({"date": day.isoformat(), "kg": round(kg, 1)})
        day += timedelta(days=1)

    resting, bpm = [], 52.0
    for i in range(30):
        bpm += rng.gauss(0, 0.8)
        resting.append({"date": (today - timedelta(days=29 - i)).isoformat(), "bpm": int(round(bpm))})

    return {
        "hrv_week": week_rows(today, hrv),
        "resting_hr": resting,
        "sleep_stages": week_rows(today, stages),
        "stress_week": week_rows(today, stress),
        "intensity_week": {"goal": 150, "days": intensity_days},
        "workouts_week": sorted(workouts, key=lambda w: w["start"]),
        "fitness_age": {"fitness_age": 31.4, "age": 38, "achievable": 28.9, "previous": 31.9},
        "daily_details": week_rows(today, details),
        "weight": {"entries": weights, "goal_kg": 80.0},
    }


def main() -> None:
    today = date.today()
    rng = random.Random(SEED)
    acts = make_activities(rng, today)
    steps = make_steps(rng, today)
    stats = fs.build_stats([{k: v for k, v in a.items() if k != "_start"} for a in acts], steps, today)

    ranges = fs.periods(today)
    goal_rng = random.Random(SEED + 1)
    stats["steps_week_days"] = [
        {"date": d, "steps": steps.get(date.fromisoformat(d)), "goal": 7500 + goal_rng.randint(0, 9) * 100}
        if d <= today.isoformat() else {"date": d, "steps": None, "goal": None}
        for d in fs.week_dates(today)
    ]
    stats["recovery_days"] = make_recovery(rng, min(ranges["week"][0], date(today.year, 1, 1)), today)
    stats["login"] = True     # show the "Logga in" button
    stats["demo"] = True      # the page says the numbers are made up
    stats["generated_at"] = datetime.now().astimezone().replace(hour=8, minute=0, second=0, microsecond=0).isoformat()

    private = make_private(rng, today, acts)
    private["generated_at"] = stats["generated_at"]

    (DOCS / "private").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(HERE / "web" / "index.html", DOCS / "index.html")
    shutil.copyfile(HERE / "web" / "index.html", DOCS / "private" / "index.html")
    (DOCS / "stats.json").write_text(json.dumps(stats, indent=1))
    (DOCS / "private" / "private.json").write_text(json.dumps(private, indent=1))
    (DOCS / ".nojekyll").write_text("")  # serve the files as they are
    print(f"Demo written to {DOCS} ({len(acts)} made-up activities since {FIRST_DAY})")


if __name__ == "__main__":
    main()
