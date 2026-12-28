"""Bulk transfer gives a bot work the same way giving it does: an unstarted item it lands on starts.

The same rule as ``CanonicalWorkService.assign_item`` — a started project, a dispatchable
bot, an unstarted card and no workflow handover — and a failed start takes the bot back off.
"""
from __future__ import annotations

from hermes_project_stewardship.dockyard import Actor, ActorKind
from hermes_project_stewardship.persistence.transfer import TaskStateConflict, TransferSaga

HUMAN = Actor(id="owner", display_name="owner", kind=ActorKind.HUMAN)


class Host:
    def __init__(self, items, *, bots=("new",)):
        self.items = {key: dict(value) for key, value in items.items()}
        self.bots = set(bots)
        self.started: list[tuple[str, str]] = []
        self.taken_back: list[tuple[str, str]] = []
        self.break_start = False
        self.break_take_back = False

    def assignable_profiles(self):
        return sorted(self.bots)

    def get_task(self, task_id, *, board=None):
        return {"task": dict(self.items[task_id])}

    def assign_task_if_unchanged(self, task_id, from_profile, to_profile, guard):
        record = self.items[task_id]
        if str(record.get("assignee") or "") != from_profile:
            raise TaskStateConflict(f"assignee_changed:{record.get('assignee')}")
        if str(record.get("status") or "") not in guard["eligible_statuses"]:
            raise TaskStateConflict("claimed_or_running")
        record["assignee"] = to_profile
        record["revision"] = int(record.get("revision") or 0) + 1
        return dict(record)

    def assign_work(self, project_id, kind, item_id, assignee):
        if self.break_take_back:
            raise RuntimeError("could not take it back")
        self.items[item_id]["assignee"] = assignee
        self.taken_back.append((item_id, assignee))
        return dict(self.items[item_id])

    def transition_work(self, project_id, kind, item_id, status):
        if self.break_start:
            raise RuntimeError("the board is busy")
        self.started.append((item_id, status))
        self.items[item_id]["status"] = "ready"
        return dict(self.items[item_id])


def item(**changes):
    base = {"id": "t1", "kind": "task", "status": "backlog", "revision": 1,
            "assignee": "gone", "created_by": "owner", "title": "Moved work"}
    base.update(changes)
    return base


def run(store, clock, host, items):
    return TransferSaga(store, host, clock=clock).execute(
        op_id="op-start", idempotency_key="k-start", project_id="demo",
        from_profile="gone", to_profile="new", items=items)


def test_a_backlog_item_transferred_to_a_bot_starts(store, clock, enabled):
    host = Host({"t1": item()})
    outcome = run(store, clock, host, [item()])
    assert outcome["state"] == "completed"
    assert host.started == [("t1", "in_progress")]
    assert host.items["t1"]["status"] == "ready"


def test_an_item_that_already_started_is_not_started_again(store, clock, enabled):
    host = Host({"t1": item(status="ready")})
    outcome = run(store, clock, host, [item(status="ready")])
    assert outcome["state"] == "completed"
    assert host.started == []


def test_a_bot_the_host_does_not_dispatch_is_assigned_but_not_started(store, clock, enabled):
    host = Host({"t1": item()}, bots=("someone-else",))
    outcome = run(store, clock, host, [item()])
    assert outcome["state"] == "completed"
    assert host.started == []
    assert host.items["t1"]["assignee"] == "new"


def test_a_workflow_step_with_a_bot_waits_for_its_turn(store, clock, enabled):
    host = Host({"t1": item(created_by="dockyard-workflow")})
    outcome = run(store, clock, host, [item(created_by="dockyard-workflow")])
    assert outcome["state"] == "completed"
    assert host.started == []


def test_a_sign_off_is_not_started(store, clock, enabled):
    host = Host({"t1": item(kind="gate")})
    outcome = run(store, clock, host, [item(kind="gate")])
    assert outcome["state"] == "completed"
    assert host.started == []


def test_a_paused_project_transfers_without_starting(store, clock, enabled):
    from hermes_project_stewardship.persistence.service import StewardshipService

    StewardshipService(store).pause(enabled)
    host = Host({"t1": item()})
    outcome = run(store, clock, host, [item()])
    assert outcome["state"] == "completed"
    assert host.started == []


def test_a_failed_start_takes_the_bot_back_and_a_retry_starts_it(store, clock, enabled):
    host = Host({"t1": item()})
    host.break_start = True
    saga = TransferSaga(store, host, clock=clock)
    outcome = saga.execute(
        op_id="op-start", idempotency_key="k-start", project_id="demo",
        from_profile="gone", to_profile="new", items=[item()])
    assert outcome["state"] == "failed"
    assert "start failed" in outcome["failed_items"][0]["detail"]
    assert host.items["t1"]["assignee"] == "gone"
    assert host.taken_back == [("t1", "gone")]

    host.break_start = False
    retried = saga.retry("op-start")
    assert retried["state"] == "completed"
    assert host.started == [("t1", "in_progress")]


def test_a_failed_take_back_says_so_in_the_failure(store, clock, enabled):
    host = Host({"t1": item()})
    host.break_start = True
    host.break_take_back = True
    outcome = run(store, clock, host, [item()])
    assert outcome["state"] == "failed"
    detail = outcome["failed_items"][0]["detail"]
    assert "start failed" in detail and "take-back also failed" in detail
    assert host.items["t1"]["assignee"] == "new"


def test_retry_of_a_lost_response_still_starts_the_item(store, clock, enabled):
    """Fix 4 already saw the assignment land; the start it never sent must happen on retry."""
    host = Host({"t1": item()})
    host.break_start = True
    saga = TransferSaga(store, host, clock=clock)
    outcome = saga.execute(
        op_id="op-lost", idempotency_key="k-lost", project_id="demo",
        from_profile="gone", to_profile="new", items=[item()])
    assert outcome["state"] == "failed"
    # The take-back failed too, so the item still says "new": a lost-response retry.
    host.break_take_back = False
    host.items["t1"]["assignee"] = "new"
    host.break_start = False
    retried = saga.retry("op-lost")
    assert retried["state"] == "completed"
    assert host.started == [("t1", "in_progress")]
