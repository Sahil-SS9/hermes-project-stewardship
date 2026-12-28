from pathlib import Path
import os

import pytest

from hermes_project_stewardship.kanban.vanilla_host import HostError, ProjectKanbanHost


def require_native():
    try:
        from hermes_cli import kanban_db
    except ImportError:
        if os.environ.get("STEWARD_REQUIRE_NATIVE_HOST") == "1":
            pytest.fail("Native host lane requires a real pinned Hermes runtime")
        pytest.skip("optional native Hermes runtime not installed")
    return kanban_db


@pytest.mark.usefixtures("tmp_path")
def test_vanilla_host_provisions_project_board_and_task(tmp_path: Path, monkeypatch):
    require_native()
    monkeypatch.delenv("HERMES_DELEGATED_CHILD_CONTEXT", raising=False)
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(tmp_path / "native-root"))
    repo = tmp_path / "repo"
    repo.mkdir()
    host = ProjectKanbanHost(hermes_home=tmp_path / "hermes")

    result = host.provision_project(
        name="Demo",
        slug="demo",
        description="mission",
        repo_path=str(repo),
        lead_profile="default",
        idempotency_key="demo-1",
    )
    project = host.get_project(result["project"]["id"])
    task = host.create_task(
        title="Task",
        project_id=project["id"],
        task_kind="task",
        initial_status="backlog",
        board="demo",
    )

    assert result["status"] == "complete"
    assert project["board_slug"] == "demo"
    assert task["status"] == "backlog"
    assert host.get_task(task["id"], board="demo")["task"]["id"] == task["id"]


@pytest.fixture()
def native_host(tmp_path, monkeypatch):
    require_native()
    monkeypatch.delenv("HERMES_DELEGATED_CHILD_CONTEXT", raising=False)
    monkeypatch.setenv("HERMES_KANBAN_HOME", str(tmp_path / "native-root"))
    repo = tmp_path / "repo"
    repo.mkdir()
    host = ProjectKanbanHost(hermes_home=tmp_path / "hermes", board="demo")
    host.provision_project(name="Demo", slug="demo", description="mission",
                           repo_path=str(repo), lead_profile="default",
                           idempotency_key="demo")
    return host


def hermes_looks(host):
    """One look of Hermes's gateway with its default settings: what its AI would take, and what a bot would get."""
    from hermes_cli.kanban_decompose import list_triage_ids

    with host._kanban() as (kb, conn, _):
        kb.recompute_ready(conn)
        ready = [task.id for task in kb.list_tasks(conn, status="ready")]
        return {"for the AI": list_triage_ids(), "for a bot": ready}


@pytest.fixture(params=["this Hermes", "0.21.0 to 0.21.2"])
def each_hermes(request, native_host, monkeypatch):
    """The older ones make the same card without a note that it was blocked."""
    if request.param != "this Hermes":
        with native_host._kanban() as (kb, _, _):
            create = kb.create_task

            def without_a_note(conn, **card):
                task_id = create(conn, **card)
                conn.execute("DELETE FROM task_events WHERE task_id=? AND kind='blocked'", (task_id,))
                return task_id

            monkeypatch.setattr(kb, "create_task", without_a_note)
            monkeypatch.setattr(kb, "VALID_INITIAL_STATUSES", {"running", "blocked"})
    return native_host


def test_nothing_starts_a_backlog_card_before_somebody_does(each_hermes):
    host = each_hermes
    task, epic = host.create_task(title="An idea", assignee="default"), host.create_epic(title="A group of ideas")
    for _ in range(2):
        assert hermes_looks(host) == {"for the AI": [], "for a bot": []}
    with host._kanban() as (kb, conn, _):
        assert kb.get_task(conn, task["id"]).status in kb.VALID_STATUSES
        assert kb.claim_task(conn, task["id"], claimer="proof") is None
    assert [task["status"], host.get_task(task["id"])["task"]["status"], host.list_tasks()["items"][0]["status"]] == ["backlog"] * 3
    assert [epic["status"], host.get_epic(epic["id"])["status"]] == ["backlog"] * 2
    assert host.transition_task(task["id"], "backlog")["status"] == "backlog", "it is there already"
    assert host.transition_task(task["id"], "ready")["status"] == "ready"
    assert hermes_looks(host) == {"for the AI": [], "for a bot": [task["id"]]}


def test_a_card_that_waits_can_be_finished_right_away(native_host):
    task, epic = native_host.create_task(title="Not needed any more"), native_host.create_epic(title="Done anyway")
    assert native_host.transition_task(task["id"], "done", summary="no longer needed")["status"] == "done"
    assert native_host.update_epic(epic["id"], status="done")["status"] == "done"


def test_what_cannot_be_finished_yet_goes_on_waiting(each_hermes):
    first, then = (each_hermes.create_task(title=title, assignee="default")["id"] for title in ("First", "Then"))
    each_hermes.link_tasks(first, then)
    with pytest.raises(HostError, match="transition"):
        each_hermes.transition_task(then, "done", summary="too early")
    each_hermes.transition_task(first, "done", summary="finished")
    assert hermes_looks(each_hermes) == {"for the AI": [], "for a bot": []}
    assert each_hermes.get_task(then)["task"]["status"] == "backlog"


def test_a_card_somebody_blocked_is_not_in_the_backlog(native_host):
    ours = [native_host.create_task(title=title)["id"] for title in ("Blocked by hand", "Gave up")]
    for task_id in ours:
        native_host.transition_task(task_id, "ready")
    native_host.block_task(ours[0], reason="Which colour?")
    with native_host._kanban() as (kb, conn, _):
        conn.execute("UPDATE tasks SET status='blocked' WHERE id=?", (ours[1],))  # as Hermes does after too many crashes, without a note
        conn.commit()
        theirs = kb.create_task(conn, title="Asks for a person", initial_status="blocked")
    states = {task["title"]: task["status"] for task in native_host.list_tasks()["items"]}
    assert states == {"Blocked by hand": "blocked", "Gave up": "blocked", "Asks for a person": "blocked"}
    assert native_host.get_task(theirs)["task"]["status"] == "blocked"
    with pytest.raises(HostError, match="transition"):
        native_host.transition_task(ours[0], "backlog")


def test_waiting_is_no_reason_for_a_block(native_host):
    task = native_host.create_task(title="Parked")["id"]
    assert "blocked" not in [event["kind"] for event in native_host.get_task_events(task)]
    native_host.transition_task(task, "ready")
    native_host.block_task(task, reason="Which colour?")
    assert [event["payload"]["reason"] for event in native_host.get_task_events(task) if event["kind"] == "blocked"] == ["Which colour?"]


def test_what_an_earlier_version_left_in_triage_still_works(native_host):
    with native_host._kanban() as (kb, conn, _):
        old = [kb.create_task(conn, title=f"Old {n}", tenant="dockyard:task", triage=True) for n in range(2)]
    assert native_host.transition_task(old[0], "backlog")["status"] == "triage"
    assert native_host.transition_task(old[0], "ready")["status"] == "ready"
    assert native_host.transition_task(old[1], "done", summary="no longer needed")["status"] == "done"


def test_claim_review_complete_preserves_native_events_and_run_history(native_host):
    task = native_host.create_task(title="Lifecycle", initial_status="backlog")
    native_host.assign_task(task["id"], "default")
    assert native_host.transition_task(task["id"], "ready")["status"] == "ready"
    with native_host._kanban() as (kb, conn, _):
        claimed = kb.claim_task(conn, task["id"], claimer="proof")
        assert claimed is not None
        run_id = claimed.current_run_id
    with pytest.raises(HostError, match="claim|transition"):
        native_host.transition_task(task["id"], "review")
    reviewed = native_host.transition_task(task["id"], "review", expected_run_id=run_id,
                                           summary="actual review handoff")
    assert reviewed["status"] == "review"
    with native_host._kanban() as (kb, conn, _):
        ended = kb.get_run(conn, run_id)
        assert ended.ended_at is not None
        assert ended.outcome == "review_requested"
    native_host.transition_task(task["id"], "done", summary="accepted")
    with native_host._kanban() as (kb, conn, _):
        row = kb.get_task(conn, task["id"])
        assert row.status == "done"
        assert row.current_run_id is None
        assert row.claim_lock is None
        kinds = {event.kind for event in kb.list_events(conn, task["id"])}
        assert {"created", "assigned", "claimed", "review_requested", "completed"} <= kinds


def test_idempotent_create_never_rewinds_completed_work(native_host):
    task = native_host.create_task(title="Replay", initial_status="ready",
                                   idempotency_key="replay")
    native_host.transition_task(task["id"], "done", summary="finished once")
    with native_host._kanban() as (kb, conn, _):
        before = len(kb.list_events(conn, task["id"]))
    replay = native_host.create_task(title="Replay", initial_status="ready",
                                     idempotency_key="replay")
    assert replay["id"] == task["id"]
    assert replay["status"] == "done"
    with native_host._kanban() as (kb, conn, _):
        assert len(kb.list_events(conn, task["id"])) == before


def test_dependencies_gate_ready_and_completion(native_host):
    """A real Hermes link still gates the blocked task: workflow steps rely on it.

    Until 04/10 this test made the link by giving the child a parent. Owner
    decision 4 = B moved parents off Hermes links (they group, never block), so
    the link is now made explicitly; the gating it proves is unchanged.
    """
    blocker = native_host.create_task(title="Blocker", initial_status="ready")
    blocked = native_host.create_task(title="Blocked", initial_status="ready")
    native_host.link_tasks(blocker["id"], blocked["id"])
    with native_host._kanban() as (kb, conn, _):
        assert kb.get_task(conn, blocked["id"]).status == "todo"
    with pytest.raises(HostError):
        native_host.transition_task(blocked["id"], "done")
    native_host.transition_task(blocker["id"], "done", summary="blocker finished")
    with native_host._kanban() as (kb, conn, _):
        kb.recompute_ready(conn)
        assert kb.get_task(conn, blocked["id"]).status == "ready"
    native_host.transition_task(blocked["id"], "done", summary="blocked finished")


# --- Owner decision 4 = B (04/10): a parent only groups, it never blocks ---

def test_parent_groups_without_blocking(native_host):
    parent = native_host.create_task(title="Parent", initial_status="ready")
    child = native_host.create_task(title="Child", initial_status="ready",
                                    parent_task_id=parent["id"])
    assert child["parent_task_id"] == parent["id"]
    assert native_host.get_task(child["id"])["task"]["parent_task_id"] == parent["id"]
    listed = {item["id"]: item for item in native_host.list_tasks()["items"]}
    assert listed[child["id"]]["parent_task_id"] == parent["id"]
    assert listed[parent["id"]]["parent_task_id"] is None
    # Not a Hermes link, so it never shows as "blocked by" and never gates.
    assert native_host.list_links(child["id"])["items"] == []
    with native_host._kanban() as (kb, conn, _):
        assert kb.get_task(conn, child["id"]).status == "ready"
    done = native_host.transition_task(child["id"], "done", summary="child finished first")
    assert done["status"] == "done"
    assert done["parent_task_id"] == parent["id"]


def test_parent_can_be_changed_and_cleared(native_host):
    first = native_host.create_task(title="First", initial_status="ready")
    second = native_host.create_task(title="Second", initial_status="ready")
    child = native_host.create_task(title="Child", initial_status="ready",
                                    parent_task_id=first["id"])
    moved = native_host.update_task(child["id"], parent_task_id=second["id"])
    assert moved["parent_task_id"] == second["id"]  # replaced, not added
    assert native_host.list_links(child["id"])["items"] == []
    cleared = native_host.update_task(child["id"], parent_task_id=None)
    assert cleared["parent_task_id"] is None
    assert native_host.get_task(child["id"])["task"]["parent_task_id"] is None
    renamed = native_host.update_task(child["id"], title="Renamed")
    assert renamed["parent_task_id"] is None  # an unrelated edit leaves the parent alone


def test_bad_parent_update_is_rejected_before_any_write(native_host):
    parent = native_host.create_task(title="Parent", initial_status="ready")
    child = native_host.create_task(title="Child", initial_status="ready",
                                    parent_task_id=parent["id"])
    grandchild = native_host.create_task(title="Grandchild", initial_status="ready",
                                         parent_task_id=child["id"])
    for bad in ("t_000000000000", child["id"], grandchild["id"]):  # missing, itself, its own child
        with pytest.raises(HostError):
            native_host.update_task(child["id"], title="Renamed", parent_task_id=bad)
    task = native_host.get_task(child["id"])["task"]
    assert task["title"] == "Child"
    assert task["parent_task_id"] == parent["id"]


def test_epic_parent_groups_without_a_link(native_host):
    outer = native_host.create_epic(title="Outer")
    inner = native_host.create_epic(title="Inner", parent_epic_id=outer["id"])
    assert inner["parent_task_id"] == outer["id"]
    assert native_host.get_epic(inner["id"])["parent_task_id"] == outer["id"]
    listed = {item["id"]: item for item in native_host.list_epics()["items"]}
    assert listed[inner["id"]]["parent_task_id"] == outer["id"]
    assert native_host.list_links(inner["id"])["items"] == []
    renamed = native_host.update_epic(inner["id"], title="Inner renamed")
    assert renamed["parent_task_id"] == outer["id"]  # an unrelated edit leaves the parent alone
    cleared = native_host.update_epic(inner["id"], parent_epic_id=None)
    assert cleared["parent_task_id"] is None
    assert native_host.get_epic(inner["id"])["parent_task_id"] is None
    with native_host._kanban() as (kb, conn, _):
        before = len(kb.list_tasks(conn))
    with pytest.raises(HostError):
        native_host.create_epic(title="Orphan", parent_epic_id="t_000000000000")
    with native_host._kanban() as (kb, conn, _):
        assert len(kb.list_tasks(conn)) == before


def test_a_deleted_parent_reads_as_no_parent(native_host):
    parent = native_host.create_task(title="Parent", initial_status="ready")
    child = native_host.create_task(title="Child", initial_status="ready",
                                    parent_task_id=parent["id"])
    with native_host._kanban() as (kb, conn, _):
        assert kb.delete_task(conn, parent["id"])
    assert native_host.get_task(child["id"])["task"]["parent_task_id"] is None
    listed = {item["id"]: item for item in native_host.list_tasks()["items"]}
    assert listed[child["id"]]["parent_task_id"] is None


def test_parents_are_kept_beside_the_boards_and_never_in_the_host_database(native_host):
    parent = native_host.create_task(title="Parent", initial_status="ready")
    native_host.create_task(title="Child", initial_status="ready", parent_task_id=parent["id"])
    store = native_host.kanban_home / "dockyard" / "work-parents.db"
    assert store.is_file()
    with native_host._kanban() as (kb, conn, _):
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert conn.execute("SELECT COUNT(*) FROM task_links").fetchone()[0] == 0
    assert not any("parent" in name for name in tables - {"task_links"})  # no host schema change


def test_block_closes_run_and_retains_reason(native_host):
    task = native_host.create_task(title="Block", assignee="default", initial_status="ready")
    with native_host._kanban() as (kb, conn, _):
        claimed = kb.claim_task(conn, task["id"], claimer="proof")
        run_id = claimed.current_run_id
    native_host.block_task(task["id"], reason="Waiting for sandbox dependency",
                            expected_run_id=run_id)
    with native_host._kanban() as (kb, conn, _):
        assert kb.get_run(conn, run_id).ended_at is not None
        row = kb.get_task(conn, task["id"])
        assert row.current_run_id is None
        assert "Waiting for sandbox dependency" in str(kb.list_events(conn, task["id"]))
    assert native_host.transition_task(task["id"], "ready")["status"] == "ready"


@pytest.mark.parametrize("bad", [{"initial_status": "not-a-status"},
                                 {"parent_task_id": "t_000000000000"}])
def test_invalid_create_does_not_leave_an_orphan(native_host, bad):
    with native_host._kanban() as (kb, conn, _):
        before = len(kb.list_tasks(conn))
    with pytest.raises((HostError, ValueError)):
        native_host.create_task(title="Must not remain", **bad)
    with native_host._kanban() as (kb, conn, _):
        assert len(kb.list_tasks(conn)) == before


# --- P1.6: create_epic must use supported native operations only ---

def test_create_epic_never_uses_status_sql_and_is_not_claimable(native_host):
    epic = native_host.create_epic(title="Epic A", description="grouping")
    assert epic["task_kind"] == "epic"
    with native_host._kanban() as (kb, conn, _):
        row = kb.get_task(conn, epic["id"])
        # grouping epics must never sit in a claimable execution state
        assert row.status in ("backlog", "blocked")
        assert row.claim_lock is None and row.claim_expires is None
        # native events only — the row must carry a real created event
        kinds = [event.kind for event in kb.list_events(conn, epic["id"])]
        assert "created" in kinds
        # not claimable as agent work via the native claim path
        assert kb.claim_task(conn, epic["id"], claimer="proof") is None
    assert native_host.get_epic(epic["id"])["id"] == epic["id"]
    with pytest.raises(HostError, match="task"):
        native_host.get_task(epic["id"])


def test_create_epic_done_goes_through_native_completion(native_host):
    epic = native_host.create_epic(title="Epic B", status="done")
    with native_host._kanban() as (kb, conn, _):
        row = kb.get_task(conn, epic["id"])
        assert row.status == "done"
        assert row.completed_at is not None
        kinds = {event.kind for event in kb.list_events(conn, epic["id"])}
        assert "created" in kinds
        assert "completed" in kinds


def test_create_epic_invalid_status_rejected_before_write(native_host):
    with native_host._kanban() as (kb, conn, _):
        before = len(kb.list_tasks(conn))
    with pytest.raises(HostError, match="status must be active or done"):
        native_host.create_epic(title="Epic C", status="archived")
    with native_host._kanban() as (kb, conn, _):
        assert len(kb.list_tasks(conn)) == before


def test_epic_parent_ownership_gates_children_and_epic_cannot_be_child_work(native_host):
    epic = native_host.create_epic(title="Epic Parent")
    child = native_host.create_task(title="Child", initial_status="ready")
    native_host.link_tasks(epic["id"], child["id"])
    with native_host._kanban() as (kb, conn, _):
        assert kb.get_task(conn, child["id"]).status == "todo"
        kb.recompute_ready(conn)
        assert kb.get_task(conn, child["id"]).status == "todo"  # epic not done -> gated
    native_host.update_epic(epic["id"], status="done")
    with native_host._kanban() as (kb, conn, _):
        kb.recompute_ready(conn)
        assert kb.get_task(conn, child["id"]).status == "ready"
    native_host.transition_task(child["id"], "done", summary="child finished")
    with native_host._kanban() as (kb, conn, _):
        assert kb.get_task(conn, epic["id"]).status == "done"
        assert kb.get_task(conn, child["id"]).status == "done"
    # epic can never be moved into an executable lane as child work
    with pytest.raises(HostError, match="transition"):
        native_host.transition_task(epic["id"], "review")


def test_update_task_validates_before_any_write(native_host):
    task = native_host.create_task(title="Original", initial_status="backlog")
    with native_host._kanban() as (kb, conn, _):
        before_events = len(kb.list_events(conn, task["id"]))
    with pytest.raises(HostError, match="work type is not supported"):
        native_host.update_task(task["id"], title="Renamed", task_kind="not-a-kind")
    with native_host._kanban() as (kb, conn, _):
        row = kb.get_task(conn, task["id"])
        assert row.title == "Original"  # no partial write
        assert len(kb.list_events(conn, task["id"])) == before_events


def _events(host, task_id, kind):
    with host._kanban() as (_kb, conn, _):
        return [row[0] for row in conn.execute(
            "SELECT payload FROM task_events WHERE task_id=? AND kind=? ORDER BY id", (task_id, kind))]


def _guard(record, assignee):
    return {"expect_assignee": assignee, "eligible_statuses": [record["status"]],
            "claim_lock_absent": True, "expected_revision": record["revision"]}


def test_guarded_transfer_assigns_through_core_and_records_the_assigned_event(native_host):
    # Catalog review (PR #136752): core's assign_task records the `assigned`
    # event and resets the failure streak; the plugin no longer writes the row.
    task = native_host.create_task(title="Move me", assignee="alice", initial_status="ready")
    record = native_host.get_task(task["id"])["task"]
    with native_host._kanban() as (_kb, conn, _):
        conn.execute("UPDATE tasks SET consecutive_failures=3, last_failure_error='x' WHERE id=?", (task["id"],))
        conn.commit()
    before = len(_events(native_host, task["id"], "assigned"))
    result = native_host.assign_task_if_unchanged(task["id"], "alice", "bob", _guard(record, "alice"))
    assert result["assignee"] == "bob"
    payloads = _events(native_host, task["id"], "assigned")
    assert len(payloads) == before + 1 and '"bob"' in payloads[-1]
    with native_host._kanban() as (_kb, conn, _):
        row = conn.execute("SELECT consecutive_failures, last_failure_error FROM tasks WHERE id=?", (task["id"],)).fetchone()
    assert tuple(row) == (0, None)


def test_guarded_transfer_refuses_without_writing_when_a_guard_fails(native_host):
    task = native_host.create_task(title="Stay put", assignee="alice", initial_status="ready")
    record = native_host.get_task(task["id"])["task"]
    before = len(_events(native_host, task["id"], "assigned"))
    stale = dict(_guard(record, "alice"), expected_revision=int(record["revision"]) + 1)
    for guard, code in ((_guard(record, "carol"), "assignee_changed"), (stale, "revision_changed"),
                        (dict(_guard(record, "alice"), eligible_statuses=["review"]), "claimed_or_running")):
        with pytest.raises(HostError) as caught:
            native_host.assign_task_if_unchanged(task["id"], "alice", "bob", guard)
        assert caught.value.message == code
    assert native_host.get_task(task["id"])["task"]["assignee"] == "alice"
    assert len(_events(native_host, task["id"], "assigned")) == before


def _live_boards_listing() -> list[str]:
    # Read-only snapshot of the operator's shared boards root: the same
    # listing the testboards cleanup (15/10/2026) used to prove the leak.
    live_boards = Path.home() / ".hermes" / "kanban" / "boards"
    if not live_boards.is_dir():
        return []
    return sorted(p.name for p in live_boards.iterdir())


def test_provisioning_from_an_isolated_home_never_escapes_the_test_home(
    tmp_path: Path, monkeypatch
):
    """Regression (testboards cleanup, 15/10/2026): provisioning from an
    isolated test home must create the board inside the pinned test home and
    never under the operator's shared boards dir. The cleanup found the live
    `alpha`/`demo` boards were pytest-born from unpinned test hosts."""
    require_native()
    live_before = _live_boards_listing()

    monkeypatch.setenv("HERMES_KANBAN_HOME", str(tmp_path / "native-root"))
    repo = tmp_path / "repo"
    repo.mkdir()
    host = ProjectKanbanHost(hermes_home=tmp_path / "hermes")

    # Even with the shared-root runtime importable, the per-test pin decides
    # the kanban home; the hermes_home ctor arg alone must never anchor it.
    assert host.kanban_home == tmp_path / "native-root"

    host.provision_project(
        name="Isolated", slug="isolated", description="never escapes",
        repo_path=str(repo), lead_profile="default",
        idempotency_key="isolated-1", board_slug="isolated",
    )

    board_dir = Path(tmp_path / "native-root") / "kanban" / "boards" / "isolated"
    assert board_dir.is_dir(), "the created board must live inside the test home"

    assert _live_boards_listing() == live_before, \
        "provisioning leaked into the operator boards dir"
