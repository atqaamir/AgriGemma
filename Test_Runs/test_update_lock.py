"""Update lock: a simulator run and a "Reset demo" never run at the same time – placeholder AI.

Run from the project root with DEMO_TODAY=2027-05-05 USE_PLACEHOLDER_AI=true:
    python Test_Runs/test_update_lock.py
A run is paused inside the update (a hook), the other action is sent from a second thread:
  1. reset during a simulator run → 409; the run completes; the farm is consistent; the
     refused reset did not use up its cooldown;
  2. simulator during a reset → 409 (another farm too); after the reset the farm is at the
     starting state; the refused run did not use up its cooldown;
  3. the lock is released after an error.
"""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["SIMULATOR_COOLDOWN_SECONDS"] = "30"

FAILED = []


def check(cond, label):
    print(f"  {'OK  ' if cond else 'FAIL'} {label}")
    if not cond:
        FAILED.append(label)


from run import app  # noqa: E402  bootstrap(): reseed + calm startup forecast

with app.app_context():
    from app.extensions import db
    from app.models.task import Task
    from app.models.weekly_plan import WeeklyPlan
    from app.services import deferred_ai_service as deferred
    from app.services import demo_reset_service
    from app.services import demo_scenario_service as scenarios
    from app.services.weekly_planning_service.weekly_planner_service import WeeklyPlannerService
    from app.utils import demo_flags

    BUSY = "Another update is running – try again in a moment"

    def sow(uid=1):
        db.session.expire_all()
        return {e["crop_name"]: [x["date"] for x in e["week_events"] if x["event_type"] == "sowing"]
                for e in WeeklyPlannerService.show_active_plan(uid)["entries"]}

    def sow_maize_tasks():
        db.session.expire_all()
        return sorted((t.due_date.isoformat(), t.is_active) for t in
                      Task.query.filter(Task.user_id == 1, Task.title.like("Sow Maize%")).all())

    def one_plan_each():
        db.session.expire_all()
        return all(WeeklyPlan.query.filter_by(user_id=u).count() == 1 for u in (1, 2, 3))

    def in_thread(fn):
        out = {}

        def target():
            with app.app_context():
                out["resp"] = fn(app.test_client())
        th = threading.Thread(target=target)
        th.start()
        return th, out

    def post(client, path, **kw):
        r = client.post(path, **kw)
        return r.status_code, (r.get_json(silent=True) or {})

    client = app.test_client()

    print("\n-- 1. reset while a simulator run is in progress")
    entered, release = threading.Event(), threading.Event()
    real_apply = scenarios.apply

    def paused_apply(user_id, key):
        entered.set()
        release.wait(30)
        return real_apply(user_id, key)
    scenarios.apply = paused_apply
    th, out = in_thread(lambda c: post(c, "/mytasks/1/run-weather-simulator", json={"scenario": "heavy_rain"}))
    check(entered.wait(30), "simulator run paused inside the update")
    code, body = post(client, "/mytasks/1/reset-demo")
    check(code == 409 and body.get("error") == BUSY, f"reset → 409 '{body.get('error')}' ({code})")
    code2, _ = post(client, "/mytasks/1/run-weather-simulator", json={"scenario": "typical"})
    check(code2 == 409, f"a second simulator run for the same farm → 409 ({code2})")
    check(demo_flags.reset_remaining() == 0, "the refused reset did not use up the reset cooldown")
    release.set()
    th.join(60)
    scenarios.apply = real_apply
    check(out.get("resp", (0,))[0] == 200, f"the simulator run completed ({out.get('resp', (0,))[0]})")
    deferred.wait(1, 60)
    check(sow() == {"Maize": ["2027-05-10"], "Cotton": ["2027-05-10"]}, f"heavy rain result: sowing 10 May ({sow()})")
    check(("2027-05-10", True) in sow_maize_tasks(), f"Sow Maize task follows the plan ({sow_maize_tasks()})")
    check(scenarios.active(1) == "heavy_rain", "scenario recorded: heavy rain")
    check(one_plan_each(), "one weekly plan per farm")

    print("\n-- 2. simulator while a reset is in progress")
    entered, release = threading.Event(), threading.Event()
    real_reset = demo_reset_service.reset_demo

    def paused_reset(*a, **kw):
        entered.set()
        release.wait(30)
        return real_reset(*a, **kw)
    demo_reset_service.reset_demo = paused_reset
    th, out = in_thread(lambda c: post(c, "/mytasks/1/reset-demo"))
    check(entered.wait(30), "reset paused inside the update")
    code, body = post(client, "/mytasks/2/run-weather-simulator", json={"scenario": "heavy_rain"})
    check(code == 409 and body.get("error") == BUSY, f"simulator (farm 2) → 409 '{body.get('error')}' ({code})")
    code, _ = post(client, "/mytasks/1/run-weather-simulator", json={"scenario": "typical"})
    check(code == 409, f"simulator (farm 1) → 409 ({code})")
    check(demo_flags.simulator_remaining(2) == 0, "the refused run did not use up the farm-2 cooldown")
    release.set()
    th.join(60)
    demo_reset_service.reset_demo = real_reset
    check(out.get("resp", (0,))[0] == 200, f"the reset completed ({out.get('resp', (0,))[0]})")
    check(sow() == {"Maize": ["2027-05-06"], "Cotton": ["2027-05-07"]}, f"starting state: maize 6, cotton 7 May ({sow()})")
    check(sow_maize_tasks() == [("2027-05-06", True)], f"Sow Maize task for 6 May ({sow_maize_tasks()})")
    check(scenarios.active(1) is None, "no scenario after the reset")
    check(one_plan_each(), "one weekly plan per farm")
    code, _ = post(client, "/mytasks/2/run-weather-simulator", json={"scenario": "typical"})
    check(code == 200, f"after the reset the simulator runs (farm 2: {code})")
    deferred.wait(2, 60)

    print("\n-- 3. the lock is released after an error")

    def failing_apply(user_id, key):
        raise RuntimeError("test failure")
    scenarios.apply = failing_apply
    demo_flags.simulator_wait_seconds = lambda uid: 0
    code, _ = post(client, "/mytasks/3/run-weather-simulator", json={"scenario": "typical"})
    scenarios.apply = real_apply
    check(code == 500, f"failing run → 500 ({code})")
    check(demo_flags.try_lock_reset(), "lock free again: a reset could start")
    demo_flags.unlock_reset()
    code, _ = post(client, "/mytasks/3/run-weather-simulator", json={"scenario": "typical"})
    check(code == 200, f"the next run for that farm works ({code})")
    deferred.wait(3, 60)

print(f"\n{'ALL PASSED' if not FAILED else f'{len(FAILED)} FAILED: {FAILED}'}")
sys.exit(1 if FAILED else 0)
