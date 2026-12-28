"""Real-host statuses: every item reaches the board in one of its five columns, and waits there until a bot gets it.

The practice server's sample board only knows the app's own words, so no
fake-backed test sees what a real Hermes calls them. Up to 0.5.8 a Backlog item
was saved as Hermes `triage`; the app still reads and moves those.
"""
from __future__ import annotations

import pytest

from hermes_project_stewardship.dockyard import Actor, ActorKind
from hermes_project_stewardship.kanban.bridge import KanbanBridge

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
