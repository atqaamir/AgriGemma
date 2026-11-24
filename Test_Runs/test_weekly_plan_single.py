"""One weekly plan per farm, updated in place – no AI, placeholder provider.

Run from the project root with DEMO_TODAY=2027-05-05 USE_PLACEHOLDER_AI=true:
    python Test_Runs/test_weekly_plan_single.py
Checks: after startup, 3 daily updates and 2 simulator runs every farm has exactly one weekly
plan (the same row), no inactive plans and no orphan entries; repeated runs give the same
entries; a second plan of a farm is removed on the next rebuild; the startup cleanup removes
inactive plans and is skipped when another table references weekly plans.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILED = []


def check(cond, label):
    print(f"  {'OK  ' if cond else 'FAIL'} {label}")
    if not cond:
        FAILED.append(label)


import run as run_module  # noqa: E402
from run import app  # noqa: E402  bootstrap: seed + startup forecast

with app.app_context():
    from datetime import timedelta
    from app.agents.coordinator_agent import CoordinatorAgent
    from app.extensions import db
    from app.models.weekly_plan import WeeklyPlan, WeeklyPlanEntry
    from app.services import deferred_ai_service as deferred
    from app.utils import clock, demo_flags

    demo_flags.simulator_wait_seconds = lambda uid: 0
    client = app.test_client()
    today = clock.today()
    USERS = (1, 2, 3)

    def plans(uid):
        db.session.expire_all()
        return WeeklyPlan.query.filter_by(user_id=uid).all()

    def contents(uid):
        p = WeeklyPlan.query.filter_by(user_id=uid, currently_active=True).first()
        return sorted((e.crop_id, e.field_id, e.growth_stage_id, e.original_events, e.week_events,
                       e.climate_adjustments) for e in p.entries)

    def no_orphans():
        ids = {p.id for p in WeeklyPlan.query.all()}
        return all(e.weekly_plan_id in ids for e in WeeklyPlanEntry.query.all())

    def one_each(tag):
        ok = all(len(plans(u)) == 1 and plans(u)[0].currently_active for u in USERS)
        check(ok, f"{tag}: exactly one (active) weekly plan per farm "
                  f"{ {u: len(plans(u)) for u in USERS} }")
        check(WeeklyPlan.query.filter_by(currently_active=False).count() == 0 and no_orphans(),
              f"{tag}: no inactive plans, no orphan entries")

    print("\n-- after startup")
    one_each("startup")
    ids0 = {u: plans(u)[0].id for u in USERS}
    window0 = {u: (plans(u)[0].week_start_date, plans(u)[0].week_end_date) for u in USERS}
    check(all(window0[u] == (today, today + timedelta(days=6)) for u in USERS), "window today..today+6")

    print("\n-- the daily update 3 times (every farm)")
    snaps = []
    for i in range(3):
        for u in USERS:
            CoordinatorAgent().daily_update(user_id=u, as_of_date=today)
        snaps.append({u: contents(u) for u in USERS})
    one_each("after 3 daily updates")
    check({u: plans(u)[0].id for u in USERS} == ids0, "the same plan rows, updated in place")
    check(snaps[0] == snaps[1] == snaps[2], "the same entries on every run")
    check(all(len(snaps[0][u]) == len(plans(u)[0].entries) for u in USERS), "entry count unchanged")

    print("\n-- the simulator twice")
    client.post("/mytasks/1/run-weather-simulator", json={"scenario": "heavy_rain"})
    deferred.wait(1, 60)
    rain1 = contents(1)
    client.post("/mytasks/1/run-weather-simulator", json={"scenario": "heavy_rain"})
    deferred.wait(1, 60)
    one_each("after 2 simulator runs")
    check({u: plans(u)[0].id for u in USERS} == ids0, "still the same plan rows")
    check(contents(1) == rain1, "repeated scenario: the same entries")
    sow = {json.loads(c[4])[0]["date"] if json.loads(c[4]) else None for c in contents(1)
           if any(e["event_type"] == "sowing" for e in json.loads(c[4]))}
    check(sow == {"2027-05-10"}, f"heavy rain result kept: maize and cotton sowing on 10 May {sow}")

    print("\n-- a second plan of a farm is removed on the next rebuild")
    extra = WeeklyPlan(user_id=1, week_start_date=today, week_end_date=today + timedelta(days=6),
                       currently_active=False)
    db.session.add(extra)
    db.session.flush()
    db.session.add(WeeklyPlanEntry(weekly_plan_id=extra.id, crop_id=1, week_events="[]"))
    db.session.commit()
    check(len(plans(1)) == 2, "set up: two plans for farm 1")
    CoordinatorAgent().daily_update(user_id=1, as_of_date=today)
    one_each("after the rebuild")

    print("\n-- startup cleanup of inactive plans (data from older versions)")
    for u in USERS:
        old = WeeklyPlan(user_id=u, week_start_date=today - timedelta(days=7), week_end_date=today - timedelta(days=1),
                         currently_active=False)
        db.session.add(old)
        db.session.flush()
        db.session.add(WeeklyPlanEntry(weekly_plan_id=old.id, crop_id=1, week_events="[]"))
    db.session.commit()
    active_before = {u: contents(u) for u in USERS}
    removed = run_module.remove_inactive_weekly_plans()
    check(removed == 3, f"3 inactive plans removed ({removed})")
    one_each("after the cleanup")
    check({u: contents(u) for u in USERS} == active_before, "active plans untouched")

    print("\n-- cleanup skipped when another table references weekly plans")
    old = WeeklyPlan(user_id=1, week_start_date=today - timedelta(days=7), week_end_date=today - timedelta(days=1),
                     currently_active=False)
    db.session.add(old)
    db.session.commit()
    with db.engine.begin() as conn:
        conn.execute(db.text("CREATE TABLE tmp_wp_ref (id INTEGER PRIMARY KEY, "
                             "wp INTEGER REFERENCES weekly_plan(id))"))
    removed = run_module.remove_inactive_weekly_plans()
    check(removed == 0 and len(plans(1)) == 2, f"skipped: nothing removed ({removed})")
    with db.engine.begin() as conn:
        conn.execute(db.text("DROP TABLE tmp_wp_ref"))
    check(run_module.remove_inactive_weekly_plans() == 1, "without the reference: removed")
    one_each("end")

print(f"\n{'ALL PASSED' if not FAILED else f'{len(FAILED)} FAILED: {FAILED}'}")
sys.exit(1 if FAILED else 0)
