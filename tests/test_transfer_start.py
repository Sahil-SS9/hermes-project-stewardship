"""Bulk transfer gives a bot work the same way giving it does: an unstarted item it lands on starts.

The same rule as ``CanonicalWorkService.assign_item`` — a started project, a dispatchable
bot, an unstarted card and no workflow handover — and a failed start takes the bot back off.
"""
from __future__ import annotations

import pytest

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
        self.lose_reply_on_start = False
        self.start_status = "ready"
        self.someone_else_on_failed_start = None

    def assignable_profiles(self):
        return sorted(self.bots)

    def get_task(self, task_id, *, board=None):
        return {"task": dict(self.items[task_id])}

    def assign_task_if_unchanged(self, task_id, from_profile, to_profile, guard):
        record = self.items[task_id]
        if self.break_take_back and to_profile not in self.bots:
            raise RuntimeError("could not take it back")
        if str(record.get("assignee") or "") != str(guard.get("expect_assignee", from_profile)):
            raise TaskStateConflict(f"assignee_changed:{record.get('assignee')}")
        if str(record.get("status") or "") not in guard["eligible_statuses"]:
            raise TaskStateConflict("claimed_or_running")
        if int(record.get("revision") or 0) != int(guard.get("expected_revision", record.get("revision") or 0)):
            raise TaskStateConflict("revision_changed")
        record["assignee"] = to_profile
        record["revision"] = int(record.get("revision") or 0) + 1
        if to_profile not in self.bots:
            self.taken_back.append((task_id, to_profile))
        return dict(record)

    def assign_work(self, project_id, kind, item_id, assignee):
        if self.break_take_back:
            raise RuntimeError("could not take it back")
        self.items[item_id]["assignee"] = assignee
        self.taken_back.append((item_id, assignee))
        return dict(self.items[item_id])

    def transition_work(self, project_id, kind, item_id, status):
        if self.break_start:
            if self.someone_else_on_failed_start:
                self.items[item_id]["assignee"] = self.someone_else_on_failed_start
            raise RuntimeError("the board is busy")
        self.started.append((item_id, status))
        self.items[item_id]["status"] = self.start_status
        if self.lose_reply_on_start:
            raise RuntimeError("the reply was lost")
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


@pytest.mark.parametrize("off", ["pause", "freeze", "disable"])
def test_a_project_that_cannot_run_work_refuses_to_give_a_bot_any(store, clock, enabled, off):
    """Giving a bot work starts it: a paused, frozen or disabled project must refuse before any write."""
    from hermes_project_stewardship.persistence.service import ServiceError, StewardshipService

    svc = StewardshipService(store)
    getattr(svc, off)(enabled)
    host = Host({"t1": item()})
    with pytest.raises(ServiceError, match="resume it before giving work to a bot"):
        run(store, clock, host, [item()])
    assert host.items["t1"]["assignee"] == "gone", "nothing was taken from the old holder"
    assert host.started == [] and host.taken_back == []
    journal = store._conn.execute("SELECT COUNT(*) AS n FROM operation_journal").fetchone()
    assert journal["n"] == 0, "nothing was journalled"
    getattr(svc, "re_enable" if off == "disable" else "resume")(enabled)
    outcome = run(store, clock, host, [item()])
    assert outcome["state"] == "completed" and host.started == [("t1", "in_progress")]


def test_a_paused_project_still_hands_work_to_a_person(store, clock, enabled):
    from hermes_project_stewardship.persistence.service import StewardshipService

    StewardshipService(store).pause(enabled)
    host = Host({"t1": item()}, bots=("new",))
    outcome = TransferSaga(store, host, clock=clock).execute(
        op_id="op-person", idempotency_key="k-person", project_id="demo",
        from_profile="gone", to_profile="a-person", items=[item()])
    assert outcome["state"] == "completed"
    assert host.items["t1"]["assignee"] == "a-person" and host.started == []


def test_a_retry_refuses_while_the_project_cannot_run_work(store, clock, enabled):
    from hermes_project_stewardship.persistence.service import ServiceError, StewardshipService

    host = Host({"t1": item()})
    host.break_start = True
    saga = TransferSaga(store, host, clock=clock)
    outcome = saga.execute(
        op_id="op-paused", idempotency_key="k-paused", project_id="demo",
        from_profile="gone", to_profile="new", items=[item()])
    assert outcome["state"] == "failed"
    host.break_start = False
    StewardshipService(store).pause(enabled)
    with pytest.raises(ServiceError, match="is paused; resume it before giving work to a bot"):
        saga.retry("op-paused")
    assert host.started == []
    StewardshipService(store).resume(enabled)
    assert saga.retry("op-paused")["state"] == "completed"
    assert host.started == [("t1", "in_progress")]


@pytest.mark.parametrize("start_status", ["ready", "todo"])
def test_a_lost_reply_on_the_start_is_a_start_not_a_failure(store, clock, enabled, start_status):
    """The host moved the card and only the reply was lost: taking the bot back would undo a real start."""
    host = Host({"t1": item()})
    host.lose_reply_on_start = True
    host.start_status = start_status
    outcome = run(store, clock, host, [item()])
    assert outcome["state"] == "completed"
    assert host.started == [("t1", "in_progress")]
    assert host.taken_back == [], "a started item was not handed back"
    assert host.items["t1"]["status"] == start_status
    assert host.items["t1"]["assignee"] == "new"


def test_a_failed_start_leaves_somebody_elses_change_alone(store, clock, enabled):
    """The take-back must not overwrite whoever else holds the item now."""
    host = Host({"t1": item()})
    host.break_start = True
    host.someone_else_on_failed_start = "another-bot"
    outcome = run(store, clock, host, [item()])
    assert outcome["state"] == "failed"
    assert host.taken_back == []
    assert host.items["t1"]["assignee"] == "another-bot"
    assert "held by another-bot now" in outcome["failed_items"][0]["detail"]


def test_an_item_waiting_its_turn_behind_another_is_not_started(store, clock, enabled):
    host = Host({"t1": item(status="todo")})
    outcome = run(store, clock, host, [item(status="todo")])
    assert outcome["state"] == "completed"
    assert host.started == []


def test_a_workflow_hand_over_recorded_in_the_bindings_is_not_started(store, clock, enabled):
    """The host record may leave created_by out; the canonical binding still says a workflow owns the step."""
    from hermes_project_stewardship.persistence.canonical_work_store import CanonicalWorkMetadataStore

    CanonicalWorkMetadataStore(store).bind_work(
        enabled, "task", "t1", initiative_ref=None,
        actor=Actor(id="dockyard-workflow:revision-1", display_name="workflow", kind=ActorKind.BOT))
    host = Host({"t1": item(created_by=None)})
    outcome = run(store, clock, host, [item(created_by=None)])
    assert outcome["state"] == "completed"
    assert host.started == []


def test_a_change_made_after_the_snapshot_is_not_taken_back():
    """The reviewer's probe: who holds it changes between the readback and the take-back."""

    class ConcurrentHost(Host):
        def get_task(self, *args, **kwargs):
            snapshot = super().get_task(*args, **kwargs)
            self.items["t1"].update(assignee="third", revision=3)
            return snapshot

    host = ConcurrentHost({"t1": item(assignee="new", revision=2)})
    saga = TransferSaga(None, host, clock=lambda: 0)
    detail = saga._after_failed_start("demo", "task", "t1", "new", "gone")
    assert "left as it is" in detail
    assert host.items["t1"]["assignee"] == "third", "somebody else's assignment survived"
    assert host.items["t1"]["revision"] == 3


@pytest.mark.parametrize("start_status", ["ready", "todo"])
def test_a_start_made_after_the_snapshot_stops_the_take_back(start_status):
    class StartsMeanwhile(Host):
        def get_task(self, *args, **kwargs):
            snapshot = super().get_task(*args, **kwargs)
            self.items["t1"].update(status=start_status, revision=3)
            return snapshot

    host = StartsMeanwhile({"t1": item(assignee="new", revision=2)})
    saga = TransferSaga(None, host, clock=lambda: 0)
    detail = saga._after_failed_start("demo", "task", "t1", "new", "gone")
    assert "left as it is" in detail and "claimed_or_running" in detail
    assert host.items["t1"]["status"] == start_status and host.items["t1"]["assignee"] == "new"


def test_a_take_back_that_conflicts_keeps_the_other_holder_and_a_retry_leaves_it(store, clock, enabled):
    class ConcurrentHost(Host):
        def transition_work(self, *args, **kwargs):
            raise RuntimeError("the board is busy")

        def get_task(self, task_id, *args, **kwargs):
            snapshot = super().get_task(task_id, *args, **kwargs)
            if self.items[task_id].get("assignee") == "new":
                self.items[task_id].update(assignee="third", revision=3)
            return snapshot

    host = ConcurrentHost({"t1": item()})
    saga = TransferSaga(store, host, clock=clock)
    outcome = saga.execute(
        op_id="op-race", idempotency_key="k-race", project_id="demo",
        from_profile="gone", to_profile="new", items=[item()])
    assert outcome["state"] == "failed"
    assert "left as it is" in outcome["failed_items"][0]["detail"]
    assert host.items["t1"]["assignee"] == "third", "somebody else's assignment survived"
    retried = saga.retry("op-race")
    assert host.items["t1"]["assignee"] == "third", "a retry took work off somebody else"
    assert retried["completed_items"] == 0, "the retry claims work it never took"


def test_a_retry_does_not_start_the_same_item_twice(store, clock, enabled):
    host = Host({"t1": item()})
    saga = TransferSaga(store, host, clock=clock)
    outcome = saga.execute(
        op_id="op-once", idempotency_key="k-once", project_id="demo",
        from_profile="gone", to_profile="new", items=[item()])
    assert outcome["state"] == "completed"
    again = saga.retry("op-once")
    assert again["state"] == "completed"
    assert host.started == [("t1", "in_progress")], "the start was sent once"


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
