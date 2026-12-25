# Adding more features

This guide adds more sections to the logged-in part of your site
(`/private/`, set up with `setup-login.sh`). Features only show there: their
data goes into `private/private.json`, behind the login, never into the
public `stats.json`.

These are already built in: HRV, resting heart rate, sleep stages, stress,
intensity minutes, workouts this week (heart rate zones, training load and
effect), fitness age, calories/floors/SpO2/breathing, and weight. This guide
has the one that isn't, strength training, and explains how to write your
own. Every feature was tested against the sample responses from your Garmin
account that `explore.py` saved, and comes in Swedish and English.

| # | Feature | Shows on | Personal health data |
|---|---------|----------|----------------------|
| 1 | [Strength training](#1-strength-training) | This month and This year | No |

At the end: [Writing your own feature](#writing-your-own-feature).

> Features need the login: until `setup-login.sh` has run, no feature data
> is fetched at all.

## How adding a feature works

Do this once per feature. It takes a few minutes.

**Edit the files in your unzipped `garmin-stats` folder,** not the copies in
`/opt/garmin-stats` or `/var/www/garmin`. The installer copies from the
unzipped folder, so changes made directly to the installed copies would be
overwritten the next time you run it.

Each feature has three pieces of code. Each one goes just **above** a
marker line that starts with `<<<`:

| Piece | File | Paste it above this line | Then add it to this list |
|-------|------|--------------------------|--------------------------|
| A. Fetches the data | `fetch_stats.py` | `# <<< Paste feature functions above this line.` | `EXTRA_FEATURES` |
| B. The section on the page | `web/index.html` | `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->` | – |
| C. Fills in the section | `web/index.html` | `// <<< Paste feature functions above this line.` | `EXTRA_RENDERERS` |

Sections show up on the page in the order you add them.

When you've pasted all three pieces, install the change and fetch new data:

```
cd ~/garmin-stats    # your unzipped folder
bash install.sh          # press Enter at each question; your settings are kept
/opt/garmin-stats/update.sh
```

Reload the page. If a feature can't get its data, the update prints
`Feature ... failed and was skipped` and carries on, and that section stays
hidden. The rest of the site keeps working.

**Tips**

- Python cares about indentation. Paste piece A starting at the very left of
  the line, with no spaces in front of `def`.
- In both lists, every line ends with a comma.
- To remove a feature, delete its line from `EXTRA_FEATURES` and from
  `EXTRA_RENDERERS`. Deleting the pasted code is optional.
- To check the Python file for typos before installing, run
  `python3 -m py_compile fetch_stats.py`. No output means it's fine.
- To change a text, edit it in the `addText({ sv: {...}, en: {...} })` block
  at the top of piece C. Change it in both languages. The Swedish text in
  piece B is only shown for a moment while the page loads.

## 1. Strength training

Your best weight for each exercise this year and your latest one, total volume (weight × reps) per week for the last 8 weeks, and your 5 latest strength workouts.

- **Shows on:** This month and This year
- **Garmin data:** `/activitylist-service/activities/search/activities` filtered to strength training this year, usually one request.
- **Personal health data:** No

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
def fetch_strength(session, today):
    """Strength workouts this year: best lift per exercise, recent workouts and weekly volume.
    Garmin gives weights in grams; they're converted to kg here."""
    start = date(today.year, 1, 1).isoformat()
    activities, offset = [], 0
    while True:
        page = api_get(session, ACTIVITIES_PATH, {
            "start": offset, "limit": 100, "startDate": start, "endDate": today.isoformat(),
            "activityType": "strength_training"}) or []
        activities += page
        if len(page) < 100:
            break
        offset += 100
        time.sleep(0.2)

    workouts = []
    for a in activities:
        if (a.get("activityType") or {}).get("typeKey") != "strength_training":
            continue
        sets = [s for s in a.get("summarizedExerciseSets") or [] if isinstance(s, dict)]
        workouts.append({
            "date": str(a.get("startTimeLocal") or "")[:10],
            "duration_s": int(a.get("duration") or 0),
            "sets": a.get("totalSets") or sum(s.get("sets") or 0 for s in sets),
            "reps": a.get("totalReps") or sum(s.get("reps") or 0 for s in sets),
            "volume_kg": round(sum(s.get("volume") or 0 for s in sets) / 1000),
            "exercises": [{
                "name": s.get("category") or "UNKNOWN",
                "sets": s.get("sets"),
                "reps": s.get("reps"),
                "max_kg": round((s.get("maxWeight") or 0) / 1000, 1),
            } for s in sets],
        })
    workouts.sort(key=lambda w: w["date"])

    best = {}
    for w in workouts:
        for e in w["exercises"]:
            if e["name"] == "UNKNOWN" or not e["max_kg"]:
                continue
            b = best.setdefault(e["name"], {"name": e["name"], "best_kg": 0, "best_date": None,
                                            "latest_kg": None, "latest_date": None})
            if e["max_kg"] >= b["best_kg"]:
                b["best_kg"], b["best_date"] = e["max_kg"], w["date"]
            b["latest_kg"], b["latest_date"] = e["max_kg"], w["date"]

    weekly = {}
    for w in workouts:
        d = date.fromisoformat(w["date"])
        monday = (d - timedelta(days=d.weekday())).isoformat()
        weekly[monday] = weekly.get(monday, 0) + w["volume_kg"]
    this_monday = today - timedelta(days=today.weekday())
    last_weeks = [(this_monday - timedelta(weeks=i)).isoformat() for i in range(7, -1, -1)]

    return {
        "best_lifts": sorted(best.values(), key=lambda b: -b["best_kg"]),
        "recent": workouts[-5:][::-1],
        "weekly_volume": [{"week": wk, "volume_kg": weekly.get(wk, 0)} for wk in last_weeks],
        "count_this_year": len(workouts),
    }
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("strength", fetch_strength),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="strengthCard" style="margin-top:16px" hidden>
    <h2 data-i18n="st.title">Styrketräning i år</h2>
    <div style="overflow-x:auto"><table>
      <thead><tr><th data-i18n="st.exercise">Övning</th><th data-i18n="st.best">Bästa</th><th data-i18n="st.latest">Senaste</th></tr></thead>
      <tbody id="strengthBest"></tbody>
    </table></div>
    <h2 style="margin-top:20px" data-i18n="st.volumeTitle">Volym per vecka (vikt × reps)</h2>
    <div id="strengthVolume"></div>
    <h2 style="margin-top:20px" data-i18n="st.recentTitle">Senaste passen</h2>
    <div style="overflow-x:auto"><table>
      <thead><tr><th data-i18n="st.date">Datum</th><th data-i18n="st.sets">Set</th><th data-i18n="st.reps">Reps</th><th data-i18n="st.volume">Volym</th><th data-i18n="time">Tid</th></tr></thead>
      <tbody id="strengthRecent"></tbody>
    </table></div>
    <div class="cmp-note" data-i18n="st.note">Vikterna kommer från de set du loggar på klockan. Övningar som Garmin inte kände igen visas inte under ”Bästa”.</div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "st.title": "Styrketräning i år", "st.exercise": "Övning", "st.best": "Bästa", "st.latest": "Senaste",
        "st.volumeTitle": "Volym per vecka (vikt × reps)", "st.recentTitle": "Senaste passen", "st.date": "Datum",
        "st.sets": "Set", "st.reps": "Reps", "st.volume": "Volym",
        "st.note": "Vikterna kommer från de set du loggar på klockan. Övningar som Garmin inte kände igen visas inte under ”Bästa”.",
        "exercise.BENCH_PRESS": "Bänkpress", "exercise.SQUAT": "Knäböj", "exercise.DEADLIFT": "Marklyft",
        "exercise.PULL_UP": "Chins", "exercise.PUSH_UP": "Armhävningar", "exercise.SHOULDER_PRESS": "Axelpress",
        "exercise.LATERAL_RAISE": "Sidolyft", "exercise.ROW": "Rodd", "exercise.CURL": "Bicepscurl",
        "exercise.TRICEPS_EXTENSION": "Triceps", "exercise.LUNGE": "Utfall", "exercise.PLANK": "Plankan",
        "exercise.SIT_UP": "Situps", "exercise.CRUNCH": "Crunches", "exercise.CALF_RAISE": "Tåhävningar",
        "exercise.HIP_RAISE": "Höftlyft", "exercise.LEG_CURL": "Lårcurl", "exercise.FLYE": "Flyes",
        "exercise.SHRUG": "Shrugs", "exercise.HYPEREXTENSION": "Rygglyft", "exercise.CORE": "Bål",
        "exercise.CARDIO": "Kondition", "exercise.LEG_RAISE": "Benlyft", "exercise.CHOP": "Vedhuggaren" },
  en: { "st.title": "Strength training this year", "st.exercise": "Exercise", "st.best": "Best", "st.latest": "Latest",
        "st.volumeTitle": "Volume per week (weight × reps)", "st.recentTitle": "Latest workouts", "st.date": "Date",
        "st.sets": "Sets", "st.reps": "Reps", "st.volume": "Volume",
        "st.note": "Weights come from the sets you log on your watch. Exercises Garmin couldn't recognise are left out of \"Best\"." },
});

function renderStrength() {
  const s = stats.strength;
  if (!showCard("strengthCard", (period === "year" || period === "month") && s && s.count_this_year)) return;
  const shortDate = iso => iso ? new Date(iso + "T12:00:00").toLocaleDateString(locale(), { day: "numeric", month: "short" }) : "";
  document.getElementById("strengthBest").innerHTML = s.best_lifts.slice(0, 8).map(b => `
    <tr><td>${codeLabel("exercise", b.name)}</td>
      <td>${nf.format(b.best_kg)} kg <span class="qual">${shortDate(b.best_date)}</span></td>
      <td>${nf.format(b.latest_kg)} kg <span class="qual">${shortDate(b.latest_date)}</span></td></tr>`).join("")
    || `<tr><td colspan="3">${DASH}</td></tr>`;

  const most = Math.max(...s.weekly_volume.map(w => w.volume_kg), 1);
  document.getElementById("strengthVolume").innerHTML = s.weekly_volume.map(w => `
    <div style="display:flex;align-items:center;gap:10px;margin:6px 0">
      <span style="width:64px;color:var(--text-secondary);font-size:13px">${shortDate(w.week)}</span>
      <div class="bar" style="flex:1;margin:0;height:8px"><span style="left:0;width:${w.volume_kg / most * 100}%"></span></div>
      <span style="width:80px;text-align:right;font-variant-numeric:tabular-nums">${nf0.format(w.volume_kg)} kg</span>
    </div>`).join("");

  document.getElementById("strengthRecent").innerHTML = s.recent.map(w => `
    <tr><td>${shortDate(w.date)}</td><td>${w.sets}</td><td>${w.reps}</td>
      <td>${nf0.format(w.volume_kg)} kg</td><td>${fmtShort(w.duration_s)}</td></tr>`).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderStrength,
```

**Note:** The weights come from the sets you log on the watch. Exercises Garmin couldn't recognise are counted in volume but left out of the best lifts.

## Writing your own feature

Every feature follows the same pattern, so you can build new ones from the
data `explore.py` found.

- **A. The fetch function** gets `(session, today)` and returns plain data:
  numbers, text, lists and dicts. It is saved in `stats.json` under the name
  you give it in `EXTRA_FEATURES`. These helpers are available:
  - `api_get(session, path, params)` calls Garmin. It retries automatically
    if Garmin is busy.
  - `recent_daily_summaries(session, today)` returns Garmin's full daily
    summary for the last 35 days, keyed by date. It is fetched only once per
    update, however many features use it. It includes steps, calories,
    heart rate, stress, Body Battery, intensity minutes, SpO2 and breathing.
  - `week_dates(today)` returns this week's dates, Monday to Sunday.
  - `number(value)` returns a number, or `None` if the value is missing.
- **B. The section** is plain HTML. Give it an `id` and the `hidden`
  attribute, so it stays hidden until it has data.
- **C. The render function** reads `stats.<name>` and fills in the section.
  It runs every time you switch tabs or language; the current tab is in
  `period` (`"week"`, `"month"`, `"year"` or `"all"`). These helpers are
  available:
  - `addText({ sv: {...}, en: {...} })` adds your texts in both languages.
    Put it at the top of piece C. Give each text a key, such as
    `"myfeature.title"`.
  - `t("myfeature.title")` gives the text in the current language. In
    piece B, `data-i18n="myfeature.title"` on an element does the same.
    Values can be inserted, as in `t("im.toGo", { n: 12 })` with the text
    `"{n} min kvar"`.
  - `codeLabel("group", code)` translates a Garmin code such as
    `"BALANCED"`, if you added `"group.BALANCED"` with `addText`.
    Otherwise it shows the code made readable.
  - `locale()` gives `"sv-SE"` or `"en-GB"`, for dates:
    `date.toLocaleDateString(locale(), ...)`.
  - `showCard(id, condition)` shows the section only when the condition is
    true, and returns that result.
  - `dayLabel("2026-12-14")` gives "mån 14" in Swedish, "Mon 14" in English.
  - `prettyName("BENCH_PRESS")` gives "Bench press".
  - `nf` and `nf0` format numbers for the current language, with one or
    no decimals: `nf.format(21.5)` gives "21,5" in Swedish.
  - `fmtDuration(seconds)` and `fmtShort(seconds)` give "1 h 31 min" and
    "1h 31m".
  - `stackedBar([[value, color], ...])` draws a split bar.
  - `DASH` is the grey dash used for missing values.

To see what Garmin returns for an endpoint, run
`/opt/garmin-stats/update.sh --debug`. It saves sample responses to
`/opt/garmin-stats/debug_responses.json`. You can also look at the
`explore_results.json` file from `explore.py`.
