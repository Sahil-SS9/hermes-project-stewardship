"""Starts the daily check once a day, from inside a Hermes process that keeps running.

A plain thread that looks at the clock once a minute. Hermes's own scheduled jobs are not used, because a job that a
plugin makes there always starts an AI. Several processes may run a timer over the same database (the app's backend
and the gateway): the lease in the database lets only one of them do the work, and the day's row tells the others it
is done.
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, time, timedelta
from pathlib import Path
from time import sleep
from typing import Any, Callable, Dict, Optional, Set

from ..runtime import open_store, own_db_path
from .service import DailyCheck
from .store import SETTINGS_KEY

logger = logging.getLogger(__name__)

EVERY_SECONDS = 60
LOOK_AGAIN_SECONDS = 600  # how often somebody looks whether the check was switched on elsewhere
AGAIN_AFTER = timedelta(minutes=30)  # a day that could not be checked is tried again


def due(check: DailyCheck) -> bool:
    """Whether today's check should start now: its time has come and nothing finished since then.

    A computer that was off at that time is simply late: the time has come, so the check runs.
    """
    settings = check.settings()
    if not settings["on"]:
        return False
    now = check.now()
    hour, minute = (int(part) for part in settings["time"].split(":"))
    slot = datetime.combine(now.astimezone(check.zone).date(), time(hour, minute), check.zone)
    if now < slot:
        return False
    run = check.db.day(check.today().isoformat())
    if run is None or run["state"] == "looked_back":
        return True
    if run["state"] == "running":
        return check.store.mutex_holder("daily-check") is None  # it died half way, and its lease has run out
    ended = datetime.fromisoformat(run["finished_at"])
    return now - ended >= AGAIN_AFTER if run["state"] == "failed" else ended < slot


class DailyTimer:
    """One timer thread per process and database; it ends when it is told to, or when the process does."""

    def __init__(self, check: DailyCheck, *, every: float = EVERY_SECONDS) -> None:
        self.check, self.every = check, every
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="daily-check-timer", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        try:
            while not self._stop.wait(self.every):
                try:
                    if due(self.check):
                        self.check.run()
                except Exception:  # the next minute is another chance; the timer itself must not end
                    logger.exception("The daily check's timer had a problem")
        finally:
            self.check.store.close_thread()


def _off() -> bool:
    return os.environ.get("STEWARD_DAILY_TIMER", "1").strip() == "0"


_timers: Dict[str, DailyTimer] = {}
_waiting: Set[str] = set()
_guard = threading.Lock()


def keep_time(check: DailyCheck) -> Optional[DailyTimer]:
    """Start this process's timer for the check's database, once. ``STEWARD_DAILY_TIMER=0`` keeps it off."""
    if _off():
        return None
    with _guard:
        timer = _timers.setdefault(str(check.store.db_path), DailyTimer(check))
        timer.start()
        return timer


def stays_running(runtime: Any) -> bool:
    """Whether this Hermes process lives long enough for a timer: the gateway, or the backend of the app."""
    role: Any = getattr(runtime, "process_role", None)
    try:
        role = role() if callable(role) else role
    except Exception:
        return False
    return role in ("gateway", "serve")


def _switched_on(path: Path) -> bool:
    """Whether the daily check is on in this database. Read-only: creates and migrates nothing."""
    if not path.is_file():
        return False
    try:
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=2)) as conn:
            row = conn.execute("SELECT value_json FROM dockyard_app_settings WHERE key=?", (SETTINGS_KEY,)).fetchone()
        return bool(row and json.loads(row[0]).get("on"))
    except (sqlite3.Error, ValueError, AttributeError):
        return False


def keep_time_when_on(path: Path, check: Callable[[], DailyCheck]) -> None:
    """Keep time from the moment the check is on in this database, whoever switches it on: the app, the terminal or another
    process. Delays nothing, and asks for ``check`` only then."""
    with _guard:
        if _off() or str(path) in _waiting:
            return
        _waiting.add(str(path))

    def wait() -> None:
        try:
            while not _switched_on(path):
                sleep(LOOK_AGAIN_SECONDS)
            keep_time(check())
        except Exception as error:  # a database from a newer version, for example: the app says so itself
            logger.info("The daily check's timer did not start: %s", error)
        finally:
            with _guard:
                _waiting.discard(str(path))

    threading.Thread(target=wait, name="daily-check-start", daemon=True).start()


def start_with_host(runtime: Any) -> None:
    """Called when Hermes loads the plugin.

    Only this process's own database counts. Every bot's gateway would otherwise keep time for the one the app uses.
    """
    if stays_running(runtime):
        path = own_db_path()  # asked for here: Hermes binds the profile to this call, not to a new thread
        keep_time_when_on(path, lambda: DailyCheck(open_store(path)))
