"""Preparation tasks follow "Skip this season" / Undo, and the Crops and Fields cards show the plan
status – no AI, placeholder provider.

Run from the project root with DEMO_TODAY=2027-05-05 USE_PLACEHOLDER_AI=true:
    python Test_Runs/test_prep_task_links.py
Checks: the seeded seedbed / soil-check tasks are linked to their crop's plan entry (also after
Reset demo); Skip cotton cancels the cotton seedbed task (history note), the maize tasks are
untouched; the weather rules for non-plan tasks leave it cancelled; the chatbot plan block says it
was cancelled because cotton is skipped; Undo reactivates exactly the tasks the skip cancelled;
the card status on Crops and Fields: none / decision pending / skipped / sow-anyway date.
"""
import json
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FAILED = []


def check(cond, label):
    print(f"  {'OK  ' if cond else 'FAIL'} {label}")
    if not cond:
        FAILED.append(label)


from run import app  # noqa: E402

with app.app_context():
    from app.extensions import db
    from app.models.seasonal_plan import SeasonalPlan
    from app.models.task import Task
    from app.services import deferred_ai_service as deferred
    from app.services import demo_scenario_service as scenarios
    from app.services.demo_reset_service import reset_demo
    from app.services.intelligence_service.context import context_builder
    from app.services.task_update_service import TaskUpdateService
    from app.utils import clock, demo_flags

    demo_flags.simulator_wait_seconds = lambda uid: 0
    client = app.test_client()
    today = clock.today()
    SEEDBED_COTTON = "Prepare seedbed for cotton — The Reservoir"
    SEEDBED_MAIZE = "Prepare seedbed for maize — Punjab Wheat Belt"
    SOIL_MAIZE = "Check soil before sowing — Punjab Wheat Belt"
    NOTE = "Cancelled: crop skipped this season"

    def entries():
        db.session.expire_all()
        plan = SeasonalPlan.query.filter_by(user_id=1, currently_active=True).first()
        return {e.crop_name_rel.name: e.id for e in plan.entries}

    def task(title):
        db.session.expire_all()
        return Task.query.filter_by(user_id=1, title=title).one()

    def state(title):
        t = task(title)
        return (t.is_active, t.completed, t.due_date, t.priority)

    def history(title):
        return json.loads(task(title).task_changes or "[]")

    def decision_id():
        db.session.expire_all()
        return Task.query.filter_by(user_id=1, task_type="decision", completed=False,
                                    is_active=True).order_by(Task.id.desc()).first().id

    def start_s3():
        reset_demo()
        client.post("/mytasks/1/run-weather-simulator", json={"scenario": scenarios.WINDOW_RUNNING_OUT})
        deferred.wait(1, 30)

    def cards():
        crops = client.get("/mycrops/1/crops").get_json()["crop_cards"]
        fields = client.get("/myfields/1/fields").get_json()["field_cards"]
        c = {x["name"]: x.get("plan_status") for x in crops}
        f = {x["name"]: x.get("plan_status") for x in fields}
        return c, f

    def links_ok(tag):
        e = entries()
        got = {t: task(t).seasonal_plan_entry_id for t in (SEEDBED_COTTON, SEEDBED_MAIZE, SOIL_MAIZE)}
        check(got == {SEEDBED_COTTON: e["Cotton"], SEEDBED_MAIZE: e["Maize"], SOIL_MAIZE: e["Maize"]},
              f"{tag}: prep tasks linked to their crop's entry {got} (entries {e})")
        check(all(task(t).task_category == "field" for t in got), f"{tag}: still category 'field'")

    print("\n-- links after startup and after Reset demo")
    links_ok("startup")
    reset_demo()
    links_ok("after reset")

    print("\n-- card status at the start: nothing extra")
    c, f = cards()
    check(c.get("Cotton") is None and c.get("Maize") is None, f"crops: no status ({c})")
    check(f.get("The Reservoir") is None and f.get("Punjab Wheat Belt") is None, f"fields: no status ({f})")

    print("\n-- scenario 3: decision pending")
    start_s3()
    c, f = cards()
    check(c.get("Cotton") == "Sowing decision pending" and c.get("Maize") is None, f"crop card ({c})")
    check(f.get("The Reservoir") == "Sowing decision pending" and f.get("Punjab Wheat Belt") is None,
          f"field card ({f})")

    print("\n-- Skip cotton")
    maize_before = (state(SEEDBED_MAIZE), state(SOIL_MAIZE), history(SEEDBED_MAIZE), history(SOIL_MAIZE))
    cotton_due = task(SEEDBED_COTTON).due_date
    r = client.post(f"/mytasks/1/decision/{decision_id()}/skip-season")
    check(r.status_code == 200, f"skip ({r.status_code})")
    check(not task(SEEDBED_COTTON).is_active and not task(SEEDBED_COTTON).completed, "cotton seedbed task cancelled")
    h = history(SEEDBED_COTTON)
    check(h and h[-1]["change_type"] == "is_active" and h[-1]["new_value"] is False and h[-1]["reason"] == NOTE,
          f"history note '{h[-1].get('reason') if h else None}'")
    check((state(SEEDBED_MAIZE), state(SOIL_MAIZE), history(SEEDBED_MAIZE), history(SOIL_MAIZE)) == maize_before,
          "maize tasks untouched")
    c, f = cards()
    check(c.get("Cotton") == "Skipped this season" and f.get("The Reservoir") == "Skipped this season",
          f"cards: skipped ({c.get('Cotton')}, {f.get('The Reservoir')})")
    pending = {x["title"] for x in client.get("/mytasks/1/tasks/pending").get_json()["task_cards"]}
    check(SEEDBED_COTTON not in pending and SEEDBED_MAIZE in pending, "pending list: cotton seedbed gone, maize kept")

    print("\n-- the weather rules for non-plan tasks (IMPACT_TASKS path) leave it cancelled")
    from app.services import task_update_service as tus
    # No rule touches land preparation today; add two for the test (move it, and set it active),
    # so the path demonstrably acts on prep tasks – but only on active ones.
    real_detect = tus._detect_band_changes
    tus._detect_band_changes = lambda loc, d: ["rainfall_up", "humidity_down"]
    tus.BAND_ACTIONS_GENERAL["rainfall_up"]["land_preparation"] = {"change": "delay", "days": 2}
    tus.BAND_ACTIONS_GENERAL["humidity_down"]["land_preparation"] = {"change": "is_active", "value": True}
    cotton_before, maize_due = state(SEEDBED_COTTON), task(SEEDBED_MAIZE).due_date
    results = [TaskUpdateService.update_tasks(1, today) for _ in range(2)]
    tus._detect_band_changes = real_detect
    del tus.BAND_ACTIONS_GENERAL["rainfall_up"]["land_preparation"]
    del tus.BAND_ACTIONS_GENERAL["humidity_down"]["land_preparation"]
    check(task(SEEDBED_MAIZE).due_date == maize_due + timedelta(days=4),
          f"the path ran: the active maize seedbed task moved ({maize_due} → {task(SEEDBED_MAIZE).due_date}) {results}")
    t = task(SEEDBED_COTTON)
    check(state(SEEDBED_COTTON) == cotton_before and not t.is_active and t.due_date == cotton_due
          and history(SEEDBED_COTTON)[-1]["reason"] == NOTE,
          f"still cancelled, not moved ({t.is_active}, {t.due_date}, {t.priority})")

    print("\n-- chatbot context after Skip")
    plan_block = context_builder._fetch_plan(1)
    cotton = next(x for x in plan_block["crops"] if x["crop"] == "Cotton")
    note = cotton["sowing_note"]
    check(note.startswith("Skipped by the farmer for this season") and "cancelled because the crop is skipped" in note
          and SEEDBED_COTTON in note, f"plan block: {note!r}")
    tasks_block = context_builder._fetch_tasks(today, frozenset(), 1)
    check(all(x["title"] != SEEDBED_COTTON for x in tasks_block["pending_list"]), "not in the pending task list")

    print("\n-- Undo")
    hand = task(SEEDBED_MAIZE)                    # a maize task cancelled by hand stays cancelled
    from app.services.domain_service.task_service import TaskService
    TaskService.record_changes(hand, [{"change_type": "is_active", "original_value": True, "new_value": False,
                                       "reason": "cancelled by the farmer"}], {"is_active": False})
    r = client.post(f"/mytasks/1/seasonal-entry/{entries()['Cotton']}/undo-decision")
    check(r.status_code == 200, f"undo ({r.status_code})")
    check(task(SEEDBED_COTTON).is_active, "cotton seedbed task reactivated")
    check(history(SEEDBED_COTTON)[-1]["reason"] == "Reactivated: skipping this season was undone", "history note on undo")
    check(not task(SEEDBED_MAIZE).is_active, "a task cancelled by hand stays cancelled")
    c, f = cards()
    check(c.get("Cotton") == "Sowing decision pending" and f.get("The Reservoir") == "Sowing decision pending",
          f"cards back to decision pending ({c.get('Cotton')})")
    note = next(x for x in context_builder._fetch_plan(1)["crops"] if x["crop"] == "Cotton")["sowing_note"]
    check("cancelled" not in (note or ""), "chatbot: no cancellation note after Undo")

    print("\n-- Sow anyway: planned date on the cards; Undo clears it")
    r = client.post(f"/mytasks/1/decision/{decision_id()}/sow-anyway")
    body = r.get_json()
    day = body.get("date")
    d = f"{int(day[8:])} {clock.today().replace(month=int(day[5:7]), day=int(day[8:])).strftime('%b')}" if day else None
    c, f = cards()
    want = f"Sowing planned: {d} (your decision)"
    check(c.get("Cotton") == want and f.get("The Reservoir") == want, f"cards: {c.get('Cotton')!r} (want {want!r})")
    check(task(SEEDBED_COTTON).is_active, "sow anyway does not touch the prep task")
    client.post(f"/mytasks/1/seasonal-entry/{entries()['Cotton']}/undo-decision")
    c, f = cards()
    check(c.get("Cotton") == "Sowing decision pending", f"after Undo: decision pending again ({c.get('Cotton')})")

    print("\n-- Skip, then another scenario: the skip no longer applies → prep task back")
    client.post(f"/mytasks/1/decision/{decision_id()}/skip-season")
    check(not task(SEEDBED_COTTON).is_active, "skipped: cotton seedbed cancelled")
    client.post("/mytasks/1/run-weather-simulator", json={"scenario": "heavy_rain"})
    deferred.wait(1, 30)
    db.session.expire_all()
    check(not any(e.skipped_on for e in SeasonalPlan.query.filter_by(user_id=1, currently_active=True).first().entries),
          "the scenario change cleared the skip (as before)")
    check(task(SEEDBED_COTTON).is_active, "cotton seedbed task reactivated with it")
    check("scenario changed" in history(SEEDBED_COTTON)[-1]["reason"], f"note: {history(SEEDBED_COTTON)[-1]['reason']!r}")
    c, f = cards()
    check(c.get("Cotton") is None and f.get("The Reservoir") is None, f"cards: no status in heavy rain ({c.get('Cotton')})")

print(f"\n{'ALL PASSED' if not FAILED else f'{len(FAILED)} FAILED: {FAILED}'}")
sys.exit(1 if FAILED else 0)
