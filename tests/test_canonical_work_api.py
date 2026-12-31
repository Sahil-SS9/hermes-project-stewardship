"""Production API routing tests for canonical Hermes work."""
from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from hermes_project_stewardship.api.server import create_app
from hermes_project_stewardship import kanban
from hermes_project_stewardship.kanban.bridge import KanbanAdapter


class FakeCanonicalAdapter(KanbanAdapter):
    def __init__(self) -> None:
        self.items: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.by_key: dict[str, tuple[str, str, str]] = {}
        self.links: set[tuple[str, str, str]] = set()
        self.sequence = 0

    def ensure_board(self, project_id: str, slug: str) -> str:
        return slug

    def add_card(self, board_id, card) -> str:
        created = self.create_work(
            "demo",
            kind="task",
            title=card.title,
            body=card.description,
            assignee=None,
            created_by="dockyard",
        )
        return created["id"]

    def move_card(self, board_id: str, card_id: str, column: str) -> None:
        return None

    def create_work(
        self,
        project_id: str,
        *,
        kind: str,
        title: str,
        body: str | None,
        assignee: str | None,
        created_by: str,
        parent_id: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        if idempotency_key and idempotency_key in self.by_key:
            return dict(self.items[self.by_key[idempotency_key]])
        self.sequence += 1
        item_id = f"e_{self.sequence}" if kind == "epic" else f"t_{self.sequence}"
        item = {
            "id": item_id,
            "ref": item_id,
            "kind": kind,
            "type": kind,
            "project_id": project_id,
            "title": title,
            "body": body,
            "status": "active" if kind == "epic" else "backlog",
            "assignee": assignee,
            "created_by": created_by,
            "parent_task_id": parent_id,
        }
        key = (project_id, kind, item_id)
        self.items[key] = item
        if idempotency_key:
            self.by_key[idempotency_key] = key
        return dict(item)

    def list_work(self, project_id: str) -> list[dict[str, Any]]:
        return [
            dict(item)
            for (owner, _kind, _item_id), item in self.items.items()
            if owner == project_id
        ]

    def get_work(self, project_id: str, kind: str, item_id: str):
        for (owner, stored_kind, stored_id), item in self.items.items():
            if owner == project_id and stored_id == item_id:
                return dict(item)
        raise ValueError("canonical work was not found")

    def update_work(self, project_id: str, kind: str, item_id: str, **changes):
        for key, item in list(self.items.items()):
            if key[0] != project_id or key[2] != item_id:
                continue
            updated = dict(item)
            new_kind = changes.pop("kind", kind) if "kind" in changes else kind
            updated.update(changes)
            updated["kind"] = new_kind
            updated["type"] = new_kind
            if "parent_id" in changes:
                updated["parent_task_id"] = changes["parent_id"]
            self.items.pop(key)
            self.items[(project_id, new_kind, item_id)] = updated
            return dict(updated)
        raise ValueError("canonical work was not found")

    def assign_work(self, project_id: str, kind: str, item_id: str, assignee: str | None):
        for key, item in self.items.items():
            if key[0] == project_id and key[2] == item_id:
                item["assignee"] = assignee
                return dict(item)
        raise ValueError("canonical work was not found")

    def transition_work(
        self,
        project_id: str,
        kind: str,
        item_id: str,
        status: str,
    ) -> dict[str, Any]:
        for key, item in self.items.items():
            if key[0] == project_id and key[2] == item_id:
                item["status"] = status
                return dict(item)
        raise ValueError("canonical work was not found")

    def link_work(self, project_id, parent_id, child_id):
        self.links.add((project_id, parent_id, child_id))
        return {"parent_task_id": parent_id, "child_task_id": child_id}

    def unlink_work(self, project_id, parent_id, child_id):
        self.links.discard((project_id, parent_id, child_id))
        return {"parent_task_id": parent_id, "child_task_id": child_id}

    def list_work_links(self, project_id: str, item_id: str):
        rows = []
        for owner, parent, child in sorted(self.links):
            if owner != project_id:
                continue
            if child == item_id:
                rows.append({"direction": "parent", "task_id": parent})
            if parent == item_id:
                rows.append({"direction": "child", "task_id": child})
        return rows


def test_unavailable_canonical_host_fails_closed_without_legacy_write(store, enabled):
    unavailable_type = getattr(kanban, "UnavailableKanbanAdapter", None)
    assert unavailable_type is not None, "fail-closed adapter is not implemented"
    app = create_app(store, kanban_adapter=unavailable_type())
    response = TestClient(app).post(
        f"/stewardship/v1/projects/{enabled}/work-items",
        json={
            "type": "task",
            "title": "Must not fall back",
            "actor_id": "sahil",
            "actor_kind": "human",
        },
    )

    assert response.status_code == 503
    assert "canonical project and Kanban host is unavailable" in response.text
    assert store._conn.execute(
        "SELECT COUNT(*) AS n FROM dockyard_work_items"
    ).fetchone()["n"] == 0


def test_api_work_and_backlog_routes_use_canonical_service_only(store, enabled):
    adapter = FakeCanonicalAdapter()
    app = create_app(store, kanban_adapter=adapter)
    client = TestClient(app)

    created = client.post(
        f"/stewardship/v1/projects/{enabled}/work-items",
        json={
            "type": "task",
            "title": "Canonical API task",
            "actor_id": "sahil",
            "actor_kind": "human",
            "idempotency_key": "api:create:1",
        },
    )
    assert created.status_code == 200, created.text
    task_id = created.json()["ref"]
    assert task_id == "t_1"

    listed = client.get(
        f"/stewardship/v1/projects/{enabled}/work-items"
    )
    assert listed.status_code == 200
    assert [item["ref"] for item in listed.json()["work_items"]] == [task_id]

    moved = client.post(
        f"/stewardship/v1/projects/{enabled}/work-items/{task_id}/transition",
        json={
            "status": "done",
            "actor_id": "sahil",
            "actor_kind": "human",
        },
    )
    assert moved.status_code == 200, moved.text
    assert moved.json() == {"ref": task_id, "status": "done"}

    queued = client.post(
        f"/stewardship/v1/projects/{enabled}/backlog/items",
        json={
            "type": "bug",
            "title": "Canonical queued bug",
            "creator_id": "sahil",
            "creator_kind": "human",
            "assignee_id": "coder-bot",
            "assignee_kind": "bot",
            "rank": 1,
            "reason": "highest customer impact",
            "body": "Collect receipts before review",
            "labels": ["release", " qa "],
            "evidence_refs": ["run-42"],
            "idempotency_key": "api:queue:1",
        },
    )
    assert queued.status_code == 200, queued.text
    assert queued.json()["ref"] == "t_2"
    queued_detail = client.get(f"/stewardship/v1/projects/{enabled}/work-items/t_2")
    assert queued_detail.status_code == 200, queued_detail.text
    assert queued_detail.json()["work_item"]["body"] == "Collect receipts before review"
    assert queued_detail.json()["work_item"]["labels"] == ["release", "qa"]
    assert queued_detail.json()["work_item"]["evidence_refs"] == ["run-42"]

    backlog = client.get(f"/stewardship/v1/projects/{enabled}/backlog")
    assert backlog.status_code == 200
    assert backlog.json()["backlog"] == [
        {
            "item_ref": "t_2",
            "item_kind": "bug",
            "rank": 1,
            "priority_reason": "highest customer impact",
            "initiative_ref": None,
        }
    ]
    assert store._conn.execute(
        "SELECT COUNT(*) AS n FROM dockyard_work_items"
    ).fetchone()["n"] == 0
    assert len(adapter.items) == 2
    assert app.state.canonical_work_service.port is adapter

    dashboard = client.get("/stewardship/v1/dashboard")
    assert dashboard.status_code == 200
    project = next(
        row for row in dashboard.json()["projects"] if row["id"] == enabled
    )
    assert project["work"] == {
        "backlog": 1,
        "active": 0,
        "done": 1,
        "blocked": 0,
    }

    report = client.post(
        f"/stewardship/v1/projects/{enabled}/reports",
        json={
            "report_type": "delivery",
            "actor_id": "sahil",
            "actor_kind": "human",
        },
    )
    assert report.status_code == 200, report.text
    assert task_id in report.json()["content"]
    assert "t_2" in report.json()["content"]

    milestone = client.post(
        f"/stewardship/v1/projects/{enabled}/milestones",
        json={
            "name": "Canonical release",
            "actor_id": "sahil",
            "actor_kind": "human",
        },
    )
    assert milestone.status_code == 200
    attached = client.post(
        f"/stewardship/v1/projects/{enabled}/milestones/Canonical release/attach",
        json={
            "ref": "t_2",
            "actor_id": "sahil",
            "actor_kind": "human",
        },
    )
    assert attached.status_code == 200, attached.text
    progress = client.get(
        f"/stewardship/v1/projects/{enabled}/milestones/Canonical release"
    )
    assert progress.status_code == 200
    assert progress.json()["total"] == 1
    assert progress.json()["done"] == 0


def test_work_item_detail_exposes_only_scoped_audit_history(store, enabled):
    adapter = FakeCanonicalAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    base = f"/stewardship/v1/projects/{enabled}"
    created = client.post(
        f"{base}/work-items",
        json={
            "type": "task",
            "title": "History-backed task",
            "actor_id": "sahil",
            "actor_kind": "human",
        },
    )
    assert created.status_code == 200, created.text
    ref = created.json()["ref"]
    transitioned = client.post(
        f"{base}/work-items/{ref}/transition",
        json={"status": "in_progress", "actor_id": "sahil", "actor_kind": "human"},
    )
    assert transitioned.status_code == 200, transitioned.text

    detail = client.get(f"{base}/work-items/{ref}")
    assert detail.status_code == 200, detail.text
    history = detail.json()["history"]
    assert [row["action"] for row in history] == [
        "workitem.transition",
        "workitem.created",
    ]
    assert all(row["detail"]["project_id"] == enabled for row in history)


def test_create_queued_item_persists_parent_and_planning_fields(store, enabled):
    adapter = FakeCanonicalAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    base = f"/stewardship/v1/projects/{enabled}"
    parent = client.post(
        f"{base}/work-items",
        json={"type": "epic", "title": "Parent epic", "actor_id": "sahil", "actor_kind": "human"},
    )
    assert parent.status_code == 200, parent.text
    child = client.post(
        f"{base}/backlog/items",
        json={
            "type": "task", "title": "Sized child task", "creator_id": "sahil", "creator_kind": "human",
            "assignee_id": "coder-bot", "assignee_kind": "bot", "rank": 1,
            "reason": "unblocks launch work", "parent_ref": parent.json()["ref"],
            "estimate_days": 2.5, "due": "2026-10-01",
        },
    )
    assert child.status_code == 200, child.text
    detail = client.get(f"{base}/work-items/{child.json()['ref']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["work_item"]["parent_task_id"] == parent.json()["ref"]
    assert detail.json()["work_item"]["estimate_days"] == 2.5
    assert detail.json()["work_item"]["due"] == "2026-10-01"
    assert any(choice["ref"] == parent.json()["ref"] for choice in detail.json()["parent_choices"])


def test_work_item_update_audit_records_from_to_values(store, enabled):
    adapter = FakeCanonicalAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    base = f"/stewardship/v1/projects/{enabled}"
    created = client.post(
        f"{base}/work-items",
        json={"type": "task", "title": "Original title", "actor_id": "sahil", "actor_kind": "human"},
    )
    assert created.status_code == 200, created.text
    ref = created.json()["ref"]
    updated = client.patch(
        f"{base}/work-items/{ref}",
        json={
            "title": "Revised title",
            "body": "New acceptance criteria",
            "labels": ["release", "verified"],
            "actor_id": "sahil",
            "actor_kind": "human",
        },
    )
    assert updated.status_code == 200, updated.text
    assigned = client.post(
        f"{base}/work-items/{ref}/assign",
        json={"assignee_id": "quan-bot", "actor_id": "sahil", "actor_kind": "human"},
    )
    assert assigned.status_code == 200, assigned.text
    transitioned = client.post(
        f"{base}/work-items/{ref}/transition",
        json={"status": "in_progress", "actor_id": "sahil", "actor_kind": "human"},
    )
    assert transitioned.status_code == 200, transitioned.text
    history = client.get(f"{base}/work-items/{ref}").json()["history"]
    event = next(row for row in history if row["action"] == "workitem.updated")
    assert event["detail"]["changes"] == [
        {"field": "title", "from": "Original title", "to": "Revised title"},
        {"field": "body", "from": None, "to": "New acceptance criteria"},
        {"field": "labels", "from": [], "to": ["release", "verified"]},
    ]
    assigned_event = next(row for row in history if row["action"] == "workitem.assigned")
    assert assigned_event["detail"] == {"from": "sahil", "to": "quan-bot", "project_id": enabled}
    status_event = next(row for row in history if row["action"] == "workitem.transition")
    assert status_event["detail"]["from"] == "backlog"
    assert status_event["detail"]["to"] == "in_progress"


class BusyStartAdapter(FakeCanonicalAdapter):
    """A host that dispatches coder-bot but refuses both starting and taking back."""

    def assignable_profiles(self):
        return ["coder-bot"]

    def transition_work(self, *args, **kwargs):
        raise RuntimeError("the board is busy")

    def assign_work(self, *args, **kwargs):
        raise RuntimeError("the board is busy")


def test_a_start_that_could_not_be_taken_back_is_reported_as_a_conflict(store, enabled):
    adapter = BusyStartAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    response = client.post(
        f"/stewardship/v1/projects/{enabled}/backlog/items",
        json={
            "type": "task",
            "title": "Given to a bot",
            "creator_id": "sahil",
            "creator_kind": "human",
            "assignee_id": "coder-bot",
            "assignee_kind": "bot",
            "rank": 1,
            "reason": "release gate",
        },
    )
    assert response.status_code == 409, response.text
    error = response.json()["error"]
    assert error["code"] == "start_incomplete"
    assert error["fields"]["item_ref"]
    assert error["message"] == (
        f"canonical work {error['fields']['item_ref']} still shows coder-bot holding it;"
        " its bot did not start and it could not be taken back"
    ), "the reply must be the safe partial result, not the host's own error text"
    assert "the board is busy" not in response.text
    held = next(item for item in adapter.items.values() if item["title"] == "Given to a bot")
    assert held["assignee"] == "coder-bot", "the bot the host never took back is still shown holding it"


class BusyStartOnlyAdapter(FakeCanonicalAdapter):
    """A host that refuses the start but takes the bot back cleanly."""

    def assignable_profiles(self):
        return ["coder-bot"]

    def transition_work(self, *args, **kwargs):
        raise RuntimeError("the board is busy")


def test_a_failed_start_that_was_taken_back_returns_the_item_unassigned(store, enabled):
    adapter = BusyStartOnlyAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    response = client.post(
        f"/stewardship/v1/projects/{enabled}/backlog/items",
        json={
            "type": "task",
            "title": "Given then taken back",
            "creator_id": "sahil",
            "creator_kind": "human",
            "assignee_id": "coder-bot",
            "assignee_kind": "bot",
            "rank": 1,
            "reason": "release gate",
        },
    )
    assert response.status_code in (200, 201), response.text
    created = response.json()
    assert created["assignee"] is None, "the bot was taken back off"
    assert created["status"] == "backlog"
    held = next(item for item in adapter.items.values() if item["title"] == "Given then taken back")
    assert held["assignee"] is None


def test_reparent_requires_and_records_reason(store, enabled):
    adapter = FakeCanonicalAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    base = f"/stewardship/v1/projects/{enabled}"
    parent = client.post(
        f"{base}/work-items",
        json={"type": "epic", "title": "Parent initiative", "actor_id": "sahil", "actor_kind": "human"},
    )
    child = client.post(
        f"{base}/work-items",
        json={"type": "task", "title": "Child task", "actor_id": "sahil", "actor_kind": "human"},
    )
    assert parent.status_code == child.status_code == 200
    ref = child.json()["ref"]

    missing_reason = client.patch(
        f"{base}/work-items/{ref}",
        json={"parent_ref": parent.json()["ref"], "actor_id": "sahil"},
    )
    assert missing_reason.status_code == 422
    updated = client.patch(
        f"{base}/work-items/{ref}",
        json={"parent_ref": parent.json()["ref"], "reason": "grouped for release", "actor_id": "sahil"},
    )
    assert updated.status_code == 200, updated.text

    history = client.get(f"{base}/work-items/{ref}").json()["history"]
    changed = next(row for row in history if row["action"] == "workitem.updated")
    assert changed["detail"]["reason"] == "grouped for release"
    assert changed["detail"]["fields"] == ["parent_ref"]


def test_edit_initiative_link_validates_project_and_can_unlink(store, enabled):
    adapter = FakeCanonicalAdapter()
    app = create_app(store, kanban_adapter=adapter)
    client = TestClient(app)
    initiative = app.state.canonical_work_service.stewardship.propose_initiative(
        enabled, title="Release evidence", rationale="Track verified release receipts",
    )
    base = f"/stewardship/v1/projects/{enabled}"
    created = client.post(f"{base}/backlog/items", json={
        "type": "task", "title": "Collect evidence", "creator_id": "sahil",
        "assignee_id": "quan-bot", "rank": 1, "reason": "Release gate",
    })
    assert created.status_code == 200, created.text
    ref = created.json()["ref"]
    route = f"{base}/work-items/{ref}"
    linked = client.patch(route, json={"initiative_ref": initiative["ref"], "actor_id": "sahil"})
    assert linked.status_code == 200, linked.text
    assert client.get(route).json()["work_item"]["initiative_ref"] == initiative["ref"]
    bad = client.patch(route, json={"initiative_ref": "UNKNOWN-REF", "actor_id": "sahil"})
    assert bad.status_code in (400, 404, 409, 422)
    assert client.get(route).json()["work_item"]["initiative_ref"] == initiative["ref"]
    unlinked = client.patch(route, json={"initiative_ref": None, "actor_id": "sahil"})
    assert unlinked.status_code == 200, unlinked.text
    assert client.get(route).json()["work_item"]["initiative_ref"] is None


def test_backlog_import_api_previews_then_writes_to_canonical_store(store, enabled):
    adapter = FakeCanonicalAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    base = f"/stewardship/v1/projects/{enabled}"
    template = client.get(f"{base}/backlog/import-template")
    assert template.status_code == 200, template.text
    assert template.json()["columns"] == ["row_key", "type", "title", "parent_key", "labels", "estimate_days", "due"]
    assert [entry["name"] for entry in template.json()["column_metadata"]] == template.json()["columns"]
    csv_text = "row_key,type,title,estimate_days,due\nrelease-1,task,Verify release checklist,2,2026-10-08\n"
    preview = client.post(f"{base}/backlog/import", json={"csv_text": csv_text, "apply": False})
    assert preview.status_code == 200, preview.text
    assert preview.json()["preview"]["valid"] is True
    assert adapter.items == {}
    applied = client.post(f"{base}/backlog/import", json={"csv_text": csv_text, "apply": True, "actor_id": "sahil", "actor_kind": "human"})
    assert applied.status_code == 200, applied.text
    assert applied.json()["imported"] == 1
    ref = applied.json()["items"][0]["ref"]
    detail = client.get(f"{base}/work-items/{ref}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["work_item"]["estimate_days"] == 2
    assert detail.json()["work_item"]["due"] == "2026-10-08"
    invalid = client.post(f"{base}/backlog/import", json={"csv_text": "row_key,type,title,estimate_days\nbad,task,Valid name,abc\n", "apply": True, "actor_id": "sahil", "actor_kind": "human"})
    assert invalid.status_code == 200, invalid.text
    assert invalid.json()["imported"] == 0
    assert len(adapter.items) == 1


class LostStartReplyAdapter(FakeCanonicalAdapter):
    """A host whose start commits, then loses the reply while returning it."""

    def assignable_profiles(self):
        return ["coder-bot"]

    def transition_work(self, project_id, kind, item_id, status):
        super().transition_work(project_id, kind, item_id, status)
        raise RuntimeError("reply lost after commit")


def test_a_lost_start_reply_is_not_taken_back(store, enabled):
    adapter = LostStartReplyAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    response = client.post(
        f"/stewardship/v1/projects/{enabled}/backlog/items",
        json={
            "type": "task",
            "title": "Lost reply",
            "creator_id": "sahil",
            "creator_kind": "human",
            "assignee_id": "coder-bot",
            "assignee_kind": "bot",
            "rank": 1,
            "reason": "release gate",
        },
    )
    assert response.status_code == 200, response.text
    created = response.json()
    assert created["assignee"] == "coder-bot" and created["status"] == "in_progress"
    held = next(item for item in adapter.items.values() if item["title"] == "Lost reply")
    assert held["assignee"] == "coder-bot" and held["status"] == "in_progress"


class NewOwnerDuringStartAdapter(FakeCanonicalAdapter):
    """A host where somebody else takes the item while the failed start is being read back."""

    def assignable_profiles(self):
        return ["coder-bot"]

    def transition_work(self, project_id, kind, item_id, status):
        for key, item in self.items.items():
            if key[0] == project_id and key[2] == item_id:
                item["assignee"] = "someone-else"
                break
        raise RuntimeError("the board is busy")


def test_a_failed_start_does_not_undo_a_new_owner(store, enabled):
    adapter = NewOwnerDuringStartAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    response = client.post(
        f"/stewardship/v1/projects/{enabled}/backlog/items",
        json={
            "type": "task",
            "title": "Someone else has it",
            "creator_id": "sahil",
            "creator_kind": "human",
            "assignee_id": "coder-bot",
            "assignee_kind": "bot",
            "rank": 1,
            "reason": "release gate",
        },
    )
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "start_incomplete"
    held = next(item for item in adapter.items.values() if item["title"] == "Someone else has it")
    assert held["assignee"] == "someone-else", "a newer owner must not be overwritten by the rollback"


class TakenOverDuringStartAdapter(FakeCanonicalAdapter):
    """The start fails, and by then somebody else has the item and is working on it."""

    def assignable_profiles(self):
        return ["coder-bot"]

    def transition_work(self, project_id, kind, item_id, status):
        for (owner, _kind, ref), item in self.items.items():
            if owner == project_id and ref == item_id:
                item.update(assignee="someone-else", status="running")
        raise RuntimeError("the board is busy")


def test_work_somebody_else_started_is_not_reported_as_the_bots_start(store, enabled):
    adapter = TakenOverDuringStartAdapter()
    client = TestClient(create_app(store, kanban_adapter=adapter))
    base = f"/stewardship/v1/projects/{enabled}"
    made = client.post(f"{base}/backlog/items", json={
        "type": "task", "title": "Made for the bot", "creator_id": "sahil", "creator_kind": "human",
        "assignee_id": "coder-bot", "assignee_kind": "bot", "rank": 1, "reason": "release gate"})
    assert made.status_code == 409 and made.json()["error"]["code"] == "start_incomplete", made.text
    waiting = adapter.create_work(enabled, kind="task", title="Given later", body=None, assignee=None, created_by="sahil")
    given = client.post(f"{base}/work-items/{waiting['ref']}/assign",
                        json={"assignee_id": "coder-bot", "actor_id": "sahil", "actor_kind": "human"})
    assert given.status_code >= 400, f"the bot has nothing here: {given.text}"
    assert {item["assignee"] for item in adapter.items.values()} == {"someone-else"}
