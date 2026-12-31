"""One press makes a task on the map's own board, and nothing starts until somebody gives it to a bot.

The tasks have a board of their own in Hermes, "Project map", for the same reason the daily check has one: most
watched projects are not set up in Project Stewardship and have no board. A task made here waits there like an
item in the app's Backlog (kanban/vanilla_host.py), and it carries the change it came from in its body, so the
map can later say which task a change belongs to.

A task waits once in its life, and the same change gives the same task until it is dropped.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..kanban.vanilla_host import HostError, ProjectKanbanHost
from .errors import MapError, NotThere

logger = logging.getLogger(__name__)

BOARD, BOARD_NAME = "project-map", "Project map"
WAITS = "backlog"
DESCRIPTION = "Tasks made from the project map of one of your projects."


def state_of(status: str, bot: Optional[str]) -> str:
    """``waiting``, ``queued``, ``working``, ``stuck``, ``review`` or ``done``, from Hermes's own word for it."""
    if status == "done":
        return "done"
    return {"blocked": "stuck", "running": "working", "review": "review"}.get(status, "queued") if bot and status != WAITS else "waiting"


class MapBoard:
    """The board in Hermes. ``home`` says which Hermes home it belongs to; it is asked for only when it is needed."""

    def __init__(self, home: Callable[[], Path]) -> None:
        self._home = home

    def _ask(self, question: Callable[[ProjectKanbanHost], Any]) -> Any:
        try:
            return question(ProjectKanbanHost(hermes_home=self._home(), board=BOARD))
        except HostError as error:
            if error.code in ("task_not_found", "board_not_found"):
                raise NotThere("this task is not on Hermes's board any more") from None
            logger.info("Hermes's board refused: %s", error)
            raise MapError("Hermes refused that for this task. Look at it on Hermes's board “Project map”.") from None
        except Exception as error:  # no Hermes here, a busy database, or a task somebody else is changing
            logger.info("Hermes's board did not answer: %s", error)
            raise MapError("Hermes's board can't be reached right now. Try again in a moment.") from None

    def folders(self) -> List[str]:
        """The project folders Hermes knows on this computer; none when it does not answer."""
        try:
            return [str(project["repo_path"]) for project in self._ask(lambda host: host.list_existing_projects()["projects"])]
        except MapError:
            return []

    def project_keys(self) -> List[Tuple[str, Tuple[str, ...]]]:
        """Each project's folder, with the two names it can be set up under in the app: Hermes's id for it and its
        short name (persistence/project_registry.py). A short name that is another project's id is that project's, so
        it is left out. None when Hermes does not answer."""
        try:
            projects = self._ask(lambda host: host.list_existing_projects()["projects"])
        except MapError:
            return []
        ids = {str(project["id"]) for project in projects}
        return [(str(project["repo_path"]), (str(project["id"]), *({str(project["slug"])} - ids))) for project in projects]

    def make(self, *, title: str, body: str, key: str, by: str) -> str:
        """A task that waits; the same ``key`` gives the same task until it is dropped."""

        def ask(host: ProjectKanbanHost) -> str:
            host.ensure_board(BOARD, name=BOARD_NAME, description=DESCRIPTION)
            made = host.create_task(title=title, body=body, created_by=by, initial_status=WAITS,
                                     idempotency_key=key, board=BOARD)
            return str(made["id"])

        return self._ask(ask)

    def tasks(self, limit: int = 200) -> List[Dict[str, Any]]:
        """The tasks on the board, in the board's own order; empty when the board cannot be read. Used to say which
        task a change belongs to."""
        try:
            listing = self._ask(lambda host: host.list_tasks(board=BOARD, limit=max(1, min(limit, 500))))
        except MapError:
            return []
        out = []
        for task in listing.get("items", []):
            out.append({"id": str(task.get("id", "")), "title": task.get("title", ""), "body": task.get("body", ""),
                        "status": task.get("status", ""), "assignee": task.get("assignee")})
        return out

    def read(self, task_id: str) -> Optional[Dict[str, Any]]:
        """How the task stands, or ``None`` when somebody took it off the board."""
        try:
            task = self._ask(lambda host: host.get_task(task_id, board=BOARD))["task"]
        except NotThere:
            return None
        if task["status"] == "archived":
            return None
        return {"id": task_id, "title": task["title"], "bot": task.get("assignee"),
                "state": state_of(task["status"], task.get("assignee"))}