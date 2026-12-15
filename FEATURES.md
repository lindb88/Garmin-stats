# Adding more features

This guide adds new sections to your training site, one feature at a time.
Every feature was tested against the sample responses from your Garmin
account that `explore.py` saved. Like the rest of the page, each feature comes
in Swedish and English and follows the SV/EN switch.

| # | Feature | Shows on | Personal health data |
|---|---------|----------|----------------------|
| 1 | [HRV this week](#1-hrv-this-week) | This week | Yes |
| 2 | [Resting heart rate, last 30 days](#2-resting-heart-rate-last-30-days) | This week and This month | Yes |
| 3 | [Sleep stages this week](#3-sleep-stages-this-week) | This week | Yes |
| 4 | [Stress this week](#4-stress-this-week) | This week | Yes |
| 5 | [Intensity minutes this week](#5-intensity-minutes-this-week) | This week | No |
| 6 | [Workouts this week](#6-workouts-this-week) | This week | No |
| 7 | [Strength training](#7-strength-training) | This month and This year | No |
| 8 | [Fitness age](#8-fitness-age) | This year | Yes |
| 9 | [More per day this week](#9-more-per-day-this-week) | This week | Yes |
| 10 | [Weight](#10-weight) | This month and This year | Yes |

At the end: [Password protection](#password-protection), and
[Writing your own feature](#writing-your-own-feature).

> **Your site is public.** Anyone with the link can see everything on it. The
> features marked "Yes" above put health data on the page. If you add them,
> consider [password protection](#password-protection) first.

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

## 1. HRV this week

Your overnight heart rate variability for each day this week, the 7-day average, Garmin's status (Balanced, Unbalanced, Low) and your normal range.

- **Shows on:** This week
- **Garmin data:** `/hrv-service/hrv/daily/{start}/{end}`, one request.
- **Personal health data:** Yes

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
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
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("hrv_week", fetch_hrv_week),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="hrvCard" style="margin-top:16px" hidden>
    <h2 data-i18n="hrv.title">HRV denna vecka</h2>
    <div style="overflow-x:auto"><table>
      <thead><tr><th data-i18n="day">Dag</th><th data-i18n="hrv.lastNight">Natten</th><th data-i18n="hrv.weekAvg">Snitt 7 d</th><th data-i18n="hrv.status">Status</th></tr></thead>
      <tbody id="hrvRows"></tbody>
    </table></div>
    <div class="cmp-note" id="hrvNote"></div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "hrv.title": "HRV denna vecka", "hrv.lastNight": "Natten", "hrv.weekAvg": "Snitt 7 d", "hrv.status": "Status",
        "hrv.range": "Ditt normalintervall är {low}–{high} ms (7-dagarssnitt). HRV mäts medan du sover.",
        "hrv.noRange": "HRV mäts medan du sover.",
        "hrvStatus.BALANCED": "Balanserad", "hrvStatus.UNBALANCED": "Obalanserad", "hrvStatus.LOW": "Låg", "hrvStatus.POOR": "Dålig" },
  en: { "hrv.title": "HRV this week", "hrv.lastNight": "Last night", "hrv.weekAvg": "7-day average", "hrv.status": "Status",
        "hrv.range": "Your normal range is {low}–{high} ms (7-day average). HRV is measured while you sleep.",
        "hrv.noRange": "HRV is measured while you sleep." },
});

function renderHrvWeek() {
  const days = stats.hrv_week || [];
  if (!showCard("hrvCard", period === "week" && days.length)) return;
  const today = stats.periods.week.end;
  document.getElementById("hrvRows").innerHTML = days.map(d => `
    <tr class="${d.date > today ? "future" : d.date === today ? "today" : ""}">
      <td>${dayLabel(d.date)}</td>
      <td>${d.last_night != null ? d.last_night + " ms" : DASH}</td>
      <td>${d.weekly_avg != null ? d.weekly_avg + " ms" : DASH}</td>
      <td>${d.status ? codeLabel("hrvStatus", d.status) : DASH}</td>
    </tr>`).join("");
  const latest = [...days].reverse().find(d => d.normal_low != null);
  document.getElementById("hrvNote").textContent = latest
    ? t("hrv.range", { low: latest.normal_low, high: latest.normal_high })
    : t("hrv.noRange");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderHrvWeek,
```

**Note:** HRV is only measured while you sleep with the watch on, so nights without data show a dash.

## 2. Resting heart rate, last 30 days

Your latest resting heart rate, the 7-day and 30-day averages, the lowest value, and a small chart with one dot per day.

- **Shows on:** This week and This month
- **Garmin data:** Garmin's daily summaries (`/usersummary-service/v2/dailysummaries`), shared with the stress, intensity minutes and "more per day" features, so adding several of them costs no extra requests.
- **Personal health data:** Yes

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
def fetch_resting_hr(session, today):
    """Resting heart rate for each of the last 30 days."""
    summaries = recent_daily_summaries(session, today)
    start = (today - timedelta(days=29)).isoformat()
    return [
        {"date": day, "bpm": (summaries[day].get("heartRate") or {}).get("restingValue")}
        for day in sorted(summaries) if day >= start
    ]
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("resting_hr", fetch_resting_hr),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card" id="restingHrCard" style="margin-top:16px" hidden>
    <h2 data-i18n="rhr.title">Vilopuls, senaste 30 dagarna</h2>
    <div class="steps-row" id="restingHrTiles"></div>
    <div id="restingHrChart" style="margin-top:16px"></div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "rhr.title": "Vilopuls, senaste 30 dagarna", "rhr.latest": "Senaste", "rhr.avg7": "7-dagarssnitt",
        "rhr.avg30": "30-dagarssnitt", "rhr.lowest": "Lägsta", "rhr.chart": "Vilopuls per dag" },
  en: { "rhr.title": "Resting heart rate, last 30 days", "rhr.latest": "Latest", "rhr.avg7": "7-day average",
        "rhr.avg30": "30-day average", "rhr.lowest": "Lowest", "rhr.chart": "Resting heart rate per day" },
});

function renderRestingHr() {
  const days = (stats.resting_hr || []).filter(d => d.bpm != null);
  if (!showCard("restingHrCard", (period === "week" || period === "month") && days.length > 0)) return;
  const values = days.map(d => d.bpm);
  const avg = Math.round(values.reduce((a, b) => a + b, 0) / values.length);
  const last7 = values.slice(-7);
  const avg7 = Math.round(last7.reduce((a, b) => a + b, 0) / last7.length);
  document.getElementById("restingHrTiles").innerHTML = [
    [t("rhr.latest"), values[values.length - 1]], [t("rhr.avg7"), avg7], [t("rhr.avg30"), avg],
    [t("rhr.lowest"), Math.min(...values)],
  ].map(([label, v]) => `<div class="tile"><div class="label">${label}</div><div class="value">${v}<small>bpm</small></div></div>`).join("");

  // Small line chart: one dot per day.
  const w = 600, h = 120, pad = 16;
  const lo = Math.min(...values) - 2, hi = Math.max(...values) + 2;
  const x = i => pad + i * (w - 2 * pad) / Math.max(1, days.length - 1);
  const y = v => h - pad - (v - lo) / (hi - lo) * (h - 2 * pad);
  const points = days.map((d, i) => `${x(i)},${y(d.bpm)}`).join(" ");
  document.getElementById("restingHrChart").innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;display:block" role="img" aria-label="${t("rhr.chart")}">
      <polyline points="${points}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linejoin="round"/>
      ${days.map((d, i) => `<circle cx="${x(i)}" cy="${y(d.bpm)}" r="4" fill="var(--accent)" stroke="var(--surface-1)" stroke-width="2"><title>${dayLabel(d.date)}: ${d.bpm} bpm</title></circle>`).join("")}
    </svg>`;
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderRestingHr,
```

**Note:** Hover over or tap a dot to see that day's value.

## 3. Sleep stages this week

For each night: a bar split into deep, REM, light and awake time, how long you slept, and Garmin's suggested sleep need for that night.

- **Shows on:** This week
- **Garmin data:** `/sleep-service/sleep/dailySleepSummariesByDate`, one request.
- **Personal health data:** Yes

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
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
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("sleep_stages", fetch_sleep_stages),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="sleepStagesCard" style="margin-top:16px" hidden>
    <h2 data-i18n="stages.title">Sömnfaser denna vecka</h2>
    <div style="overflow-x:auto"><table>
      <thead><tr><th data-i18n="stages.night">Natten före</th><th class="barcell" data-i18n="stages.stages">Faser</th><th data-i18n="stages.slept">Sov</th><th data-i18n="stages.need">Behov</th></tr></thead>
      <tbody id="sleepStagesRows"></tbody>
    </table></div>
    <div class="cmp-note">
      <span class="swatch" style="background:var(--run)"></span><span data-i18n="stages.deep">Djup</span>
      <span class="swatch" style="background:var(--accent)"></span><span data-i18n="stages.rem">REM</span>
      <span class="swatch" style="background:var(--walk)"></span><span data-i18n="stages.light">Lätt</span>
      <span class="swatch" style="background:var(--track)"></span><span data-i18n="stages.awake">Vaken</span>
      · <span data-i18n="stages.note">”Behov” är hur mycket sömn Garmin föreslog den natten.</span>
    </div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "stages.title": "Sömnfaser denna vecka", "stages.night": "Natten före", "stages.stages": "Faser",
        "stages.slept": "Sov", "stages.need": "Behov", "stages.deep": "Djup", "stages.rem": "REM",
        "stages.light": "Lätt", "stages.awake": "Vaken",
        "stages.note": "”Behov” är hur mycket sömn Garmin föreslog den natten." },
  en: { "stages.title": "Sleep stages this week", "stages.night": "Night before", "stages.stages": "Stages",
        "stages.slept": "Slept", "stages.need": "Need", "stages.deep": "Deep", "stages.rem": "REM",
        "stages.light": "Light", "stages.awake": "Awake",
        "stages.note": "\"Need\" is how much sleep Garmin suggested for that night." },
});

function renderSleepStages() {
  const days = stats.sleep_stages || [];
  if (!showCard("sleepStagesCard", period === "week" && days.length)) return;
  const today = stats.periods.week.end;
  document.getElementById("sleepStagesRows").innerHTML = days.map(d => {
    const has = d.slept_s != null;
    return `<tr class="${d.date > today ? "future" : d.date === today ? "today" : ""}">
      <td>${dayLabel(d.date)}</td>
      <td class="barcell">${has ? stackedBar([[d.deep_s, "var(--run)"], [d.rem_s, "var(--accent)"],
                                              [d.light_s, "var(--walk)"], [d.awake_s, "var(--track)"]]) : DASH}</td>
      <td>${has ? fmtShort(d.slept_s) : DASH}</td>
      <td>${d.need_min != null && has ? fmtShort(d.need_min * 60) : DASH}</td>
    </tr>`;
  }).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderSleepStages,
```

**Note:** Garmin's sleep need moves with your training, HRV and recent sleep, which is why it changes from night to night.

## 4. Stress this week

Your average stress level per day (0 to 100), a bar showing how the day split between rest and low, medium and high stress, and Garmin's rating.

- **Shows on:** This week
- **Garmin data:** Garmin's daily summaries (shared, see resting heart rate).
- **Personal health data:** Yes

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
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
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("stress_week", fetch_stress_week),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="stressCard" style="margin-top:16px" hidden>
    <h2 data-i18n="stress.title">Stress denna vecka</h2>
    <div style="overflow-x:auto"><table>
      <thead><tr><th data-i18n="day">Dag</th><th data-i18n="stress.avg">Snitt</th><th class="barcell" data-i18n="stress.split">Fördelning</th><th data-i18n="stress.rating">Bedömning</th></tr></thead>
      <tbody id="stressRows"></tbody>
    </table></div>
    <div class="cmp-note">
      <span class="swatch" style="background:var(--run)"></span><span data-i18n="stress.rest">Vila</span>
      <span class="swatch" style="background:var(--walk)"></span><span data-i18n="stress.low">Låg</span>
      <span class="swatch" style="background:var(--strength)"></span><span data-i18n="stress.medium">Medel</span>
      <span class="swatch" style="background:var(--bike)"></span><span data-i18n="stress.high">Hög</span>
      · <span data-i18n="stress.note">Garmins stressnivå går från 0 till 100.</span>
    </div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "stress.title": "Stress denna vecka", "stress.avg": "Snitt", "stress.split": "Fördelning",
        "stress.rating": "Bedömning", "stress.rest": "Vila", "stress.low": "Låg", "stress.medium": "Medel",
        "stress.high": "Hög", "stress.note": "Garmins stressnivå går från 0 till 100.",
        "stressRating.calm": "Lugn", "stressRating.balanced": "Balanserad", "stressRating.stressful": "Stressig",
        "stressRating.very_stressful": "Mycket stressig" },
  en: { "stress.title": "Stress this week", "stress.avg": "Average", "stress.split": "Day split",
        "stress.rating": "Rating", "stress.rest": "Rest", "stress.low": "Low", "stress.medium": "Medium",
        "stress.high": "High", "stress.note": "Garmin's stress level runs from 0 to 100." },
});

function renderStressWeek() {
  const days = stats.stress_week || [];
  if (!showCard("stressCard", period === "week" && days.length)) return;
  const today = stats.periods.week.end;
  document.getElementById("stressRows").innerHTML = days.map(d => `
    <tr class="${d.date > today ? "future" : d.date === today ? "today" : ""}">
      <td>${dayLabel(d.date)}</td>
      <td>${d.avg != null ? d.avg : DASH}</td>
      <td class="barcell">${d.avg != null ? stackedBar([[d.rest, "var(--run)"], [d.low, "var(--walk)"],
                                                        [d.medium, "var(--strength)"], [d.high, "var(--bike)"]]) : DASH}</td>
      <td>${d.rating ? codeLabel("stressRating", d.rating) : DASH}</td>
    </tr>`).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderStressWeek,
```

**Note:** Garmin rates stress from heart rate variability during the day, so exercise doesn't count as stress.

## 5. Intensity minutes this week

Your progress towards the weekly intensity minutes goal (150 by default), plus moderate and vigorous minutes per day.

- **Shows on:** This week
- **Garmin data:** Garmin's daily summaries (shared, see resting heart rate).
- **Personal health data:** No

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
def fetch_intensity_week(session, today):
    """Intensity minutes per day this week and the weekly goal."""
    summaries = recent_daily_summaries(session, today)
    days, goal = [], None
    for day in week_dates(today):
        im = (summaries.get(day) or {}).get("intensityMinutes") or {}
        goal = im.get("goal") or goal
        days.append({"date": day, "moderate": im.get("moderate"), "vigorous": im.get("vigorous")})
    return {"goal": goal, "days": days}
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("intensity_week", fetch_intensity_week),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="intensityCard" style="margin-top:16px" hidden>
    <h2 data-i18n="im.title">Intensitetsminuter denna vecka</h2>
    <div id="intensityTotal"></div>
    <div style="overflow-x:auto;margin-top:12px"><table>
      <thead><tr><th data-i18n="day">Dag</th><th data-i18n="im.moderate">Måttlig</th><th data-i18n="im.vigorous">Hög</th><th data-i18n="im.counts">Räknas som</th></tr></thead>
      <tbody id="intensityRows"></tbody>
    </table></div>
    <div class="cmp-note" data-i18n="im.note">Precis som hos Garmin räknas minuter med hög intensitet dubbelt mot veckomålet.</div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "im.title": "Intensitetsminuter denna vecka", "im.moderate": "Måttlig", "im.vigorous": "Hög",
        "im.counts": "Räknas som", "im.of": "av {goal} min", "im.reached": "Veckomålet nått ✓",
        "im.toGo": "{n} min kvar",
        "im.note": "Precis som hos Garmin räknas minuter med hög intensitet dubbelt mot veckomålet." },
  en: { "im.title": "Intensity minutes this week", "im.moderate": "Moderate", "im.vigorous": "Vigorous",
        "im.counts": "Counts as", "im.of": "of {goal} min", "im.reached": "Weekly goal reached ✓",
        "im.toGo": "{n} min to go",
        "im.note": "Like Garmin, vigorous minutes count double towards the weekly goal." },
});

function renderIntensityWeek() {
  const data = stats.intensity_week;
  if (!showCard("intensityCard", period === "week" && data && data.days)) return;
  const today = stats.periods.week.end;
  const counted = d => (d.moderate || 0) + 2 * (d.vigorous || 0);
  const total = data.days.reduce((a, d) => a + counted(d), 0);
  const goal = data.goal || 150;
  document.getElementById("intensityTotal").innerHTML = `
    <div class="tile"><div class="value">${total}<small>${t("im.of", { goal })}</small></div>
      <div class="bar" style="height:8px"><span style="left:0;width:${Math.min(100, total / goal * 100)}%"></span></div>
      <div class="sub" style="margin-top:6px">${total >= goal ? t("im.reached") : t("im.toGo", { n: goal - total })}</div></div>`;
  document.getElementById("intensityRows").innerHTML = data.days.map(d => {
    const future = d.date > today;
    return `<tr class="${future ? "future" : d.date === today ? "today" : ""}">
      <td>${dayLabel(d.date)}</td>
      <td>${future || d.moderate == null ? DASH : d.moderate + " min"}</td>
      <td>${future || d.vigorous == null ? DASH : d.vigorous + " min"}</td>
      <td>${future || d.moderate == null ? DASH : counted(d) + " min"}</td>
    </tr>`;
  }).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderIntensityWeek,
```

**Note:** Vigorous minutes count double, the same way Garmin counts them.

## 6. Workouts this week

Every workout this week with its average heart rate, training load and training effect, plus your total time in each heart rate zone.

- **Shows on:** This week
- **Garmin data:** `/activitylist-service/activities/search/activities` for this week, one request.
- **Personal health data:** No

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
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
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("workouts_week", fetch_workouts_week),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="workoutsCard" style="margin-top:16px" hidden>
    <h2 data-i18n="wo.title">Träningspass denna vecka</h2>
    <div style="overflow-x:auto"><table>
      <thead><tr><th data-i18n="wo.when">När</th><th data-i18n="activity">Aktivitet</th><th data-i18n="time">Tid</th><th class="hide-xs" data-i18n="wo.avgHr">Snittpuls</th><th class="hide-xs" data-i18n="wo.load">Belastning</th><th data-i18n="wo.effect">Effekt</th></tr></thead>
      <tbody id="workoutsRows"></tbody>
    </table></div>
    <h2 style="margin-top:20px" data-i18n="wo.zones">Tid i pulszoner</h2>
    <div id="workoutsZones"></div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "wo.title": "Träningspass denna vecka", "wo.when": "När", "wo.avgHr": "Snittpuls", "wo.load": "Belastning",
        "wo.effect": "Effekt", "wo.zones": "Tid i pulszoner", "wo.zone": "Zon {n}",
        "activityType.running": "Löpning", "activityType.trail_running": "Terränglöpning",
        "activityType.treadmill_running": "Löpband", "activityType.track_running": "Löpning på bana",
        "activityType.cycling": "Cykling", "activityType.road_biking": "Landsvägscykling",
        "activityType.mountain_biking": "Mountainbike", "activityType.indoor_cycling": "Inomhuscykling",
        "activityType.gravel_cycling": "Grusvägscykling", "activityType.walking": "Promenad",
        "activityType.hiking": "Vandring", "activityType.strength_training": "Styrketräning",
        "activityType.yoga": "Yoga", "activityType.lap_swimming": "Simning i bassäng",
        "activityType.open_water_swimming": "Simning i öppet vatten", "activityType.indoor_cardio": "Kondition inomhus",
        "activityType.hiit": "HIIT", "activityType.other": "Annat",
        "effect.RECOVERY": "Återhämtning", "effect.AEROBIC_BASE": "Aerob bas", "effect.TEMPO": "Tempo",
        "effect.LACTATE_THRESHOLD": "Mjölksyratröskel", "effect.VO2MAX": "VO2-max",
        "effect.ANAEROBIC_CAPACITY": "Anaerob kapacitet", "effect.SPRINT": "Sprint" },
  en: { "wo.title": "Workouts this week", "wo.when": "When", "wo.avgHr": "Avg HR", "wo.load": "Load",
        "wo.effect": "Effect", "wo.zones": "Time in heart rate zones", "wo.zone": "Zone {n}",
        "activityType.hiit": "HIIT", "effect.VO2MAX": "VO2 max" },
});

function renderWorkoutsWeek() {
  const workouts = stats.workouts_week || [];
  if (!showCard("workoutsCard", period === "week" && workouts.length)) return;
  document.getElementById("workoutsRows").innerHTML = workouts.map(w => {
    const when = new Date(w.start.replace(" ", "T"));
    const effect = w.aerobic_effect != null
      ? `${w.aerobic_effect.toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 })}<span class="qual">${w.effect_label && w.effect_label !== "UNKNOWN" ? codeLabel("effect", w.effect_label) : ""}</span>` : DASH;
    return `<tr>
      <td>${when.toLocaleDateString(locale(), { weekday: "short" })} <span class="qual">${when.toLocaleTimeString(locale(), { hour: "2-digit", minute: "2-digit" })}</span></td>
      <td>${codeLabel("activityType", w.type)}${w.distance_km ? ` <span class="qual">${nf.format(w.distance_km)} km</span>` : ""}</td>
      <td>${fmtShort(w.duration_s)}</td>
      <td class="hide-xs">${w.avg_hr != null ? Math.round(w.avg_hr) : DASH}</td>
      <td class="hide-xs">${w.training_load != null ? Math.round(w.training_load) : DASH}</td>
      <td>${effect}</td>
    </tr>`;
  }).join("");

  const zones = [0, 1, 2, 3, 4].map(i => workouts.reduce((a, w) => a + (w.zones_s[i] || 0), 0));
  const most = Math.max(...zones, 1);
  document.getElementById("workoutsZones").innerHTML = zones.map((s, i) => `
    <div style="display:flex;align-items:center;gap:10px;margin:6px 0">
      <span style="width:56px;color:var(--text-secondary);font-size:13px">${t("wo.zone", { n: i + 1 })}</span>
      <div class="bar" style="flex:1;margin:0;height:8px"><span style="left:0;width:${s / most * 100}%"></span></div>
      <span style="width:64px;text-align:right;font-variant-numeric:tabular-nums">${fmtShort(s)}</span>
    </div>`).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderWorkoutsWeek,
```

**Note:** On phones, the time of day, average heart rate and load columns are hidden to make room.

## 7. Strength training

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

## 8. Fitness age

Garmin's fitness age next to your actual age, and the fitness age Garmin says you could reach.

- **Shows on:** This year
- **Garmin data:** `/fitnessage-service/fitnessage/v2/{date}`, one request.
- **Personal health data:** Yes

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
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
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("fitness_age", fetch_fitness_age),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card" id="fitnessAgeCard" style="margin-top:16px" hidden>
    <h2 data-i18n="fa.title">Fitnessålder</h2>
    <div class="steps-row" id="fitnessAgeTiles"></div>
    <div class="cmp-note" data-i18n="fa.note">Garmin räknar ut den från din aktivitet, vilopuls och kroppsmått.</div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "fa.title": "Fitnessålder", "fa.fitness": "Fitnessålder", "fa.actual": "Verklig ålder",
        "fa.possible": "Möjlig fitnessålder", "fa.years": "år",
        "fa.note": "Garmin räknar ut den från din aktivitet, vilopuls och kroppsmått." },
  en: { "fa.title": "Fitness age", "fa.fitness": "Fitness age", "fa.actual": "Actual age",
        "fa.possible": "Possible fitness age", "fa.years": "years",
        "fa.note": "Garmin works this out from your activity, resting heart rate and body measurements." },
});

function renderFitnessAge() {
  const f = stats.fitness_age;
  if (!showCard("fitnessAgeCard", period === "year" && f && f.fitness_age != null)) return;
  const tiles = [[t("fa.fitness"), f.fitness_age], [t("fa.actual"), f.age], [t("fa.possible"), f.achievable]];
  document.getElementById("fitnessAgeTiles").innerHTML = tiles.filter(([, v]) => v != null).map(([label, v]) =>
    `<div class="tile"><div class="label">${label}</div><div class="value">${nf.format(v)}<small>${t("fa.years")}</small></div></div>`).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderFitnessAge,
```

**Note:** This shows your actual age on the page.

## 9. More per day this week

Calories burned (total and active), floors climbed, average blood oxygen (SpO2) and average breathing rate for each day.

- **Shows on:** This week
- **Garmin data:** Garmin's daily summaries (shared, see resting heart rate).
- **Personal health data:** Yes

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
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
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("daily_details", fetch_daily_details),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="dailyDetailsCard" style="margin-top:16px" hidden>
    <h2 data-i18n="dd.title">Mer per dag denna vecka</h2>
    <div style="overflow-x:auto"><table>
      <thead><tr><th data-i18n="day">Dag</th><th data-i18n="dd.calories">Kalorier</th><th class="hide-xs" data-i18n="dd.active">Aktiva</th><th data-i18n="dd.floors">Våningar</th><th>SpO2</th><th class="hide-xs" data-i18n="dd.breaths">Andetag/min</th></tr></thead>
      <tbody id="dailyDetailsRows"></tbody>
    </table></div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "dd.title": "Mer per dag denna vecka", "dd.calories": "Kalorier", "dd.active": "Aktiva",
        "dd.floors": "Våningar", "dd.breaths": "Andetag/min" },
  en: { "dd.title": "More per day this week", "dd.calories": "Calories", "dd.active": "Active",
        "dd.floors": "Floors", "dd.breaths": "Breaths/min" },
});

function renderDailyDetails() {
  const days = stats.daily_details || [];
  if (!showCard("dailyDetailsCard", period === "week" && days.length)) return;
  const today = stats.periods.week.end;
  const cell = (v, unit = "") => v != null ? nf0.format(v) + unit : DASH;
  document.getElementById("dailyDetailsRows").innerHTML = days.map(d => `
    <tr class="${d.date > today ? "future" : d.date === today ? "today" : ""}">
      <td>${dayLabel(d.date)}</td><td>${cell(d.calories)}</td><td class="hide-xs">${cell(d.active_calories)}</td>
      <td>${cell(d.floors)}</td><td>${cell(d.spo2, " %")}</td><td class="hide-xs">${cell(d.breaths)}</td>
    </tr>`).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderDailyDetails,
```

**Note:** On phones, the active calories and breathing columns are hidden to make room.

## 10. Weight

Your latest weight, the change over 30 and 90 days, your goal, and your last 8 weigh-ins.

- **Shows on:** This month and This year
- **Garmin data:** `/weight-service/weight/range/{start}/{end}` and `/goal-service/goal/user/effective/weightgoal/{start}/{end}`, two requests.
- **Personal health data:** Yes

**A.** In `fetch_stats.py`, paste this above `# <<< Paste feature functions above this line.`:

```python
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
```

Then add this line inside `EXTRA_FEATURES = [ ... ]`:

```python
    ("weight", fetch_weight),
```

**B.** In `web/index.html`, paste this above `<!-- <<< Paste feature sections (cards) above this line. See FEATURES.md. -->`:

```html
  <section class="card recovery" id="weightCard" style="margin-top:16px" hidden>
    <h2 data-i18n="wt.title">Vikt</h2>
    <div class="steps-row" id="weightTiles"></div>
    <div style="overflow-x:auto;margin-top:12px"><table>
      <thead><tr><th data-i18n="wt.date">Datum</th><th data-i18n="wt.weight">Vikt</th><th data-i18n="wt.change">Förändring</th></tr></thead>
      <tbody id="weightRows"></tbody>
    </table></div>
  </section>
```

**C.** In `web/index.html`, paste this above `// <<< Paste feature functions above this line.`:

```js
addText({
  sv: { "wt.title": "Vikt", "wt.latest": "Senaste", "wt.change30": "Förändring, 30 dagar",
        "wt.change90": "Förändring, 90 dagar", "wt.goal": "Mål", "wt.date": "Datum", "wt.weight": "Vikt",
        "wt.change": "Förändring" },
  en: { "wt.title": "Weight", "wt.latest": "Latest", "wt.change30": "Change, 30 days",
        "wt.change90": "Change, 90 days", "wt.goal": "Goal", "wt.date": "Date", "wt.weight": "Weight",
        "wt.change": "Change" },
});

function renderWeight() {
  const w = stats.weight;
  if (!showCard("weightCard", (period === "month" || period === "year") && w && w.entries.length)) return;
  const e = w.entries, latest = e[e.length - 1];
  const daysAgo = n => { const d = new Date(latest.date + "T12:00:00"); d.setDate(d.getDate() - n); return isoDate(d); };
  const before = n => [...e].reverse().find(x => x.date <= daysAgo(n));
  const diff = (to, from) => `${to.kg - from.kg >= 0 ? "+" : "−"}${nf.format(Math.abs(to.kg - from.kg))} kg`;
  const tiles = [[t("wt.latest"), `${nf.format(latest.kg)}<small>kg</small>`],
                 [t("wt.change30"), before(30) ? diff(latest, before(30)) : "–"],
                 [t("wt.change90"), before(90) ? diff(latest, before(90)) : "–"]];
  if (w.goal_kg) tiles.push([t("wt.goal"), `${nf.format(w.goal_kg)}<small>kg</small>`]);
  document.getElementById("weightTiles").innerHTML = tiles.map(([label, v]) =>
    `<div class="tile"><div class="label">${label}</div><div class="value" style="font-size:22px">${v}</div></div>`).join("");
  const rows = e.slice(-8).reverse();
  document.getElementById("weightRows").innerHTML = rows.map((x, i) => `
    <tr><td>${new Date(x.date + "T12:00:00").toLocaleDateString(locale(), { day: "numeric", month: "short", year: "numeric" })}</td>
      <td>${nf.format(x.kg)} kg</td><td>${rows[i + 1] ? diff(x, rows[i + 1]) : "–"}</td></tr>`).join("");
}
```

Then add this line inside `const EXTRA_RENDERERS = [ ... ];`:

```js
  renderWeight,
```

**Note:** Weigh-ins synced from other apps, such as MyFitnessPal, are included. "Change, 30 days" compares with your last weigh-in from at least 30 days before the latest one.

## Password protection

Use this to keep the site to yourself, or to the people you give the password
to. These steps are for Apache on Debian or Ubuntu, using the
`/etc/apache2/conf-available/garmin.conf` file from the setup.

1. Install the password tool and create a user. It asks you to choose a
   password. Replace `yourname` with any username you like.

   ```
   sudo apt install apache2-utils
   sudo htpasswd -c /etc/apache2/garmin.htpasswd yourname
   ```

   To add more people later, run the same command **without** `-c`.
   With `-c`, the file is replaced.

2. Open the site's Apache config:

   ```
   sudo nano /etc/apache2/conf-available/garmin.conf
   ```

   In the `<Directory /var/www/garmin>` block, replace the line
   `Require all granted` with:

   ```
       AuthType Basic
       AuthName "Training stats"
       AuthUserFile /etc/apache2/garmin.htpasswd
       Require valid-user
   ```

3. Check the config and reload Apache:

   ```
   sudo apache2ctl configtest && sudo systemctl reload apache2
   ```

   If you get "command not found", you probably became root with `su` instead
   of `su -`. Use `su -`, or type the full path: `/usr/sbin/apache2ctl`.

Your browser will now ask for the username and password.

**Use HTTPS if the site can be reached from the internet.** Without it, the
password is sent unencrypted. If you have a domain name pointing at the
server, you can set up a free certificate with:

```
sudo apt install certbot python3-certbot-apache
sudo certbot --apache
```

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
