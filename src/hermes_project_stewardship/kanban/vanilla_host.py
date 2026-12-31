"""Adapter implementing Project Stewardship's host contract on vanilla Hermes APIs."""
from __future__ import annotations

from contextlib import closing, contextmanager, suppress
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
from typing import Any, Collection, Iterator

from .work_parents import WorkParents

CONTRACT_VERSION = 2
_BOARD_CLAIMED_MESSAGE = (
    "That board already belongs to another project (or to one that no longer exists). "
    "Choose a different board."
)
_PROVISION_LOCK = threading.Lock()  # one provisioning at a time in this process
MAX_PAGE_SIZE = 500
_BACKLOG = frozenset({"backlog", "triage"})  # nobody has started it; triage is where the app put it up to 0.5.8
_OVER = frozenset({"done", "archived"})
_WAITS = "initial_status"  # Hermes's own note for a card that was made in ``blocked``
_PROFILE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_TASK_KINDS = {"task", "bug", "spike", "subtask", "gate", "epic"}
_METHODS = {
    "get_board", "get_project", "get_task", "get_epic", "list_profiles",
    "validate_project", "provision_project", "list_tasks", "list_epics",
    "create_task", "create_epic", "update_task", "assign_task", "update_epic",
    "transition_task", "block_task", "link_tasks", "unlink_tasks", "list_links",
}


class HostError(RuntimeError):
    def __init__(self, code: str, message: str, *, fields=None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.fields = dict(fields or {})


def _record(value: Any) -> dict[str, Any]:
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return asdict(value)


def _page(items: list[dict[str, Any]], limit: int, offset: int = 0) -> dict[str, Any]:
    if isinstance(limit, bool) or not 1 <= int(limit) <= MAX_PAGE_SIZE:
        raise HostError("validation_error", "limit must be between 1 and 500")
    size = int(limit)
    start = max(0, int(offset))
    end = start + size
    return {"items": items[start:end], "limit": size, "offset": start,
            "next_offset": end if end < len(items) else None,
            "has_more": end < len(items)}


class ProjectKanbanHost:
    """Small compatibility layer; Hermes remains owner of both canonical stores."""

    finishes_from_backlog = True  # other hosts want a card to be ready first (host_adapter.py _ready_first)

    def __init__(self, *, hermes_home: str | Path, board: str = "default", **_kwargs) -> None:
        self.hermes_home = Path(hermes_home)
        self.kanban_home = self._shared_kanban_home()
        self.board = (board or "default").strip()
        # Grouping parents live beside the boards, never as Hermes links (owner decision 4 = B).
        self._work_parents = WorkParents(self.kanban_home / "dockyard" / "work-parents.db")

    def _shared_kanban_home(self) -> Path:
        """The board root core itself uses: never the plugin's own guess.

        Core resolves HERMES_KANBAN_HOME (tests and pinned deployments) and
        otherwise the shared Hermes root, so a profile process stays on the
        shared board. Without a runtime the adapter fails closed later; the
        fallback here only names a path.
        """
        try:
            from hermes_cli import kanban_db
        except ImportError:
            return Path(os.environ.get("HERMES_KANBAN_HOME") or self.hermes_home)
        return Path(kanban_db.kanban_home())

    @staticmethod
    def _modules():
        import hermes_constants
        from hermes_cli import kanban_db, projects_db
        return hermes_constants, kanban_db, projects_db

    @contextmanager
    def _scope(self, board: str | None = None) -> Iterator[str]:
        # Context-local only: os.environ is shared by every thread in the
        # Hermes process, so it is never written here (catalog review).
        hermes_constants, kanban_db, _ = self._modules()
        selected = (board or self.board or "default").strip()
        token = hermes_constants.set_hermes_home_override(self.hermes_home)
        try:
            with kanban_db.scoped_current_board(selected):
                yield selected
        finally:
            hermes_constants.reset_hermes_home_override(token)

    def capabilities(self) -> dict[str, Any]:
        return {"contract_version": CONTRACT_VERSION, "methods": sorted(_METHODS)}

    def _hermes_root(self) -> Path:
        """The Hermes root that holds every profile's directory.

        Profile names are root-level, so they are listed from here. Projects
        stay with the profile this host serves (core keeps projects.db per
        profile), so the scoped project calls keep using hermes_home. Newer
        cores resolve the root of an explicit home themselves; older ones take
        no argument, so core's rule is applied here instead:
        <root>/profiles/<name> -> <root>; any other home is its own root.
        """
        try:
            import hermes_constants

            return Path(hermes_constants.get_default_hermes_root(home=self.hermes_home))
        except (ImportError, AttributeError, TypeError):
            home = self.hermes_home
            return home.parent.parent if home.parent.name == "profiles" else home

    def list_profiles(self) -> list[dict[str, Any]]:
        profiles = [{"name": "default", "is_default": True}]
        root = self._hermes_root() / "profiles"
        if root.is_dir():
            for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
                if path.is_dir() and _PROFILE_RE.fullmatch(path.name):
                    profiles.append({"name": path.name, "is_default": False})
        return profiles

    def list_dispatchable_profiles(self) -> list[dict[str, Any]]:
        """The profiles Hermes' Kanban dispatcher claims cards for.

        ``kanban.dispatch_profiles`` narrows the existing profiles when set.
        This is the dispatcher's own answer, as ``hermes kanban diagnostics``
        prints it: ``any``, the names, or ``none (why)``. A Hermes without
        that setting dispatches for every profile.
        """
        profiles = self.list_profiles()
        try:
            from hermes_cli.kanban_db_dispatch import dispatch_profile_allowlist_summary
        except ImportError:
            return profiles
        with self._scope():
            answer = dispatch_profile_allowlist_summary()
            if answer == "any" and not self._names_dispatch_profiles():
                return profiles
        allowed = set() if answer.startswith("none (") else set(answer.split(", "))
        return [p for p in profiles if p["name"] in allowed]

    @staticmethod
    def _names_dispatch_profiles() -> bool:
        """Whether the setting is there at all. Hermes also answers ``any`` when somebody wrote just that word: it then
        starts work for a profile of that name only, so usually for none."""
        from hermes_cli.config_effective import load_user_config_effective

        kanban = (load_user_config_effective() or {}).get("kanban")
        return isinstance(kanban, dict) and "dispatch_profiles" in kanban

    def list_existing_projects(self) -> dict[str, Any]:
        """Phase 7 preflight (P7.1): what the host ALREADY owns.

        Returns the native projects (with slug/board/repo path) and the valid
        lead profiles, read through the host's own scoped connection. Used by
        onboarding to offer connect-existing before create-new; a read-only
        listing that provisions nothing.
        """
        import hermes_constants

        _, _, projects_db = self._modules()
        token = hermes_constants.set_hermes_home_override(self.hermes_home)
        try:
            with projects_db.connect_closing() as conn:
                rows = projects_db.list_projects(conn)
        finally:
            hermes_constants.reset_hermes_home_override(token)
        projects = [
            {
                "id": str(p.id),
                "slug": str(p.slug),
                "name": str(p.name),
                "board_slug": str(p.board_slug) if p.board_slug else None,
                "repo_path": str(p.primary_path),
            }
            for p in rows
        ]
        return {
            "projects": projects,
            "profiles": self.list_profiles(),
            # Issue #30: the profile whose registry this is, and, only when it is
            # empty, the other profiles that have projects, so the wizard can say
            # where the user's projects are instead of a bare "none".
            "profile": self._served_profile(),
            "other_profiles": [] if projects else self._other_profile_projects(),
        }

    def _served_profile(self) -> str:
        home = self.hermes_home.resolve()
        if home == self._hermes_root().resolve() or home.parent.name != "profiles":
            return "default"
        return home.name

    def _other_profile_projects(self) -> list[dict[str, Any]]:
        """Other profiles on this root whose own project registry has projects.

        Onboarding offers only the projects of the profile this host serves (see
        ``list_existing_projects``). Up to Hermes 1.0 each profile has its own
        registry; since 1.1 one shared registry attaches projects to profiles.
        Names and counts only, never the projects themselves: they stay with
        their profile. Read-only and best effort: each registry is opened
        read-only (never created or migrated) and an unreadable one is skipped.
        """
        root = self._hermes_root()
        served = self.hermes_home.resolve()
        found: list[dict[str, Any]] = []
        with suppress(sqlite3.Error, ValueError), closing(sqlite3.connect(
                (root / "projects.db").resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            shared = conn.execute(
                "SELECT a.profile, count(*) FROM project_agents a JOIN projects p ON p.id = a.project_id"
                " WHERE p.archived = 0 AND a.profile <> ? GROUP BY a.profile ORDER BY a.profile",
                (self._served_profile(),)).fetchall()
            return [{"name": name, "project_count": int(count)} for name, count in shared]
        for profile in self.list_profiles():
            home = root if profile["is_default"] else root / "profiles" / profile["name"]
            registry = home / "projects.db"
            if home.resolve() == served or not registry.is_file():
                continue
            try:
                uri = registry.resolve().as_uri() + "?mode=ro"
                with closing(sqlite3.connect(uri, uri=True, timeout=2)) as conn:
                    (count,) = conn.execute(
                        "SELECT count(*) FROM projects WHERE archived = 0").fetchone()
            except sqlite3.Error:
                continue
            if count:
                found.append({"name": profile["name"], "project_count": int(count)})
        return found

    def _validate(self, **payload: Any) -> dict[str, Any]:
        _, kanban_db, projects_db = self._modules()
        name = str(payload.get("name") or "").strip()
        slug_raw = str(payload.get("slug") or "").strip()
        board_raw = str(payload.get("board_slug") or slug_raw).strip()
        description = str(payload.get("description") or "").strip()
        lead = str(payload.get("lead_profile") or "").strip()
        errors: dict[str, list[str]] = {}
        try:
            slug = projects_db.normalize_slug(slug_raw)
            if not slug or slug != slug_raw:
                raise ValueError
        except ValueError:
            slug = None
            errors["slug"] = ["Use a lowercase project slug"]
        try:
            board_slug = kanban_db._normalize_board_slug(board_raw)
            if not board_slug or board_slug != board_raw:
                raise ValueError
        except ValueError:
            board_slug = None
            errors["board_slug"] = ["Use a lowercase board slug"]
        repo = Path(str(payload.get("repo_path") or "")).expanduser()
        try:
            repo = repo.resolve(strict=True)
            if not repo.is_dir():
                raise OSError
        except (OSError, RuntimeError):
            errors["repo_path"] = ["Repository path must be an existing directory"]
        if not name:
            errors["name"] = ["Project name is required"]
        if not description:
            errors["description"] = ["Project mission is required"]
        if lead not in {item["name"] for item in self.list_profiles()}:
            errors["lead_profile"] = ["Lead profile is not available"]
        if errors:
            raise HostError("validation_error", "Project details are invalid", fields=errors)
        return {
            "name": name, "slug": slug, "description": description,
            "repo_path": str(repo), "lead_profile": lead, "board_slug": board_slug,
        }

    def validate_project(self, **payload: Any) -> dict[str, Any]:
        with self._scope():
            clean = self._validate(**payload)
            # Say so now, not at the last wizard step: a NEW project cannot
            # take a board that already belongs to another project.
            _, kanban_db, projects_db = self._modules()
            with projects_db.connect_closing() as conn:
                is_new = projects_db.get_project(conn, clean["slug"]) is None
                if is_new and self._board_owner(conn, kanban_db, projects_db, clean["board_slug"]):
                    raise HostError(
                        "validation_error", "Project details are invalid",
                        fields={"board_slug": [_BOARD_CLAIMED_MESSAGE]},
                    )
            return clean

    def _journal_path(self) -> Path:
        """P7.5 durable provisioning journal (plugin-owned, inside the host's
        own hermes_home — no host schema change). Maps slug → idempotency_key
        and the stage reached, surviving restarts."""
        return self.hermes_home / "dockyard" / "provisioning-journal.json"

    def _journal_load(self) -> dict[str, Any]:
        path = self._journal_path()
        try:
            import json

            return json.loads(path.read_text())
        except Exception:
            return {}

    def _journal_save(self, journal: dict[str, Any]) -> None:
        import json

        path = self._journal_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(journal, indent=1, sort_keys=True))

    @contextmanager
    def _provision_guard(self) -> Iterator[None]:
        """One provisioning at a time: threads in this process and other
        processes on the same Hermes home. Without it two projects could pass
        the board-owner check together and both claim one board."""
        with _PROVISION_LOCK:
            handle = None
            try:
                import fcntl

                path = self.hermes_home / "dockyard" / "provisioning.lock"
                path.parent.mkdir(parents=True, exist_ok=True)
                handle = open(path, "a")  # noqa: SIM115 - closed in finally
                fcntl.flock(handle, fcntl.LOCK_EX)
            except ImportError:  # no flock on this platform: the thread lock still holds
                handle = None
            try:
                yield
            finally:
                if handle is not None:
                    handle.close()  # closing releases the flock

    def provision_project(
        self, *, idempotency_key: str, earlier_keys: Collection[str] = (), **payload: Any,
    ) -> dict[str, Any]:
        with self._provision_guard():
            return self._provision_project(idempotency_key=idempotency_key, earlier_keys=earlier_keys, **payload)

    def _provision_project(
        self, *, idempotency_key: str, earlier_keys: Collection[str], **payload: Any,
    ) -> dict[str, Any]:
        """P7.5: restart- and retry-safe provisioning.

        Stages: validated → project-created → board-created. A failure after
        project creation leaves a RESUMABLE partial (never deleted), recorded
        in the durable journal with its key. Retry with the SAME key + details
        resumes the original operation to completion, and so does one whose
        ``earlier_keys`` name it: a corrected request has a key of its own. A
        retry with any other key on the same slug is an explicit idempotency
        conflict. A completed provisioning replayed under its own key returns
        the existing records.
        """
        _, kanban_db, projects_db = self._modules()
        with self._scope(payload.get("board_slug")):
            clean = self._validate(**payload)
            journal = self._journal_load()
            journaled = journal.get(clean["slug"]) or {}
            with projects_db.connect_closing() as conn:
                existing = projects_db.get_project(conn, clean["slug"])
                if existing is not None:
                    record = _record(existing)
                    # A project that never bound a board (board_slug NULL,
                    # reported as null since #41) is connected by binding the
                    # board onboarding adopted for it. Any other board
                    # difference is still a real conflict.
                    unbound = not str(record.get("board_slug") or "").strip()
                    same = (
                        record.get("name") == clean["name"]
                        and record.get("primary_path") == clean["repo_path"]
                        and (unbound or record.get("board_slug") == clean["board_slug"])
                    )
                    if not same:
                        raise HostError("idempotency_conflict", "Project slug is already in use")
                    known_key = str(journaled.get("key") or "")
                    if known_key and known_key not in {str(idempotency_key), *earlier_keys}:
                        # Provisioning was started under a different key:
                        # explicit conflict — never duplicate or take over.
                        raise HostError("idempotency_conflict", "Project slug is already in use")
                    if not known_key:
                        # Completed provisioning from an older version without
                        # a journal entry (or connected existing): key claims
                        # it now; replay stays read-only.
                        journal[clean["slug"]] = {"key": str(idempotency_key), "stage": "complete"}
                        self._journal_save(journal)
                        journal = self._journal_load()
                        journaled = journal[clean["slug"]]
                    if unbound:
                        # Same rule as a new project: never take a board that
                        # already belongs to another project.
                        if self._board_owner(conn, kanban_db, projects_db, clean["board_slug"]):
                            raise HostError("board_already_claimed", _BOARD_CLAIMED_MESSAGE)
                        projects_db.update_project(
                            conn, str(record.get("id")), board_slug=clean["board_slug"])
                        record = _record(projects_db.get_project(conn, clean["slug"]))
                    try:
                        board = self.get_board(clean["board_slug"])
                    except HostError:
                        board = None
                    if board is None:
                        # Resume the partial: create the missing board for the
                        # EXISTING project id (never a duplicate record).
                        try:
                            board = kanban_db.create_board(
                                clean["board_slug"], name=clean["name"],
                                description=clean["description"],
                                default_workdir=clean["repo_path"],
                                project_id=str(record.get("id")),
                            )
                        except Exception as exc:
                            raise HostError(
                                "provisioning_incomplete",
                                "Previous attempt is incomplete; the canonical board could not be resumed",
                            ) from exc
                    elif not str(board.get("project_id") or "").strip():
                        # A board made outside provisioning (`hermes kanban
                        # boards create`) carries no project binding, and
                        # ensure_board refuses every later adapter call with
                        # "project is not bound to the requested canonical
                        # board". Adopt it for this project; a board already
                        # bound to a different project is left alone.
                        board = kanban_db.write_board_metadata(
                            clean["board_slug"], project_id=str(record.get("id")))
                    if record.get("archived") is True:
                        with projects_db.connect_closing() as conn:
                            projects_db.restore_project(conn, str(record.get("id")))
                        record = self.get_project(str(record.get("id")))
                    if journaled.get("stage") != "complete":
                        journal[clean["slug"]] = {"key": str(idempotency_key), "stage": "complete"}
                        self._journal_save(journal)
                    return {
                        "status": "complete", "replayed": True,
                        "project": record, "board": board,
                    }
                # A board that already belongs to another project is never
                # taken over: refuse before anything is created.
                owner = self._board_owner(conn, kanban_db, projects_db, clean["board_slug"])
                if owner:
                    raise HostError("board_already_claimed", _BOARD_CLAIMED_MESSAGE)
                project_id = projects_db.create_project(
                    conn, name=clean["name"], slug=clean["slug"],
                    description=clean["description"], primary_path=clean["repo_path"],
                    board_slug=clean["board_slug"],
                )
            # Journal the project-created stage BEFORE the risky board step so
            # a crash leaves a resumable partial with its key, not debris.
            journal[clean["slug"]] = {"key": str(idempotency_key), "stage": "project-created", "project_id": str(project_id)}
            self._journal_save(journal)
            try:
                board = kanban_db.create_board(
                    clean["board_slug"], name=clean["name"],
                    description=clean["description"], default_workdir=clean["repo_path"],
                    project_id=project_id,
                )
            except Exception:
                # P7.5: keep the record as a RESUMABLE partial (archived so it
                # never reads as live). Same-key retry resumes it; the record
                # itself is never deleted.
                with projects_db.connect_closing() as conn:
                    projects_db.archive_project(conn, project_id)
                raise
            journal[clean["slug"]] = {"key": str(idempotency_key), "stage": "complete", "project_id": str(project_id)}
            self._journal_save(journal)
            return {
                "status": "complete", "replayed": False,
                "project": self.get_project(project_id), "board": board,
            }

    @staticmethod
    def _board_owner(conn, kanban_db, projects_db, board_slug: str) -> str:
        """Who owns this board, or "" if nobody.

        A board is claimed when its board.json names a project, or when any
        project (archived ones too) names it as its board.
        """
        if kanban_db.board_exists(board_slug):
            bound = str(kanban_db.read_board_metadata(board_slug).get("project_id") or "").strip()
            if bound:
                return bound
        for project in projects_db.list_projects(conn, include_archived=True):
            if str(project.board_slug or "").strip().lower() == board_slug:
                return str(project.id)
        return ""

    def get_project(self, project_id: str) -> dict[str, Any]:
        _, _, projects_db = self._modules()
        with self._scope(), projects_db.connect_closing() as conn:
            project = projects_db.get_project(conn, project_id)
            if project is None:
                raise HostError("project_not_found", "canonical project was not found")
            return _record(project)

    def get_board(self, board: str | None = None) -> dict[str, Any]:
        _, kanban_db, _ = self._modules()
        selected = board or self.board
        with self._scope(selected):
            if not kanban_db.board_exists(selected):
                raise HostError("board_not_found", "canonical board was not found")
            return dict(kanban_db.read_board_metadata(selected))

    @contextmanager
    def _kanban(self, board: str | None = None):
        _, kanban_db, _ = self._modules()
        selected = board or self.board
        try:
            from importlib import import_module
            connect_closing = import_module("hermes_cli.kanban_db_connect").connect_closing
        except ImportError:
            with self._scope(selected):
                conn = kanban_db.connect(board=selected)
                try:
                    yield kanban_db, conn, selected
                finally:
                    conn.close()
        else:
            with self._scope(selected), connect_closing(board=selected) as conn:
                yield kanban_db, conn, selected

    @staticmethod
    def _task_record(task: Any) -> dict[str, Any]:
        record = _record(task)
        tenant = str(record.get("tenant") or "")
        record["task_kind"] = tenant.removeprefix("dockyard:") if tenant.startswith("dockyard:") else "task"
        record["initial_status"] = record.get("status")
        revision_fields = {
            key: record.get(key)
            for key in ("assignee", "status", "claim_lock", "claim_expires", "current_run_id")
        }
        record["revision"] = int.from_bytes(
            hashlib.sha256(
                json.dumps(revision_fields, sort_keys=True, separators=(",", ":")).encode()
            ).digest()[:8], "big"
        ) & ((1 << 63) - 1)
        return record

    def _with_parents(self, conn, board: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Add each record's grouping parent (owner decision 4 = B).

        The parent comes from the plugin's own store, never from a Hermes link,
        and shows only while the parent task still exists on the board. It
        replaces any native parent field the host has: for Project Stewardship items the
        plugin's store is the only writer.
        """
        stored = self._work_parents.for_board(board)
        wanted = {str(r["id"]): stored[str(r["id"])] for r in records if str(r["id"]) in stored}
        parent_ids = sorted(set(wanted.values()))
        existing: set[str] = set()
        for start in range(0, len(parent_ids), 500):
            chunk = parent_ids[start:start + 500]
            rows = conn.execute(f"SELECT id FROM tasks WHERE id IN ({','.join('?' * len(chunk))})", chunk)
            existing.update(str(row[0]) for row in rows)
        for record in records:
            parent = wanted.get(str(record["id"]))
            record["parent_task_id"] = parent if parent in existing else None
        return records

    @staticmethod
    def _with_backlog(conn, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Say ``backlog`` for a card that waits since ``_add_card`` made it, whichever state this Hermes keeps it in.

        Hermes notes how a card was made and why it is blocked, so one that somebody blocked, that gave up, or that
        was made outside Project Stewardship stays ``blocked``.
        """
        blocked = {str(record["id"]): record for record in records if record.get("status") == "blocked"}
        waiting: set[str] = set()
        for start in range(0, len(blocked), 500):
            chunk = list(blocked)[start:start + 500]
            for task_id, kind, payload in conn.execute(
                "SELECT task_id, kind, payload FROM task_events WHERE kind IN ('created', 'blocked', 'unblocked')"
                f" AND task_id IN ({','.join('?' * len(chunk))}) ORDER BY id", chunk,
            ):
                note = json.loads(payload or "{}") or {}
                if kind == "created":
                    if note.get("status") == "blocked" and str(note.get("tenant") or "").startswith("dockyard:"):
                        waiting.add(task_id)
                elif kind == "unblocked" or note.get("reason") != _WAITS:
                    waiting.discard(task_id)
        for task_id in waiting:
            blocked[task_id].update(status="backlog", initial_status="backlog")
        return records

    def _full_record(self, conn, board: str, task: Any) -> dict[str, Any]:
        return self._with_parents(conn, board, self._with_backlog(conn, [self._task_record(task)]))[0]

    @staticmethod
    def _native_status(status: str) -> str:
        return "ready" if status == "todo" else status

    # ---- a card that waits for a person

    @staticmethod
    def _add_card(kb: Any, conn: Any, *, waits: bool, **card: Any) -> str:
        """Make a card; one that ``waits`` is not started by anything before somebody moves it.

        It doesn't wait in ``triage``: with Hermes's default settings an AI rewrites and starts whatever is there.
        ``blocked`` is the state Hermes keeps for a person. A Hermes with a ``backlog`` of its own has a better one.
        """
        if not waits:
            return kb.create_task(conn, **card)
        if "backlog" in kb.VALID_INITIAL_STATUSES:
            return kb.create_task(conn, initial_status="backlog", **card)
        with kb.write_txn(conn):
            task_id = kb.create_task(conn, initial_status="blocked", **card)
            if conn.execute("SELECT 1 FROM task_events WHERE task_id=? AND kind='blocked'", (task_id,)).fetchone() is None:
                # Hermes 0.21.0 to 0.21.2 doesn't note it, and would release the card with its next look.
                kb._append_event(conn, task_id, "blocked", {"reason": _WAITS})
        return task_id

    @staticmethod
    def _release(kb: Any, conn: Any, task: Any) -> bool:
        """Let Hermes have a card that waits, or that somebody blocked. It is ready then, or waits for the cards before it."""
        if task.status == "blocked":
            return kb.unblock_task(conn, task.id)
        if task.status == "triage":
            return kb.specify_triage_task(conn, task.id)
        moved = kb.transition_task(conn, task.id, "todo")  # a Hermes with a backlog of its own has this as well
        kb.recompute_ready(conn)
        return moved

    def get_task(self, task_id: str, *, board: str | None = None) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, selected):
            task = kb.get_task(conn, task_id)
            if task is None or self._task_record(task)["task_kind"] == "epic":
                raise HostError("task_not_found", "canonical task was not found")
            return {"task": self._full_record(conn, selected, task)}

    def get_epic(self, epic_id: str, *, board: str | None = None) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, selected):
            task = kb.get_task(conn, epic_id)
            if task is None or self._task_record(task)["task_kind"] != "epic":
                raise HostError("epic_not_found", "canonical epic was not found")
            return self._full_record(conn, selected, task)

    def _list(self, *, epic: bool, board: str | None, limit: int, offset: int = 0) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, selected):
            items = [self._task_record(task) for task in kb.list_tasks(conn, include_archived=False)]
            items = [item for item in items if (item["task_kind"] == "epic") is epic]
            self._with_parents(conn, selected, self._with_backlog(conn, items))
        return _page(items, limit, offset)

    def list_tasks(self, *, board: str | None = None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        return self._list(epic=False, board=board, limit=limit, offset=offset)

    def list_epics(self, *, board: str | None = None, limit: int = 100, offset: int = 0) -> dict[str, Any]:
        return self._list(epic=True, board=board, limit=limit, offset=offset)

    def create_task(
        self, *, title: str, body: str | None = None, assignee: str | None = None,
        created_by: str | None = None, project_id: str | None = None,
        task_kind: str = "task", parent_task_id: str | None = None,
        initial_status: str = "backlog", idempotency_key: str | None = None,
        board: str | None = None, **_kwargs: Any,
    ) -> dict[str, Any]:
        if task_kind not in _TASK_KINDS - {"epic"}:
            raise HostError("validation_error", "canonical work type is not supported")
        if initial_status not in {"backlog", "todo", "ready", "review", "done"}:
            raise HostError("validation_error", "canonical task status is invalid")
        with self._kanban(board) as (kb, conn, selected):
            if parent_task_id and kb.get_task(conn, parent_task_id) is None:
                raise HostError("task_not_found", "canonical parent task was not found")
            existing = None
            if idempotency_key:
                existing = conn.execute(
                    "SELECT id FROM tasks WHERE idempotency_key=? AND status != 'archived' ORDER BY created_at DESC LIMIT 1",
                    (idempotency_key,),
                ).fetchone()
            if existing:
                return self._full_record(conn, selected, kb.get_task(conn, str(existing["id"])))
            task_id = self._add_card(
                kb, conn, waits=initial_status == "backlog",
                title=title, body=body, assignee=assignee, created_by=created_by,
                tenant=f"dockyard:{task_kind}",
                idempotency_key=idempotency_key, board=selected, project_id=project_id,
            )
            if parent_task_id:
                # Grouping only: never a Hermes link, so it never gates the child.
                self._work_parents.set(selected, task_id, str(parent_task_id))
            if initial_status in {"review", "done"}:
                operation = kb.request_review if initial_status == "review" else kb.complete_task
                # Hermes 1.1 closes no card without a word of evidence, and
                # the refusal left the new card behind, open.
                if not operation(conn, task_id, summary=f"created as {initial_status}"):
                    raise HostError("transition_conflict", "canonical task transition was rejected")
            return self._full_record(conn, selected, kb.get_task(conn, task_id))

    def create_epic(
        self, *, title: str, description: str | None = None,
        parent_epic_id: str | None = None, status: str = "active",
        board: str | None = None, **_kwargs: Any,
    ) -> dict[str, Any]:
        if status not in {"active", "done"}:
            raise HostError("validation_error", "epic status must be active or done")
        with self._kanban(board) as (kb, conn, selected):
            if parent_epic_id and kb.get_task(conn, parent_epic_id) is None:
                raise HostError("epic_not_found", "canonical parent epic was not found")
            # Epics are grouping records, never claimable agent work: they wait
            # like a Backlog item and are only ever closed through native completion.
            epic_id = self._add_card(
                kb, conn, waits=True, title=title, body=description, created_by="dockyard",
                tenant="dockyard:epic", board=selected,
            )
            if parent_epic_id:
                self._work_parents.set(selected, epic_id, str(parent_epic_id))
            epic = self._full_record(conn, selected, kb.get_task(conn, epic_id))
        return self.transition_task(epic_id, "done", board=board, summary="epic created as closed") if status == "done" else epic

    def transition_task(
        self, task_id: str, status: str, *, board: str | None = None,
        force_review: bool = False, **_kwargs: Any,
    ) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, selected):
            task = kb.get_task(conn, task_id)
            if task is None:
                raise HostError("task_not_found", "canonical task was not found")
            native_status = self._native_status(status)
            expected_run_id = _kwargs.get("expected_run_id")
            if task.current_run_id is not None and expected_run_id != task.current_run_id:
                if not (native_status == "review" and force_review):
                    raise HostError("transition_conflict", "transition requires ownership of the current claim")
            if status == "backlog":
                record = self._full_record(conn, selected, task)
                if record["status"] not in _BACKLOG:
                    raise HostError("transition_conflict", "canonical task transition is not supported")
                return record
            if native_status == "done":
                try:
                    # Hermes finishes no card from its backlog. One that comes after an open card is refused, and goes on waiting.
                    before = [kb.get_task(conn, one) for one in kb.parent_ids(conn, task_id)]
                    if task.status in _BACKLOG and all(one is None or one.status in _OVER for one in before):
                        self._release(kb, conn, task)
                    completed = kb.complete_task(
                        conn, task_id, result=_kwargs.get("result"),
                        summary=_kwargs.get("summary"), expected_run_id=expected_run_id,
                    )
                except ValueError:
                    # e.g. EmptyCompletionError: newer hosts refuse a close
                    # with no evidence. Keep the stable HostError contract.
                    raise HostError("transition_conflict", "canonical task transition was rejected") from None
                if not completed:
                    raise HostError("transition_conflict", "canonical task transition was rejected")
            elif native_status == "blocked":
                if not kb.block_task(conn, task_id, reason=_kwargs.get("reason"), expected_run_id=expected_run_id):
                    raise HostError("transition_conflict", "canonical task transition was rejected")
            elif native_status == "review":
                if not kb.request_review(
                    conn, task_id, summary=_kwargs.get("summary"),
                    expected_run_id=expected_run_id, force=force_review,
                ):
                    raise HostError("transition_conflict", "canonical task transition was rejected")
            elif native_status == "ready" and task.status in {*_BACKLOG, "blocked"}:
                if not self._release(kb, conn, task):
                    raise HostError("transition_conflict", "canonical task transition was rejected")
            elif native_status != task.status:
                raise HostError("transition_conflict", "canonical task transition is not supported")
            return self._full_record(conn, selected, kb.get_task(conn, task_id))

    def ensure_board(self, slug: str, *, name: str, description: str = "") -> None:
        """A board that belongs to no project. Does nothing when it is there."""
        _, kanban_db, _ = self._modules()
        with self._scope(slug):
            if not kanban_db.board_exists(slug):
                kanban_db.create_board(slug, name=name, description=description)

    def last_words(self, task_id: str, *, board: str | None = None) -> str | None:
        """What a bot said last about a task: its answer, or what it is stuck on.

        Workers hand off in the summary of their run and leave the task's own result empty.
        """
        with self._kanban(board) as (kb, conn, _):
            task = kb.get_task(conn, task_id)
            return (task.result if task else None) or kb.latest_summary(conn, task_id)

    def archive_task(self, task_id: str, *, board: str | None = None) -> bool:
        """Take a task off its board; Hermes stops a bot that is working on it."""
        with self._kanban(board) as (kb, conn, _):
            return bool(kb.archive_task(conn, task_id))

    def block_task(self, task_id: str, *, board: str | None = None, **_kwargs: Any) -> dict[str, Any]:
        return self.transition_task(task_id, "blocked", board=board, **_kwargs)

    def update_task(self, task_id: str, *, board: str | None = None, **changes: Any) -> dict[str, Any]:
        columns = {"title": "title", "body": "body"}
        if "task_kind" in changes and str(changes["task_kind"]) not in _TASK_KINDS:
            raise HostError("validation_error", "canonical work type is not supported")
        with self._kanban(board) as (kb, conn, selected):
            if kb.get_task(conn, task_id) is None:
                raise HostError("task_not_found", "canonical task was not found")
            # A parent only groups (owner decision 4 = B). It is checked before
            # any write, replaced or cleared (None) beside the board, and never
            # written as a Hermes link.
            parent_id = str(changes["parent_task_id"]) if changes.get("parent_task_id") else None
            if parent_id is not None:
                if kb.get_task(conn, parent_id) is None:
                    raise HostError("task_not_found", "canonical parent task was not found")
                stored = self._work_parents.for_board(selected)
                cursor: str | None = parent_id
                seen: set[str] = set()
                while cursor and cursor not in seen:
                    if cursor == task_id:
                        raise HostError("validation_error", "a work item cannot sit under itself")
                    seen.add(cursor)
                    cursor = stored.get(cursor)
            # Hermes core has no API to edit a task's title, body or tenant after
            # creation (status and assignee go through core's own functions), so
            # these three columns are the only fields written here directly.
            for key, column in columns.items():
                if key in changes:
                    conn.execute(f"UPDATE tasks SET {column}=? WHERE id=?", (changes[key], task_id))
            if "task_kind" in changes:
                kind = str(changes["task_kind"])
                if kind not in _TASK_KINDS:
                    raise HostError("validation_error", "canonical work type is not supported")
                conn.execute("UPDATE tasks SET tenant=? WHERE id=?", (f"dockyard:{kind}", task_id))
            if "parent_task_id" in changes:
                self._work_parents.set(selected, task_id, parent_id)
            return self._full_record(conn, selected, kb.get_task(conn, task_id))

    def update_epic(self, epic_id: str, *, board: str | None = None, **changes: Any) -> dict[str, Any]:
        mapped = {"title": changes.get("title"), "body": changes.get("description")}
        fields = {k: v for k, v in mapped.items() if v is not None}
        if "parent_epic_id" in changes:
            fields["parent_task_id"] = changes["parent_epic_id"]  # None clears
        result = self.update_task(epic_id, board=board, **fields)
        if "status" in changes:
            if changes["status"] == "done" and result["status"] not in _BACKLOG:
                raise HostError("transition_conflict", "epic is not in the backlog")
            closing = changes["status"] == "done"
            result = self.transition_task(
                epic_id, "done" if closing else "ready", board=board,
                **({"summary": changes.get("summary") or "Epic closed through Hermes Project Stewardship."} if closing else {}),
            )
        return result

    def assign_task(self, task_id: str, assignee: str | None, *, board: str | None = None) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, selected):
            if not kb.assign_task(conn, task_id, assignee):
                raise HostError("task_not_found", "canonical task was not found")
            return self._full_record(conn, selected, kb.get_task(conn, task_id))

    def assign_task_if_unchanged(
        self, task_id: str, from_profile: str, to_profile: str,
        guard: dict[str, Any], *, board: str | None = None,
    ) -> dict[str, Any]:
        """Assign the task only while it is still what the guard allows: one transaction, one write.

        The guards are read and the write is made inside the same ``BEGIN IMMEDIATE``, and the UPDATE's own
        WHERE clause carries the conditions (who holds it, its status, no claim, the revision the caller
        saw). SQLite refuses another writer while this transaction is open, and a change that landed before
        it is caught by the WHERE clause -- so nothing can slip between the check and the write.

        Core's ``assign_task`` opens its own transaction and refuses to nest, so the write it makes is made
        here: the same ``assigned`` event is recorded through core's own writer and the same observer is
        told after the commit. A Hermes whose board does not offer those is refused rather than guessed at.
        """
        with self._kanban(board) as (kb, conn, selected):
            append_event = getattr(kb, "_append_event", None)
            notify = getattr(kb, "notify_task_updated", None)
            if append_event is None or notify is None:
                raise HostError("write_conflict", "assign_guard_unsupported")
            canonical = getattr(kb, "_canonical_assignee", None)
            with kb.write_txn(conn):
                task = kb.get_task(conn, task_id)
                if task is None:
                    raise HostError("task_not_found", "canonical task was not found")
                record = self._task_record(task)
                if record.get("task_kind") == "epic":
                    raise HostError("write_conflict", "epic_assignment_unsupported")
                holder = str(record.get("assignee") or "")
                # Guard the status seen by the caller, but match the stored value in SQL.
                # Older hosts store waiting cards as blocked until their first start.
                stored_status = str(record.get("status") or "")
                status = self._with_backlog(conn, [record])[0]["status"]
                if holder != str(guard.get("expect_assignee") or from_profile):
                    raise HostError("write_conflict", "assignee_changed")
                if status not in set(guard.get("eligible_statuses") or ()):
                    raise HostError("write_conflict", "claimed_or_running")
                if guard.get("claim_lock_absent") and (
                    record.get("claim_lock") or record.get("current_run_id")
                ):
                    raise HostError("write_conflict", "claimed_or_running")
                if int(record["revision"]) != int(guard.get("expected_revision", -1)):
                    raise HostError("write_conflict", "revision_changed")
                profile = canonical(to_profile) if canonical else to_profile
                changed = conn.execute(
                    "UPDATE tasks SET assignee = ?, consecutive_failures = 0, last_failure_error = NULL "
                    "WHERE id = ? AND COALESCE(assignee, '') = ? AND status = ? "
                    "AND COALESCE(claim_lock, '') = '' AND COALESCE(current_run_id, '') = ''",
                    (profile, task_id, holder, stored_status),
                ).rowcount
                if changed != 1:
                    # The row is not the one the guard was read for: leave it exactly as it is now.
                    raise HostError("write_conflict", "revision_changed")
                append_event(conn, task_id, "assigned", {"assignee": profile, "from": record.get("assignee")})
            notify(conn, task_id, ("assignee",))
            return self._full_record(conn, selected, kb.get_task(conn, task_id))

    def link_tasks(self, parent_id: str, child_id: str, *, board: str | None = None) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, _):
            kb.link_tasks(conn, parent_id, child_id)
        return {"parent_task_id": parent_id, "child_task_id": child_id}

    def unlink_tasks(self, parent_id: str, child_id: str, *, board: str | None = None) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, _):
            removed = kb.unlink_tasks(conn, parent_id, child_id)
        return {"parent_task_id": parent_id, "child_task_id": child_id, "removed": removed}

    def list_links(self, task_id: str, *, board: str | None = None, limit: int = 500) -> dict[str, Any]:
        with self._kanban(board) as (kb, conn, _):
            if kb.get_task(conn, task_id) is None:
                raise HostError("task_not_found", "canonical task was not found")
            items = [
                {"parent_task_id": parent, "child_task_id": task_id}
                for parent in kb.parent_ids(conn, task_id)
            ] + [
                {"parent_task_id": task_id, "child_task_id": child}
                for child in kb.child_ids(conn, task_id)
            ]
        return _page(items, limit)

    def get_task_runs(self, task_id: str, *, board: str | None = None) -> list[dict[str, Any]]:
        """Observation read surface (Phase 3): native run history, read-only.

        Returns vanilla's own ``task_runs`` rows for the task — the run
        identity the observation boundary requires (never fabricated from
        task state alone).
        """
        with self._kanban(board) as (kb, conn, _):
            if kb.get_task(conn, task_id) is None:
                raise HostError("task_not_found", "canonical task was not found")
            rows = conn.execute(
                "SELECT id, task_id, profile, step_key, status, started_at,"
                " ended_at, outcome, summary, error"
                " FROM task_runs WHERE task_id=? ORDER BY id",
                (task_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_task_events(self, task_id: str, *, board: str | None = None) -> list[dict[str, Any]]:
        """Observation read surface (Phase 3): native lifecycle events.

        Returns vanilla's own ``task_events`` rows via kb.list_events — the
        durable lifecycle evidence (created/claimed/completed/blocked, each
        with its run id) that observation is built from. Hermes's note that a
        card was made waiting is no block, so it is left out.
        """
        with self._kanban(board) as (kb, conn, _):
            if kb.get_task(conn, task_id) is None:
                raise HostError("task_not_found", "canonical task was not found")
            events = kb.list_events(conn, task_id)
        return [
            {
                "kind": str(e.kind),
                "payload": e.payload,
                "created_at": e.created_at,
                "run_id": e.run_id,
            }
            for e in events
            if not (e.kind == "blocked" and (e.payload or {}).get("reason") == _WAITS)
        ]
