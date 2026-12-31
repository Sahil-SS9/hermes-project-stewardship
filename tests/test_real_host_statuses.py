"""Real-host statuses: every item reaches the board in one of its five columns, and waits there until a bot gets it.

The practice server's sample board only knows the app's own words, so no
fake-backed test sees what a real Hermes calls them. Up to 0.5.8 a Backlog item
was saved as Hermes `triage`; the app still reads and moves those.
"""
from __future__ import annotations

import pytest

from hermes_project_stewardship.dockyard import Actor, ActorKind
from hermes_project_stewardship.kanban.bridge import KanbanBridge
from hermes_project_stewardship.persistence import CanonicalWorkStartPartialError
from hermes_project_stewardship.persistence.service import ServiceError

from .r2_helpers import HUMAN

BOT = "default"  # every Hermes has this one


def a_bot_gets(world, pid):
    """One look of Hermes's dispatcher: the cards it would hand to a bot now."""
    with world.adapter.host._kanban(world.adapter.project_board(pid)) as (kb, conn, _):
        kb.recompute_ready(conn)
        return [task.id for task in kb.list_tasks(conn, status="ready")]


def new_item(world, pid, title, assignee=None):
    bot = Actor(id=assignee, display_name=assignee, kind=ActorKind.BOT) if assignee else None
    item, _ = world.work.create_queued_item(pid, title=title, item_type="task", creator=HUMAN, assignee=bot, rank=1, reason="comes first")
    return item


def test_an_item_waits_until_somebody_gives_it_to_a_bot(real_host):
    world, pid = real_host
    mine = world.work.create_item(pid, "task", "Written down by a person", actor=HUMAN)["ref"]
    nobodys = new_item(world, pid, "Has no bot")["ref"]
    assert a_bot_gets(world, pid) == []
    for who in ("somebody-who-is-no-bot", None):
        assert world.work.assign_item(pid, nobodys, who, actor=HUMAN)["status"] == "backlog"
    assert a_bot_gets(world, pid) == []
    assert world.work.assign_item(pid, nobodys, BOT, actor=HUMAN)["status"] == "in_progress"
    given = new_item(world, pid, "Made for a bot", BOT)
    assert given["status"] == "in_progress"
    assert sorted(a_bot_gets(world, pid)) == sorted([nobodys, given["ref"]])
    assert world.work.get(pid, mine)["status"] == "backlog"


def test_an_item_behind_an_open_one_starts_when_that_one_is_done(real_host):
    world, pid = real_host
    first, then = (new_item(world, pid, title)["ref"] for title in ("First", "Then"))
    world.adapter.link_work(pid, first, then)
    for _ in range(2):  # giving it again changes nothing
        assert world.work.assign_item(pid, then, BOT, actor=HUMAN)["status"] == "backlog"
        assert a_bot_gets(world, pid) == []
    world.work.transition(pid, first, "done", actor=HUMAN)
    assert a_bot_gets(world, pid) == [then]


@pytest.mark.parametrize("kind, made_by, has, starts", [
    ("gate", "owner", None, False), ("task", "dockyard-workflow", "another-bot", False), ("task", "dockyard-workflow:revision-1", "another-bot", False),
    ("task", "dockyard-workflow", None, True)])
def test_a_sign_off_and_a_step_with_a_bot_wait_for_their_turn(real_host, kind, made_by, has, starts):
    """The workflow hands those over itself. A step without a bot waits for a person, who can give it to one."""
    world, pid = real_host
    ref = world.adapter.create_work(pid, kind=kind, title="A step", body=None, assignee=has, created_by=made_by)["id"]
    assert world.work.get(pid, ref)["starts_when_given"] is starts
    assert world.work.assign_item(pid, ref, BOT, actor=HUMAN)["status"] == ("in_progress" if starts else "backlog")
    assert a_bot_gets(world, pid) == ([ref] if starts else [])


def test_no_bot_starts_in_a_paused_project(real_host):
    world, pid = real_host
    ref = new_item(world, pid, "Has no bot")["ref"]
    world.svc.pause(pid)
    with pytest.raises(ValueError, match="is paused; resume it before giving work to a bot"):
        world.work.assign_item(pid, ref, BOT, actor=HUMAN)
    assert world.work.get(pid, ref)["assignee"] is None
    assert world.work.assign_item(pid, ref, "a-person", actor=HUMAN)["assignee"] == "a-person"
    world.svc.resume(pid)
    assert world.work.assign_item(pid, ref, BOT, actor=HUMAN)["status"] == "in_progress"


def test_an_item_is_given_whole_or_not_at_all(real_host, monkeypatch):
    world, pid = real_host
    ref = new_item(world, pid, "Has no bot")["ref"]

    def busy(*_, **__):
        raise RuntimeError("the board is busy")

    monkeypatch.setattr(world.adapter, "transition_work", busy)
    with pytest.raises(RuntimeError):
        world.work.assign_item(pid, ref, BOT, actor=HUMAN)
    assert new_item(world, pid, "Made for a bot", BOT)["assignee"] is None, "it is there, and says that nobody has it"
    assert {item["assignee"] for item in world.work.list(pid)} == {None}
    assert a_bot_gets(world, pid) == []


def test_a_bot_that_was_not_started_and_not_taken_back_is_reported(real_host, monkeypatch):
    """Saying nobody has it would hide work the bot may still hold."""
    world, pid = real_host
    before = {item["ref"] for item in world.work.list(pid)}

    def busy(*_, **__):
        raise RuntimeError("the board is busy")

    monkeypatch.setattr(world.adapter, "transition_work", busy)
    monkeypatch.setattr(world.adapter, "assign_work", busy)
    monkeypatch.setattr(world.adapter, "assign_task_if_unchanged", busy)  # what takes a bot back off
    with pytest.raises(CanonicalWorkStartPartialError) as caught:
        new_item(world, pid, "Made for a bot", BOT)
    assert caught.value.item_ref
    assert isinstance(caught.value.__cause__, RuntimeError), "the start failure is kept as the cause"
    stuck = [item for item in world.work.list(pid) if item["ref"] not in before]
    assert len(stuck) == 1 and stuck[0]["ref"] == caught.value.item_ref
    assert stuck[0]["assignee"] == BOT, "the readback still shows the bot holding it"


def test_a_readback_that_cannot_prove_the_bot_is_gone_is_reported(real_host, monkeypatch):
    """A failed readback is not evidence that nobody has it."""
    world, pid = real_host
    before = {item["ref"] for item in world.work.list(pid)}

    def busy(*_, **__):
        raise RuntimeError("the board is busy")

    monkeypatch.setattr(world.adapter, "transition_work", busy)
    real_list = world.work.list

    def blind(project_id, *args, **kwargs):
        raise RuntimeError("the board cannot be reached")

    monkeypatch.setattr(world.work, "list", blind)
    with pytest.raises(CanonicalWorkStartPartialError) as caught:
        new_item(world, pid, "Made for a bot", BOT)
    assert caught.value.item_ref
    assert isinstance(caught.value.__cause__, RuntimeError)
    monkeypatch.setattr(world.work, "list", real_list)
    stuck = [item for item in world.work.list(pid) if item["ref"] not in before]
    assert len(stuck) == 1 and stuck[0]["title"] == "Made for a bot"
    assert stuck[0]["assignee"] in (BOT, None), "the take-back ran, but the readback could not prove it"


def test_a_failed_start_leaves_a_newer_holder_alone(real_host, monkeypatch):
    world, pid = real_host
    ref = new_item(world, pid, "Taken over")["ref"]

    def taken_over(*_):
        world.adapter.assign_work(pid, "task", ref, "another")
        raise RuntimeError("the board is busy")

    monkeypatch.setattr(world.adapter, "transition_work", taken_over)
    with pytest.raises(RuntimeError, match="the board is busy"):
        world.work.assign_item(pid, ref, BOT, actor=HUMAN)
    assert world.work.get(pid, ref)["assignee"] == "another"


def test_a_start_whose_reply_was_lost_reads_as_the_start_it_was(real_host, monkeypatch):
    """The board moved the card and only its answer went missing: the bot keeps it, and is told apart from a bot that
    has to wait for another item, as when the answer arrives."""
    world, pid = real_host
    free, first, then = (new_item(world, pid, title)["ref"] for title in ("Free", "First", "Then"))
    world.adapter.link_work(pid, first, then)
    real = world.adapter.transition_work

    def lost(*args):
        real(*args)
        raise RuntimeError("the reply was lost")

    monkeypatch.setattr(world.adapter, "transition_work", lost)
    started, waits = (world.work.assign_item(pid, ref, BOT, actor=HUMAN) for ref in (free, then))
    assert (started["assignee"], started["status"], started["canonical_status"]) == (BOT, "in_progress", "ready")
    assert (waits["assignee"], waits["status"], waits["canonical_status"]) == (BOT, "backlog", "todo")
    assert started["starts_when_given"] is waits["starts_when_given"] is False, "both are with the bot now"
    assert a_bot_gets(world, pid) == [free]


def test_a_given_item_says_the_host_word_for_started_or_waiting(real_host):
    """The board's toast reads ready/todo: a second view would turn them into in_progress/backlog."""
    world, pid = real_host
    first, second = (new_item(world, pid, title)["ref"] for title in ("Goes now", "Waits its turn"))
    world.adapter.link_work(pid, first, second)
    started = world.work.assign_item(pid, first, BOT, actor=HUMAN)
    assert started["status"] == "in_progress"
    assert started["canonical_status"] == world.adapter.get_work(pid, "task", first)["status"] == "ready"
    waiting = world.work.assign_item(pid, second, BOT, actor=HUMAN)
    assert waiting["status"] == "backlog"
    assert waiting["canonical_status"] == world.adapter.get_work(pid, "task", second)["status"] == "todo"
    made = new_item(world, pid, "Made for a bot", BOT)
    assert made["status"] == "in_progress"
    assert made["canonical_status"] == world.adapter.get_work(pid, "task", made["ref"])["status"] == "ready"


def test_a_paused_project_cannot_be_given_a_bot_on_an_initiative(real_host):
    world, pid = real_host
    ref = world.initiative(pid, "Repair the checkout", status="approved")
    world.svc.pause(pid)
    bridge = KanbanBridge(world.svc, world.adapter)
    with pytest.raises(ServiceError, match="is paused; resume it before giving work to a bot"):
        bridge.bind(ref, assignee=BOT)
    assert world.work.list(pid) == [], "nothing was put on the board"
    world.svc.resume(pid)
    cards = bridge.bind(ref, assignee=BOT)["card_ids"]
    assert world.work.get(pid, cards[0])["status"] == "in_progress"


def _bulk_transfer(world, pid, ref, from_profile, to_profile):
    from hermes_project_stewardship.persistence.transfer import TransferSaga

    record = world.adapter.get_work(pid, "task", ref)
    return TransferSaga(world.store, world.adapter).execute(
        op_id=f"op-{ref}", idempotency_key=f"k-{ref}", project_id=pid,
        from_profile=from_profile, to_profile=to_profile,
        items=[{"id": ref, "kind": "task", "status": record["status"],
                "revision": int(record.get("revision") or 0)}],
    )


def test_a_bulk_transfer_to_a_bot_starts_the_item_like_giving_it_does(real_host):
    world, pid = real_host
    ref = new_item(world, pid, "Handed over in bulk")["ref"]
    world.work.assign_item(pid, ref, "a-person", actor=HUMAN)
    outcome = _bulk_transfer(world, pid, ref, "a-person", BOT)
    assert outcome["state"] == "completed", outcome
    assert world.adapter.get_work(pid, "task", ref)["status"] == "ready"
    assert a_bot_gets(world, pid) == [ref]
    assert world.work.get(pid, ref)["status"] == "in_progress"


def test_failed_bulk_start_restores_owner_of_a_waiting_card(real_host, monkeypatch):
    """On Hermes without native backlog, only the stored word is 'blocked'."""
    world, pid = real_host
    board = world.adapter.project_board(pid)
    with world.adapter.host._kanban(board) as (kb, _, _):
        monkeypatch.setattr(kb, "VALID_INITIAL_STATUSES", set(kb.VALID_INITIAL_STATUSES) - {"backlog"})
    ref = new_item(world, pid, "Still waiting for a person")["ref"]
    world.work.assign_item(pid, ref, "a-person", actor=HUMAN)
    with world.adapter.host._kanban(board) as (kb, conn, _):
        assert kb.get_task(conn, ref).status == "blocked"
    assert world.adapter.get_work(pid, "task", ref)["status"] == "backlog"

    def refuse_start(*args, **kwargs):
        raise RuntimeError("the board is busy")

    monkeypatch.setattr(world.adapter, "transition_work", refuse_start)
    outcome = _bulk_transfer(world, pid, ref, "a-person", BOT)
    assert outcome["state"] == "failed", outcome
    card = world.adapter.get_work(pid, "task", ref)
    assert (card["assignee"], card["status"]) == ("a-person", "backlog"), outcome
    assert "taken back to a-person" in outcome["failed_items"][0]["detail"]
    assert a_bot_gets(world, pid) == []


def test_a_genuine_block_does_not_pass_a_waiting_card_guard(real_host):
    from hermes_project_stewardship.persistence.transfer import TaskStateConflict

    world, pid = real_host
    ref = new_item(world, pid, "Blocked after starting", BOT)["ref"]
    world.work.transition(pid, ref, "blocked", actor=HUMAN)
    card = world.adapter.get_work(pid, "task", ref)
    assert card["status"] == "blocked" and card["assignee"] == BOT
    guard = {"expect_assignee": BOT, "eligible_statuses": ["backlog", "triage"],
             "claim_lock_absent": True, "expected_revision": card["revision"]}
    with pytest.raises(TaskStateConflict):
        world.adapter.assign_task_if_unchanged(ref, BOT, "a-person", guard)
    assert world.adapter.get_work(pid, "task", ref)["assignee"] == BOT


def test_lost_bulk_start_reply_keeps_the_bot_queued_behind_a_dependency(real_host, monkeypatch):
    world, pid = real_host
    first, then = (new_item(world, pid, title)["ref"] for title in ("First", "Then"))
    world.adapter.link_work(pid, first, then)
    world.work.assign_item(pid, then, "a-person", actor=HUMAN)
    move = world.adapter.transition_work

    def move_but_lose_reply(*args, **kwargs):
        move(*args, **kwargs)
        raise RuntimeError("the reply was lost")

    with monkeypatch.context() as patch:
        patch.setattr(world.adapter, "transition_work", move_but_lose_reply)
        outcome = _bulk_transfer(world, pid, then, "a-person", BOT)
    card = world.adapter.get_work(pid, "task", then)
    assert (card["assignee"], card["status"]) == (BOT, "todo"), outcome
    assert outcome["state"] == "completed" and outcome["completed_items"] == 1
    assert a_bot_gets(world, pid) == []
    world.work.transition(pid, first, "done", actor=HUMAN)
    assert a_bot_gets(world, pid) == [then]
    assert world.adapter.get_work(pid, "task", then)["assignee"] == BOT


def test_a_bulk_transfer_to_a_bot_is_refused_while_the_project_is_paused(real_host):
    world, pid = real_host
    ref = new_item(world, pid, "Kept while paused")["ref"]
    world.work.assign_item(pid, ref, "a-person", actor=HUMAN)
    world.svc.pause(pid)
    with pytest.raises(ServiceError, match="is paused; resume it before giving work to a bot"):
        _bulk_transfer(world, pid, ref, "a-person", BOT)
    assert world.adapter.get_work(pid, "task", ref)["assignee"] == "a-person"
    assert a_bot_gets(world, pid) == []
    world.svc.resume(pid)
    assert _bulk_transfer(world, pid, ref, "a-person", BOT)["state"] == "completed"
    assert a_bot_gets(world, pid) == [ref]


@pytest.mark.parametrize("bot", [BOT, None])
def test_an_approved_initiative_starts_with_the_bot_it_was_given_to(real_host, bot):
    world, pid = real_host
    ref = world.initiative(pid, "Repair the checkout", status="approved")
    cards = KanbanBridge(world.svc, world.adapter).bind(ref, assignee=bot)["card_ids"]
    a_bot_gets(world, pid)
    assert world.work.get(pid, cards[0])["status"] == ("in_progress" if bot else "backlog")


def test_new_task_and_epic_read_back_as_backlog(real_host):
    world, pid = real_host
    task = world.work.create_item(pid, "task", "New task", actor=HUMAN)["ref"]
    epic = world.work.create_item(pid, "epic", "New epic", actor=HUMAN)["ref"]
    rows = {row["ref"]: row for row in world.work.list(pid)}
    assert rows[task]["canonical_status"] == "backlog"  # whichever state this Hermes keeps it in
    assert rows[task]["status"] == "backlog"  # what the board receives
    assert rows[epic]["status"] == "backlog"
    assert world.work.get(pid, task)["status"] == "backlog"


def test_an_item_an_earlier_version_saved_is_still_in_the_backlog(real_host):
    world, pid = real_host
    host = world.adapter.host
    with host._kanban(world.adapter.project_board(pid)) as (kb, conn, board):
        old = kb.create_task(conn, title="From before", tenant="dockyard:task", triage=True, board=board)
    item = next(row for row in world.work.list(pid) if row["title"] == "From before")
    assert item["status"] == "backlog"
    assert host.transition_task(old, "ready", board=board)["status"] == "ready"


def test_an_item_that_cannot_be_done_yet_goes_on_waiting(real_host):
    """Refusing it must not start it as soon as the item before it is done."""
    world, pid = real_host
    first, then = (world.work.create_item(pid, "task", title, actor=HUMAN)["ref"] for title in ("First", "Then"))
    world.adapter.link_work(pid, first, then)
    with pytest.raises(Exception, match="rejected"):
        world.work.transition(pid, then, "done", actor=HUMAN)
    world.work.transition(pid, first, "done", actor=HUMAN)
    with world.adapter.host._kanban(world.adapter.project_board(pid)) as (kb, conn, _):
        kb.recompute_ready(conn)
        assert kb.list_tasks(conn, status="ready") == []
    assert world.work.get(pid, then)["status"] == "backlog"


def test_each_move_lands_in_a_board_column(real_host):
    world, pid = real_host
    seen = {}
    walker = world.work.create_item(pid, "task", "Walks the board", actor=HUMAN)["ref"]
    seen["new"] = world.work.get(pid, walker)["status"]
    for target in ("in_progress", "in_review", "done"):
        world.work.transition(pid, walker, target, actor=HUMAN)
        seen[target] = world.work.get(pid, walker)["status"]
    stuck = world.work.create_item(pid, "task", "Gets blocked", actor=HUMAN)["ref"]
    world.work.transition(pid, stuck, "in_progress", actor=HUMAN)
    world.work.transition(pid, stuck, "blocked", actor=HUMAN)
    seen["blocked"] = world.work.get(pid, stuck)["status"]
    assert seen == {
        "new": "backlog",
        "in_progress": "in_progress",
        "in_review": "in_review",
        "done": "done",
        "blocked": "blocked",
    }


def test_a_competing_writer_cannot_get_between_the_guard_and_the_write(real_host, monkeypatch):
    """The reviewer's second race, through the real host: a second writer tries to change who holds the card
    at the very moment the guard is read. The guard and the write are one transaction, so the other writer
    is refused by the database and the card is left as the guard saw it."""
    import sqlite3

    world, pid = real_host
    ref = new_item(world, pid, "Raced at the write")["ref"]
    world.work.assign_item(pid, ref, "gone", actor=HUMAN)
    host = world.adapter.host
    board = world.adapter.project_board(pid)
    record = world.adapter.get_work(pid, "task", ref)
    from hermes_project_stewardship.persistence.transfer import TransferEligibility
    guard = {"expect_assignee": "gone", "eligible_statuses": sorted(TransferEligibility.ELIGIBLE_STATUSES),
             "claim_lock_absent": True, "expected_revision": int(record["revision"])}
    refused = []
    armed = {"once": True}

    with host._kanban(board) as (kb, conn, _):
        real_get = kb.get_task
        db_file = conn.execute("PRAGMA database_list").fetchone()[2]

        def get_task_then_compete(connection, task_id, *args, **kwargs):
            row = real_get(connection, task_id, *args, **kwargs)
            if armed["once"]:  # only while the guard is being read, not on the read-back after the commit
                armed["once"] = False
                other = sqlite3.connect(db_file, timeout=0.05)
                try:
                    other.execute("UPDATE tasks SET assignee = 'third' WHERE id = ?", (task_id,))
                    other.commit()
                except sqlite3.OperationalError as error:  # the write this transaction is holding
                    refused.append(str(error))
                finally:
                    other.close()
            return row

        monkeypatch.setattr(kb, "get_task", get_task_then_compete)
        try:
            assigned = host.assign_task_if_unchanged(ref, "gone", "new", guard, board=board)
        finally:
            monkeypatch.setattr(kb, "get_task", real_get)
    assert refused and "locked" in refused[0].lower(), "the second writer could not write inside the transaction"
    assert assigned["assignee"] == "new", (assigned.get("assignee"), refused)
    assert world.adapter.get_work(pid, "task", ref)["assignee"] == "new"
    events = world.adapter.host.get_task_events(ref, board=board)
    assert any(e["kind"] == "assigned" and e["payload"].get("from") == "gone" for e in events), \
        "core's own assigned event is recorded, as it is for a plain assign"


def test_a_take_back_through_the_real_adapter_leaves_a_newer_holder_alone(real_host, monkeypatch):
    """The reviewer's race, through the real adapter: somebody else takes the card between the
    snapshot and the take-back. The conditional take-back must conflict, never overwrite."""
    from hermes_project_stewardship.persistence.transfer import TransferSaga

    world, pid = real_host
    ref = new_item(world, pid, "Raced over")["ref"]
    world.work.assign_item(pid, ref, "gone", actor=HUMAN)
    state = {"armed": False}
    real_get = world.adapter.get_task

    def get_task(task_id, *args, **kwargs):
        snapshot = real_get(task_id, *args, **kwargs)
        if state["armed"]:
            state["armed"] = False
            world.adapter.assign_work(pid, "task", ref, "another")
        return snapshot

    def failing_transition(project_id, kind, item_id, status):
        state["armed"] = True
        raise RuntimeError("the board is busy")

    monkeypatch.setattr(world.adapter, "get_task", get_task)
    monkeypatch.setattr(world.adapter, "transition_work", failing_transition)
    record = world.adapter.get_work(pid, "task", ref)
    outcome = TransferSaga(world.store, world.adapter).execute(
        op_id="op-race", idempotency_key="k-race", project_id=pid,
        from_profile="gone", to_profile=BOT,
        items=[{"id": ref, "kind": "task", "status": record["status"],
                "revision": int(record.get("revision") or 0)}],
    )
    assert outcome["state"] == "failed", outcome
    assert "left as it is" in outcome["failed_items"][0]["detail"]
    assert world.adapter.get_work(pid, "task", ref)["assignee"] == "another", "the newer holder survived"


def test_only_the_bots_hermes_starts_work_for_are_offered(real_host):
    """The real dispatcher's answer to a real config file."""
    host = real_host[0].adapter.host
    for name in ("coder", "idle"):
        (host.hermes_home / "profiles" / name).mkdir(parents=True, exist_ok=True)

    def offered(settings):
        (host.hermes_home / "config.yaml").write_text(settings, encoding="utf-8")
        return [profile["name"] for profile in host.list_dispatchable_profiles()]

    assert {"default", "coder", "idle"} <= set(offered("{}\n"))
    assert offered("kanban:\n  dispatch_profiles: [coder, default]\n") == ["default", "coder"]
    assert offered("kanban:\n  dispatch_profiles: []\n") == []
    assert offered("kanban:\n  dispatch_profiles: any\n") == [], "Hermes reads it as a name, and nobody has it"
