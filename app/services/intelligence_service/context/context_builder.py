"""
Intent-aware context builder for the farm chatbot.

build_chatbot_context(user_id, intent_result) -> dict

Instead of fetching ALL farm data and passing it to Gemma (which wastes tokens
and degrades answer quality), this module fetches ONLY the data sources that
are relevant to the farmer's intent.

Architecture:
  IntentResult.primary → ContextSpec → selective DB fetches → flat context dict

The context dict is consumed by components.py to render the prompt block.
The dashboard pipeline continues to use ContextAggregationService (full fetch).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field as dc_field
from datetime import date

from app.services.intelligence_service.intent.intent_classifier import FarmIntent, IntentResult
from app.utils import clock

logger = logging.getLogger(__name__)


@dataclass
class ContextSpec:
    """Declares which data sources a given intent requires."""
    needs_fields:   bool              = False
    needs_crops:    bool              = True   # always cheap
    needs_tasks:    bool              = False
    task_types:     frozenset[str]    = dc_field(default_factory=frozenset)
    needs_weather:  bool              = True
    forecast_days:  int               = 2
    needs_alerts:   bool              = False
    needs_rules:    bool              = False
    needs_climate:  bool              = False
    needs_seasonal: bool              = False
    max_tasks:      int               = 6
    max_fields:     int               = 4
    max_crops:      int               = 4


# ── Per-intent context specs ───────────────────────────────────────────────────

_SPECS: dict[FarmIntent, ContextSpec] = {
    FarmIntent.IRRIGATION: ContextSpec(
        needs_fields=True,
        needs_crops=True,
        needs_tasks=True,   task_types=frozenset({"irrigation"}),
        needs_weather=True, forecast_days=3,
        needs_alerts=True,
        needs_rules=True,
        max_tasks=5,
    ),
    FarmIntent.WEATHER: ContextSpec(
        needs_fields=False,
        needs_crops=True,
        needs_tasks=False,
        needs_weather=True, forecast_days=7,
        needs_alerts=False,
        needs_rules=False,
        needs_climate=True,
        max_crops=3,
    ),
    FarmIntent.HARVEST: ContextSpec(
        needs_fields=False,
        needs_crops=True,
        needs_tasks=True,   task_types=frozenset({"harvesting", "general"}),
        needs_weather=True, forecast_days=4,
        needs_alerts=False,
        needs_rules=False,
        needs_climate=True,
        needs_seasonal=True,
        max_tasks=4,
    ),
    FarmIntent.FERTILIZATION: ContextSpec(
        needs_fields=False,
        needs_crops=True,
        needs_tasks=True,   task_types=frozenset({"fertilization", "fertilizing"}),
        needs_weather=True, forecast_days=2,
        needs_alerts=False,
        needs_rules=True,
        max_tasks=4,
    ),
    FarmIntent.SOIL: ContextSpec(
        needs_fields=True,
        needs_crops=True,
        needs_tasks=False,
        needs_weather=False,
        needs_alerts=False,
        needs_rules=True,
        max_fields=4,
    ),
    FarmIntent.TASK: ContextSpec(
        needs_fields=False,
        needs_crops=False,
        needs_tasks=True,
        needs_weather=True, forecast_days=2,
        needs_alerts=False,
        needs_rules=False,
        max_tasks=8,
    ),
    FarmIntent.ALERT: ContextSpec(
        needs_fields=True,
        needs_crops=True,
        needs_tasks=True,   task_types=frozenset({"inspection", "general"}),
        needs_weather=True, forecast_days=2,
        needs_alerts=True,
        needs_rules=True,
        max_tasks=4,
    ),
    FarmIntent.PLANTING: ContextSpec(
        needs_fields=True,
        needs_crops=True,
        needs_tasks=False,
        needs_weather=True, forecast_days=7,
        needs_alerts=False,
        needs_rules=True,
        needs_climate=True,
        needs_seasonal=True,
        max_fields=4,
        max_crops=6,
    ),
    FarmIntent.GENERAL: ContextSpec(
        needs_fields=True,
        needs_crops=True,
        needs_tasks=True,
        needs_weather=True, forecast_days=3,
        needs_alerts=True,
        needs_rules=False,
        max_tasks=5,
        max_crops=4,
    ),
    FarmIntent.GREETING: ContextSpec(
        needs_crops=False,
        needs_weather=False,
    ),
}


# ── Public entry points ────────────────────────────────────────────────────────

def build_notification_context(user_id: int) -> dict:
    """
    Minimal context for the notification / alert pipeline.

    Fetches only what alert detection and the AI explanation prompt actually need:
      - farmer_name  → personalises the AI explanation
      - weather      → temperature + rainfall thresholds for alert detection
      - fields       → health_status for field-level alerts
      - crops        → crop_name_id, growth_stage_id, moisture_level for rulebook lookups
      - rules        → rulebook text injected into the AI explanation prompt

    Does NOT fetch: tasks, climate, seasonal plan, weekly plan, existing alerts.
    Returns a dict that is compatible with both _detect_from_context() (expects
    farm.active_crops_data / farm.active_fields_data) and build_alerts_batch_explanation_prompt()
    (expects farmer_name, weather, rules).
    """
    ctx: dict = {"user_id": user_id}      # the AI text guard checks crops per user

    ctx["farmer_name"] = _safe("farmer_name", _fetch_farmer_name, user_id)
    ctx["weather"]     = _safe("weather", _fetch_weather, user_id) or {}

    fields = _safe("fields", _fetch_fields, user_id) or []
    crops  = _safe("crops",  _fetch_crops, user_id)  or []

    # Keep the nested structure that _detect_from_context() expects
    ctx["farm"] = {
        "active_fields_data": fields,
        "active_crops_data":  crops,
    }

    # Rules only for the crops we have (for the AI explanation)
    ctx["rules"] = _safe("rules", _fetch_rules, crops, ctx["weather"]) or ""

    return ctx


def build_chatbot_context(user_id: int, intent_result: IntentResult) -> dict:
    """
    Fetch only the data sources needed for this intent combination.
    Returns a flat dict consumed by components.py renderers.
    """
    spec  = _merge_specs(intent_result)
    today = clock.today()
    ctx: dict = {}

    ctx["farmer_name"] = _safe("farmer_name", _fetch_farmer_name, user_id)
    ctx["intent"]      = intent_result.primary.value
    # Core summary for every question: scenario, sowing status per crop, today's/tomorrow's tasks.
    ctx["core"]        = _safe("core", _fetch_core, user_id) or ""
    # Open sowing decisions (decision needed / overdue): status, the "Decide" task, the options
    # and the stored recommendation – for planting, task and general questions.
    if intent_result.primary in (FarmIntent.PLANTING, FarmIntent.TASK, FarmIntent.GENERAL) or \
            any(i in (FarmIntent.PLANTING, FarmIntent.TASK) for i in intent_result.secondary):
        ctx["decisions"] = _safe("decisions", fetch_decisions, user_id) or []
    # The farm's plan (dates, sowing status, Not Feasible crops) for every question.
    ctx["plan"]        = _safe("plan", _fetch_plan, user_id) or {}
    # Forecast change vs. the app's climate normal (typical / unusual), for every question.
    ctx["forecast_vs_normal"] = _safe("forecast_vs_normal", _fetch_forecast_vs_normal, user_id)

    if spec.needs_weather:
        weather = _safe("weather", _fetch_weather, user_id) or {}
        if "forecast" in weather:
            weather = dict(weather)
            weather["forecast"] = weather["forecast"][: spec.forecast_days]
        ctx["weather"] = weather

    if spec.needs_fields:
        ctx["fields"] = (_safe("fields", _fetch_fields, user_id) or [])[: spec.max_fields]

    if spec.needs_crops:
        ctx["crops"] = (_safe("crops", _fetch_crops, user_id) or [])[: spec.max_crops]

    if spec.needs_tasks:
        ctx["tasks"] = _safe(
            "tasks", _fetch_tasks, today, spec.task_types, user_id
        ) or {}

    if spec.needs_alerts:
        raw_fields = _safe("fields_raw", _fetch_fields_raw, user_id) or []
        ctx["alerts"] = (_safe("alerts", _fetch_alerts, raw_fields) or [])[:5]

    if spec.needs_rules:
        crops   = ctx.get("crops") or []
        weather = ctx.get("weather") or {}
        ctx["rules"] = _safe("rules", _fetch_rules, crops, weather) or ""

    if spec.needs_climate:
        ctx["climate"] = _safe("climate", _fetch_climate, user_id) or {}

    if spec.needs_seasonal:
        ctx["seasonal_plan"] = _safe("seasonal", _fetch_seasonal, user_id) or {}

    return ctx


# ── Spec merging ───────────────────────────────────────────────────────────────

def _merge_specs(intent_result: IntentResult) -> ContextSpec:
    """
    Merge primary + secondary intent specs.
    Booleans are OR'd; numeric limits take the maximum.
    """
    base = _SPECS.get(intent_result.primary, _SPECS[FarmIntent.GENERAL])
    if not intent_result.secondary:
        return base

    merged = ContextSpec(
        needs_fields=base.needs_fields,
        needs_crops=base.needs_crops,
        needs_tasks=base.needs_tasks,
        task_types=base.task_types,
        needs_weather=base.needs_weather,
        forecast_days=base.forecast_days,
        needs_alerts=base.needs_alerts,
        needs_rules=base.needs_rules,
        needs_climate=base.needs_climate,
        needs_seasonal=base.needs_seasonal,
        max_tasks=base.max_tasks,
        max_fields=base.max_fields,
        max_crops=base.max_crops,
    )
    for intent in intent_result.secondary:
        s = _SPECS.get(intent, _SPECS[FarmIntent.GENERAL])
        merged.needs_fields   = merged.needs_fields   or s.needs_fields
        merged.needs_crops    = merged.needs_crops    or s.needs_crops
        merged.needs_tasks    = merged.needs_tasks    or s.needs_tasks
        merged.task_types     = merged.task_types     | s.task_types
        merged.needs_weather  = merged.needs_weather  or s.needs_weather
        merged.forecast_days  = max(merged.forecast_days, s.forecast_days)
        merged.needs_alerts   = merged.needs_alerts   or s.needs_alerts
        merged.needs_rules    = merged.needs_rules    or s.needs_rules
        merged.needs_climate  = merged.needs_climate  or s.needs_climate
        merged.needs_seasonal = merged.needs_seasonal or s.needs_seasonal
        merged.max_tasks      = max(merged.max_tasks, s.max_tasks)
        merged.max_fields     = max(merged.max_fields, s.max_fields)
        merged.max_crops      = max(merged.max_crops, s.max_crops)

    return merged


# ── Safe wrapper ───────────────────────────────────────────────────────────────

def _safe(name: str, fn, *args):
    try:
        return fn(*args)
    except Exception as exc:
        logger.warning("context_builder[%s]: %s", name, exc)
        return None


# ── Data fetchers ──────────────────────────────────────────────────────────────

def _fetch_farmer_name(user_id: int) -> str:
    from app.services.domain_service.user_service import UserService
    user = UserService.get_user_by_id(user_id)
    return (user.name or "Farmer") if user else "Farmer"


def _fetch_weather(user_id: int) -> dict:
    from app.services.weather_service.forecast_service import ForecastService
    return ForecastService.get_current_summary(user_id) or {}


def _active_fields_of(user_id: int) -> list:
    from app.repositories.field_repository import FieldRepository
    return [f for f in FieldRepository.get_by_user_id(user_id) if f.currently_active]


def _crop_status(crop) -> str:
    """'Maize: not sown yet, planned 6 May' / 'Rice: not feasible here, not sown' /
    'Cotton: sown 7 May, Flowering stage' — so the model knows whether plants exist."""
    from app.services.plan_override_service import PlanOverrideService
    name = crop.name or "Crop"
    if crop.planting_date:
        d = crop.planting_date
        return f"{name}: sown {d.day} {d.strftime('%b')}, {crop.growth_stage or '?'} stage"
    p = PlanOverrideService.planned_sowing(crop)
    if p and p["not_feasible"]:
        return f"{name}: not feasible here, not sown"
    if p and p["date"]:
        d = p["date"]
        return f"{name}: not sown yet, planned {d.day} {d.strftime('%b')}" + (" (overdue)" if p["overdue"] else "")
    return f"{name}: not sown yet"


def _fetch_fields(user_id: int) -> list:
    """The user's active fields, with the status of the crop on each."""
    out = []
    for f in _active_fields_of(user_id):
        crops = [c for c in f.crops if c.currently_active]
        out.append({
            "id":           f.id,
            "name":         f.name,
            "health_status": f.health_status,
            "moisture_level": f.moisture_level,
            "heat_level":   f.heat_level,
            "stress_risk":  f.stress_risk,
            "disease_risk": f.disease_risk,
            "crop_status":  "; ".join(_crop_status(c) for c in crops) or "no crop",
            "bare":         all(not c.planting_date for c in crops),
        })
    return out


def _fetch_fields_raw(user_id: int) -> list:
    return _active_fields_of(user_id)


def _fetch_crops(user_id: int) -> list:
    """The user's active crops."""
    from app.services.domain_service.crop_service import CropService
    return [
        {
            "id":             c.id,
            "name":           c.name,
            "growth_stage":   c.growth_stage,
            "health_status":  c.current_health_status,
            "water_requirement": c.currently_water_requirement,
            "crop_name_id":   c.crop_name_id,
            "growth_stage_id": c.current_growth_stage_id,
            "soil_type_id":   c.field.soil_type_id if c.field else None,
            "moisture_level": c.field.moisture_level if c.field else None,
            "field_name":     c.field.name if c.field else None,
            "status":         _crop_status(c),
            "sown":           bool(c.planting_date),
        }
        for c in CropService.get_active_crops_by_user(user_id)
    ]


def _fetch_tasks(today: date, type_filter: frozenset[str], user_id: int) -> dict:
    """The user's pending tasks (not completed, not cancelled)."""
    from app.repositories.task_repository import TaskRepository
    pending = list(TaskRepository.get_pending(user_id))

    if type_filter:
        filtered = [t for t in pending if t.task_type in type_filter]
        if filtered:
            pending = filtered

    overdue  = [t for t in pending if t.due_date and t.due_date < today]
    critical = [t for t in pending if t.priority == "critical"]

    # Prioritise: overdue → critical → high → due date
    def _sort_key(t):
        is_overdue  = bool(t.due_date and t.due_date < today)
        is_critical = t.priority == "critical"
        is_high     = t.priority == "high"
        return (not is_overdue, not is_critical, not is_high, t.due_date or date.max)

    pending.sort(key=_sort_key)

    return {
        "pending_count":       len(pending),
        "overdue_count":       len(overdue),
        "critical_count":      len(critical),
        "high_priority_count": sum(1 for t in pending if t.priority == "high"),
        "pending_list": [
            {
                "title":       t.title,
                "priority":    t.priority,
                "task_type":   t.task_type,
                "due_date":    str(t.due_date) if t.due_date else None,
                "field_name":  t.field.name if t.field else None,
                "crop_name":   t.crop.name if t.crop else None,
                "is_overdue":  bool(t.due_date and t.due_date < today),
                "description": t.description,
            }
            for t in pending
        ],
    }


def _fetch_forecast_vs_normal(user_id: int):
    from app.services import forecast_vs_normal_service
    return forecast_vs_normal_service.build(user_id)


def _fetch_plan(user_id: int) -> dict:
    """Per crop of the active seasonal plan: field, sowing status/date and its reason
    (weekly plan), and the effective irrigation start, fertilization and harvest dates."""
    from datetime import timedelta
    import json as _json
    from app.models.seasonal_plan import SeasonalPlan
    from app.services.plan_override_service import PlanOverrideService
    from app.services.weekly_planning_service.weekly_planner_service import WeeklyPlannerService

    today = clock.today()
    fmt = lambda d: f"{d.day} {d.strftime('%b')}" if d else None
    plan = SeasonalPlan.query.filter_by(user_id=user_id, currently_active=True).first()
    if not plan:
        return {}
    weekly = {}
    try:
        for e in WeeklyPlannerService.show_active_plan(user_id).get("entries", []):
            weekly[e["crop_name"]] = e
    except Exception:
        pass

    crops = []
    for entry in plan.entries:
        name = entry.crop_name_rel.name if entry.crop_name_rel else f"Crop {entry.crop_name_id}"
        crop = PlanOverrideService.active_crop_for_entry(entry, user_id)
        field = crop.field.name if crop and crop.field else None
        if entry.feasibility == "Not Feasible":
            try:
                reason = "; ".join(_json.loads(entry.adjustments_to_make or "[]"))
            except (TypeError, ValueError):
                reason = entry.adjustments_to_make
            crops.append({"crop": name, "field": field, "not_feasible": True, "reason": reason})
            continue
        # today + 1: also counts today's forecast decisions (as-of rule)
        eff = PlanOverrideService.effective_dates(entry, today + timedelta(days=1))
        w = weekly.get(name, {})
        adj = w.get("climate_adjustments_made", [])
        sowing_note = next((a.get("adjustment") for a in adj if a.get("factor") == "sowing_window"), None)
        week_sowing = next((x["date"] for x in w.get("week_events", []) if x.get("event_type") == "sowing"), None)
        sowing = (date.fromisoformat(week_sowing) if week_sowing
                  else None if w.get("sowing_status") in ("decision_needed", "overdue") else eff["sowing"])
        notes = [a["adjustment"] for a in adj
                 if a.get("factor") != "sowing_window" and "irrigation" in (a.get("adjustment") or "").lower()
                 and not a["adjustment"].startswith("[Monitor]")][:1]
        if entry.skipped_on or w.get("sowing_status") in ("decision_needed", "overdue"):
            # No sowing scheduled: irrigation, fertilization and harvest dates do not apply yet.
            skipped_note = "Skipped by the farmer for this season"
            if entry.skipped_on:
                # Its preparation tasks were cancelled with it (they are no longer in the task list).
                from app.models.task import Task
                from app.services.decision_actions_service import _cancelled_by_skip
                gone = [t.title for t in Task.query.filter(
                            Task.user_id == user_id, Task.seasonal_plan_entry_id == entry.id,
                            Task.task_category != "plan", Task.completed.is_(False), Task.is_active.is_(False))
                        .order_by(Task.id) if _cancelled_by_skip(t)]
                if gone:
                    skipped_note += ("; its preparation tasks were cancelled because the crop is skipped: "
                                     + "; ".join(gone))
            crops.append({"crop": name, "field": field, "sown_on": None, "sowing": None,
                          "sowing_note": (skipped_note if entry.skipped_on else
                                          (sowing_note or "decision needed") +
                                          " – no sowing, irrigation, fertilization or harvest dates until the "
                                          "farmer decides"),
                          "irrigation_start": None, "fertilization": None, "harvest": None, "notes": []})
            continue
        crops.append({
            "crop": name, "field": field,
            "sown_on": fmt(eff["sowing_done_on"]),
            "sowing": fmt(sowing), "sowing_note": sowing_note,
            "irrigation_start": fmt(eff["irrigation_start"]),
            "fertilization": fmt(eff["fertilization"]),
            "harvest": fmt(eff["harvesting"]),
            "notes": [n.split(";")[0] for n in notes],
        })
    return {"today": f"{today.strftime('%A')} {today.day} {today.strftime('%B %Y')}", "crops": crops}


def _fetch_alerts(active_fields: list) -> list:
    from app.services.domain_service.notification_service import NotificationService
    svc = NotificationService()
    seen, result = set(), []
    for f in active_fields:
        for a in svc.get_active_alerts(f.id):
            msg = a.get("message", "")
            if msg not in seen:
                result.append(a)
                seen.add(msg)
    return result


def _fetch_rules(crops: list, weather: dict) -> str:
    from app.services.rules_context_service import RulesContextService
    return RulesContextService.build_for_crops(crops, weather)


def _fetch_climate(user_id: int) -> dict:
    from app.services.weather_service.forecast_service import ForecastService
    return ForecastService.get_climate_context(user_id) or {}


def _fetch_seasonal(user_id: int) -> dict:
    from app.services.seasonal_planner_service import SeasonalPlannerService
    plan = SeasonalPlannerService.get_active_plan(user_id)
    if not plan:
        return {}
    entries = plan.entries or []
    return {
        "growth_stage_id": plan.growth_stage_id,
        "entries": [
            {
                "crop_id":              e.crop_name_id,
                "sowing":               e.sowing,
                "harvesting":           e.harvesting,
                "irrigation_frequency": e.irrigation_frequency,
                "adjustments":          e.adjustments_to_make,
            }
            for e in entries
        ],
    }

# ── Core summary (every chatbot context) ───────────────────────────────────────────────
CORE_MAX_CHARS = 400
_SOWING_LABEL = {
    "planned": "sowing {d}", "window_set": "sowing moved to {d}", "farmer_planned": "sow anyway {d} (farmer)",
    "no_suitable_day": "no suitable sowing day in the forecast", "decision_needed": "decision needed",
    "overdue": "sowing overdue, decision needed", "done": "sown", "skipped": "skipped by the farmer",
}


def _fetch_core(user_id: int) -> str:
    """One short block for every question (<= CORE_MAX_CHARS): the active scenario, the sowing
    status per crop (incl. decision needed / overdue / Not Feasible / skipped) and today's and
    tomorrow's pending tasks. Fixed text from the DB, no AI."""
    from datetime import timedelta
    from app.models.seasonal_plan import SeasonalPlan
    from app.repositories.task_repository import TaskRepository
    from app.services import demo_scenario_service
    from app.services.weekly_planning_service.weekly_planner_service import WeeklyPlannerService

    today = clock.today()
    fmt = lambda iso: (lambda d: f"{d.day} {d.strftime('%b')}")(date.fromisoformat(iso))
    key = demo_scenario_service.active(user_id)
    scenario = demo_scenario_service.SCENARIOS[key]["label"] if key else "none"

    weekly = {}
    try:
        weekly = {e["crop_name"]: e for e in WeeklyPlannerService.show_active_plan(user_id).get("entries", [])}
    except Exception:
        pass
    sowing = []
    decisions = fetch_decisions(user_id)
    plan = SeasonalPlan.query.filter_by(user_id=user_id, currently_active=True).first()
    for entry in (plan.entries if plan else []):
        name = entry.crop_name_rel.name if entry.crop_name_rel else f"Crop {entry.crop_name_id}"
        if entry.feasibility == "Not Feasible":
            sowing.append(f"{name} not feasible")
            continue
        w = weekly.get(name) or {}
        status = "skipped" if entry.skipped_on else w.get("sowing_status")
        day = next((x["date"] for x in w.get("week_events", []) if x.get("event_type") == "sowing"), None)
        label = _SOWING_LABEL.get(status)
        if label and "{d}" in label:
            label = label.format(d=fmt(day)) if day else label.split(" {d}")[0]
        if status in ("decision_needed", "overdue"):
            rec = next((recommended_option(d["recommendation"]) for d in decisions if d["crop"] == name), None)
            label += f" (open Decide task{'; recommended: ' + rec if rec else ''}; the farmer decides)"
        sowing.append(f"{name} {label or 'no sowing this week'}")

    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    short = lambda title: title if len(title) <= 45 else title[:44].rstrip() + "…"
    tasks = {today: [], today + timedelta(days=1): []}
    overdue = 0
    for t in sorted(TaskRepository.get_pending(user_id), key=lambda t: (rank.get(t.priority, 4), t.id)):
        if t.due_date in tasks:
            tasks[t.due_date].append(f"{short(t.title)} ({t.priority})" if t.priority in ("critical", "high")
                                     else short(t.title))
        elif t.due_date and t.due_date < today:
            overdue += 1

    head = f"CORE: scenario {scenario}. Sowing: {'; '.join(sowing) or 'no plan'}."
    tail = f" Overdue: {overdue}." if overdue else ""
    share = (CORE_MAX_CHARS - len(head) - len(tail)) // 2      # today and tomorrow get the same room
    parts = []
    for label, d in (("Today", today), ("Tomorrow", today + timedelta(days=1))):
        items, room = tasks[d], share + (share - len(parts[0]) if parts else 0)   # tomorrow gets today's leftover
        part = f" {label}: " + (", ".join(items) if items else "no tasks") + "."
        while items and len(part) > room:
            items = items[:-1]
            more = len(tasks[d]) - len(items)
            part = f" {label}: " + (", ".join(items) + f" +{more} more" if items else f"{more} tasks") + "."
        parts.append(part)
    out = head + "".join(parts) + tail
    return out[:CORE_MAX_CHARS]

# ── Open sowing decisions (decision needed / overdue) ─────────────────────────────────
def fetch_decisions(user_id: int) -> list:
    """One dict per open "Decide: <crop> sowing" task: crop, field, status, window, task title,
    the options and the stored AI recommendation (None if there is none). No AI call."""
    from datetime import datetime as _dt, timedelta
    from app.models.seasonal_plan import SeasonalPlanEntry
    from app.models.task import Task
    from app.rules.rule_engine.rule_engine import RuleEngine
    fmt = lambda d: f"{d.day} {d.strftime('%b')}"
    out = []
    tasks = (Task.query.filter(Task.user_id == user_id, Task.task_type == "decision", Task.is_active.is_(True),
                               Task.completed.is_(False)).order_by(Task.id).all())
    for t in tasks:
        entry = SeasonalPlanEntry.query.get(t.seasonal_plan_entry_id) if t.seasonal_plan_entry_id else None
        if entry is None or not entry.sowing:
            continue
        planned = _dt.strptime(entry.sowing, "%m/%d/%Y").date()
        end = planned + timedelta(days=RuleEngine.MAX_SOWING_DELAY_DAYS)
        out.append({
            "crop": entry.crop_name_rel.name if entry.crop_name_rel else f"Crop {entry.crop_name_id}",
            "field": t.field.name if t.field else None,
            "status": "overdue" if clock.today() > end else "decision_needed",
            "window": f"{fmt(planned)}–{fmt(end)}",
            "task": t.title,
            "options": RuleEngine.SOWING_OVERDUE_OPTIONS,
            "recommendation": t.ai_explanation or None,
        })
    return out


def recommended_option(text: str | None) -> str | None:
    """'sow anyway with precautions' from a stored recommendation text."""
    from app.services.decision_recommendation_service import OPTIONS
    return next((v.lower() for v in OPTIONS.values() if (text or "").startswith(v + ".")), None)
