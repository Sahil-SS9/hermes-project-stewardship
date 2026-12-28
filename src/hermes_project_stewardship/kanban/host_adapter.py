"""Project Stewardship adapter for the versioned in-process ProjectKanbanHost service."""
from __future__ import annotations

import hashlib
from importlib import import_module
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Optional

from .bridge import BoardCard, KanbanAdapter


_REQUIRED_HOST_METHODS = frozenset(
    {
        "get_board",
        "get_project",
        "get_task",
        "get_epic",
        "list_profiles",
        "validate_project",
        "provision_project",
        "list_tasks",
        "list_epics",
        "create_task",
        "create_epic",
        "update_task",
        "assign_task",
        "update_epic",
        "transition_task",
        "link_tasks",
        "unlink_tasks",
        "list_links",
    }
)
_COLUMN_STATUS = {
    "todo": "backlog",
    "doing": "ready",
    "review": "review",
    "done": "done",
    "blocked": "blocked",
}
# Hermes Kanban refuses to complete a card with no result/summary evidence.
# Project Stewardship closes cards on an operator's explicit move, so say so.
_DONE_EVIDENCE = "Completed through Hermes Project Stewardship (operator marked this item done)."

_SAFE_HOST_MESSAGES = {
    "board_not_found": "canonical board was not found",
    "project_not_found": "canonical project was not found",
    "task_not_found": "canonical task was not found",
    "epic_not_found": "canonical epic was not found",
    "transition_conflict": "canonical task transition was rejected",
    "validation_error": "Project details are invalid",
    "write_conflict": "canonical work could not be written",
    "write_forbidden": "canonical work write is not permitted",
    "idempotency_conflict": "Idempotency key was already used for different project details",
    "board_already_claimed": "That board already belongs to another project (or to one that no longer exists). Choose a different board.",
    "host_unavailable": "canonical project and Kanban host is unavailable",
}


# The host's codes for "Hermes has no project (or board) for this id": an
# unlinked stewardship project (10/10/2026), not an outage. Reads that only
# annotate stewardship records with live Hermes state degrade on these codes;
# every other host failure still fails closed.
MISSING_LINK_CODES = frozenset({"project_not_found", "board_not_found"})


class KanbanAdapterError(RuntimeError):
    """Stable, redacted error raised at the Project Stewardship to Hermes boundary."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        fields: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.fields = dict(fields or {})

    def to_envelope(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "fields": dict(self.fields),
            }
        }


class UnavailableKanbanAdapter(KanbanAdapter):
    """Fail closed when the canonical Hermes host cannot be loaded."""

    def __init__(self, error: KanbanAdapterError | None = None) -> None:
        self.error = error or KanbanAdapterError(
            "host_unavailable",
            "canonical project and Kanban host is unavailable",
        )

    def _refuse(self):
        raise KanbanAdapterError(
            self.error.code,
            self.error.message,
            fields=self.error.fields,
        )

    def ensure_board(self, project_id: str, slug: str) -> str:
        return self._refuse()

    def add_card(self, board_id: str, card: BoardCard) -> str:
        return self._refuse()

    def move_card(self, board_id: str, card_id: str, column: str) -> None:
        self._refuse()

    def create_work(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def list_work(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return self._refuse()

    def get_work(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def transition_work(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def link_work(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def unlink_work(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def list_work_links(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        return self._refuse()

    def update_work(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def assign_work(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def list_profiles(self) -> list[dict[str, Any]]:
        return self._refuse()

    def validate_project(self, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()

    def provision_project(self, **kwargs: Any) -> dict[str, Any]:
        return self._refuse()


class ProjectKanbanHostAdapter(KanbanAdapter):
    """Translate Project Stewardship board/card calls to canonical Hermes host calls.

    P3 deliberately binds only to existing project and board records. Native
    project and board provisioning belongs to the separately gated P4 slice.
    """

    contract_version = 2
    requires_bound_board = True

    def __init__(self, host: Any) -> None:
        self.host = host
        self._board_projects: dict[str, str] = {}
        self.host_provenance: dict[str, Any] | None = None
        self._verify_contract()

    def _verify_contract(self) -> None:
        try:
            document = self.host.capabilities()
            version = int(document.get("contract_version", 0))
            methods = set(document.get("methods") or ())
        except Exception:
            raise KanbanAdapterError(
                "host_contract_unavailable",
                "canonical project and Kanban host is unavailable",
            ) from None
        if version < self.contract_version or not _REQUIRED_HOST_METHODS.issubset(
            methods
        ):
            raise KanbanAdapterError(
                "host_contract_unavailable",
                "canonical project and Kanban host is unavailable",
            )

    @staticmethod
    def _mapped_error(exc: Exception) -> KanbanAdapterError:
        host_code = str(getattr(exc, "code", "host_unavailable"))
        if host_code in _SAFE_HOST_MESSAGES:
            raw_fields = getattr(exc, "fields", {})
            fields = dict(raw_fields) if isinstance(raw_fields, Mapping) else {}
            return KanbanAdapterError(
                host_code,
                _SAFE_HOST_MESSAGES[host_code],
                fields=fields,
            )
        return KanbanAdapterError(
            "host_unavailable",
            "canonical project and Kanban host is unavailable",
        )

    def list_profiles(self) -> list[dict[str, Any]]:
        try:
            return list(self.host.list_profiles())
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def assignable_profiles(self) -> list[str]:
        """The profiles the host's dispatcher runs when it can say, else every profile."""
        lister = getattr(self.host, "list_dispatchable_profiles", None)
        try:
            rows = lister() if callable(lister) else self.host.list_profiles()
            return [str(profile["name"]) for profile in rows]
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def list_existing_projects(self) -> dict[str, Any]:
        try:
            return dict(self.host.list_existing_projects())
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def validate_project(self, **payload: Any) -> dict[str, Any]:
        try:
            return dict(self.host.validate_project(**payload))
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def provision_project(self, **payload: Any) -> dict[str, Any]:
        try:
            result = dict(self.host.provision_project(**payload))
            project = dict(result.get("project") or {})
            project_id = str(project.get("id") or "")
            board = dict(result.get("board") or {})
            board_slug = str(board.get("slug") or payload.get("board_slug") or "")
            if project_id:
                project = dict(self.host.get_project(project_id))
            if board_slug:
                board = dict(self.host.get_board(board_slug))
            if project:
                result["project"] = project
            if board:
                result["board"] = board
            return result
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def ensure_board(self, project_id: str, slug: str) -> str:
        try:
            project = self.host.get_project(project_id)
            if project.get("board_slug") != slug:
                raise KanbanAdapterError(
                    "project_board_mismatch",
                    "project is not bound to the requested canonical board",
                    fields={"project_id": project_id, "board_slug": slug},
                )
            board = self.host.get_board(slug)
            if board.get("slug") != slug or board.get("project_id") != project.get("id"):
                raise KanbanAdapterError(
                    "project_board_mismatch",
                    "project is not bound to the requested canonical board",
                    fields={"project_id": project_id, "board_slug": slug},
                )
        except KanbanAdapterError:
            raise
        except Exception as exc:
            raise self._mapped_error(exc) from None
        self._board_projects[slug] = str(project["id"])
        return slug

    def bound_board_slug(self, project_id: str) -> Optional[str]:
        try:
            project = self.host.get_project(project_id)
        except Exception:
            return None
        slug = str(project.get("board_slug") or "").strip()
        return slug or None

    @staticmethod
    def _status_for_column(column: str) -> str:
        try:
            return _COLUMN_STATUS[column]
        except KeyError:
            raise KanbanAdapterError(
                "validation_error",
                "Project Stewardship board column is not supported by canonical Kanban",
                fields={"column": column},
            ) from None

    def _ready_first(self, current_status: Any) -> bool:
        """Whether this host only finishes a card that somebody has started."""
        return current_status in {"backlog", "triage", "todo"} and not getattr(self.host, "finishes_from_backlog", False)

    @staticmethod
    def _idempotency_key(board_id: str, card: BoardCard) -> str:
        payload = json.dumps(
            {
                "board": board_id,
                "title": card.title,
                "description": card.description,
                "metadata": card.metadata,
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        digest = hashlib.sha256(payload).hexdigest()
        return f"dockyard-card:{digest}"

    def project_board(self, project_id: str) -> str:
        """Resolve and verify the canonical board bound to a project."""
        try:
            project = self.host.get_project(project_id)
            slug = str(project.get("board_slug") or "")
            if not slug:
                raise KanbanAdapterError(
                    "project_board_mismatch",
                    "project has no canonical board binding",
                    fields={"project_id": project_id},
                )
            return self.ensure_board(str(project.get("id") or project_id), slug)
        except KanbanAdapterError:
            raise
        except Exception as exc:
            raise self._mapped_error(exc) from None

    @staticmethod
    def _work_record(
        raw: Mapping[str, Any],
        *,
        project_id: str,
        kind: str,
    ) -> dict[str, Any]:
        record = dict(raw)
        item_id = str(record.get("id") or "")
        if not item_id:
            raise KanbanAdapterError(
                "host_unavailable",
                "canonical project and Kanban host returned invalid work",
            )
        actual_kind = "epic" if kind == "epic" else str(
            record.get("task_kind") or kind or "task"
        )
        record["id"] = item_id
        record["ref"] = item_id
        record["kind"] = actual_kind
        record["type"] = actual_kind
        record["project_id"] = project_id
        record["status"] = str(
            record.get("status")
            or record.get("initial_status")
            or ("active" if actual_kind == "epic" else "backlog")
        )
        if actual_kind == "epic" and "body" not in record:
            record["body"] = record.get("description")
        return record

    def list_work(self, project_id: str) -> list[dict[str, Any]]:
        board = self.project_board(project_id)
        native_project_id = self._board_projects.get(board)
        try:
            def all_pages(method):
                output = []
                offset = 0
                while True:
                    try:
                        page = method(board=board, limit=500, offset=offset)
                    except TypeError as exc:
                        if offset:
                            raise KanbanAdapterError(
                                "host_unavailable", "canonical pagination was incomplete"
                            ) from exc
                        page = method(board=board, limit=500)
                    output.extend(page.get("items") or ())
                    if not page.get("has_more"):
                        return output
                    next_offset = page.get("next_offset")
                    if next_offset is None or int(next_offset) <= offset:
                        raise KanbanAdapterError(
                            "host_unavailable", "canonical pagination was incomplete"
                        )
                    offset = int(next_offset)

            task_rows = all_pages(self.host.list_tasks)
            epic_rows = all_pages(self.host.list_epics)
            tasks = []
            for raw in task_rows:
                owner = raw.get("project_id")
                if owner not in (None, "", project_id, native_project_id):
                    continue
                tasks.append(
                    self._work_record(raw, project_id=project_id, kind="task")
                )
            epics = [
                self._work_record(raw, project_id=project_id, kind="epic")
                for raw in epic_rows
            ]
            return tasks + epics
        except KanbanAdapterError:
            raise
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def get_work(
        self,
        project_id: str,
        kind: str,
        item_id: str,
    ) -> dict[str, Any]:
        board = self.project_board(project_id)
        native_project_id = self._board_projects.get(board)
        try:
            if kind == "epic":
                raw = self.host.get_epic(item_id, board=board)
                return self._work_record(raw, project_id=project_id, kind="epic")
            envelope = self.host.get_task(item_id, board=board)
            raw = envelope.get("task", envelope)
            owner = raw.get("project_id")
            if owner not in (None, "", project_id, native_project_id):
                raise KanbanAdapterError(
                    "task_not_found",
                    "canonical task was not found",
                    fields={"task": item_id},
                )
            return self._work_record(raw, project_id=project_id, kind=kind)
        except KanbanAdapterError:
            raise
        except Exception as exc:
            raise self._mapped_error(exc) from None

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
        board = self.project_board(project_id)
        try:
            if kind == "epic":
                raw = self.host.create_epic(
                    title=title,
                    description=body,
                    parent_epic_id=parent_id,
                    status="active",
                    board=board,
                )
                return self._work_record(raw, project_id=project_id, kind="epic")
            if kind not in {"task", "bug", "spike", "subtask", "gate"}:
                raise KanbanAdapterError(
                    "validation_error",
                    "canonical work type is not supported",
                    fields={"kind": kind},
                )
            raw = self.host.create_task(
                title=title,
                body=body,
                assignee=assignee,
                created_by=created_by,
                project_id=project_id,
                task_kind=kind,
                parent_task_id=parent_id,
                initial_status="backlog",
                idempotency_key=idempotency_key,
                board=board,
            )
            return self._work_record(raw, project_id=project_id, kind=kind)
        except KanbanAdapterError:
            raise
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def transition_work(
        self,
        project_id: str,
        kind: str,
        item_id: str,
        status: str,
    ) -> dict[str, Any]:
        board = self.project_board(project_id)
        current = self.get_work(project_id, kind, item_id)
        if kind == "epic":
            if status == "blocked":
                raise KanbanAdapterError(
                    "validation_error",
                    "canonical epics do not support a blocked state",
                    fields={"status": status},
                )
            epic_status = "done" if status == "done" else "active"
            try:
                self.host.update_epic(
                    item_id,
                    status=epic_status,
                    board=board,
                )
                # Host mutation responses are not the readback contract: some
                # hosts return the pre-transition card.  Re-read canonically so
                # callers (notably WorkflowService.advance) observe the state
                # that was actually persisted.
                return self.get_work(project_id, kind, item_id)
            except Exception as exc:
                raise self._mapped_error(exc) from None
        target = {
            "backlog": "backlog",
            "in_progress": "ready",
            "in_review": "review",
            "done": "done",
            "blocked": "blocked",
        }.get(status)
        if target is None:
            raise KanbanAdapterError(
                "validation_error",
                "Project Stewardship work status is not supported by canonical Kanban",
                fields={"status": status},
            )
        try:
            current_status = current["status"]
            if target == "blocked":
                self.host.block_task(
                    item_id,
                    reason="Project Stewardship work item blocked",
                    kind="dependency",
                    board=board,
                )
                return self.get_work(project_id, kind, item_id)
            if target == "done" and self._ready_first(current_status):
                self.host.transition_task(item_id, "ready", board=board)
            options: dict[str, Any] = {"board": board}
            if target == "review":
                options["force_review"] = True
            if target == "done":
                options["summary"] = _DONE_EVIDENCE
            self.host.transition_task(item_id, target, **options)
            # Always use canonical post-write readback.  Mutation payloads can
            # be stale on hosts that return the pre-transition card.
            return self.get_work(project_id, kind, item_id)
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def link_work(
        self,
        project_id: str,
        parent_id: str,
        child_id: str,
    ) -> dict[str, Any]:
        board = self.project_board(project_id)
        try:
            return dict(self.host.link_tasks(parent_id, child_id, board=board))
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def unlink_work(
        self,
        project_id: str,
        parent_id: str,
        child_id: str,
    ) -> dict[str, Any]:
        board = self.project_board(project_id)
        try:
            return dict(self.host.unlink_tasks(parent_id, child_id, board=board))
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def work_block_reason(self, project_id: str, item_id: str) -> str | None:
        """Why the item was last blocked, from the host's own event history.

        Advisory text only (a workflow passes it to the next round); a host
        without an event history, or a failed read, gives None.
        """
        reader: Any = getattr(self.host, "get_task_events", None)
        if not callable(reader):
            return None
        try:
            events = list(reader(item_id, board=self.project_board(project_id)) or [])
        except Exception:
            return None
        for event in reversed(events):
            if str(event.get("kind")) != "blocked":
                continue
            payload = event.get("payload")
            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except ValueError:
                    payload = None
            reason = payload.get("reason") if isinstance(payload, Mapping) else None
            text = str(reason).strip() if reason else ""
            return text or None
        return None

    def list_work_links(
        self,
        project_id: str,
        item_id: str,
    ) -> list[dict[str, Any]]:
        """Links of one item as ``{direction, task_id}`` rows.

        ``direction == "parent"``: ``task_id`` blocks this item (it is a
        dependency of it). ``direction == "child"``: this item blocks
        ``task_id``. The real Hermes host returns ``{parent_task_id,
        child_task_id}`` rows; they are converted here, relative to the item
        asked about, so every service reads one shape.

        A page or row in any other shape raises ``host_link_shape_invalid``.
        This method never turns an unrecognised answer into an empty list: an
        empty list means "this item has no links".
        """
        board = self.project_board(project_id)
        try:
            page = self.host.list_links(item_id, board=board, limit=500)
        except Exception as exc:
            raise self._mapped_error(exc) from None
        # Converted outside the try: _mapped_error would hide our own code.
        return _link_rows_for(item_id, page)

    def update_work(
        self,
        project_id: str,
        current_kind: str,
        item_id: str,
        **changes: Any,
    ) -> dict[str, Any]:
        board = self.project_board(project_id)
        try:
            if current_kind == "epic":
                payload = {}
                if "title" in changes:
                    payload["title"] = changes["title"]
                if "body" in changes:
                    payload["description"] = changes["body"]
                if "parent_id" in changes:
                    payload["parent_epic_id"] = changes["parent_id"]  # None clears
                raw = self.host.update_epic(item_id, board=board, **payload)
                return self._work_record(raw, project_id=project_id, kind="epic")
            payload = {}
            if "title" in changes:
                payload["title"] = changes["title"]
            if "body" in changes:
                payload["body"] = changes["body"]
            if "kind" in changes:
                payload["task_kind"] = changes["kind"]
            if "parent_id" in changes:
                payload["parent_task_id"] = changes["parent_id"]
            raw = self.host.update_task(item_id, board=board, **payload)
            return self._work_record(
                raw,
                project_id=project_id,
                kind=str(changes.get("kind", current_kind)),
            )
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def assign_work(
        self,
        project_id: str,
        kind: str,
        item_id: str,
        assignee: str | None,
    ) -> dict[str, Any]:
        if kind == "epic":
            raise KanbanAdapterError(
                "validation_error",
                "canonical epics cannot be assigned",
                fields={"kind": kind},
            )
        board = self.project_board(project_id)
        try:
            raw = self.host.assign_task(item_id, assignee, board=board)
            return self._work_record(raw, project_id=project_id, kind=kind)
        except Exception as exc:
            raise self._mapped_error(exc) from None

    def get_task(self, task_id: str) -> dict[str, Any]:
        """TransferSaga canonical readback through the bound project board."""
        for board, project_id in self._board_projects.items():
            try:
                raw = self.host.get_task(task_id, board=board)
                return {"task": self._work_record(
                    raw.get("task", raw), project_id=project_id, kind="task"
                )}
            except Exception as exc:
                mapped = self._mapped_error(exc)
                if mapped.code != "task_not_found":
                    raise mapped from None
        raise KanbanAdapterError("task_not_found", "canonical task was not found")

    def assign_task_if_unchanged(
        self, task_id: str, from_profile: str, to_profile: str, guard: dict[str, Any]
    ) -> dict[str, Any]:
        from ..persistence.transfer import TaskStateConflict
        for board, project_id in self._board_projects.items():
            try:
                raw = self.host.assign_task_if_unchanged(
                    task_id, from_profile, to_profile, guard, board=board
                )
                return self._work_record(raw, project_id=project_id, kind="task")
            except Exception as exc:
                mapped = self._mapped_error(exc)
                if mapped.code == "write_conflict":
                    raise TaskStateConflict(mapped.message) from None
                if mapped.code != "task_not_found":
                    raise mapped from None
        raise KanbanAdapterError("task_not_found", "canonical task was not found")

    def add_card(self, board_id: str, card: BoardCard) -> str:
        project_id = self._board_projects.get(board_id)
        if project_id is None:
            raise KanbanAdapterError(
                "project_board_mismatch",
                "canonical board must be bound before work is created",
                fields={"board_slug": board_id},
            )
        status = self._status_for_column(card.column)
        try:
            task = self.host.create_task(
                title=card.title,
                body=card.description,
                assignee=card.assignee,
                created_by="dockyard",
                project_id=project_id,
                task_kind="task",
                initial_status="backlog",
                idempotency_key=self._idempotency_key(board_id, card),
                board=board_id,
            )
            current_status = task.get("status", task.get("initial_status"))
            if current_status != status:
                options: dict[str, Any] = {"board": board_id}
                if status == "review":
                    # A fresh card gets there through ready; the native
                    # host refuses the direct way, even forced.
                    if current_status in {"backlog", "triage"}:
                        task = self.host.transition_task(
                            str(task.get("id") or ""),
                            "ready",
                            **options,
                        )
                        current_status = task.get("status")
                    options["force_review"] = True
                task = self.host.transition_task(
                    str(task.get("id") or ""),
                    status,
                    **options,
                )
        except Exception as exc:
            raise self._mapped_error(exc) from None
        task_id = task.get("id")
        if not task_id:
            raise KanbanAdapterError(
                "host_unavailable",
                "canonical project and Kanban host returned an invalid task",
            )
        return str(task_id)

    def move_card(self, board_id: str, card_id: str, column: str) -> None:
        if board_id not in self._board_projects:
            raise KanbanAdapterError(
                "project_board_mismatch",
                "canonical board must be bound before work is changed",
                fields={"board_slug": board_id},
            )
        status = self._status_for_column(column)
        options: dict[str, Any] = {"board": board_id}
        if status == "review":
            options["force_review"] = True
        try:
            envelope = self.host.get_task(card_id, board=board_id)
            task = envelope.get("task", envelope)
            current_status = task.get("status", task.get("initial_status"))
            if current_status == status:
                return
            if status == "done" and self._ready_first(current_status):
                self.host.transition_task(card_id, "ready", board=board_id)
            if status == "done":
                options["summary"] = _DONE_EVIDENCE
            self.host.transition_task(card_id, status, **options)
        except Exception as exc:
            raise self._mapped_error(exc) from None


_HOST_CONTRACT_METHODS = (
    "capabilities", "list_profiles", "list_existing_projects",
    "validate_project", "provision_project", "list_tasks", "list_epics",
    "get_task", "get_project", "get_board",
)


def _link_shape_error() -> KanbanAdapterError:
    return KanbanAdapterError(
        "host_link_shape_invalid",
        "canonical Kanban host returned a link in an unrecognised shape",
    )


def _link_ref(value: Any) -> str | None:
    return value if isinstance(value, str) and value else None


def _link_rows_for(item_id: str, page: Any) -> list[dict[str, str]]:
    """Convert one host page of link rows to ``{direction, task_id}`` rows.

    Accepted row forms (anything else raises ``host_link_shape_invalid``):
    - the real host's ``{parent_task_id, child_task_id}``, where exactly one
      end is ``item_id``; and
    - ``{direction: "parent" | "child", task_id}``, passed through unchanged.
    """
    if not isinstance(page, Mapping):
        raise _link_shape_error()
    rows = page.get("items")
    if not isinstance(rows, (list, tuple)):
        raise _link_shape_error()
    if page.get("has_more"):
        # More links exist than this page holds. A partial list would read as
        # a complete one, so refuse it.
        raise KanbanAdapterError(
            "host_link_shape_invalid",
            "canonical Kanban host returned an incomplete page of links",
        )
    converted: list[dict[str, str]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            raise _link_shape_error()
        has_pair = "parent_task_id" in row or "child_task_id" in row
        has_direction = "direction" in row or "task_id" in row
        if has_pair == has_direction:  # neither form, or both forms at once
            raise _link_shape_error()
        if has_direction:
            direction, other = row.get("direction"), _link_ref(row.get("task_id"))
            if direction not in ("parent", "child") or other is None:
                raise _link_shape_error()
            converted.append({"direction": str(direction), "task_id": other})
            continue
        parent = _link_ref(row.get("parent_task_id"))
        child = _link_ref(row.get("child_task_id"))
        if parent is None or child is None or parent == child:
            raise _link_shape_error()
        if child == item_id:
            converted.append({"direction": "parent", "task_id": parent})
        elif parent == item_id:
            converted.append({"direction": "child", "task_id": child})
        else:
            raise _link_shape_error()  # a link that is not about this item
    return converted


def _host_contract_complete(host_type: Any) -> bool:
    """P1.3 selection: a host class is usable only if it implements the full plugin
    contract. Probing the class (not importing it into production) keeps an
    incomplete fork module from silently replacing the vanilla host."""
    import tempfile
    try:
        probe_root = Path(tempfile.mkdtemp(prefix="dockyard-host-probe-"))
    except OSError:
        return False
    try:
        probe = host_type(hermes_home=probe_root, board="__probe__")
        caps = getattr(probe, "capabilities", None)
        if callable(caps):
            declared = caps()
            methods = set(declared.get("methods") or []) if isinstance(declared, dict) else set()
            return bool(methods) and all(m in methods for m in _HOST_CONTRACT_METHODS)
        return all(callable(getattr(probe, m, None)) for m in _HOST_CONTRACT_METHODS)
    except Exception:
        return False
    finally:
        import shutil
        shutil.rmtree(probe_root, ignore_errors=True)


def create_project_kanban_adapter(
    *,
    hermes_home: str | Path | None = None,
    board: str | None = None,
) -> ProjectKanbanHostAdapter:
    """Compose Project Stewardship against the active Hermes host implementation.

    P1.3 selection order: the plugin's own vanilla host is the canonical
    implementation and always satisfies the contract. A host-tree module
    (``hermes_cli.project_kanban_host``) is used only when it provably
    implements the same contract; an incomplete module (e.g. a fork predating
    ``list_existing_projects``) is recorded as rejected provenance and the
    vanilla implementation is used instead. Without any host runtime the
    factory still fails closed (``host_contract_unavailable``) — never a
    silent fallback onto a missing tree.
    """
    from .vanilla_host import ProjectKanbanHost as vanilla_type
    rejected_host_module: str | None = None
    host_type: Any = None
    try:
        import_module("hermes_cli.kanban_db")
    except Exception:
        host_type = None
    else:
        try:
            host_module = import_module("hermes_cli.project_kanban_host")
            fork_type = getattr(host_module, "ProjectKanbanHost")
        except (ImportError, AttributeError):
            host_type = vanilla_type
        else:
            if _host_contract_complete(fork_type):
                host_type = fork_type
            else:
                rejected_host_module = getattr(
                    fork_type, "__module__", "hermes_cli.project_kanban_host")
                host_type = vanilla_type
    if host_type is None:
        try:
            constants_module = import_module("hermes_constants")
        except Exception:
            raise KanbanAdapterError(
                "host_contract_unavailable",
                "canonical project and Kanban host is unavailable",
            ) from None
        resolved_home = (
            Path(hermes_home)
            if hermes_home is not None
            else Path(constants_module.get_hermes_home())
        )
        host_type = vanilla_type  # constructor below fails closed without runtime
    try:
        constants_module = import_module("hermes_constants")
    except Exception:
        raise KanbanAdapterError(
            "host_contract_unavailable",
            "canonical project and Kanban host is unavailable",
        ) from None
    resolved_home = (
        Path(hermes_home)
        if hermes_home is not None
        else Path(constants_module.get_hermes_home())
    )
    host = host_type(hermes_home=resolved_home, board=board or "default")
    adapter = ProjectKanbanHostAdapter(host)
    # P1.7: record the actually imported host so unsupported trees are
    # diagnosable; vanilla fallback must never be confused with a fork module.
    adapter.host_provenance = {
        "host_module": getattr(host_type, "__module__", None),
        "host_class": host_type.__name__,
        "rejected_host_module": rejected_host_module,
        "imported_paths": [
            name for name in ("hermes_constants", "hermes_cli.project_kanban_host")
            if name in sys.modules
        ],
        "host_signature": f"{host_type.__name__}(hermes_home=..., board=...)",
        "resolved_home": str(resolved_home),
        "contract_version": adapter.host.capabilities().get("contract_version"),
    }
    return adapter


def open_project_board(store: Any) -> ProjectKanbanHostAdapter | UnavailableKanbanAdapter:
    """The real Hermes board, from the home that owns the store's data.

    For whatever judges progress outside the app: a bot's tools, the command
    line, the sweeps after an observation. A bot runs in its own profile while
    the project lives in the root one, so the board is opened there, as its
    memory is. Without a reachable host the adapter refuses, and the ladder
    reports that. A stand-in board would count as an empty one.
    """
    from ..bot_context import owner_home

    try:
        return create_project_kanban_adapter(hermes_home=owner_home(store.db_path))
    except KanbanAdapterError as exc:
        return UnavailableKanbanAdapter(exc)
