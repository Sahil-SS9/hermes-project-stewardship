"""Progress is judged on the real board, never on an empty stand-in.

``stewardctl roadmap`` and the prompt that an initiative is ready to confirm
built a reference board of their own, which never holds a card. The command
refused to place a card that was there, and the prompt never came (27/12/2026).
The bots' status had the same fault, see test_bot_status_reads_the_board.py.
"""

from __future__ import annotations

import pytest

from hermes_project_stewardship.cli.app import EXIT_OK, EXIT_REFUSED, main
from hermes_project_stewardship.kanban import host_adapter
from hermes_project_stewardship.kanban.host_adapter import KanbanAdapterError
from hermes_project_stewardship.observation.recovery import ReconcileService
from hermes_project_stewardship.persistence.store import Store

from .r2_helpers import World, make_ready

PID = "alpha"


@pytest.fixture()
def world(tmp_path):
    """In real time: the command line reads the same database by its own clock."""
    store = Store(tmp_path / "dockyard.db")
    w = World(store, store._clock)
    w.project(PID)
    yield w
    store.close()


@pytest.fixture()
def real_board(world, monkeypatch):
    """The board Hermes answers with holds the cards of ``world``."""
    monkeypatch.setattr(host_adapter, "create_project_kanban_adapter", lambda **_: world.adapter)
    return world.adapter


@pytest.fixture()
def no_board(monkeypatch):
    def refuse(**_):
        raise KanbanAdapterError("host_contract_unavailable", "canonical project and Kanban host is unavailable")

    monkeypatch.setattr(host_adapter, "create_project_kanban_adapter", refuse)


def stewardctl(world, *words):
    return main(["--db", str(world.store.db_path), "roadmap", *words])


def status_of(world, ref):
    return world.store._conn.execute("SELECT status FROM project_initiatives WHERE ref=?", (ref,)).fetchone()[0]


def events(world, name):
    return [row["subject"] for row in world.store._conn.execute(
        "SELECT subject FROM domain_events WHERE event_type=? ORDER BY id", (name,))]


# -- the command line ---------------------------------------------------------

def test_the_command_places_a_card_that_is_on_the_board(world, real_board, capsys):
    card, goal = world.item(PID, "Checkout button works"), world.goal(PID, "Checkout works")
    assert stewardctl(world, "place", PID, "task", card, "--parent", goal) == EXIT_OK, capsys.readouterr().err
    assert world.store._conn.execute("SELECT goal_id FROM goal_tasks WHERE item_ref=?", (card,)).fetchone()[0] == goal


def test_the_command_confirms_what_the_app_shows_as_ready(world, real_board, capsys):
    ref = world.ready_initiative(PID)
    assert world.roadmap.initiative_state(PID, ref)["ready_to_confirm"] is True
    assert stewardctl(world, "confirm", PID, ref) == EXIT_OK, capsys.readouterr().err
    assert status_of(world, ref) == "completed"


def test_without_a_board_the_command_says_so_and_changes_nothing(world, no_board, capsys):
    """"Every milestone must be reached" would blame the work for a board
    that could not be read."""
    ref = world.ready_initiative(PID)
    card, goal = world.item(PID, "Checkout button works"), world.goal(PID, "Checkout works")
    for words in (("confirm", PID, ref), ("place", PID, "task", card, "--parent", goal)):
        assert stewardctl(world, *words) == EXIT_REFUSED
        said = capsys.readouterr().err
        assert "board" in said and "cannot be read" in said, said
    assert status_of(world, ref) == "executing"
    assert world.store._conn.execute("SELECT COUNT(*) FROM goal_tasks WHERE item_ref=?", (card,)).fetchone()[0] == 0


# -- the two sweeps after an observation --------------------------------------

def sweeps(world):
    return ReconcileService(world.store, object(), service=world.svc, clock=world.clock)


def failed_after_delivery(world):
    ref = world.ready_initiative(PID)
    world.confirm(PID, ref)
    goal = world.store._conn.execute("SELECT goal_id FROM project_goals WHERE project_id=?", (PID,)).fetchone()[0]
    world.ladder.set_goal_check(PID, goal, {"evaluator_type": "manual", "target": ">=1"}, actor="owner")
    world.ladder.record_goal_assessment(
        PID, goal, passed=False, evidence=["ticket:9"], trusted_principal="owner", interface="desktop")
    return ref


def test_a_person_is_asked_to_confirm_what_is_ready(world, real_board):
    ref = world.ready_initiative(PID)
    sweeps(world)._raise_ready_to_confirm(PID)
    assert events(world, "initiative.ready_to_confirm") == [ref]


@pytest.mark.parametrize("board", ["real_board", "no_board"])
def test_a_delivered_initiative_whose_check_fails_is_marked(world, request, board):
    """A failed check says enough by itself, so no board is needed for this."""
    request.getfixturevalue(board)
    ref = failed_after_delivery(world)
    sweeps(world)._regress_completed_if_checks_failed(PID)
    assert status_of(world, ref) == "regressed"


def test_without_a_board_nobody_is_asked_to_confirm(world, no_board):
    ready = world.ready_initiative(PID)
    sweeps(world)._raise_ready_to_confirm(PID)
    assert events(world, "initiative.ready_to_confirm") == []
    assert status_of(world, ready) == "executing"


def test_the_app_uses_the_board_it_was_started_with(store, svc, enabled, no_board):
    """Without Hermes the app keeps its cards on a board of its own."""
    from fastapi.testclient import TestClient

    from hermes_project_stewardship.api.server import create_app
    from hermes_project_stewardship.kanban import ReferenceKanbanAdapter

    from .test_observation_recovery import seed_observation

    svc.update_features(enabled, {"reconciliation": True}, actor="sahil", interface="api")
    app = create_app(store, kanban_adapter=ReferenceKanbanAdapter(store))
    ref = svc.propose_initiative(enabled, title="Ready", rationale="because", requires_approval=False)["ref"]
    with store.tx() as cx:
        cx.execute("UPDATE project_initiatives SET status='executing' WHERE ref=?", (ref,))
    make_ready(app, enabled, ref)
    seed_observation(store, ref=ref, project=enabled)
    answer = TestClient(app).post(f"/stewardship/v1/projects/{enabled}/reconcile",
                                  json={"actor": "sahil", "interface": "api"})
    assert answer.status_code == 200, answer.text
    assert answer.json()["observations_run"] == 1
    assert ref in [row["subject"] for row in store._conn.execute(
        "SELECT subject FROM domain_events WHERE event_type='initiative.ready_to_confirm'")]
