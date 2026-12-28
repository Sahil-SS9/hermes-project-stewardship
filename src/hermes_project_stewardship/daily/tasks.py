"""One press makes a task, and nothing starts until somebody gives it to a bot.

The tasks have a board of their own in Hermes, "Daily check", because most watched projects are not set up in Project
Stewardship and have no board. A new task is parked, the state Hermes keeps for a person. Every other state starts by
itself: with Hermes's default settings an AI picks up whatever is new, and a default bot takes whatever is ready.

A task is parked once in its life. Hermes hands one that is parked again to that same AI, so taking a task back from a
bot replaces it with a fresh one.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ..kanban.vanilla_host import HostError, ProjectKanbanHost
from .errors import DailyCheckError, NotThere

logger = logging.getLogger(__name__)

BOARD, BOARD_NAME = "daily-check", "Daily check"
PARKED = "blocked"
_WITH_A_BOT = {PARKED: "stuck", "running": "working", "review": "review"}


def state_of(status: str, bot: Optional[str]) -> str:
    """``waiting``, ``queued``, ``working``, ``stuck``, ``review`` or ``done``, from Hermes's own word for it."""
    if status == "done":
        return "done"
    return _WITH_A_BOT.get(status, "queued") if bot else "waiting"


class TaskBoard:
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
            raise DailyCheckError("Hermes refused that for this task. Look at it on Hermes's board “Daily check”.") from None
        except Exception as error:  # no Hermes here, a busy database, or a task somebody else is changing
            logger.info("Hermes's board did not answer: %s", error)
            raise DailyCheckError("Hermes's board can't be reached right now. Try again in a moment.") from None

    def bots(self) -> List[str]:
        """The bots that Hermes starts tasks for."""
        return self._ask(lambda host: [str(profile["name"]) for profile in host.list_dispatchable_profiles()])

    def folders(self) -> List[str]:
        """The project folders Hermes knows on this computer; none when it does not answer."""
        try:
            return [str(project["repo_path"]) for project in self._ask(lambda host: host.list_existing_projects())["projects"]]
        except DailyCheckError:
            return []

    def make(self, *, title: str, body: str, key: str, by: str) -> str:
        """A parked task; the same ``key`` gives the same task until it is dropped."""

        def ask(host: ProjectKanbanHost) -> str:
            host.ensure_board(BOARD, name=BOARD_NAME, description="Tasks made from the daily check of your GitHub projects.")
            made = host.create_task(title=title, body=body, created_by=by, initial_status=PARKED, idempotency_key=key, board=BOARD)
            return str(made["id"])

        return self._ask(ask)

    def give(self, task_id: str, bot: str) -> None:
        """Hand a parked task to a bot. Hermes starts it by itself from here."""

        def ask(host: ProjectKanbanHost) -> None:
            host.assign_task(task_id, bot, board=BOARD)
            try:
                host.transition_task(task_id, "ready", board=BOARD)
            except Exception:  # half given would look as if the bot had it, and it would never start
                host.assign_task(task_id, None, board=BOARD)
                raise

        self._ask(ask)

    def drop(self, task_id: str) -> None:
        """Take it off the board; a bot that is working on it is stopped. Hermes keeps it in its archive."""
        self._ask(lambda host: host.archive_task(task_id, board=BOARD))

    def close(self, task_id: str, why: str) -> None:
        self._ask(lambda host: host.transition_task(task_id, "done", board=BOARD, summary=why))

    def read(self, task_id: str) -> Optional[Dict[str, Any]]:
        """How the task stands, or ``None`` when somebody took it off the board."""
        try:
            task = self._ask(lambda host: host.get_task(task_id, board=BOARD))["task"]
        except NotThere:
            return None
        if task["status"] == "archived":
            return None
        done, state = task.get("completed_at"), state_of(task["status"], task.get("assignee"))
        said = self._ask(lambda host: host.last_words(task_id, board=BOARD)) if state in ("done", "review", "stuck") else None
        return {"id": task_id, "title": task["title"], "bot": task.get("assignee"), "state": state, "result": said, "done_at": datetime.fromtimestamp(done, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if done else None}
