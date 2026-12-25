"""steward_status reads the real Hermes board, not an empty stand-in.

The bots' status tool built its own reference board, which never holds a card.
So a goal whose work was finished, and which the app showed as met, was
reported to a bot as in progress, with the board marked "ok" (24/12/2026).
"""

from __future__ import annotations

import pytest

from hermes_project_stewardship import plugin
from hermes_project_stewardship.dockyard import Actor, ActorKind
from hermes_project_stewardship.kanban import ReferenceKanbanAdapter, host_adapter
from hermes_project_stewardship.kanban.host_adapter import KanbanAdapterError
from hermes_project_stewardship.persistence.canonical_work_service import CanonicalWorkService
from hermes_project_stewardship.persistence.ladder_service import LadderService
from hermes_project_stewardship.persistence.roadmap_service import RoadmapService
from hermes_project_stewardship.runtime import _db_in, open_store
from hermes_project_stewardship.persistence.service import StewardshipService

OWNER = Actor(id="owner", display_name="owner", kind=ActorKind.HUMAN)


@pytest.fixture(autouse=True)
def fresh_plugin_state():
    plugin.PluginState.reset()
    yield
    plugin.PluginState.reset()
    plugin.PluginState.db_path = None


@pytest.fixture()
def board(store, svc, enabled):
    """The project's real board: one goal, and its only card is done."""
    adapter = ReferenceKanbanAdapter(store)
    work = CanonicalWorkService(store, adapter)
    goal = svc.create_goal(enabled, title="Checkout works", objective_ids=[], actor="owner",
                           interface="test")["goal_id"]
    card = work.create_item(enabled, "task", "Checkout button works", actor=OWNER)["ref"]
    LadderService(store, svc, work, RoadmapService(store, svc, work)).set_task_goal(
        enabled, card, goal, actor="owner", interface="test")
    work.transition(enabled, card, "done", actor=OWNER)
    return adapter


def ladder(store, enabled, monkeypatch, factory):
    monkeypatch.setattr(host_adapter, "create_project_kanban_adapter", factory)
    plugin.PluginState.db_path = store.db_path
    return plugin.tool_steward_status(enabled)["ladder"]


def test_a_bot_sees_the_goal_the_app_shows_as_met(store, enabled, board, monkeypatch):
    answer = ladder(store, enabled, monkeypatch, lambda **_: board)
    assert answer["work_host"] == "ok"
    assert (answer["goals"]["met"], answer["goals"]["in_progress"]) == (1, 0)


def test_no_board_is_said_so_never_counted_as_empty(store, enabled, board, monkeypatch):
    def no_host(**_):
        raise KanbanAdapterError("host_contract_unavailable", "canonical project and Kanban host is unavailable")

    answer = ladder(store, enabled, monkeypatch, no_host)
    assert answer["work_host"] == "unavailable"
    assert (answer["goals"]["unknown"], answer["goals"]["in_progress"]) == (1, 0)


@pytest.mark.parametrize("explicit", [False, True], ids=["root_profile", "explicit_path"])
def test_the_board_comes_from_the_root_profile(tmp_path, monkeypatch, explicit):
    """A bot runs in its own profile while the project lives in the root one.
    Hermes 0.21 keeps a project list per profile, so the board is opened from
    the root too, also when the database was put somewhere else."""
    root = tmp_path / "hermes"
    (root / "profiles" / "coder").mkdir(parents=True)
    path = tmp_path / "elsewhere.db" if explicit else _db_in(root)
    store = open_store(path)
    StewardshipService(store).enable("alpha", mission="m", lead_profile="lead", autonomy_level=2)
    store.close()
    for name in ("STEWARD_DB_PATH", "DOCKYARD_PLUGIN_DB"):
        monkeypatch.delenv(name, raising=False)
    if explicit:
        monkeypatch.setenv("STEWARD_DB_PATH", str(path))
    monkeypatch.setenv("HERMES_HOME", str(root / "profiles" / "coder"))
    monkeypatch.setattr("hermes_project_stewardship.runtime._HOST_REGISTERED", True)
    homes = []

    def factory(*, hermes_home=None, board=None):
        homes.append(hermes_home)
        raise KanbanAdapterError("host_unavailable", "not needed here")

    monkeypatch.setattr(host_adapter, "create_project_kanban_adapter", factory)
    assert plugin.tool_steward_status("alpha")["ladder"]["work_host"] == "unavailable"
    assert homes == [root]
