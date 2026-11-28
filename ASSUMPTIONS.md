# Assumptions

The following assumptions define the current scope and operational boundaries of the system. These simplifications allow the platform to focus on core climate-adaptive planning functionality without over-engineering edge cases that are outside the current project scope.

---

## Scheduling

- The farming day begins at **5:00 AM** and ends at **7:00 PM** local time.
- Daily tasks are generated one day at a time.
- The weekly plan is a rolling 7-day window starting today.
  - The 5:00 AM daily update regenerates it every morning (today..today+6) from the unchanged seasonal plan, then applies the forecast.
  - The Monday 3:30 AM weekly plan job is still scheduled but now redundant: the daily update already rolls the plan every day.

---

## Farmer Behaviour

- The farmer always completes all assigned tasks.
- The farmer follows the generated plan; weather-driven changes are applied without asking for approval.
  - The exception is a sowing window that runs out: then the farmer decides (Sow anyway / Skip, both can be undone).
    General approval workflows for other changes are not implemented.

---

## Farm Conditions

- There is no crop damage, pest outbreak, weed growth, or disease event in the current system.
- Fertiliser management is not yet supported.
- Crops are always assumed to require irrigation regardless of environmental moisture conditions.
- Each field contains exactly one active crop at a time.
  - Intercropping and staggered crop rotation are not currently supported.
- Crop growth stages are updated manually.
  - The system does not automatically progress crops through lifecycle stages over time.
- Resource constraints are ignored.
  - Labour availability, water limitations, and equipment availability are not considered during planning.
- Tasks are treated as fully independent.
  - Delaying one task does not automatically shift downstream dependent tasks.

---

## Geographic Scope

- The system currently supports only:
  - Lahore
  - Karachi
  - Islamabad
- Users outside these cities are mapped to Lahore by default.
- All fields belonging to a farmer are assumed to exist within the same geographic region.
- Weather is region-based rather than coordinate-based.
  - Two farms within the same city receive identical weather conditions regardless of physical distance.

---

## Weather & Climate Scenarios

- Weather data is evaluated at daily resolution only.
  - Intra-day conditions such as morning dew, afternoon heat peaks, or overnight frost are not modelled.
- Weather changes can only delay tasks.
  - Tasks are never moved earlier than originally scheduled.
- The system currently supports exactly four weather-change scenarios:

| Scenario | Description |
|---|---|
| **A** | No weather change — no action required |
| **B** | Forecast changed, but no impact on planning or tasks |
| **C** | Forecast changed and impacts the weekly plan only |
| **D** | Forecast changed and impacts both the weekly plan and daily tasks |

### Heavy rain and the seed bed (placeholders until an agronomist validates them)

- **Seed bed after heavy rain (R1).** The fields' soil moisture is a stored reading that rain does not change. For the
  sowing-day check, a day with **≥ 20 mm** of forecast rain, and **one drying day** after it, count as a saturated seed
  bed (soil moisture > 60 %). The existing waterlogging rule then decides ("Waterlogged seed-beds cause seed rot …",
  delay sowing). The plan text says "soil moisture >60 % (seed bed after ≥20 mm rain)". 20 mm and the one drying day
  are placeholders (`RuleEngine.SEEDBED_RAIN_MM`, `SEEDBED_DRYING_DAYS`).
- **Rainfall rule on the weekly total (R2).** The rainfall bands (< 50 … > 300 mm) are seasonal amounts (e.g. maize
  "ideal 100–200 mm at sowing"). The weekly rules (dry week, irrigation adjustments) therefore compare the **forecast
  total of the visible days**, not one day's rain – still an approximation of a seasonal amount. The sowing-day check
  keeps per-day values (plus R1), so one rainy day does not block a whole week. The baseline pass at seeding is unchanged.
- Light showers (e.g. 8 mm and 4 mm) do not trigger R1; plans of users without heavy rain are unchanged.

---

## Demo Scenario: Pre-Sowing Decision

- **The rule base covers Kharif crops** (Maize, Rice, Cotton), which are sown roughly April–July.
  Outside that season (e.g. in November) no day is suitable for sowing them, which is the correct answer.
- **The demo runs on a simulated date in the Kharif season** (demo clock):
  - `DEMO_TODAY=YYYY-MM-DD` in the environment (e.g. `2027-05-05`) sets "today" for planning, weather,
    tasks, jobs and seeders. Empty or unset means the real date.
  - Timestamps (created at, job start/end) keep the real time.
  - The UI shows a banner such as "Demo date: 5 May 2027 (Kharif season)" when it is set.
- **Rabi crops** (wheat, chickpea) are a data addition for later: crop and rulebook values validated by an agronomist.
- The demo represents a farmer **planning to sow this week**, not a crop already in the ground.
  - Seeded sowing dates are set relative to today (today to today + 2), so they always fall inside the simulator's week.
  - The demo weather is realistic for early May in Punjab (hot, dry, long sunshine). Nothing in it is hand-picked
    for a crop.
  - **Starting state** (fresh start and "Reset demo"): user 1's forecast equals the baseline, so there is no
    forecast change and the plan is as planned (maize 6 May, cotton 7 May); today's and tomorrow's tasks exist.
  - **Weather Change Simulator scenarios** (dropdown; `app/services/demo_scenario_service.py`). Each writes the full
    7-day forecast for user 1's region (baseline + its days) and runs the complete daily update right away (plan,
    task sync with moves/cancellations, "Why" explanations, notifications, stale banner on insights), as if the
    forecast changed during the day after the 7 PM tasks existed. All changes come from the rules:
    - *Light showers (normal for May)* (expected change: typical early-May weather) – a western disturbance on 7–8 May (27.5–28 °C, 8 and 4 mm,
      5.5–6 h sun). Cotton moves 7 → 9 May (temperature 20–30 °C, sunlight 4–8 h), with harvest, irrigation start
      and fertilization; maize stays on 6 May. No task moves (plan tasks exist for today and tomorrow only).
    - *Heavy rain (unusual for May)* (unexpected change: heavy rain, unusual for early May) – thunderstorms with 38, 62 and 45 mm on 6–8 May
      (86–92 % humidity, 1.5–3 h sun, 25.5–27 °C). Waterlogged seed bed (heavy-rain rule above): maize 6 → 10 May,
      cotton 7 → 10 May, with cascades; the Sow Maize task moves to 10 May. A banner shows while it is active.
    - *Sowing window running out* – **changes the plan as well as the forecast** (said in the ⓘ text and the
      banner): cotton's planned sowing date becomes 24 April (not sown), so its window 24 Apr–8 May ends inside the
      forecast. The forecast: a slow western disturbance on 5–8 May (cloud, 2–6 mm showers, 27–28.5 °C, 4.5–6.5 h
      sun; within the usual range for May), hot and sunny again from 9 May. The unchanged rules leave no suitable
      day in the window (temperature 20–30 °C, sunlight 4–8 h) → "decision needed" and a "Decide: Cotton sowing"
      task. Maize stays on 6 May. The seeded "Sowing week ahead" note is removed (it would no longer be true).
      Running another scenario restores cotton's date (7 May), the note and removes a farmer decision made on the
      simulated plan; Reset demo reseeds everything.
  - The active scenario is kept in memory (one gunicorn worker); a restart reseeds, so it starts with none.
- The whole seasonal plan uses the growth stage **Sowing**, and so do user 1's crop records.
  - A crop has no planting date until its sowing task is completed; the completion sets the planting date (and the
    harvest date from the crop duration), un-completing clears it. Until then the pages show
    "Planned: <date> (weekly plan)" from the effective sowing date, or "Not Feasible".
  - Every seeded task fits a hot, dry early May and the plan (no tasks for Not Feasible or unsown crops).
  - The rulebook lookups and the seeded demo weather were designed for this stage (e.g. a cold spell → "delay sowing by 4 days").
- **Why not sowing dates in the past?** In real farming, sowing usually happened earlier, and that is valid.
  But a past sowing date combined with the fixed "Sowing" stage would be inconsistent, and sowing-stage rules
  (such as delaying sowing) have nothing to act on once sowing is over.
- **Intended future behaviour:**
  - The farmer enters the actual sowing date per field.
  - The growth stage advances automatically based on days since sowing.
  - The rules for the current stage apply, so mid-season weather triggers stage-specific changes
    (e.g. more irrigation during flowering in a heatwave).

---

## Planned vs Actual Dates (Plan Event Overrides)

- The **seasonal plan holds the planned dates** and is never changed by daily operations.
- **Actual dates** live in a separate layer, `PlanEventOverride`, one row per change of a one-time event
  (sowing, fertilization, harvesting, irrigation start):
  - `forecast_shift`: a forecast rule moved the event (e.g. "Sowing delayed by 4 days — unfavourable sunlight conditions").
    A sowing delay also moves harvest, irrigation start and fertilization by the same number of days.
  - `farmer_completed`: the farmer marked the sowing task done; the actual sowing date is the completion date, and
    harvest, irrigation start and fertilization move by the difference to the previous sowing date (the date the plan
    showed until then, which may already include a forecast shift).
    Un-completing the task removes these rows again.
- The weekly plan is built from **effective dates**: the latest override per event, otherwise the seasonal date.
  Irrigation repeats from the effective irrigation start until the effective harvest date.
- **The farmer beats the forecast:** once sowing is recorded as done, it is no longer an upcoming event and the
  forecast cannot shift it; a later forecast can still move harvest.
- Every override stores the day of the decision (`as_of_date`). When planning for a day, that day's own forecast
  decisions are recalculated, not re-applied, so running the daily update or the simulator twice gives the same result.
- Temporary adjustments (extra or removed irrigation sessions, "avoid this window") are **not** stored; they are
  recalculated every day from the forecast.
- **Extra irrigation sessions** (e.g. a dry week: rainfall <50 mm → "irrigation increase days") are only placed on
  free days from the effective irrigation start up to the day before the effective harvest, never before sowing.
  If no day of the plan window qualifies, the plan says so, e.g. "Dry week: no extra irrigation – irrigation starts
  13 May". Pre-sowing irrigation (rauni) is not modelled yet.
- **Sowing window:** each crop has a sowing window from the planned (seasonal) sowing date to
  planned + `MAX_SOWING_DELAY_DAYS` (14 days, a **placeholder until validated by an agronomist**).
  - Every day the plan picks the **first suitable day** in the window within the visible forecast (today..today+6):
    a day where none of the crop's sowing-stage rules (temperature, humidity, sunlight, rainfall, soil moisture, pH)
    says "delay sowing" or "avoid". Rules don't add up — a day is suitable or not.
  - It is recalculated from scratch every day, so sowing can move **earlier** again when the forecast improves,
    but never before the planned date and never before today.
  - No suitable day in the forecast: sowing is provisionally the first window day after the forecast, with
    "No suitable sowing day in the forecast – re-checked daily".
  - **No suitable day left in the window** (the window end is in the forecast and no remaining day is suitable):
    sowing is **not** scheduled on an unsuitable day. The crop shows "No suitable sowing day left in the sowing
    window – decision needed" with the same options as overdue; it is re-checked daily until the window ends.
  - Harvest, irrigation start and fertilization follow the effective sowing date. A completed sowing (farmer) is never
    moved.
- **Sowing overdue → human decision:** when the window has passed and sowing was not completed, the crop stays in the
  weekly plan as "Sowing overdue – decision needed" (no sowing, irrigation or fertilization events) with the options:
  sow anyway with precautions, switch to a short-duration variety, switch crop, or skip the season. The system does
  not choose. **One notification per crop** (decision needed or overdue, whichever comes first) is sent **on the day it
  happens**, also on days without a plan impact.
- **Decision task:** while a crop is "decision needed" or overdue, the plan task sync keeps one task
  "Decide: <crop> sowing – <field>" (critical, due today, category plan, type `decision`) next to the deactivated
  "Sow" task. Its description gives the window, the unsuitable days with the rules' reasons, the options and what
  completing it means (the decision is made; the sowing is still recorded via the sowing task). It closes, with the
  reason in its history, when a suitable day appears ("Sow" task back) or sowing is recorded as done; it is reopened
  rather than duplicated, and not re-created once the farmer has completed it.
- **AI recommendation** (`decision_recommendation_service.py`): the code collects the facts – window, unsuitable
  days, forecast by day with the rules' sowing check, verdict, sowing-to-harvest days from the plan, the first
  suitable day after the window and the harvest date it gives, the four options. One batched AI call (minimal
  thinking) recommends one option with a 2–3 sentence reason; the behaviour guidance is in the facts block. Shown as
  "Recommendation – the decision is yours" on the task's detail view and after the decision notification's text.
  - Per-option facts, only from app data: *sow anyway* – the first suitable day, days after the window end, the
    harvest date it gives and whether it falls within the crop type's harvest months (`crop_type_timeline` in the
    rule base); *short-duration variety* – "needs different seed; the app has no variety data, so the effect on
    harvest is not modelled"; *switch crop* – "needs a new seasonal plan entry; not modelled"; *skip this season* –
    "no <crop> this season on <field>". Guidance: prefer the option the facts support most directly; the original
    planned harvest date is not a target unless the facts say why; no claimed effect for options that are not
    modelled. Scenario 3 with the fallback model: "sow anyway" (9 May, harvest about 9 Oct, within Sep–Oct).
  - Checked before it is shown: the shared AI-text guard (drafts, crops, tone, dates only from the facts), a known
    option, 2–3 sentences, **every number must appear in the facts**, no agronomic claim words (yield, pests,
    germination, fertiliser, …) or variety names that are not in the facts.
  - No answer or a rejected answer: no recommendation – the options only ("No AI recommendation – choose one of the
    options"). After a simulator run it is written in the background; at the daily update in the same step.
  - AI unavailable (HTTP 503/429 or a timeout on the primary model is retried on `GOOGLE_AI_FALLBACK_MODEL`; both
    failing): the recommendation is left open, not marked final. The background run retries once about 20 s later
    (skipped when a newer run or Reset started), and opening the Decide task's details asks again (one call at a
    time per task, at most once a minute). A rejected answer and the placeholder provider stay "options only".
- **The farmer's answer** (buttons on the decision task, in-page confirmation, no browser dialogs):
  - *Sow anyway*: `farmer_planned` overrides (sowing on the first suitable day in the forecast – the same fact the
    recommendation gets, e.g. 9 May – or tomorrow when the forecast has none, said in the confirmation; + cascaded
    harvest, irrigation start, fertilization). They win over every `forecast_shift` (the daily re-plan never moves
    the date) and lose to `farmer_completed`; no rule changes. "Sow <crop>" is created for that date, with a note
    when this is against the AI recommendation; completing it records the actual sowing date as usual.
  - The harvest card shows "<crop>: sowing decision pending" / "skipped this season" instead of a harvest date.
  - *Skip this season*: `seasonal_plan_entry.skipped_on` (nullable column, added at startup like the other added
    columns) – no plan events or tasks for the crop; the weekly plan shows "Skipped by the farmer".
    The crop's preparation tasks are cancelled too: the seeded seedbed and "Check soil before sowing" tasks are
    linked to their crop's plan entry (`seasonal_plan_entry_id`, set by crop + field after the plan is built,
    never by title); Skip deactivates the open ones with the history note "Cancelled: crop skipped this season",
    and Undo reactivates exactly those (a task cancelled or completed separately stays as it is); so does a
    scenario change in the simulator, which already clears a skip made in scenario 3. The weather
    rules for non-plan tasks only touch active tasks, so they never move or reopen a cancelled one. The chatbot
    is told which preparation tasks were cancelled because the crop is skipped.
  - The Crops and Fields pages show the plan status on the crop/field card, read from the plan (the crop record
    is not changed): "Skipped this season", "Sowing decision pending" or "Sowing planned: <date> (your decision)".
  - Both close (complete) the decision task with the reason in its history. **Undo** on the weekly plan page removes
    the `farmer_planned` overrides / clears `skipped_on` and reopens the decision task; refused once sowing is
    recorded as done.
  - "Switch to a short-duration variety" and "switch crop" stay text options in the recommendation (no seed or crop
    change is modelled).
- **The daily update always applies the forecast to the weekly plan** (sowing window, actual dates) and then syncs the
  plan tasks (below). Their only AI call is one batched explanation call when plan tasks were created, moved or
  reactivated (0 calls when nothing changed); their only notification is the sowing decision above. Other
  notifications, weather-rule task updates and AI summaries only follow on days with a plan impact (plus the existing
  weather-only notification on "change without impact" days).
- A same-day rebuild without the forecast (weekly job, app restart) shows that day's plan without its forecast
  decisions until the next daily update or simulator run.
- **Demo:** overrides are deleted together with the seasonal plans when the app restarts and reseeds (`run.py`),
  so actual dates do not survive a restart.

---

## Season Lifecycle (next step)

- A seasonal plan covers **one growing cycle**: from its first sowing to its last harvest.
- **Today** a seasonal plan is generated only at app start (seed data) and has no end: it stays active after its last
  harvest, and nothing prepares the next season.
- **Planned next:**
  - each seasonal plan gets a season name with a start and end (e.g. "Kharif 2027", first sowing → last harvest);
  - the plan completes automatically after the last **effective** harvest (actual dates, incl. farmer completions);
  - 4–6 weeks before the next sowing window, a notification asks the farmer which crops to plan for that season.
  - This needs **Rabi crops** (wheat, chickpea) in the rule base first; today it covers Kharif crops only.
- Season months (`SEASON_MONTHS`): Summer Apr–Jun, Rainy Jul–Sep, Fall Oct–Nov (Rabi sowing; the rule base scores
  Rabi best in Fall), Winter Dec–Mar. Every month belongs to exactly one season (`Test_Runs/test_season_months.py`).

---

## Tasks from the Weekly Plan

- **Plan tasks** (`task_category = "plan"`) are created from the weekly plan's events: sowing, irrigation,
  fertilization and harvesting, e.g. "Sow Cotton – The Reservoir".
- **The rules decide the task and its date; the AI only explains it.**
  - The description is deterministic: the plan event plus the rule behind it (sowing window text, "Extra session:
    Dry week: rainfall <50 mm forecast", "Moved from 1 Jun: …" for a rule-shifted fertilization or harvest).
  - The "Why this task" explanation (`ai_explanation`) is written by the AI from the rule facts only (event, crop,
    field, due date, rule text, extra/regular session, the forecast for that day): 1–2 sentences, no other date than
    the due date, no new advice. An explanation that names another date is dropped and logged.
  - When: only for plan tasks that were created, moved or reactivated, in **one batched call per user and run**
    (fast provider, minimal thinking), limited to 8 s. On a failure or timeout the explanation stays empty and the
    task is created as usual; the next run fills it in (pending plan tasks without an explanation, max 10 per
    batch). Without a model (placeholder AI) a fixed text from the rule facts is used.
  - The 7 PM job creates tomorrow's tasks; every daily update (and the Weather Change Simulator) also creates any
    missing tasks for today and tomorrow.
  - A task is linked to its seasonal plan entry, and to a crop + field only when exactly one active crop on an active
    field matches the entry (crop, soil type, water source); otherwise it is created unlinked with a warning.
  - No task for a "Not Feasible" entry or for a sowing that is already recorded as done; never duplicated.
- **Plan tasks follow the plan** after every re-plan:
  - Sowing, fertilization and harvest have one task per entry: when the plan moves the event, the task's due date
    moves; when the event leaves the 7-day window (e.g. no suitable sowing day, decision needed) the task is
    deactivated; when it comes back, the same task is reactivated with the new date. A missed fertilization or
    harvest task (due date passed) is left as it is.
  - **Irrigation tasks are never moved**: an irrigation change is handled as deactivate (dropped date) + create (new
    date), matched by entry, type and date. A date that comes back reactivates its task.
  - Completed tasks are never changed.
- **The weekly plan owns a plan task's due date, type and category**: the API ignores changes to them and the edit form
  shows them read-only ("Set by the weekly plan"). Completing, notes, title, priority and description stay editable.
- Weather-rule task updates (impact-on-tasks days) skip plan tasks (the plan already contains the weather's effect) and
  leave unaffected tasks' priority alone.
- Every task change is recorded in the task's history with the (demo) date (`changed_on`); change notifications report
  only the changes of that day.
- **A deactivated task is "Cancelled", not something to do:** it is left out of every pending list and count (tasks,
  crop and field pages and cards, dashboard) and of the chatbot / AI task context. The "all tasks" view shows it greyed
  out as "Cancelled" with the reason from its history. Completed tasks stay as they are.
- The chatbot, AI and notification context only contain the current user's tasks, fields and crops.

---

## Chatbot

- The chatbot answers from the farm's own data: every question gets the plan (today's date, each crop's field,
  sowing date and reason, irrigation start, fertilization and harvest dates, Not Feasible crops) and the same 7-day
  forecast the weekly plan uses. The plan's dates are authoritative.
- **Open sowing decisions in the chat**: planting, task and general questions get a "SOWING DECISION NEEDED" block
  (window, the open Decide task, the options, the stored recommendation, "the farmer decides; sowing is on hold, not
  cancelled"); the plan line gives no event dates for such a crop; the forecast block's task changes say "on hold –
  sowing decision needed" for a Sow task put on hold; the rule-based answer starts with the decision.
- **Core summary** in every chatbot context (`context_builder._fetch_core`, ≤ 400 characters, no AI): the active
  scenario, the sowing status per crop (planned / moved / sow anyway / decision needed / overdue / sown / skipped /
  not feasible) and today's and tomorrow's pending tasks, highest priority first ("+N more" when cut). It comes
  right after the farmer's name, so the budget cut never drops it; the context budgets are unchanged.
- **Hybrid intent** (`hybrid_intent.py`): whole-word keywords first (English and some Roman Urdu). Explicit general
  questions (health, price, risk, problem, spray, inspection, plan change, …) and short follow-ups ("And maize?")
  count as a keyword match. Only when nothing matched, or the keyword result is uncertain (confidence < 0.5), one
  `complete_intent` call on the fast provider picks one of the 10 labels (temperature 0, minimal thinking, a 3 s
  deadline for the primary and the fallback model together); an invalid label, an error or a timeout gives GENERAL.
  No embeddings. The 40 existing eval questions never trigger it; 8 eval questions the keywords miss (paraphrases,
  typos, Roman Urdu) do. Real run (fallback model set): 4 of 8 recovered in each of two runs – every label the
  model returned was right; the misses were 503s / timeouts inside the 3 s; added latency only on those questions
  (mean about 2 s, at most 3.1 s).
- Web search only for general questions that are not about the farm (e.g. a seed price), with a 3 s limit.
- The last 6 messages of the conversation are passed as history.
- An unusable AI answer (empty, a template, an echo) is retried once; then a rule-based answer is shown.
- **Rule-based answer** (both models down; `fallback_answer.py`, no AI): sowing questions get, per crop, the sowing
  status and date from the plan – a moved sowing as from → to with its reason (the plan's adjustment text, or in the
  heavy-rain scenario the rain days, amounts and the waterlogging rule); task questions get today's and tomorrow's
  tasks in priority order; anything else gets "I can't reach the AI right now; here's what your plan says." with the
  forecast verdict, sowing status and tasks. Not Feasible crops are named as such, never as active. Every answer
  ends with "The plan re-checks the forecast every morning; the decision is yours."
- **Forecast change vs. the app's climate normal** (`forecast_vs_normal_service`, no AI): when the forecast differs
  from the baseline weather, every question gets a block with the changed days (forecast vs. expected before), the
  7-day forecast against the app's normal for the month (region climate profile), a verdict, today's plan changes
  with the rule reasons (rulebook reasoning texts of the factors that made the skipped sowing days unsuitable) and
  today's task moves/cancellations. Verdict (placeholder thresholds): **unusual** when the 7-day rain is more than
  2× the month's normal rain and at least 20 mm, or the average temperature is 7 °C or more from the month's normal
  mean; otherwise **typical for the season**. Prompt rules: explain from the forecast, the normal and the rule reasons;
  say typical or unusual and compare "with the app's normal for <month>"; "less predictable" is allowed, but no
  statistics or climate-change figures that are not in the data; the farmer decides, the plan re-checks the forecast
  every morning. The climate profiles are approximate monthly values in the app, not an official climatology.
  The answer guidance is in the block itself (data, not only the system prompt): a typical verdict is phrased as
  "within the usual range for early May" (never "than normal"); the unusual block says how to handle doubt
  (first: forecasts can be wrong, so the plan re-checks every morning and moves sowing back earlier if the rain does
  not come; then: unusual for May; the forecast for their area vs. the app's normal; the risk from the rule, e.g.
  seed rot in waterlogged soil; the decision is the farmer's); skipped days read "Unsuitable on 6–9 May because: …"; the block
  ends with "The plan re-checks the forecast every morning; the decision stays with the farmer."
- **Chat latency limit:** a chat answer gets one Gemma attempt that must start answering within 8 s (also on a
  503/429), then the fallback model with the rest of the 15 s budget (about 14.5 s after a fast 503, about 7 s after a
  Gemma timeout), then the rule-based answer – about 15 s at most. The "unusable answer" retry is one quick call on
  the fallback model, only with ≥ 4 s left and never after a fallback timeout. Background calls (notifications, insights,
  "Why" texts) keep their own limits.
- Evaluation: `Test_Runs/chatbot_eval.py` (28 questions incl. 3 Roman Urdu, expected facts and "must not say" checks).

---

## Task insights and farm report (grounded AI)

- **Signals first, no AI:** `insight_signals_service` turns the farm's data into evidence-backed signals, each with
  an id (S1…) and its sources (task ids, plan events, forecast days, fields): deadlines (an event in 1–2 days + the
  tasks due before it), dependencies (a critical/high field task + a sowing or first irrigation on that field in 3–6
  days), weather windows (rain ≥ 2 mm, average ≥ 36 °C – the thresholds the forecast summary already uses; a dry week
  only when the plan's rainfall rule says so), plan changes (planned vs effective date with the reason and what moved
  with it, sown, decision needed / overdue, Not Feasible), load (high/critical tasks per day, overdue) and field status
  (bare vs sown, scores in words). No new agronomic thresholds.
- **One AI call per button:** "Task insights" (tasks page) and the farm report (dashboard sparkle / "Farm report").
  Opening a stored result never calls the AI. Gemma via Google AI with minimal thinking and temperature 0.1.
- **The AI connects, it does not decide:** it may only connect the given signals, every insight cites signal ids,
  it recommends ("I'd recommend…") and never moves dates or creates tasks.
- **Validation in code** drops an insight with no or unknown evidence, a date not in the signals it cites, "I
  understand / I know / you must", first-person changes ("I've moved…") or leaves/stems on a bare field. The priority
  order is limited to real tasks due today/tomorrow; a farm-report section with a date not in the data falls back to
  its rule text. If the AI fails, times out or returns no JSON, a rule-based **basic summary** is shown (labelled).
- **Staleness:** each result stores the signals and a fingerprint of the demo date, the tasks and the plan. When they
  change the page says "Your farm changed since this report – regenerate?" – no automatic AI call. "What changed" in
  the farm report is a diff of the stored signals, computed in code.
- **Limits:** the validator is strict – an insight that names a date from a signal it did not cite is dropped even if
  the date is right. Google AI sometimes answers HTTP 503 ("high demand") or very slowly; without an answer the page
  shows the basic summary.
- **Fallback model (optional):** `GOOGLE_AI_FALLBACK_MODEL` (e.g. `gemini-3.1-flash-lite`). When the main Gemma model
  answers HTTP 503/429 or times out, the same request is sent once to the fallback model (direct, chat, JSON and
  streaming calls) before giving up; with a fallback set, a 503 goes straight to it instead of retrying the busy model.
  The log says which model answered, and stored insights / reports record it ("… (fallback)"). The fallback is not a
  Gemma model, so answers can differ in style; it is only used when Gemma is unavailable. Empty = no fallback.
- Evaluation: `Test_Runs/insights_eval.py` (real AI, demo date: 3× task insights, 1× farm report, the four expected
  links, dropped items, "must not say" checks, latency); placeholder tests `Test_Runs/test_insight_signals.py`,
  `test_insight_reports.py`, `test_task_insights.py`, `test_farm_report.py`.
- **"Recommended order"** (sort option on the to-do list): today's and tomorrow's tasks in the order of the stored
  task insights when they are fresh, each with its one-line reason; when the farm has changed since (or there are no
  insights) the rule-based order – due date (overdue counts as today), then priority – with the rules' reasons. The
  other tasks follow by due date and priority. No AI call; priorities are never changed.
- **Browser storage** (theme, language, the chat's active conversation, the change pop-ups seen): every access is in
  try/catch, so a browser that blocks site data still gets working pages (the choices are just not remembered).

---

## Live Demo (Render)

- There is no login. To keep the public demo safe, the admin tools are **off unless `DEMO_ADMIN_ENABLED=true`**
  (unset on Render): Flask-Admin (`/admin`), "Refresh Data" (wipes and reseeds the database) and the AI prompt test
  page (`/test/ai`). Locally, `.env` sets `DEMO_ADMIN_ENABLED=true`.
- The Weather Change Simulator stays public (it is the demo). Each run makes an AI call, so one user can run it at most
  every `SIMULATOR_COOLDOWN_SECONDS` (default 30); a click inside the cooldown gets "Simulator just ran – try again in
  N s" (HTTP 429). The cooldown is kept in memory, which works because the app runs one gunicorn worker.
- **Reset demo** (button next to the simulator, `POST /mytasks/<id>/reset-demo`) is public too, unlike Refresh Data:
  it puts the farm back to the fresh-start state (reseed of the demo tables + the calm startup forecast, no AI, no
  notifications), so the scenarios can be run again. It never touches vocabulary or rulebook tables. One reset per
  60 s for the whole app (HTTP 429 with "try again in N s"); the confirmation is in the page (no browser popup).
  Everyone using the live demo at that moment sees the reset (one shared demo farm).
- **Update lock:** a simulator run and a reset never run at the same time (another tab or another visitor gets
  HTTP 409 "Another update is running – try again in a moment"). A simulator run locks its farm; a reset reseeds every
  farm, so it starts only when no farm is busy. The lock is checked before the cooldown (a refused click does not use
  it up) and released when the update is done; the AI texts that follow in the background are not part of it. In the
  page, both buttons and the scenario dropdown are disabled until the in-place refresh is done. Like the cooldown, the
  lock is kept in memory (one gunicorn worker); with several workers both move to a shared store such as Redis.
- **Rate limit after a simulator click:** the daily update itself makes several AI calls (change notifications,
  "Why" explanations), so a chatbot question right after a click may hit Google's rate limit (HTTP 429) for Gemma.
  `GOOGLE_AI_FALLBACK_MODEL` (set on Render) answers in that case; without it the chatbot shows its rule-based answer.
- `GET /health` returns "ok" for an uptime ping that keeps the free Render instance awake.
- **Keep-alive:** the free Render instance sleeps after 15 minutes without requests (the next request then waits for a
  cold start, which also reseeds the demo). The GitHub Actions workflow `.github/workflows/keep-alive.yml` pings
  `/health` every 10 minutes to keep it awake.
  - GitHub may delay scheduled runs (often by several minutes under load), so the instance can still fall asleep now
    and then.
  - GitHub disables scheduled workflows after 60 days without repository activity; re-enable it under
    Actions → Keep alive.
- `SECRET_KEY` should be set on Render (the app has no sessions yet, so the default is not a risk today).

---

## System Behaviour

- All background jobs are assumed to succeed successfully.
- Retry mechanisms and failure recovery workflows are not currently implemented.
- Change-history requests always return summarised reports for the selected date range.

---

# Known Limitations

---

## Simulated Weather Data

Weather forecasts are currently generated using hardcoded monthly climate profiles rather than a live weather API.

The system simulates realistic climate conditions for the supported regions, but the forecasts are not:
- real-time
- location-accurate
- day-accurate

Future versions will integrate live weather providers such as:
- OpenWeatherMap
- Pakistan Meteorological Department APIs

**Known issue (not fixed):** the seeded *baseline* weather for users 2 (Sindh) and 3 (Islamabad) has 55–62 mm of rain
**per day** while their forecast is a dry heatwave. That looks like monthly amounts stored as daily values. It only
affects those users' seeded baseline (and the "expected before" values the chatbot sees for them); user 1's demo
weather and both simulator scenarios are realistic daily values. The heavy-rain weekly-total rule (R2) is applied to
the forecast pass only, so this baseline does not change their plans.

---

## Geographic Scope — Pakistan Only

The rule base, climate profiles, and agricultural thresholds are calibrated specifically for Pakistani farming conditions.

The current implementation is not intended to generalise globally without:
- regional climate tuning
- updated agricultural rule sets
- localisation adjustments

---

## Wind Speed — Tracked but Not Used

Wind speed data is stored in the system but is not currently used in:
- planning
- risk analysis
- recommendation generation

As a result, the platform does not yet respond to:
- high-wind irrigation inefficiencies
- spraying risks
- wind-induced crop stress

---

## Task Scheduling — Date-Level Only

Tasks are scheduled by date only, not by time-of-day.

This limits the system’s ability to optimise work around:
- peak daytime heat
- ideal irrigation timing
- temperature-sensitive operations

---

## Google AI — HTTP 500 Error

Occasionally, calls to the Gemma model (`gemma-4-26b-a4b-it`) may return HTTP 500 errors.

This is a server-side issue related to the current early-access release of the Gemma 4 Mixture-of-Experts model and its streaming endpoint stability.

The system already handles this gracefully:
- failed streaming requests automatically fall back to standard non-streaming `generateContent` calls
- chatbot functionality continues normally
- responses simply appear all at once instead of streaming token-by-token

Potential long-term fixes include:
- waiting for Google to stabilise the streaming endpoint
- switching permanently to non-streaming responses

---

# Future Work

The following improvements and extensions are planned for future development iterations.

---

## Planning & Intelligence

- Allow farmers to regenerate weekly plans based on unfinished tasks.
- Support advancing tasks earlier when weather conditions require it (sowing already can, within its window).
- Allow farmers to:
  - reject
  - negotiate
  - modify
  proposed plan changes.
- Expand change-history tracking into a complete time-series intelligence system.
- Build full audit trails for all planning modifications.

---

## Weather & Climate Intelligence

- Integrate live weather APIs for real-time forecasting.
- Add intra-day weather awareness for:
  - heat-sensitive scheduling
  - optimal irrigation timing
  - safer field operations
- Expand geographic support beyond the current three cities.
- Add wind-speed-aware planning and risk analysis.

---

## Farm Management

- Add full crop growth management including:
  - irrigation scheduling
  - pest management
  - weed control
  - fertilisation
- Add fertiliser and pesticide modules.
- Add advanced soil metrics:
  - pH
  - salinity (EC)
  - sulphur
  - nutrient tracking
- Add environmental irrigation-need checks.
- Build a standardised crop-health classification system.
- Add AI-powered pest detection using image analysis.
- Add crop variety and seed recommendation workflows.
- Expand crop support coverage.

---

## Owners, Helpers and Access (README: "Who it helps")

- Logins and roles: owner vs. helper. The helper ticks off tasks; the owner makes the hard decisions (decision tasks,
  Sow anyway / Skip this season).
- How-to guidance per task, step by step, for a helper who is not a farming expert.
- Proof of work: who ticked a task and when, optionally with a photo.
- SMS and push notifications in Urdu.
- An icon-first or voice mode for farmers and helpers with low literacy.

---

## Planning & Task Intelligence

- Automatically advance crop growth stages over time: derive the current stage from the actual sowing date plus
  crop-specific stage durations (rule data with a source), with farmer correction, so flowering rules apply during
  flowering.
- Introduce task dependency chains. Preparation tasks (seedbed, soil check) are linked to their crop's plan entry
  but do not move when sowing moves; with dependencies they would follow the sowing date (e.g. seedbed 1 day
  before sowing).
- Standard preparation steps (seedbed, pre-sowing irrigation/rauni, soil check) generated by the rules as plan
  events, linked to the crop, with validated lead times, so they move and cancel with sowing (task dependencies).
  Today they're seeded demo tasks.
- AI-suggested tasks: the AI may propose a task from the chat or the insights (e.g. "my field has a hard crust" →
  "Break the crust before sowing"), shown as [Add task] / [No thanks]; it never adds tasks silently. Accepted
  suggestions become normal tasks linked to the field and crop.
- Model resource constraints including:
  - labour
  - water
  - equipment
- Capacity-aware day plan: when critical tasks exceed the farmer's labour for a day, recommend specific tasks to
  postpone, with reasons; the farmer confirms. Priorities stay unchanged (order ≠ importance).
- Support multi-region farms with field-specific weather planning.
- Refine the sowing-day check:
  - hard vs. soft constraints ("avoid" / "significant delay" block; "minimal delay" is a penalty)
  - day scores from the rule scores, with a cost for waiting
  - field factors (pH, soil moisture) as preparation tasks instead of daily vetoes
  - finer per-crop thresholds instead of shared bands
- Generalise the sowing window into an event window for every one-time event: fertilization (first day without
  heavy rain that day or the next, so fertilizer isn't washed away) and harvest (first dry day around maturity),
  with window lengths from validated rule data and "decision needed" when a window runs out. Today fertilization
  and harvest still use "delay by N days" rules, which can add up and never move earlier.
- Farmer-chosen sowing date: let the farmer pick any day, including one the rules rate unsuitable, with a warning
  that shows why (e.g. temperature and sunlight vs. what the crop prefers) and the first suitable day; store it as
  `farmer_planned` and cascade from it. The system informs, the farmer decides.
- After a farmer-chosen date, the forecast never moves it. If an earlier suitable day appears inside the window,
  suggest it instead of overriding: a notification with [Move to <day>] / [Keep <date>], remembering "keep" so the
  farmer isn't asked again.
- Season lifecycle: a plan ends after the last harvest; the farmer is prompted to plan the next season 4–6 weeks
  before its sowing window (needs Rabi crops).
- Add pre-sowing irrigation (rauni) as its own planned event, with rule data.
- Simplify the risk statuses (IMPACT_PLAN / IMPACT_TASKS) into one severity used for notification urgency, and run
  the weather rules for today's non-plan tasks as a normal pipeline step.

---

## Rules & Customisation

- Allow farmers to define custom operational rules.
- Add automated rule-engine update workflows.
- Migrate the intelligence layer toward a RAG (Retrieval-Augmented Generation) architecture for richer contextual agricultural reasoning:
  a knowledge base of validated agronomy guides with citations, replacing general web search for farming questions.
- Record provenance per rule (source, validation status); have an agronomist validate the placeholder thresholds
  (14-day sowing window, 20 mm saturation, one drying day).
- Add Rabi crops (wheat, chickpea) as rule data.

---

## UI & User Experience

- Make the interface significantly more reactive and real-time.
- Ensure plans, alerts, and tasks update instantly without manual refreshes.
- Sow anyway / Skip on the crops and fields pages still reload the page; use the in-place refresh there too.
- Refresh task insights and the farm report lazily: regenerate once when a stale page is opened, debounced, and only
  for meaningful changes.

---

## Notifications & Communication

- Add:
  - SMS notifications
  - email notifications
  - push notifications
- Build job execution audit trails for debugging and operational transparency.

---

## Automation & Background Jobs

- Add:
  - retry logic
  - fallback mechanisms
  - job-failure recovery
- Automatically register crops after sowing completion.
- Add frontend crop management workflows.
- Automatically refresh weather datasets periodically whenever internet connectivity is available.
- Merge the three scheduled jobs into one idempotent pipeline, run twice a day in the farm's timezone (evening for
  tomorrow's tasks; a pre-dawn re-check that notifies only on changes).
- Move the scheduler out of the web process (cron service or worker); at scale, a queue with parallel per-farm workers.
- Use one database transaction per farm update.

---

## Chatbot & Intent Classification

- Improve multi-intent understanding.
- Improve conversational context retention across messages.
- Enhance context extraction for agricultural conversations.
- Pass each rule's agronomic reason into the "Why" explanations.
- Collect real farmers' questions (with consent) and add them to the eval.

---

## Disaster Management

- Add disaster-management workflows tied to crop growth stages.
- Allow farmers to report abnormal crop development.
- Build AI-assisted diagnosis workflows that analyse:
  - historical tasks
  - crop stages
  - environmental conditions
  - operational history

to identify potential causes and recommend corrective actions.

---

## AI quality

- Keep an inventory of every user-facing AI output, all routed through the shared guard.
- Persistent data and login (today every restart reseeds the demo).
